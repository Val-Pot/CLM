"""SQLite economic application with explicit, deny-by-default delivery gates.

This composes the existing Agreement/Compensation/Settlement handlers over the
canonical SQLite schema. It is an application reference, not a claim that a
production database or identity-provider adapter has been deployed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, FrozenSet

from .core import ActorContext, CommandError, CommandRequest, CommandEndpoint
from .query import QueryRequest, QueryEndpoint
from .contract_lifecycle_application import build_contract_lifecycle_ci_application


class AllowlistedCommandEndpoint(CommandEndpoint):
    """Expose only the exact immutable command names approved by composition."""

    def __init__(self, endpoint: Any, allowlist: FrozenSet[str]):
        self._endpoint = endpoint
        self._allowlist = allowlist

    def handle(self, request: CommandRequest, actor: ActorContext):
        if not isinstance(request, CommandRequest):
            raise CommandError("INVALID_REQUEST", "a CommandRequest is required")
        if request.command_name not in self._allowlist:
            raise CommandError("FORBIDDEN", "command is not published by this runtime")
        return self._endpoint.handle(request, actor)


class AllowlistedQueryEndpoint(QueryEndpoint):
    """Expose only the exact immutable query names approved by composition."""

    def __init__(self, endpoint: Any, allowlist: FrozenSet[str]):
        self._endpoint = endpoint
        self._allowlist = allowlist

    def handle(self, request: QueryRequest, actor: ActorContext):
        if not isinstance(request, QueryRequest):
            raise CommandError("INVALID_REQUEST", "a QueryRequest is required")
        if request.query_name not in self._allowlist:
            raise CommandError("FORBIDDEN", "query is not published by this runtime")
        return self._endpoint.handle(request, actor)


@dataclass(frozen=True)
class SQLiteEconomicApplication:
    """Economic Core plus separately gated command and query delivery surfaces."""

    core_application: Any
    command_endpoint: AllowlistedCommandEndpoint
    query_endpoint: AllowlistedQueryEndpoint
    command_allowlist: FrozenSet[str]
    query_allowlist: FrozenSet[str]


def _closed_allowlist(value: FrozenSet[str], label: str) -> FrozenSet[str]:
    if not isinstance(value, frozenset):
        raise CommandError("INVALID_REQUEST", f"{label} must be an immutable frozenset")
    if any(not isinstance(name, str) or not name.strip() for name in value):
        raise CommandError("INVALID_REQUEST", f"{label} contains an invalid operation name")
    return value


def build_sqlite_economic_application(
    *,
    unit_of_work_factory,
    read_only_session_factory,
    authorization_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
    command_allowlist: FrozenSet[str] = frozenset(),
    query_allowlist: FrozenSet[str] = frozenset(),
) -> SQLiteEconomicApplication:
    """Compose the canonical SQLite economic Core behind explicit delivery gates.

    Both allow-lists default to empty. Names are checked against the frozen Core
    registries, and no wildcard, prefix or client-selected dispatch is supported.
    Domain party checks remain inside the command handlers; Core ACL checks run
    before handlers; query membership checks run before read-model handlers.
    """
    commands = _closed_allowlist(command_allowlist, "command_allowlist")
    queries = _closed_allowlist(query_allowlist, "query_allowlist")

    core = build_contract_lifecycle_ci_application(
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_event_id_factory=audit_event_id_factory,
        id_factory=id_factory,
        clock=clock,
    )
    registered_commands = frozenset(core.command_registry.definitions)
    registered_queries = frozenset(core.query_registry.definitions)
    if not commands.issubset(registered_commands):
        raise CommandError("INVALID_REQUEST", "command allow-list contains an unregistered command")
    if not queries.issubset(registered_queries):
        raise CommandError("INVALID_REQUEST", "query allow-list contains an unregistered query")

    return SQLiteEconomicApplication(
        core_application=core,
        command_endpoint=AllowlistedCommandEndpoint(core.command_endpoint, commands),
        query_endpoint=AllowlistedQueryEndpoint(core.query_endpoint, queries),
        command_allowlist=commands,
        query_allowlist=queries,
    )
