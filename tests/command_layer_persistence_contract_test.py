"""Executable contract tests for persistence-neutral application interfaces."""
import ast
import inspect
import sqlite3
import unittest

from tools.command_layer.persistence import (
    CallableUnitOfWorkFactory,
    ReadOnlySession,
    ReadOnlySessionFactory,
    UnitOfWork,
    UnitOfWorkFactory,
    TransactionalUnitOfWork,
    UnitOfWorkAccess,
)
from tools.command_layer import core, query, repositories
from tools.command_layer.core import CommandError
from tools.command_layer.sqlite_adapters import (
    SQLiteReadOnlySessionFactory,
    SQLiteUnitOfWork,
    SQLiteUnitOfWorkFactory,
)


class _FakeUnitOfWork:
    def __init__(self):
        self.active = True

    def execute(self, statement, parameters=()):
        return statement, parameters

    def executemany(self, statement, parameters):
        return statement, parameters

    def _commit(self):
        self.active = False

    def _rollback(self):
        self.active = False

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        if exc_type:
            self._rollback()
        return False


class _FakeTransactionalUnitOfWork(_FakeUnitOfWork):
    pass


class _FakeReadOnlySession:
    def __init__(self):
        self.active = True

    def fetch_one(self, statement, parameters=()):
        return None

    def fetch_all(self, statement, parameters=()):
        return []

    def close(self):
        self.active = False


class _FakeReadOnlySessionFactory:
    def open(self):
        return _FakeReadOnlySession()


class PersistenceContractTests(unittest.TestCase):
    def test_unit_of_work_contract_is_database_neutral(self):
        uow = _FakeUnitOfWork()
        self.assertIsInstance(uow, UnitOfWork)
        factory = CallableUnitOfWorkFactory(lambda: _FakeUnitOfWork())
        self.assertIsInstance(factory, UnitOfWorkFactory)
        with factory.begin() as opened:
            self.assertTrue(opened.active)
            access = UnitOfWorkAccess(_FakeTransactionalUnitOfWork())
            self.assertFalse(hasattr(access, "_commit"))
            self.assertFalse(hasattr(access, "_rollback"))

    def test_read_only_session_contract_has_only_read_capabilities(self):
        session = _FakeReadOnlySession()
        factory = _FakeReadOnlySessionFactory()
        self.assertIsInstance(session, ReadOnlySession)
        self.assertIsInstance(factory, ReadOnlySessionFactory)
        self.assertIsNone(session.fetch_one("select 1"))
        self.assertEqual(session.fetch_all("select 1"), [])
        self.assertFalse(hasattr(session, "execute_write"))

    def test_application_modules_do_not_import_sqlite_or_expose_sqlite_types(self):
        for module in (core, query, repositories):
            source = inspect.getsource(module)
            tree = ast.parse(source)
            imports = {
                alias.name
                for node in ast.walk(tree)
                if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names
            }
            self.assertNotIn("sqlite3", imports, module.__name__)
            self.assertNotIn("SQLiteUnitOfWork", source, module.__name__)
            self.assertNotIn("SQLiteReadOnlySession", source, module.__name__)

    def test_dispatchers_and_endpoints_accept_only_neutral_dependencies(self):
        from tools.command_layer.core import (
            CommandDispatcher, CommandEndpoint, CommandExecutionPipeline,
        )
        from tools.command_layer.query import QueryDispatcher
        self.assertNotIn("connection", inspect.signature(CommandExecutionPipeline.execute).parameters)
        self.assertNotIn("connection", inspect.signature(CommandDispatcher.dispatch).parameters)
        self.assertNotIn("connection", inspect.signature(CommandEndpoint.__init__).parameters)
        self.assertNotIn("database_path", inspect.signature(QueryDispatcher.__init__).parameters)

    def test_sqlite_unit_of_work_factory_commit_rollback_and_context_lifecycle(self):
        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        factory = SQLiteUnitOfWorkFactory(lambda: connection)
        self.assertIsInstance(factory, UnitOfWorkFactory)

        with factory.begin() as uow:
            self.assertIsInstance(uow, UnitOfWork)
            uow.execute("INSERT INTO sample(value) VALUES (?)", ("committed",))
            uow._commit()
        self.assertEqual(
            connection.execute("SELECT value FROM sample").fetchall(), [("committed",)]
        )

        with self.assertRaises(RuntimeError):
            with factory.begin() as uow:
                uow.execute("INSERT INTO sample(value) VALUES (?)", ("rolled-back",))
                raise RuntimeError("abort transaction")
        self.assertEqual(
            connection.execute("SELECT value FROM sample").fetchall(), [("committed",)]
        )

        with factory.begin() as uow:
            uow.execute("INSERT INTO sample(value) VALUES (?)", ("implicit-rollback",))
        self.assertEqual(
            connection.execute("SELECT value FROM sample").fetchall(), [("committed",)]
        )
        connection.close()

    def test_sqlite_unit_of_work_rejects_use_outside_active_scope(self):
        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE TABLE sample (value TEXT)")
        uow = SQLiteUnitOfWork(connection)
        with self.assertRaises(CommandError):
            uow.execute("SELECT 1")
        with uow:
            uow._commit()
        with self.assertRaises(CommandError):
            uow.execute("SELECT 1")
        connection.close()

    def test_sqlite_unit_of_work_factory_rejects_invalid_connection_provider(self):
        with self.assertRaises(CommandError):
            SQLiteUnitOfWorkFactory(lambda: object()).begin()

    def test_sqlite_read_only_factory_opens_and_closes_read_sessions(self):
        connection = sqlite3.connect(":memory:")
        connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
        connection.execute("INSERT INTO sample(value) VALUES ('visible')")
        connection.commit()
        # Read-only factory intentionally requires a file-backed database.
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "readonly.sqlite"
            file_db = sqlite3.connect(database)
            file_db.execute("CREATE TABLE sample (value TEXT NOT NULL)")
            file_db.execute("INSERT INTO sample(value) VALUES ('visible')")
            file_db.commit()
            file_db.close()

            factory = SQLiteReadOnlySessionFactory(database)
            self.assertIsInstance(factory, ReadOnlySessionFactory)
            with factory.open() as session:
                self.assertIsInstance(session, ReadOnlySession)
                self.assertEqual(session.fetch_one("SELECT value FROM sample")[0], "visible")
                with self.assertRaises(CommandError):
                    session.fetch_one("DELETE FROM sample")
            self.assertFalse(session.active)
            with self.assertRaises(CommandError):
                session.fetch_one("SELECT value FROM sample")
        connection.close()

    def test_sqlite_read_only_factory_rejects_missing_database(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as directory:
            factory = SQLiteReadOnlySessionFactory(Path(directory) / "missing.sqlite")
            with self.assertRaises(CommandError) as failure:
                factory.open()
            self.assertEqual(failure.exception.code, "NOT_FOUND")


if __name__ == "__main__":
    unittest.main(verbosity=2)
