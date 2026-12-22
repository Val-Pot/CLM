"""End-to-end tests for the composed SQLite ContributionInput application."""
import unittest

from tools.command_layer.contribution_input_application import (
    CREATE_OWN, OWN_QUERY, PROJECT_QUERY,
    build_contribution_input_application,
    build_contribution_input_ci_application,
)
from tools.command_layer.core import AuthorizationFacts, CommandError
from tools.command_layer.query import QueryAccessFacts, QueryRequest
from tools.command_layer.sqlite_adapters import (
    SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory,
)
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

from contribution_input_create_own_contract_test import (
    CreateOwnContributionInputTests,
)


class _NoopLocks:
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class _CountingRepositoryBundleFactory:
    def __init__(self):
        self.delegate = SQLiteDomainRepositoryBundleFactory()
        self.write_calls = 0
        self.read_calls = 0

    def for_write(self, unit_of_work):
        self.write_calls += 1
        return self.delegate.for_write(unit_of_work)

    def for_read(self, session):
        self.read_calls += 1
        return self.delegate.for_read(session)


class ContributionInputCompositionE2ETests(unittest.TestCase):
    """Exercise command, audit and read models through one composition root."""

    def setUp(self):
        self.fixture = CreateOwnContributionInputTests()
        self.fixture.setUp()
        f = self.fixture

        def authorize(uow, actor, project_id, permission_code):
            user = uow.execute(
                "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
            ).fetchone()
            participant = uow.execute(
                """SELECT project_participant_id,status,left_at
                   FROM project_participants WHERE project_id=? AND user_id=?""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            if participant is None:
                raise CommandError("FORBIDDEN", "active participant is required")
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=(participant[1] == "ACTIVE" and participant[2] is None),
                participant_id=participant[0],
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=(permission_code == CREATE_OWN and f.allowed),
                grant_project_id=project_id,
                grant_permission_code=permission_code,
            )

        self.project_query_allowed = True

        def query_access(actor, project_id, permission_code):
            user = f.db.execute(
                "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
            ).fetchone()
            participant = f.db.execute(
                """SELECT status,left_at FROM project_participants
                   WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL
                   ORDER BY joined_at DESC LIMIT 1""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            allowed = (
                permission_code == "contribution_input.view_own"
                or (permission_code == "contribution_input.view_project"
                    and actor.actor_user_id == f.actor_id
                    and self.project_query_allowed)
            )
            return QueryAccessFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(participant and participant[0] == "ACTIVE"
                                        and participant[1] is None),
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                query_allowed=allowed,
            )

        self.app = build_contribution_input_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: f.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(f.db.execute(
                "PRAGMA database_list"
            ).fetchone()[2]),
            authorization_resolver=authorize,
            query_access_resolver=query_access,
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_event_id_factory=lambda: f.audit_id,
            id_factory=iter((f.input_id, f.assignment_id, bytes.fromhex("0000000000007000800000000000000c"))).__next__,
            clock=lambda: "2026-12-20T09:00:00.000000Z",
        )

    def tearDown(self):
        self.fixture.tearDown()

    def test_adapter_neutral_composition_uses_injected_repository_factory(self):
        f = self.fixture
        repository_factory = _CountingRepositoryBundleFactory()
        app = build_contribution_input_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: f.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(f.db.execute(
                "PRAGMA database_list"
            ).fetchone()[2]),
            repository_bundle_factory=repository_factory,
            authorization_resolver=lambda *args: self._authorization_facts(f, *args),
            query_access_resolver=lambda actor, project, permission: QueryAccessFacts(
                True, True, actor.actor_user_id, project, True
            ),
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_event_id_factory=lambda: f.audit_id,
            id_factory=iter((f.input_id, f.assignment_id, bytes.fromhex("0000000000007000800000000000000c"))).__next__,
            clock=lambda: "2026-12-20T09:00:00.000000Z",
        )

        created = app.command_endpoint.handle(f.request(), f.actor)
        own = app.query_endpoint.handle(QueryRequest(OWN_QUERY, f.project, {}), f.actor)

        self.assertEqual(created.contribution_input_id, f.input_id)
        self.assertEqual(own.data["items"][0]["id"], f.input_id.hex())
        self.assertGreaterEqual(repository_factory.write_calls, 2)
        self.assertGreaterEqual(repository_factory.read_calls, 1)

    def test_create_audit_and_both_read_models_work_through_composition(self):
        f = self.fixture
        created = self.app.command_endpoint.handle(f.request(), f.actor)
        self.assertEqual(created.project_participant_id, f.actor_pp)

        audit = f.db.execute(
            """SELECT actor_user_id,action_code,object_id,result
               FROM audit_events WHERE audit_event_id=?""",
            (f.audit_id,),
        ).fetchone()
        self.assertEqual(
            audit, (f.actor_id, "CONTRIBUTION_INPUT_CREATED", f.input_id, "SUCCESS")
        )

        own = self.app.query_endpoint.handle(
            QueryRequest(OWN_QUERY, f.project, {}), f.actor
        )
        self.assertEqual(len(own.data["items"]), 1)
        self.assertEqual(own.data["items"][0]["id"], f.input_id.hex())
        self.assertEqual(own.data["items"][0]["values"][0]["value"], "1.2500")

        project = self.app.query_endpoint.handle(
            QueryRequest(PROJECT_QUERY, f.project, {}), f.actor
        )
        self.assertEqual(
            [item["id"] for item in project.data["items"]], [f.input_id.hex()]
        )

    def test_audit_failure_rolls_back_composed_command(self):
        f = self.fixture
        failing_app = build_contribution_input_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: f.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(f.db.execute(
                "PRAGMA database_list"
            ).fetchone()[2]),
            authorization_resolver=lambda *args: self._authorization_facts(f, *args),
            query_access_resolver=lambda actor, project, permission: QueryAccessFacts(
                True, True, actor.actor_user_id, project, True
            ),
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_event_id_factory=lambda: b"invalid-id",
            id_factory=iter((f.input_id, f.assignment_id, bytes.fromhex("0000000000007000800000000000000c"))).__next__,
            clock=lambda: "2026-12-20T09:00:00.000000Z",
        )
        with self.assertRaises(CommandError):
            failing_app.command_endpoint.handle(f.request(), f.actor)
        for table in (
            "contribution_inputs", "contribution_input_profile_assignments",
            "contribution_input_values", "audit_events",
        ):
            count = f.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            self.assertEqual(count, 0, table)

    def test_composed_command_rejects_inactive_user_without_writes(self):
        f = self.fixture
        f.db.execute("UPDATE users SET status='INACTIVE' WHERE user_id=?", (f.actor_id,))
        f.db.commit()

        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(f.request(), f.actor)

        self.assertEqual(failure.exception.code, "FORBIDDEN")
        for table in (
            "contribution_inputs", "contribution_input_profile_assignments",
            "contribution_input_values", "audit_events",
        ):
            self.assertEqual(
                f.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table
            )

    def test_composed_command_rejects_inactive_membership_without_writes(self):
        f = self.fixture
        f.db.execute(
            "UPDATE project_participants SET status='LEFT',left_at=? "
            "WHERE project_participant_id=?",
            ("2026-12-20T09:00:00.000000Z", f.actor_pp),
        )
        f.db.commit()

        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(f.request(), f.actor)

        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(
            f.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0], 0
        )
        self.assertEqual(
            f.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 0
        )

    def test_composed_command_rejects_foreign_project_without_writes(self):
        f = self.fixture
        from tools.command_layer.core import CommandRequest

        foreign_request = CommandRequest(CREATE_OWN, f.other_project, f.request().payload)
        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(foreign_request, f.actor)

        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(
            f.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0], 0
        )
        self.assertEqual(
            f.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 0
        )

    def test_composed_queries_reject_project_without_active_membership(self):
        f = self.fixture
        for query_name in (OWN_QUERY, PROJECT_QUERY):
            with self.subTest(query=query_name):
                with self.assertRaises(CommandError) as failure:
                    self.app.query_endpoint.handle(
                        QueryRequest(query_name, f.other_project, {}), f.actor
                    )
                self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_composed_project_query_requires_its_exact_permission(self):
        f = self.fixture
        self.project_query_allowed = False

        with self.assertRaises(CommandError) as failure:
            self.app.query_endpoint.handle(
                QueryRequest(PROJECT_QUERY, f.project, {}), f.actor
            )

        self.assertEqual(failure.exception.code, "FORBIDDEN")

    @staticmethod
    def _authorization_facts(f, uow, actor, project_id, permission_code):
        participant = uow.execute(
            """SELECT project_participant_id,status,left_at FROM project_participants
               WHERE project_id=? AND user_id=?""",
            (project_id, actor.actor_user_id),
        ).fetchone()
        user = uow.execute(
            "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
        ).fetchone()
        return AuthorizationFacts(
            user_active=bool(user and user[0] == "ACTIVE"),
            participant_active=bool(participant and participant[1] == "ACTIVE"
                                    and participant[2] is None),
            participant_id=participant[0],
            participant_user_id=actor.actor_user_id,
            participant_project_id=project_id,
            direct_grant_valid=True,
            grant_project_id=project_id,
            grant_permission_code=permission_code,
        )


if __name__ == "__main__":
    unittest.main()
