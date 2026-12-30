"""SQLite-only persistence adapters for CI and reference tests.

Application orchestration imports only persistence protocols. This module owns
all SQLite driver details and can be replaced without changing application code.
"""
from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
import sqlite3
from typing import Callable
from urllib.parse import quote

from .core import CommandError
from .persistence import UnitOfWork, UnitOfWorkFactory, ReadOnlySessionFactory


class SQLiteUnitOfWork(AbstractContextManager["SQLiteUnitOfWork"]):
    """SQLite CI transaction owner; BEGIN IMMEDIATE is not a production lock proof."""

    def __init__(self, connection: sqlite3.Connection, *, close_connection: bool = False):
        self.__connection = connection
        self.__close_connection = close_connection
        self.__active = False
        self.__committed = False

    @property
    def active(self) -> bool:
        return self.__active

    def __enter__(self) -> "SQLiteUnitOfWork":
        if self.__connection.in_transaction:
            if self.__close_connection:
                self.__connection.close()
            raise CommandError("STATE_CONFLICT", "connection already has an active transaction")
        self.__connection.execute("BEGIN IMMEDIATE")
        self.__active = True
        return self

    def execute(self, sql: str, parameters=()):
        if not self.__active:
            raise CommandError("STATE_CONFLICT", "repository access requires an active Unit of Work")
        return self.__connection.execute(sql, parameters)

    def executemany(self, sql: str, parameters):
        if not self.__active:
            raise CommandError("STATE_CONFLICT", "repository access requires an active Unit of Work")
        return self.__connection.executemany(sql, parameters)

    def _commit(self) -> None:
        if not self.__active or self.__committed:
            raise CommandError("STATE_CONFLICT", "unit of work is not active")
        self.__connection.commit()
        self.__committed = True
        self.__active = False

    def _rollback(self) -> None:
        if self.__active:
            self.__connection.rollback()
            self.__active = False

    def __exit__(self, exc_type, exc, traceback) -> bool:
        try:
            if exc_type is not None or not self.__committed:
                self._rollback()
        finally:
            if self.__close_connection:
                self.__connection.close()
        return False


class SQLiteUnitOfWorkFactory:
    """Creates SQLite Unit of Work instances from an injected connection provider.

    Connections remain caller-managed by default for compatibility. Set
    close_connections=True when the factory owns each newly opened connection.
    """

    def __init__(
        self,
        connection_provider: Callable[[], sqlite3.Connection],
        *,
        close_connections: bool = False,
    ):
        if not callable(connection_provider):
            raise CommandError("INVALID_REQUEST", "SQLite connection provider is required")
        if not isinstance(close_connections, bool):
            raise CommandError("INVALID_REQUEST", "close_connections must be boolean")
        self._connection_provider = connection_provider
        self._close_connections = close_connections

    def begin(self) -> SQLiteUnitOfWork:
        connection = self._connection_provider()
        if not isinstance(connection, sqlite3.Connection):
            raise CommandError("INTERNAL_ERROR", "SQLite provider returned an invalid connection")
        return SQLiteUnitOfWork(connection, close_connection=self._close_connections)


_READ_ONLY_DENIED_ACTIONS = {
    sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE,
    sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_INDEX, sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER, sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER, sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_DROP_INDEX, sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_INDEX, sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER, sqlite3.SQLITE_DROP_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_ALTER_TABLE, sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH,
    sqlite3.SQLITE_TRANSACTION, sqlite3.SQLITE_SAVEPOINT, sqlite3.SQLITE_PRAGMA,
}


def _read_only_authorizer(action, arg1, arg2, database_name, trigger_name):
    return sqlite3.SQLITE_DENY if action in _READ_ONLY_DENIED_ACTIONS else sqlite3.SQLITE_OK


class SQLiteReadOnlySession:
    """Owns a file-backed SQLite connection opened with URI mode=ro."""

    def __init__(self, connection: sqlite3.Connection):
        if not isinstance(connection, sqlite3.Connection):
            raise CommandError("INVALID_REQUEST", "SQLite connection is required")
        self.__connection = connection
        self.__connection.set_authorizer(_read_only_authorizer)
        self.__closed = False

    @classmethod
    def open(cls, database_path: str | Path) -> "SQLiteReadOnlySession":
        path = Path(database_path).resolve()
        if not path.is_file():
            raise CommandError("NOT_FOUND", "read database does not exist")
        uri = f"file:{quote(str(path))}?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        # A read session may assemble one logical summary from several SELECTs.
        # Start a deferred transaction before installing the read-only authorizer;
        # after its first SELECT, SQLite pins a consistent WAL snapshot for all
        # subsequent reads in this session.
        connection.execute("BEGIN")
        return cls(connection)

    @property
    def active(self) -> bool:
        return not self.__closed

    def _execute(self, sql: str, parameters=()):
        if self.__closed:
            raise CommandError("STATE_CONFLICT", "read-only session is closed")
        try:
            return self.__connection.execute(sql, parameters)
        except sqlite3.DatabaseError as exc:
            raise CommandError("FORBIDDEN", "query attempted an operation outside read-only access") from exc

    def fetch_one(self, sql: str, parameters=()):
        return self._execute(sql, parameters).fetchone()

    def fetch_all(self, sql: str, parameters=()):
        return self._execute(sql, parameters).fetchall()

    def close(self) -> None:
        if not self.__closed:
            self.__connection.close()
            self.__closed = True

    def __enter__(self):
        if self.__closed:
            raise CommandError("STATE_CONFLICT", "read-only session is closed")
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.close()
        return False


class SQLiteReadOnlySessionFactory:
    """Opens a fresh read-only SQLite session for each query."""

    def __init__(self, database_path: str | Path):
        self._database_path = Path(database_path)

    def open(self) -> SQLiteReadOnlySession:
        return SQLiteReadOnlySession.open(self._database_path)


def run_in_unit_of_work(connection: sqlite3.Connection, operation):
    """SQLite CI helper; transaction ownership remains inside this adapter."""
    with SQLiteUnitOfWork(connection) as uow:
        result = operation(uow)
        uow._commit()
        return result
