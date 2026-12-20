"""Explicit CI application composition for the CLM Command/Query boundary.

This module wires already-reviewed definitions to shared infrastructure. It
intentionally does not invent domain handlers, permissions, lock plans, audit
writers, or production transport registrations. Only definitions passed by the
composition root become reachable through the returned endpoints.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .core import (
    CommandDefinition,
    CommandDispatcher,
    CommandEndpoint,
    CommandError,
    CommandRegistry,
)
from .query import (
    QueryDefinition,
    QueryDispatcher,
    QueryEndpoint,
    QueryRegistry,
)
from .persistence import UnitOfWorkFactory, ReadOnlySessionFactory


@dataclass(frozen=True)
class CIApplication:
    """Frozen, explicitly composed command and query application surface."""

    command_registry: CommandRegistry
    query_registry: QueryRegistry
    command_endpoint: CommandEndpoint
    query_endpoint: QueryEndpoint


def build_ci_application(
    *,
    command_definitions: Iterable[CommandDefinition],
    query_definitions: Iterable[QueryDefinition],
    unit_of_work_factory: UnitOfWorkFactory,
    read_only_session_factory: ReadOnlySessionFactory,
    authorization_resolver,
    lock_backend_factory,
    audit_writer,
    repository_bundle_factory=None,
) -> CIApplication:
    """Build one CI application from complete, server-owned definitions.

    No defaults are provided for security-sensitive dependencies. Missing
    definitions stay unavailable; unknown names are denied by frozen registries.
    """
    if not callable(authorization_resolver):
        raise CommandError("INVALID_REQUEST", "authorization resolver is required")
    if not callable(lock_backend_factory):
        raise CommandError("INVALID_REQUEST", "lock backend factory is required")
    if not callable(audit_writer):
        raise CommandError("INVALID_REQUEST", "audit writer is required")

    commands = CommandRegistry()
    for definition in command_definitions:
        if not isinstance(definition, CommandDefinition):
            raise CommandError("INVALID_REQUEST", "all command definitions must be validated")
        commands.register(definition)
    commands.freeze()

    queries = QueryRegistry()
    for definition in query_definitions:
        if not isinstance(definition, QueryDefinition):
            raise CommandError("INVALID_REQUEST", "all query definitions must be validated")
        queries.register(definition)
    queries.freeze()

    command_dispatcher = CommandDispatcher(
        commands,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        unit_of_work_factory=unit_of_work_factory,
        repository_bundle_factory=repository_bundle_factory,
    )
    query_dispatcher = QueryDispatcher(
        queries, read_only_session_factory, repository_bundle_factory
    )
    return CIApplication(
        command_registry=commands,
        query_registry=queries,
        command_endpoint=CommandEndpoint(command_dispatcher),
        query_endpoint=QueryEndpoint(query_dispatcher),
    )
