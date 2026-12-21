"""Persistence-neutral CI reference Query Layer over a read-only session contract."""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Callable, Mapping

from .core import ActorContext, CommandError, canonical_uuid_bytes
from .persistence import ReadOnlySession, ReadOnlySessionFactory
from .immutable import freeze_value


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
        object.__setattr__(self, "project_id", canonical_uuid_bytes(self.project_id))
        if not isinstance(self.filters, Mapping):
            raise CommandError("INVALID_REQUEST", "query filters must be a mapping")
        object.__setattr__(self, "filters", freeze_value(dict(self.filters)))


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
        object.__setattr__(self, "data", freeze_value(dict(self.data)))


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
        self.__definitions: dict[str, QueryDefinition] | Mapping[str, QueryDefinition] = {}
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
        if not self.__frozen:
            self.__definitions = MappingProxyType(dict(self.__definitions))
            self.__frozen = True

    def get(self, name: str) -> QueryDefinition:
        if not self.__frozen:
            raise CommandError("STATE_CONFLICT", "query registry must be frozen before execution")
        definition = self.__definitions.get(name)
        if definition is None:
            raise CommandError("INVALID_REQUEST", "query is not registered")
        return definition

    @property
    def definitions(self) -> Mapping[str, QueryDefinition]:
        if not self.__frozen:
            raise CommandError("STATE_CONFLICT", "query registry must be frozen before inspection")
        return self.__definitions

    @property
    def frozen(self) -> bool:
        return self.__frozen


class _LegacyReadRepositoryBundleFactory:
    """Compatibility adapter for query handlers using the read-only SQL port."""

    def for_read(self, session):
        return ReadOnlyQueryRepository(session)


class QueryDispatcher:
    """Executes named queries only, with trusted actor and read-only repository."""

    def __init__(self, registry: QueryRegistry, session_factory: ReadOnlySessionFactory, repository_bundle_factory=None):
        if not isinstance(registry, QueryRegistry) or not registry.frozen:
            raise CommandError("INVALID_REQUEST", "a frozen QueryRegistry is required")
        if not isinstance(session_factory, ReadOnlySessionFactory):
            raise CommandError("INVALID_REQUEST", "ReadOnlySessionFactory is required")
        self.__registry = registry
        self.__session_factory = session_factory
        self.__repository_bundle_factory = repository_bundle_factory or _LegacyReadRepositoryBundleFactory()

    def dispatch(self, request: QueryRequest, actor: ActorContext) -> ReadModel:
        if not isinstance(request, QueryRequest):
            raise CommandError("INVALID_REQUEST", "a QueryRequest is required")
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted ActorContext is required")
        try:
            definition = self.__registry.get(request.query_name)
            facts = definition.access_resolver(actor, request.project_id, request.filters)
            QueryAccessGuard().require(actor, request.project_id, facts)
            with self.__session_factory.open() as session:
                result = definition.handler(
                    self.__repository_bundle_factory.for_read(session),
                    actor, request.project_id, request.filters,
                )
            if not isinstance(result, ReadModel):
                raise CommandError("INTERNAL_ERROR", "query handler returned an invalid read model")
            return result
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError("INTERNAL_ERROR", "query execution failed") from exc


class QueryEndpoint:
    """Delivery-facing query façade; exposes named query dispatch only."""

    def __init__(self, dispatcher: QueryDispatcher):
        if not isinstance(dispatcher, QueryDispatcher):
            raise CommandError("INVALID_REQUEST", "QueryDispatcher is required")
        self.__dispatcher = dispatcher

    def handle(self, request: QueryRequest, actor: ActorContext) -> ReadModel:
        return self.__dispatcher.dispatch(request, actor)
