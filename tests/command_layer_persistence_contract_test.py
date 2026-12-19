"""Contract checks for persistence-neutral application interfaces."""
import ast
import inspect
from pathlib import Path
from contextlib import contextmanager

from tools.command_layer.persistence import (
    CallableUnitOfWorkFactory,
    ReadOnlySession,
    ReadOnlySessionFactory,
    UnitOfWork,
    UnitOfWorkFactory,
)
from tools.command_layer import core, query, repositories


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
