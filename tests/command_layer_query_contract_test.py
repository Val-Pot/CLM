"""CI tests for named Query Layer and read-only access contracts."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.query import (
    QueryAccessFacts, QueryDefinition, QueryDispatcher, QueryEndpoint,
    QueryRegistry, QueryRequest, ReadModel, ReadOnlyQueryRepository,
)


from tools.command_layer.sqlite_adapters import SQLiteReadOnlySession, SQLiteReadOnlySessionFactory


class QueryLayerContractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "clm-query-test.sqlite"
        db = sqlite3.connect(self.path)
        db.execute("CREATE TABLE projects (project_id BLOB PRIMARY KEY, workspace_id BLOB NOT NULL, name TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL)")
        db.execute("CREATE TABLE secret_records (project_id BLOB, secret TEXT NOT NULL)")
        self.project = bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f")
        self.actor_id = bytes.fromhex("01890f3e7c007cc398c4dc0c0c07398f")
        db.execute("INSERT INTO projects VALUES (?, ?, ?, ?, ?)", (self.project, self.actor_id, "Pilot", "ACTIVE", "2026-01-01T00:00:00Z"))
        db.execute("INSERT INTO secret_records VALUES (?, ?)", (self.project, "hidden"))
        db.commit()
        db.close()
        self.actor = ActorContext(self.actor_id)

    def tearDown(self):
        self.temp.cleanup()

    def allowed_facts(self, actor, project, filters):
        return QueryAccessFacts(
            user_active=True, participant_active=True,
            participant_user_id=actor.actor_user_id,
            participant_project_id=project, query_allowed=True,
        )

    def make_dispatcher(self, *, access_resolver=None, handler=None):
        registry = QueryRegistry()
        registry.register(QueryDefinition(
            name="project.summary",
            access_resolver=access_resolver or self.allowed_facts,
            handler=handler or (
                lambda repo, actor, project, filters: ReadModel({
                    "title": repo.fetch_one(
                        "SELECT title FROM projects WHERE project_id = ?", (project,)
                    )[0]
                })
            ),
        ))
        registry.freeze()
        return QueryDispatcher(registry, SQLiteReadOnlySessionFactory(self.path))

    def test_query_request_deeply_detaches_and_freezes_nested_filters(self):
        source = {"limit": 5, "nested": {"ids": ["one"]}}
        request = QueryRequest(
            "project.summary",
            str(__import__("uuid").UUID(bytes=self.project)),
            source,
        )
        source["limit"] = 99
        source["nested"]["ids"].append("two")
        self.assertEqual(request.project_id, self.project)
        self.assertEqual(request.filters["limit"], 5)
        self.assertEqual(request.filters["nested"]["ids"], ["one"])
        with self.assertRaises(TypeError):
            request.filters["limit"] = 10
        with self.assertRaises(TypeError):
            request.filters["nested"]["ids"].append("three")

    def test_read_model_deeply_freezes_nested_output(self):
        source = {"items": [{"name": "original"}]}
        model = ReadModel(source)
        source["items"][0]["name"] = "changed"
        source["items"].append({"name": "later"})
        self.assertEqual(model.data["items"][0]["name"], "original")
        self.assertEqual(len(model.data["items"]), 1)
        with self.assertRaises(TypeError):
            model.data["items"][0]["name"] = "mutated"
        with self.assertRaises(TypeError):
            model.data["items"].append({"name": "mutated"})

    def test_named_query_returns_read_model(self):
        result = self.make_dispatcher().dispatch(
            QueryRequest("project.summary", self.project, {}), self.actor
        )
        self.assertIsInstance(result, ReadModel)
        self.assertEqual(result.data["title"], "Pilot")
        with self.assertRaises(TypeError):
            result.data["title"] = "changed"

    def test_unexpected_access_resolver_error_is_sanitized(self):
        def broken_resolver(*args):
            raise RuntimeError("sensitive resolver internals")
        dispatcher = self.make_dispatcher(access_resolver=broken_resolver)
        with self.assertRaises(CommandError) as failure:
            dispatcher.dispatch(QueryRequest("project.summary", self.project, {}), self.actor)
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertNotIn("sensitive resolver internals", str(failure.exception))

    def test_unexpected_query_handler_error_is_sanitized(self):
        def broken_handler(*args):
            raise RuntimeError("sensitive query internals")
        dispatcher = self.make_dispatcher(handler=broken_handler)
        with self.assertRaises(CommandError) as failure:
            dispatcher.dispatch(QueryRequest("project.summary", self.project, {}), self.actor)
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertNotIn("sensitive query internals", str(failure.exception))

    def test_unknown_query_is_rejected(self):
        with self.assertRaises(CommandError) as failure:
            self.make_dispatcher().dispatch(
                QueryRequest("project.secret_dump", self.project, {}), self.actor
            )
        self.assertEqual(failure.exception.code, "INVALID_REQUEST")

    def test_query_registry_rejects_duplicates_and_mutation_after_freeze(self):
        registry = QueryRegistry()
        definition = QueryDefinition("q", self.allowed_facts, lambda *args: ReadModel({}))
        registry.register(definition)
        with self.assertRaises(CommandError):
            registry.register(definition)
        registry.freeze()
        with self.assertRaises(CommandError):
            registry.register(QueryDefinition("q2", self.allowed_facts, lambda *args: ReadModel({})))

    def test_inactive_or_mismatched_project_membership_is_denied_before_query(self):
        for facts in (
            QueryAccessFacts(False, True, self.actor_id, self.project, True),
            QueryAccessFacts(True, False, self.actor_id, self.project, True),
            QueryAccessFacts(True, True, self.actor_id, bytes.fromhex("01890f3e7c037cc398c4dc0c0c07398f"), True),
            QueryAccessFacts(True, True, self.actor_id, self.project, False),
            QueryAccessFacts(True, True, bytes.fromhex("01890f3e7c047cc398c4dc0c0c07398f"), self.project, True),
        ):
            called = []
            dispatcher = self.make_dispatcher(
                access_resolver=lambda *args, f=facts: f,
                handler=lambda *args: called.append(True) or ReadModel({}),
            )
            with self.assertRaises(CommandError) as failure:
                dispatcher.dispatch(QueryRequest("project.summary", self.project, {}), self.actor)
            self.assertEqual(failure.exception.code, "FORBIDDEN")
            self.assertEqual(called, [])

    def test_query_authorization_denial_happens_before_session_open(self):
        class NeverOpenFactory:
            def open(self):
                raise AssertionError("read session must not open before authorization")

        registry = QueryRegistry()
        registry.register(QueryDefinition(
            name="project.summary",
            access_resolver=lambda *args: QueryAccessFacts(
                user_active=True, participant_active=False,
                participant_user_id=self.actor_id,
                participant_project_id=self.project, query_allowed=True,
            ),
            handler=lambda *args: self.fail("handler must not run after denial"),
        ))
        registry.freeze()
        dispatcher = QueryDispatcher(registry, NeverOpenFactory())
        with self.assertRaises(CommandError) as failure:
            dispatcher.dispatch(QueryRequest("project.summary", self.project, {}), self.actor)
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_read_only_session_denies_mutation_even_through_fetch_api(self):
        with SQLiteReadOnlySession.open(self.path) as session:
            repo = ReadOnlyQueryRepository(session)
            self.assertEqual(repo.fetch_one("SELECT COUNT(*) FROM secret_records")[0], 1)
            with self.assertRaises(CommandError):
                repo.fetch_one("DELETE FROM secret_records")
            with self.assertRaises(CommandError):
                repo.fetch_all("PRAGMA writable_schema=ON")
        db = sqlite3.connect(self.path)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM secret_records").fetchone()[0], 1)
        db.close()

    def test_read_only_session_cannot_be_upgraded_or_attach_database(self):
        with SQLiteReadOnlySession.open(self.path) as session:
            with self.assertRaises(CommandError):
                session._execute("PRAGMA query_only=OFF")
            with self.assertRaises(CommandError):
                session._execute("ATTACH DATABASE ':memory:' AS extra")

    def test_repository_rejects_closed_session(self):
        session = SQLiteReadOnlySession.open(self.path)
        session.close()
        with self.assertRaises(CommandError):
            ReadOnlyQueryRepository(session)

    def test_query_request_does_not_carry_actor_or_permission(self):
        request = QueryRequest("project.summary", self.project, {"actor_user_id": "untrusted"})
        self.assertFalse(hasattr(request, "actor"))
        self.assertFalse(hasattr(request, "permission_code"))
        result = self.make_dispatcher().dispatch(request, self.actor)
        self.assertEqual(result.data["title"], "Pilot")

    def test_query_endpoint_exposes_only_handle(self):
        endpoint = QueryEndpoint(self.make_dispatcher())
        result = endpoint.handle(QueryRequest("project.summary", self.project, {}), self.actor)
        self.assertEqual(result.data["title"], "Pilot")
        for name in ("dispatcher", "connection", "repository", "database_path"):
            self.assertFalse(hasattr(endpoint, name), name)


if __name__ == "__main__":
    unittest.main()
