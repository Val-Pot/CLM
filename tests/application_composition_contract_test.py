import unittest
from contextlib import contextmanager

from tools.command_layer.application import build_ci_application
from tools.command_layer.core import CommandDefinition, CommandError, LockPlan
from tools.command_layer.query import QueryDefinition, ReadModel
from tools.command_layer.persistence import UnitOfWorkFactory, ReadOnlySessionFactory


class _Transaction:
    active = True
    def execute(self, statement, parameters=()):
        raise AssertionError("composition test must not execute SQL")
    def executemany(self, statement, parameters):
        raise AssertionError("composition test must not execute SQL")
    def _commit(self):
        self.active = False
    def _rollback(self):
        self.active = False


class _UowFactory:
    @contextmanager
    def begin(self):
        tx = _Transaction()
        try:
            yield tx
        finally:
            if tx.active:
                tx._rollback()


class _ReadSession:
    active = True
    def fetch_one(self, statement, parameters=()):
        raise AssertionError("composition test must not execute SQL")
    def fetch_all(self, statement, parameters=()):
        raise AssertionError("composition test must not execute SQL")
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


class ApplicationCompositionTests(unittest.TestCase):
    def setUp(self):
        self.uow_factory = _UowFactory()
        self.read_factory = _ReadFactory()
        self.assertIsInstance(self.uow_factory, UnitOfWorkFactory)
        self.assertIsInstance(self.read_factory, ReadOnlySessionFactory)

    def build(self, commands=(), queries=()):
        return build_ci_application(
            command_definitions=commands,
            query_definitions=queries,
            unit_of_work_factory=self.uow_factory,
            read_only_session_factory=self.read_factory,
            authorization_resolver=lambda *args: None,
            lock_backend_factory=lambda *args: None,
            audit_writer=lambda *args: None,
        )

    def test_composition_freezes_both_registries_and_exposes_only_supplied_names(self):
        command = CommandDefinition(
            name="test.command",
            permission_code="test.permission",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=lambda context, payload: {"ok": True},
        )
        query = QueryDefinition(
            name="test.query",
            access_resolver=lambda actor, project, filters: None,
            handler=lambda repo, actor, project, filters: ReadModel({"ok": True}),
        )
        app = self.build([command], [query])
        self.assertTrue(app.command_registry.frozen)
        self.assertTrue(app.query_registry._QueryRegistry__frozen)
        self.assertEqual(tuple(app.command_registry.definitions), ("test.command",))
        with self.assertRaises(CommandError):
            app.command_registry.get("not.registered")
        with self.assertRaises(CommandError):
            app.query_registry.get("not.registered")

    def test_empty_definitions_do_not_create_implicit_endpoints(self):
        app = self.build()
        self.assertEqual(dict(app.command_registry.definitions), {})
        with self.assertRaises(CommandError):
            app.command_registry.get("contribution.recognize")
        with self.assertRaises(CommandError):
            app.query_registry.get("ledger.balance")

    def test_duplicate_command_or_query_name_fails_closed(self):
        command = CommandDefinition(
            name="duplicate",
            permission_code="test.permission",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=lambda context, payload: None,
        )
        with self.assertRaises(CommandError):
            self.build([command, command])
        query = QueryDefinition(
            name="duplicate",
            access_resolver=lambda actor, project, filters: None,
            handler=lambda repo, actor, project, filters: ReadModel({}),
        )
        with self.assertRaises(CommandError):
            self.build(queries=[query, query])

    def test_missing_shared_security_dependency_is_rejected(self):
        with self.assertRaises(CommandError):
            build_ci_application(
                command_definitions=(),
                query_definitions=(),
                unit_of_work_factory=self.uow_factory,
                read_only_session_factory=self.read_factory,
                authorization_resolver=None,
                lock_backend_factory=lambda *args: None,
                audit_writer=lambda *args: None,
            )


if __name__ == "__main__":
    unittest.main()
