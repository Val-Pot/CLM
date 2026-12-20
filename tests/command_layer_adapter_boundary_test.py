"""CI tests for Web/MCP delivery adapter application boundaries."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.adapters import (
    MCPAdapterFixture, PrincipalResolver, ResolvedPrincipal, WebAdapterFixture,
)
from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandDefinition, CommandDispatcher,
    CommandEndpoint, CommandError, CommandRegistry, LockBackend, LockPlan,
)
from tools.command_layer.query import (
    QueryAccessFacts, QueryDefinition, QueryDispatcher, QueryEndpoint,
    QueryRegistry, ReadModel,
)
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.command_layer.repositories import WriteRepository


class AdapterStateReadRepository:
    def __init__(self, session):
        self._session = session

    def get_value(self, project_id):
        row = self._session.fetch_one(
            "SELECT value FROM project_state WHERE project_id = ?", (project_id,)
        )
        return row[0]


class AdapterReadRepositoryBundleFactory:
    def for_read(self, session):
        class Bundle:
            def __init__(self, active_session):
                self.state = AdapterStateReadRepository(active_session)
        return Bundle(session)


class NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class AdapterBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "adapter-boundary.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("""
            CREATE TABLE project_state (
                project_id BLOB PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        self.project = bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f")
        self.actor_id = bytes.fromhex("01890f3e7c007cc398c4dc0c0c07398f")
        self.other_actor_id = bytes.fromhex("01890f3e7c047cc398c4dc0c0c07398f")
        self.participant = bytes.fromhex("01890f3e7c027cc398c4dc0c0c07398f")
        self.db.execute("INSERT INTO project_state VALUES (?, 'initial')", (self.project,))
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.other_actor = ActorContext(self.other_actor_id)
        self.resolved_actors = []
        self.command_facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.participant,
            participant_user_id=self.actor_id,
            participant_project_id=self.project,
            direct_grant_valid=True,
            grant_project_id=self.project,
            grant_permission_code="sample.update",
        )

        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="project.set_value",
            permission_code="sample.update",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=self.command_handler,
        ))
        registry.freeze()
        dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=self.authorization_resolver,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_writer=lambda context, result: None,
        )
        self.command_endpoint = CommandEndpoint(dispatcher)

        queries = QueryRegistry()
        queries.register(QueryDefinition(
            "project.read",
            lambda actor, project, filters: QueryAccessFacts(
                True, True, actor.actor_user_id, project, actor.actor_user_id == self.actor_id
            ),
            lambda repo, actor, project, filters: ReadModel({
                "value": repo.state.get_value(project)
            }),
        ))
        queries.freeze()
        self.query_endpoint = QueryEndpoint(QueryDispatcher(queries, SQLiteReadOnlySessionFactory(self.path), AdapterReadRepositoryBundleFactory()))

        self.principals = {
            "web-session-valid": ResolvedPrincipal(self.actor, "web:test-client"),
            "mcp-client-valid": ResolvedPrincipal(self.actor, "mcp:test-client"),
            "other-user-session": ResolvedPrincipal(self.other_actor, "web:test-client"),
        }
        self.resolver = PrincipalResolver(self.resolve_credential)
        self.web = WebAdapterFixture(self.resolver, self.command_endpoint, self.query_endpoint)
        self.mcp = MCPAdapterFixture(self.resolver, self.command_endpoint, self.query_endpoint)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def resolve_credential(self, credential):
        if credential not in self.principals:
            raise CommandError("FORBIDDEN", "credential is not authenticated")
        principal = self.principals[credential]
        self.resolved_actors.append(principal.actor.actor_user_id)
        return principal

    def authorization_resolver(self, uow, actor, project_id, permission_code):
        self.assertEqual(actor.actor_user_id, self.actor_id)
        self.assertEqual(project_id, self.project)
        self.assertEqual(permission_code, "sample.update")
        return self.command_facts

    def command_handler(self, context, payload):
        WriteRepository(context).execute_write(
            "UPDATE project_state SET value = ? WHERE project_id = ?",
            (payload["value"], context.project_id),
        )
        return {"updated": True}

    def command_envelope(self, value="via-adapter"):
        return {
            "command_name": "project.set_value",
            "project_id": str(__import__("uuid").UUID(bytes=self.project)),
            "payload": {"value": value},
        }

    def query_envelope(self):
        return {
            "query_name": "project.read",
            "project_id": str(__import__("uuid").UUID(bytes=self.project)),
            "filters": {},
        }

    def test_web_adapter_routes_command_and_query_through_endpoints(self):
        result = self.web.handle_command(self.command_envelope(), "web-session-valid")
        self.assertEqual(result, {"ok": True, "data": {"updated": True}})
        query = self.web.handle_query(self.query_envelope(), "web-session-valid")
        self.assertEqual(query, {"ok": True, "data": {"value": "via-adapter"}})

    def test_mcp_adapter_routes_command_and_query_through_endpoints(self):
        result = self.mcp.handle_command(self.command_envelope("from-mcp"), "mcp-client-valid")
        self.assertEqual(result, {"ok": True, "data": {"updated": True}})
        query = self.mcp.handle_query(self.query_envelope(), "mcp-client-valid")
        self.assertEqual(query, {"ok": True, "data": {"value": "from-mcp"}})

    def test_actor_in_payload_cannot_replace_resolved_actor(self):
        envelope = self.command_envelope()
        envelope["payload"]["actor_user_id"] = str(__import__("uuid").UUID(bytes=self.other_actor_id))
        result = self.web.handle_command(envelope, "web-session-valid")
        self.assertEqual(result["ok"], True)
        self.assertEqual(self.resolved_actors[-1], self.actor_id)
        self.assertEqual(self.db.execute(
            "SELECT value FROM project_state WHERE project_id = ?", (self.project,)
        ).fetchone()[0], "via-adapter")

    def test_top_level_actor_permission_and_scope_overrides_are_rejected(self):
        for field, value in (
            ("actor_user_id", "spoofed"),
            ("permission_code", "admin"),
            ("role", "Founder"),
            ("scope", "ALL"),
        ):
            envelope = self.command_envelope()
            envelope[field] = value
            result = self.web.handle_command(envelope, "web-session-valid")
            self.assertFalse(result["ok"], field)
            self.assertEqual(result["error"]["code"], "INVALID_REQUEST", field)

    def test_invalid_credentials_fail_closed_for_both_adapters(self):
        self.assertEqual(
            self.web.handle_command(self.command_envelope(), "invalid")["error"]["code"],
            "FORBIDDEN",
        )
        self.assertEqual(
            self.mcp.handle_query(self.query_envelope(), "invalid")["error"]["code"],
            "FORBIDDEN",
        )

    def test_query_access_denial_is_preserved_by_web_and_mcp(self):
        self.assertEqual(
            self.web.handle_query(self.query_envelope(), "other-user-session")["error"]["code"],
            "FORBIDDEN",
        )
        self.assertEqual(
            self.mcp.handle_query(self.query_envelope(), "other-user-session")["error"]["code"],
            "FORBIDDEN",
        )

    def test_unknown_names_are_rejected_by_application_registries(self):
        command = self.command_envelope()
        command["command_name"] = "project.raw_sql"
        self.assertEqual(
            self.web.handle_command(command, "web-session-valid")["error"]["code"],
            "INVALID_REQUEST",
        )
        query = self.query_envelope()
        query["query_name"] = "project.dump_everything"
        self.assertEqual(
            self.mcp.handle_query(query, "mcp-client-valid")["error"]["code"],
            "INVALID_REQUEST",
        )

    def test_adapters_expose_no_database_or_repository_handles(self):
        for adapter in (self.web, self.mcp):
            for name in ("connection", "database", "repository", "dispatcher",
                         "command_endpoint", "query_endpoint", "principal_resolver"):
                self.assertFalse(hasattr(adapter, name), name)

    def test_web_and_mcp_adapter_errors_are_sanitized_and_consistent(self):
        secret = "database-password=must-not-leak"

        def fail(request, actor):
            raise CommandError("INTERNAL_ERROR", secret)

        self.command_endpoint.handle = fail
        web_result = self.web.handle_command(self.command_envelope(), "web-session-valid")
        mcp_result = self.mcp.handle_command(self.command_envelope(), "mcp-client-valid")

        expected = {
            "ok": False,
            "error": {
                "code": "INTERNAL_ERROR",
                "message": "Application operation failed",
            },
        }
        self.assertEqual(web_result, expected)
        self.assertEqual(mcp_result, expected)
        self.assertNotIn(secret, repr(web_result))
        self.assertNotIn(secret, repr(mcp_result))

    def test_unknown_application_error_codes_are_mapped_to_internal_error(self):
        self.command_endpoint.handle = lambda request, actor: (_ for _ in ()).throw(
            CommandError("DATABASE_FAILURE", "driver details must not leak")
        )
        result = self.web.handle_command(self.command_envelope(), "web-session-valid")
        self.assertEqual(
            result,
            {
                "ok": False,
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Application operation failed",
                },
            },
        )

    def test_known_public_error_and_unexpected_exception_are_sanitized(self):
        secret = "sql=SELECT * FROM private_table"

        self.command_endpoint.handle = lambda request, actor: (_ for _ in ()).throw(
            CommandError("FORBIDDEN", secret)
        )
        for adapter, credential in (
            (self.web, "web-session-valid"),
            (self.mcp, "mcp-client-valid"),
        ):
            denied = adapter.handle_command(self.command_envelope(), credential)
            self.assertEqual(
                denied["error"],
                {"code": "FORBIDDEN", "message": "Request is not authorized"},
            )
            self.assertNotIn(secret, repr(denied))

        self.command_endpoint.handle = lambda request, actor: (_ for _ in ()).throw(
            RuntimeError(secret)
        )
        for adapter, credential in (
            (self.web, "web-session-valid"),
            (self.mcp, "mcp-client-valid"),
        ):
            failed = adapter.handle_command(self.command_envelope(), credential)
            self.assertEqual(
                failed["error"],
                {"code": "INTERNAL_ERROR", "message": "Application operation failed"},
            )
            self.assertNotIn(secret, repr(failed))

    def test_transport_envelope_is_strict(self):
        result = self.web.handle_query(
            {"query_name": "project.read", "project_id": self.query_envelope()["project_id"],
             "filters": {}, "sql": "SELECT * FROM project_state"},
            "web-session-valid",
        )
        self.assertEqual(result["error"]["code"], "INVALID_REQUEST")



    def test_mcp_rejects_non_mapping_and_malformed_command_payloads(self):
        cases = (
            None,
            [],
            {"command_name": "project.set_value", "project_id": self.command_envelope()["project_id"]},
            {**self.command_envelope(), "payload": []},
            {**self.command_envelope(), "payload": {"value": "x"}, "extra": "not-allowed"},
        )
        for envelope in cases:
            with self.subTest(envelope=envelope):
                result = self.mcp.handle_command(envelope, "mcp-client-valid")
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], "INVALID_REQUEST")

    def test_mcp_rejects_malformed_query_and_filter_envelopes(self):
        cases = (
            None,
            [],
            {"query_name": "project.read", "project_id": self.query_envelope()["project_id"]},
            {**self.query_envelope(), "filters": []},
            {**self.query_envelope(), "filters": {}, "actor_user_id": "spoofed"},
        )
        for envelope in cases:
            with self.subTest(envelope=envelope):
                result = self.mcp.handle_query(envelope, "mcp-client-valid")
                self.assertFalse(result["ok"])
                self.assertEqual(result["error"]["code"], "INVALID_REQUEST")

    def test_mcp_rejects_non_uuidv7_project_identifiers_before_endpoint_dispatch(self):
        envelope = self.command_envelope()
        envelope["project_id"] = "01890f3e-7c01-1cc3-98c4-dc0c0c07398f"
        before = self.db.execute(
            "SELECT value FROM project_state WHERE project_id = ?", (self.project,)
        ).fetchone()[0]
        result = self.mcp.handle_command(envelope, "mcp-client-valid")
        after = self.db.execute(
            "SELECT value FROM project_state WHERE project_id = ?", (self.project,)
        ).fetchone()[0]
        self.assertEqual(result["error"]["code"], "INVALID_REQUEST")
        self.assertEqual(after, before)

    def test_mcp_resolves_identity_out_of_band_and_ignores_query_identity_fields(self):
        envelope = self.query_envelope()
        envelope["filters"] = {"actor_user_id": str(__import__("uuid").UUID(bytes=self.other_actor_id))}
        result = self.mcp.handle_query(envelope, "mcp-client-valid")
        self.assertEqual(result, {"ok": True, "data": {"value": "initial"}})
        self.assertEqual(self.resolved_actors[-1], self.actor_id)

    def test_mcp_invalid_principal_resolver_result_fails_closed(self):
        adapter = MCPAdapterFixture(
            PrincipalResolver(lambda credential: {"actor": self.actor}),
            self.command_endpoint,
            self.query_endpoint,
        )
        result = adapter.handle_query(self.query_envelope(), "credential")
        self.assertEqual(result["error"]["code"], "FORBIDDEN")
        self.assertEqual(result["error"]["message"], "Request is not authorized")


    def test_all_application_error_codes_have_stable_non_sensitive_adapter_mapping(self):
        cases = (
            ("INVALID_REQUEST", "INVALID_REQUEST", "Request is invalid"),
            ("NOT_FOUND", "FORBIDDEN", "Request is not authorized"),
            ("FORBIDDEN", "FORBIDDEN", "Request is not authorized"),
            ("STATE_CONFLICT", "STATE_CONFLICT", "Request conflicts with the current state"),
            ("DOMAIN_INVARIANT", "STATE_CONFLICT", "Request conflicts with the current state"),
            ("REVIEW_LOCKED", "STATE_CONFLICT", "Request conflicts with the current state"),
            ("CONCURRENCY_RETRY_EXHAUSTED", "STATE_CONFLICT",
             "Request conflicts with the current state"),
            ("INTERNAL_ERROR", "INTERNAL_ERROR", "Application operation failed"),
        )
        secret = "SQL constraint failed: private_table row=foreign-object-id"
        for source_code, public_code, public_message in cases:
            with self.subTest(source_code=source_code):
                self.command_endpoint.handle = lambda request, actor, code=source_code: (
                    (_ for _ in ()).throw(CommandError(code, secret))
                )
                for adapter, credential in (
                    (self.web, "web-session-valid"),
                    (self.mcp, "mcp-client-valid"),
                ):
                    result = adapter.handle_command(self.command_envelope(), credential)
                    self.assertEqual(
                        result,
                        {"ok": False, "error": {
                            "code": public_code, "message": public_message
                        }},
                    )
                    self.assertNotIn(secret, repr(result))
                    self.assertNotIn("private_table", repr(result))
                    self.assertNotIn("foreign-object-id", repr(result))

    def test_query_endpoint_database_exceptions_are_sanitized_for_both_adapters(self):
        secret = "sqlite3.IntegrityError: UNIQUE constraint failed: secret_table.secret"

        def fail(request, actor):
            raise RuntimeError(secret)

        self.query_endpoint.handle = fail
        for adapter, credential in (
            (self.web, "web-session-valid"),
            (self.mcp, "mcp-client-valid"),
        ):
            result = adapter.handle_query(self.query_envelope(), credential)
            self.assertEqual(
                result,
                {"ok": False, "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Application operation failed",
                }},
            )
            self.assertNotIn(secret, repr(result))
            self.assertNotIn("secret_table", repr(result))

    def test_principal_resolver_exception_details_never_reach_adapter_response(self):
        secret = "token=private; database=internal"

        def fail(credential):
            raise RuntimeError(secret)

        adapter = MCPAdapterFixture(
            PrincipalResolver(fail), self.command_endpoint, self.query_endpoint
        )
        result = adapter.handle_command(self.command_envelope(), "credential")
        self.assertEqual(
            result,
            {"ok": False, "error": {
                "code": "FORBIDDEN", "message": "Request is not authorized"
            }},
        )
        self.assertNotIn(secret, repr(result))
        self.assertNotIn("private", repr(result))


    def test_query_not_found_and_domain_errors_are_collapsed_to_safe_public_codes(self):
        cases = (
            ("NOT_FOUND", "FORBIDDEN", "Request is not authorized"),
            ("FORBIDDEN", "FORBIDDEN", "Request is not authorized"),
            ("DOMAIN_INVARIANT", "STATE_CONFLICT",
             "Request conflicts with the current state"),
            ("REVIEW_LOCKED", "STATE_CONFLICT",
             "Request conflicts with the current state"),
            ("CONCURRENCY_RETRY_EXHAUSTED", "STATE_CONFLICT",
             "Request conflicts with the current state"),
        )
        secret = "private Evidence ID=01890f3e-7c01-7cc3-98c4-dc0c0c07398f"

        for source_code, public_code, public_message in cases:
            with self.subTest(source_code=source_code):
                def fail(request, actor, code=source_code):
                    raise CommandError(code, secret)

                self.query_endpoint.handle = fail
                for adapter, credential in (
                    (self.web, "web-session-valid"),
                    (self.mcp, "mcp-client-valid"),
                ):
                    result = adapter.handle_query(self.query_envelope(), credential)
                    self.assertEqual(
                        result,
                        {"ok": False, "error": {
                            "code": public_code, "message": public_message
                        }},
                    )
                    self.assertNotIn(secret, repr(result))
                    self.assertNotIn("01890f3e", repr(result))

if __name__ == "__main__":
    unittest.main()
