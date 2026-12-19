"""Contract checks for persistence-neutral application interfaces."""
import ast
import inspect
import sqlite3
from pathlib import Path
import pytest

from tools.command_layer.persistence import (
    CallableUnitOfWorkFactory,
    ReadOnlySession,
    ReadOnlySessionFactory,
    UnitOfWork,
    UnitOfWorkFactory,
)
from tools.command_layer import core, query, repositories
from tools.command_layer.core import CommandError
from tools.command_layer.sqlite_adapters import (
    SQLiteReadOnlySessionFactory,
    SQLiteUnitOfWork,
    SQLiteUnitOfWorkFactory,
)


class _FakeUnitOfWork:
    active = True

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


class _FakeReadOnlySession:
    active = True

    def fetch_one(self, statement, parameters=()):
        return None

    def fetch_all(self, statement, parameters=()):
        return []

    def close(self):
        self.active = False


class _FakeReadOnlySessionFactory:
    def open(self):
        return _FakeReadOnlySession()


def test_unit_of_work_contract_is_database_neutral():
    uow = _FakeUnitOfWork()
    assert isinstance(uow, UnitOfWork)
    factory = CallableUnitOfWorkFactory(lambda: _FakeUnitOfWork())
    assert isinstance(factory, UnitOfWorkFactory)
    with factory.begin() as opened:
        assert opened.active


def test_read_only_session_contract_has_only_read_capabilities():
    session = _FakeReadOnlySession()
    factory = _FakeReadOnlySessionFactory()
    assert isinstance(session, ReadOnlySession)
    assert isinstance(factory, ReadOnlySessionFactory)
    assert session.fetch_one("select 1") is None
    assert session.fetch_all("select 1") == []
    assert not hasattr(session, "execute_write")


def test_application_modules_do_not_import_sqlite_or_expose_sqlite_types():
    for module in (core, query, repositories):
        source = inspect.getsource(module)
        tree = ast.parse(source)
        imports = {
            alias.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        }
        assert "sqlite3" not in imports
        assert "SQLiteUnitOfWork" not in source
        assert "SQLiteReadOnlySession" not in source


def test_dispatchers_and_endpoints_accept_only_neutral_dependencies():
    from tools.command_layer.core import CommandDispatcher, CommandEndpoint, CommandExecutionPipeline
    from tools.command_layer.query import QueryDispatcher
    assert "connection" not in inspect.signature(CommandExecutionPipeline.execute).parameters
    assert "connection" not in inspect.signature(CommandDispatcher.dispatch).parameters
    assert "connection" not in inspect.signature(CommandEndpoint.__init__).parameters
    assert "database_path" not in inspect.signature(QueryDispatcher.__init__).parameters



def test_sqlite_unit_of_work_factory_commit_rollback_and_context_lifecycle(tmp_path):
    database = tmp_path / "uow.sqlite"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
    connection.commit()
    factory = SQLiteUnitOfWorkFactory(lambda: connection)
    assert isinstance(factory, UnitOfWorkFactory)

    with factory.begin() as uow:
        assert isinstance(uow, UnitOfWork)
        uow.execute("INSERT INTO sample(value) VALUES (?)", ("committed",))
        uow._commit()
    assert connection.execute("SELECT value FROM sample").fetchall() == [("committed",)]

    with pytest.raises(RuntimeError):
        with factory.begin() as uow:
            uow.execute("INSERT INTO sample(value) VALUES (?)", ("rolled-back",))
            raise RuntimeError("abort transaction")
    assert connection.execute("SELECT value FROM sample").fetchall() == [("committed",)]

    with factory.begin() as uow:
        uow.execute("INSERT INTO sample(value) VALUES (?)", ("implicit-rollback",))
    assert connection.execute("SELECT value FROM sample").fetchall() == [("committed",)]
    connection.close()


def test_sqlite_unit_of_work_rejects_use_outside_active_scope(tmp_path):
    connection = sqlite3.connect(tmp_path / "inactive.sqlite")
    connection.execute("CREATE TABLE sample (value TEXT)")
    connection.commit()
    uow = SQLiteUnitOfWork(connection)
    with pytest.raises(CommandError):
        uow.execute("SELECT 1")
    with uow:
        uow._commit()
    with pytest.raises(CommandError):
        uow.execute("SELECT 1")
    connection.close()


def test_sqlite_unit_of_work_factory_rejects_invalid_connection_provider():
    with pytest.raises(CommandError):
        SQLiteUnitOfWorkFactory(lambda: object()).begin()


def test_sqlite_read_only_factory_opens_and_closes_independent_read_sessions(tmp_path):
    database = tmp_path / "readonly.sqlite"
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE sample (value TEXT NOT NULL)")
    connection.execute("INSERT INTO sample(value) VALUES ('visible')")
    connection.commit()
    connection.close()

    factory = SQLiteReadOnlySessionFactory(database)
    assert isinstance(factory, ReadOnlySessionFactory)
    with factory.open() as session:
        assert isinstance(session, ReadOnlySession)
        assert session.fetch_one("SELECT value FROM sample")[0] == "visible"
        with pytest.raises(CommandError):
            session.fetch_one("DELETE FROM sample")
    assert not session.active
    with pytest.raises(CommandError):
        session.fetch_one("SELECT value FROM sample")


def test_sqlite_read_only_factory_rejects_missing_database(tmp_path):
    factory = SQLiteReadOnlySessionFactory(tmp_path / "missing.sqlite")
    with pytest.raises(CommandError) as failure:
        factory.open()
    assert failure.value.code == "NOT_FOUND"
