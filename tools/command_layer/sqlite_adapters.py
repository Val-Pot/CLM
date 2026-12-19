"""SQLite-only adapters used by CI fixtures and reference tests.

Application dispatchers depend on persistence protocols, never on this module.
"""
from __future__ import annotations

from pathlib import Path
import sqlite3
from typing import Callable

from .core import CommandError, SQLiteUnitOfWork
from .query import SQLiteReadOnlySession


class SQLiteUnitOfWorkFactory:
    """Creates a SQLite Unit of Work from a caller-owned connection provider."""

    def __init__(self, connection_provider: Callable[[], sqlite3.Connection]):
        if not callable(connection_provider):
            raise CommandError("INVALID_REQUEST", "SQLite connection provider is required")
        self._connection_provider = connection_provider

    def begin(self) -> SQLiteUnitOfWork:
        connection = self._connection_provider()
        if not isinstance(connection, sqlite3.Connection):
            raise CommandError("INTERNAL_ERROR", "SQLite provider returned an invalid connection")
        return SQLiteUnitOfWork(connection)


class SQLiteReadOnlySessionFactory:
    """Opens a new read-only SQLite session for each query."""

    def __init__(self, database_path: str | Path):
        self._database_path = Path(database_path)

    def open(self) -> SQLiteReadOnlySession:
        return SQLiteReadOnlySession.open(self._database_path)
