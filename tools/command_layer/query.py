"""CI reference Query Layer: named queries over a read-only SQLite session.

This is a test contract, not a production database adapter or security boundary.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import sqlite3
from types import MappingProxyType
from typing import Callable, Mapping
from urllib.parse import quote

from .core import ActorContext, CommandError, canonical_uuid_bytes
from .persistence import ReadOnlySession, ReadOnlySessionFactory


_READ_ONLY_DENIED_ACTIONS = {
    sqlite3.SQLITE_INSERT,
    sqlite3.SQLITE_UPDATE,
    sqlite3.SQLITE_DELETE,
    sqlite3.SQLITE_CREATE_INDEX,
    sqlite3.SQLITE_CREATE_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_INDEX,
    sqlite3.SQLITE_CREATE_TEMP_TABLE,
    sqlite3.SQLITE_CREATE_TEMP_TRIGGER,
    sqlite3.SQLITE_CREATE_TEMP_VIEW,
    sqlite3.SQLITE_CREATE_TRIGGER,
    sqlite3.SQLITE_CREATE_VIEW,
    sqlite3.SQLITE_DROP_INDEX,
    sqlite3.SQLITE_DROP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_INDEX,
    sqlite3.SQLITE_DROP_TEMP_TABLE,
    sqlite3.SQLITE_DROP_TEMP_TRIGGER,
    sqlite3.SQLITE_DROP_TEMP_VIEW,
    sqlite3.SQLITE_DROP_TRIGGER,
    sqlite3.SQLITE_DROP_VIEW,
    sqlite3.SQLITE_ALTER_TABLE,
    sqlite3.SQLITE_ATTACH,
    sqlite3.SQLITE_DETACH,
    sqlite3.SQLITE_TRANSACTION,
    sqlite3.SQLITE_SAVEPOINT,
    sqlite3.SQLITE_PRAGMA,
}


def _read_only_authorizer(action, arg1, arg2, database_name, trigger_name):
    if action in _READ_ONLY_DENIED_ACTIONS:
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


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


class ReadOnlyQueryRepository:
    """Read-only persistence capability bound to a dedicated read-only session."""

    def __init__(self, session: ReadOnlySession):
        if not isinstance(session, ReadOnlySession) or not session.active:
            raise CommandError("STATE_CONFLICT", "active read-only session is required")
        self.__session = session

    def fetch_one(self, sql: str, parameters=()):
        return self.__session.fetch_one(sql, parameters)

    def fetch_all(self, sql: str, parameters=()):
        return self.__session.fetch_all(sql, parameters)


@dataclass(frozen=True)
class QueryRequest:
    query_name: str
    project_id: bytes
    filters: Mapping[str, object]

    def __post_init__(self):
        if not isinstance(self.query_name, str) or not self.query_name.strip():
            raise CommandError("INVALID_REQUEST", "query name is required")
        canonical_uuid_bytes(self.project_id)
        if not isinstance(self.filters, Mapping):
            raise CommandError("INVALID_REQUEST", "query filters must be a mapping")


@dataclass(frozen=True)
class QueryAccessFacts:
    user_active: bool
    participant_active: bool
    participant_user_id: bytes
    participant_project_id: bytes
    query_allowed: bool


class QueryAccessGuard:
    """Deny-by-default Project access guard over server-resolved current facts."""

    def require(self, actor: ActorContext, project_id: bytes, facts: QueryAccessFacts) -> None:
        if not isinstance(actor, ActorContext) or not isinstance(facts, QueryAccessFacts):
            raise CommandError("FORBIDDEN", "trusted actor and resolved query access facts are required")
        canonical_uuid_bytes(project_id)
        canonical_uuid_bytes(facts.participant_user_id)
        canonical_uuid_bytes(facts.participant_project_id)
        if (not facts.user_active or not facts.participant_active
                or facts.participant_user_id != actor.actor_user_id
                or facts.participant_project_id != project_id
                or not facts.query_allowed):
            raise CommandError("FORBIDDEN", "query access denied")


@dataclass(frozen=True)
class ReadModel:
    """Small immutable DTO envelope returned by named query handlers."""

    data: Mapping[str, object]

    def __post_init__(self):
        if not isinstance(self.data, Mapping):
            raise CommandError("INTERNAL_ERROR", "query handler must return a mapping read model")
        object.__setattr__(self, "data", MappingProxyType(dict(self.data)))


@dataclass(frozen=True)
class QueryDefinition:
    name: str
    access_resolver: Callable[[ActorContext, bytes, Mapping[str, object]], QueryAccessFacts]
    handler: Callable[[ReadOnlyQueryRepository, ActorContext, bytes, Mapping[str, object]], ReadModel]

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("query name is required")
        if not callable(self.access_resolver) or not callable(self.handler):
            raise ValueError("query access resolver and handler must be callable")


class QueryRegistry:
    """Explicit named-query allow-list, frozen before execution."""

    def __init__(self):
        self.__definitions: dict[str, QueryDefinition] = {}
        self.__frozen = False

    def register(self, definition: QueryDefinition) -> None:
        if self.__frozen:
            raise CommandError("STATE_CONFLICT", "query registry is frozen")
        if not isinstance(definition, QueryDefinition):
            raise CommandError("INVALID_REQUEST", "a QueryDefinition is required")
        if definition.name in self.__definitions:
            raise CommandError("STATE_CONFLICT", "query is already registered")
        self.__definitions[definition.name] = definition

    def freeze(self) -> None:
        self.__frozen = True

    def get(self, name: str) -> QueryDefinition:
        if not self.__frozen:
            raise CommandError("STATE_CONFLICT", "query registry must be frozen before execution")
        definition = self.__definitions.get(name)
        if definition is None:
            raise CommandError("INVALID_REQUEST", "query is not registered")
        return definition


class QueryDispatcher:
    """Executes named queries only, with trusted actor and read-only repository."""

    def __init__(self, registry: QueryRegistry, session_factory: ReadOnlySessionFactory):
        if not isinstance(registry, QueryRegistry):
            raise CommandError("INVALID_REQUEST", "QueryRegistry is required")
        if not isinstance(session_factory, ReadOnlySessionFactory):
            raise CommandError("INVALID_REQUEST", "ReadOnlySessionFactory is required")
        self.__registry = registry
        self.__session_factory = session_factory

    def dispatch(self, request: QueryRequest, actor: ActorContext) -> ReadModel:
        if not isinstance(request, QueryRequest):
            raise CommandError("INVALID_REQUEST", "a QueryRequest is required")
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted ActorContext is required")
        definition = self.__registry.get(request.query_name)
        facts = definition.access_resolver(actor, request.project_id, request.filters)
        QueryAccessGuard().require(actor, request.project_id, facts)
        with self.__session_factory.open() as session:
            result = definition.handler(
                ReadOnlyQueryRepository(session), actor, request.project_id, request.filters
            )
        if not isinstance(result, ReadModel):
            raise CommandError("INTERNAL_ERROR", "query handler returned an invalid read model")
        return result


class QueryEndpoint:
    """Delivery-facing query façade; exposes named query dispatch only."""

    def __init__(self, dispatcher: QueryDispatcher):
        if not isinstance(dispatcher, QueryDispatcher):
            raise CommandError("INVALID_REQUEST", "QueryDispatcher is required")
        self.__dispatcher = dispatcher

    def handle(self, request: QueryRequest, actor: ActorContext) -> ReadModel:
        return self.__dispatcher.dispatch(request, actor)
