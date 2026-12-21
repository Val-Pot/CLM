import unittest
from contextlib import contextmanager

from tools.command_layer.contribution_input_application import (
    ASSIGN_RULE, CREATE_OWN, OWN_QUERY, PROJECT_QUERY,
    build_contribution_input_ci_application,
)
from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.persistence import UnitOfWorkFactory, ReadOnlySessionFactory


USER = bytes.fromhex("00000000000070008000000000000001")
PROJECT = bytes.fromhex("00000000000070008000000000000002")
PARTICIPANT = bytes.fromhex("00000000000070008000000000000003")
INPUT = bytes.fromhex("00000000000070008000000000000007")


class _Tx:
    active = True
    def execute(self, sql, params=()):
        if "FROM project_participants" in sql:
            return _Row((PARTICIPANT,))
        raise AssertionError("unexpected SQL in denied command test")
    def executemany(self, sql, params):
        raise AssertionError("unexpected SQL")
    def _commit(self):
        self.active = False
    def _rollback(self):
        self.active = False


class _Row:
    def __init__(self, value):
        self.value = value
    def fetchone(self):
        return self.value


class _UowFactory:
    @contextmanager
    def begin(self):
        tx = _Tx()
        try:
            yield tx
        finally:
            if tx.active:
                tx._rollback()


class _ReadSession:
    active = True
    def fetch_one(self, sql, params=()):
        raise AssertionError("read must be denied before SQL")
    def fetch_all(self, sql, params=()):
        raise AssertionError("read must be denied before SQL")
    def close(self):
        self.active = False


class _ReadFactory:
    @contextmanager
    def open(self):
        session = _ReadSession()
        try:
            yield session
        finally:
            session.close()


class ContributionInputApplicationTests(unittest.TestCase):
    def setUp(self):
        self.actor = ActorContext(USER)
        self.app = build_contribution_input_ci_application(
            unit_of_work_factory=_UowFactory(),
            read_only_session_factory=_ReadFactory(),
            authorization_resolver=lambda *args: None,
            query_access_resolver=lambda actor, project, permission: QueryAccessFacts(
                user_active=True,
                participant_active=True,
                participant_user_id=USER,
                participant_project_id=project,
                query_allowed=False,
            ),
            lock_backend_factory=lambda uow: _Locks(),
            audit_event_id_factory=lambda: bytes.fromhex("00000000000070008000000000000004"),
            id_factory=lambda: bytes.fromhex("00000000000070008000000000000005"),
            clock=lambda: "2026-12-20T09:00:00.000000Z",
        )

    def test_real_mvp_slice_is_registered_and_frozen(self):
        self.assertTrue(self.app.command_registry.frozen)
        self.assertEqual(
            set(self.app.command_registry.definitions),
            {CREATE_OWN, ASSIGN_RULE},
        )
        self.assertEqual(
            self.app.command_registry.get(ASSIGN_RULE).permission_code,
            "contribution_input.assign_rule",
        )
        self.app.query_registry.get(OWN_QUERY)
        self.app.query_registry.get(PROJECT_QUERY)
        with self.assertRaises(CommandError):
            self.app.command_registry.get("contribution_input.create_for_other")

    def test_rule_assignment_lock_plan_includes_project_and_input_anchor(self):
        definition = self.app.command_registry.get(ASSIGN_RULE)
        plan = definition.lock_plan_resolver(
            {"contribution_input_id": INPUT}, self.actor, PROJECT
        )
        self.assertEqual(
            plan.acquisition_sequence(),
            (("Project", PROJECT), ("ContributionInput", INPUT)),
        )

    def test_invalid_rule_assignment_target_is_rejected_before_locking(self):
        definition = self.app.command_registry.get(ASSIGN_RULE)
        with self.assertRaises(CommandError) as failure:
            definition.lock_plan_resolver({}, self.actor, PROJECT)
        self.assertEqual(failure.exception.code, "INVALID_REQUEST")

    def test_query_access_is_checked_before_read_model_sql(self):
        from tools.command_layer.query import QueryRequest
        with self.assertRaises(CommandError) as failure:
            self.app.query_endpoint.handle(
                QueryRequest(OWN_QUERY, PROJECT, {}),
                self.actor,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_command_requires_existing_trusted_authorization_resolver(self):
        from tools.command_layer.core import CommandRequest
        with self.assertRaises(CommandError):
            self.app.command_endpoint.handle(
                CommandRequest(CREATE_OWN, PROJECT, {
                    "contribution_type_id": bytes.fromhex("00000000000070008000000000000006"),
                    "input_kind": "WORK_RESULT",
                }),
                self.actor,
            )


class _Locks:
    def lock_project_anchor(self, project_id):
        pass
    def lock_resource(self, resource_type, resource_id):
        pass


if __name__ == "__main__":
    unittest.main()
