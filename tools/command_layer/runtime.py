"""Production-neutral runtime composition contract.

This module owns dependency assembly and trusted principal-to-actor binding only.
It does not provide a production transport, identity provider or DB adapter.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Protocol, runtime_checkable

from .application import CIApplication, build_ci_application
from .core import ActorContext, CommandError, CommandRequest
from .query import QueryRequest
from .persistence import UnitOfWorkFactory, ReadOnlySessionFactory
from .domain_ports import RepositoryBundleFactory


@runtime_checkable
class TrustedIdentityResolver(Protocol):
    """Resolve an already authenticated transport principal into an ActorContext."""

    def resolve(self, principal: Any) -> ActorContext: ...


@dataclass(frozen=True)
class RuntimeConfig:
    command_definitions: tuple
    query_definitions: tuple
    command_allowlist: frozenset[str]
    query_allowlist: frozenset[str]
    unit_of_work_factory: UnitOfWorkFactory
    read_only_session_factory: ReadOnlySessionFactory
    identity_resolver: TrustedIdentityResolver
    authorization_resolver: Any
    lock_backend_factory: Any
    audit_writer: Any
    repository_bundle_factory: RepositoryBundleFactory | None = None


@dataclass(frozen=True)
class ApplicationRuntime:
    """Frozen application endpoints plus request-scoped trusted identity mapping."""

    application: CIApplication
    identity_resolver: TrustedIdentityResolver
    command_allowlist: frozenset[str]
    query_allowlist: frozenset[str]

    def handle_command(self, request: CommandRequest, principal: Any):
        if not isinstance(request, CommandRequest):
            raise CommandError("INVALID_REQUEST", "a CommandRequest is required")
        if request.command_name not in self.command_allowlist:
            raise CommandError("FORBIDDEN", "command is not enabled in this runtime")
        actor = self.identity_resolver.resolve(principal)
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted identity resolver returned an invalid actor")
        return self.application.command_endpoint.handle(request, actor)

    def handle_query(self, request: QueryRequest, principal: Any):
        if not isinstance(request, QueryRequest):
            raise CommandError("INVALID_REQUEST", "a QueryRequest is required")
        if request.query_name not in self.query_allowlist:
            raise CommandError("FORBIDDEN", "query is not enabled in this runtime")
        actor = self.identity_resolver.resolve(principal)
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted identity resolver returned an invalid actor")
        return self.application.query_endpoint.handle(request, actor)


def build_application_runtime(config: RuntimeConfig) -> ApplicationRuntime:
    """Validate and freeze a complete, explicit application runtime.

    Empty allow-lists are valid and intentionally expose no operations. Every
    supplied definition must be listed, and every allow-listed name must have
    exactly one supplied definition. No wildcard or implicit registration exists.
    """
    if not isinstance(config, RuntimeConfig):
        raise CommandError("INVALID_REQUEST", "RuntimeConfig is required")
    if not isinstance(config.identity_resolver, TrustedIdentityResolver):
        raise CommandError("INVALID_REQUEST", "trusted identity resolver is required")
    if config.repository_bundle_factory is not None and not isinstance(
        config.repository_bundle_factory, RepositoryBundleFactory
    ):
        raise CommandError("INVALID_REQUEST", "repository bundle factory must implement write/read composition")
    if not isinstance(config.command_allowlist, frozenset) or not isinstance(config.query_allowlist, frozenset):
        raise CommandError("INVALID_REQUEST", "operation allow-lists must be immutable frozensets")
    if not all(isinstance(name, str) and name.strip() for name in config.command_allowlist | config.query_allowlist):
        raise CommandError("INVALID_REQUEST", "allow-list names must be non-empty strings")

    command_names = [definition.name for definition in config.command_definitions]
    query_names = [definition.name for definition in config.query_definitions]
    if len(command_names) != len(set(command_names)) or set(command_names) != set(config.command_allowlist):
        raise CommandError("INVALID_REQUEST", "command definitions must exactly match the command allow-list")
    if len(query_names) != len(set(query_names)) or set(query_names) != set(config.query_allowlist):
        raise CommandError("INVALID_REQUEST", "query definitions must exactly match the query allow-list")

    application = build_ci_application(
        command_definitions=config.command_definitions,
        query_definitions=config.query_definitions,
        unit_of_work_factory=config.unit_of_work_factory,
        read_only_session_factory=config.read_only_session_factory,
        authorization_resolver=config.authorization_resolver,
        lock_backend_factory=config.lock_backend_factory,
        audit_writer=config.audit_writer,
        repository_bundle_factory=config.repository_bundle_factory,
    )
    return ApplicationRuntime(
        application=application,
        identity_resolver=config.identity_resolver,
        command_allowlist=config.command_allowlist,
        query_allowlist=config.query_allowlist,
    )
