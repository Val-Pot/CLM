"""Composition roots for unified CI Core application surfaces.

The legacy routed façade remains available for compatibility. New integrated
runtimes should use compose_unified_core_application: it creates one real
CommandRegistry/CommandDispatcher and one QueryRegistry/QueryDispatcher.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .application import CIApplication, build_ci_application
from .core import CommandError
from .query import QueryDefinition


@dataclass(frozen=True)
class UnifiedCommandRegistry:
    definitions: Mapping

    def __post_init__(self):
        object.__setattr__(self, "definitions", MappingProxyType(dict(self.definitions)))

    @property
    def frozen(self) -> bool:
        return True

    def get(self, name):
        definition = self.definitions.get(name)
        if definition is None:
            raise CommandError("INVALID_REQUEST", "command is not registered")
        return definition


class UnifiedQueryRegistry:
    """Read-only registry facade; definitions remain owned by component registries."""

    def __init__(self, applications):
        self._applications = tuple(applications.values())

    def get(self, name):
        for application in self._applications:
            try:
                return application.query_registry.get(name)
            except CommandError:
                continue
        raise CommandError("INVALID_REQUEST", "query is not registered")


class UnifiedCommandEndpoint:
    def __init__(self, applications, command_owners):
        self._applications = applications
        self._command_owners = MappingProxyType(dict(command_owners))

    def handle(self, request, actor):
        try:
            owner = self._command_owners[request.command_name]
        except (KeyError, AttributeError):
            raise CommandError("INVALID_REQUEST", "command is not registered") from None
        return self._applications[owner].command_endpoint.handle(request, actor)


class UnifiedQueryEndpoint:
    def __init__(self, applications, query_owners):
        self._applications = applications
        self._query_owners = MappingProxyType(dict(query_owners))

    def handle(self, request, actor):
        try:
            owner = self._query_owners[request.query_name]
        except (KeyError, AttributeError):
            raise CommandError("INVALID_REQUEST", "query is not registered") from None
        return self._applications[owner].query_endpoint.handle(request, actor)


@dataclass(frozen=True)
class UnifiedCIApplication:
    command_registry: UnifiedCommandRegistry
    query_registry: UnifiedQueryRegistry
    command_endpoint: UnifiedCommandEndpoint
    query_endpoint: UnifiedQueryEndpoint
    component_applications: Mapping


def _component_inventory(applications):
    if not isinstance(applications, Mapping) or not applications:
        raise CommandError("INVALID_REQUEST", "component applications are required")
    selected = dict(applications)
    command_definitions, command_owners = {}, {}
    query_definitions, query_owners = {}, {}
    for owner, application in selected.items():
        commands = getattr(application, "command_registry", None)
        queries = getattr(application, "query_registry", None)
        if not getattr(commands, "frozen", False) or not getattr(queries, "frozen", False):
            raise CommandError("INVALID_REQUEST", "component registries must be frozen")
        if not callable(getattr(application.command_endpoint, "handle", None)):
            raise CommandError("INVALID_REQUEST", "component CommandEndpoint is required")
        if not callable(getattr(application.query_endpoint, "handle", None)):
            raise CommandError("INVALID_REQUEST", "component QueryEndpoint is required")
        for name, definition in commands.definitions.items():
            if name in command_definitions:
                raise CommandError("STATE_CONFLICT", "duplicate command across Core components")
            command_definitions[name], command_owners[name] = definition, owner
        for name, definition in queries.definitions.items():
            if name in query_definitions:
                raise CommandError("STATE_CONFLICT", "duplicate query across Core components")
            query_definitions[name], query_owners[name] = definition, owner
    return selected, command_definitions, command_owners, query_definitions, query_owners


def compose_ci_application_surfaces(*, applications: Mapping[str, object], query_names):
    """Compatibility facade routing operations to their reviewed component apps."""
    selected, command_definitions, command_owners, query_definitions, query_owners = (
        _component_inventory(applications)
    )
    expected = set(query_names)
    if expected != set(query_definitions):
        raise CommandError("INVALID_REQUEST", "explicit query inventory does not match component registries")
    return UnifiedCIApplication(
        command_registry=UnifiedCommandRegistry(command_definitions),
        query_registry=UnifiedQueryRegistry(selected),
        command_endpoint=UnifiedCommandEndpoint(selected, command_owners),
        query_endpoint=UnifiedQueryEndpoint(selected, query_owners),
        component_applications=MappingProxyType(selected),
    )


def compose_unified_core_application(*, applications: Mapping[str, CIApplication]) -> CIApplication:
    """Build one shared Core dispatcher over component-owned reviewed definitions.

    All components must share the exact same transaction factory, read-session
    factory, authorization resolver and lock backend factory. Auditing is routed
    by the trusted command name carried in CommandExecutionContext, not by a
    permission code that may legitimately be shared by multiple commands.
    """
    selected, command_definitions, command_owners, query_definitions, _ = (
        _component_inventory(applications)
    )
    if not all(isinstance(app, CIApplication) for app in selected.values()):
        raise CommandError("INVALID_REQUEST", "CIApplication components are required")

    shared_fields = (
        "unit_of_work_factory", "read_only_session_factory",
        "authorization_resolver", "lock_backend_factory",
    )
    first = next(iter(selected.values()))
    for field in shared_fields:
        expected = getattr(first, field)
        if any(getattr(app, field) is not expected for app in selected.values()):
            raise CommandError(
                "INVALID_REQUEST",
                f"all Core components must share the same {field}",
            )

    audit_writers = {owner: app.audit_writer for owner, app in selected.items()}
    if any(not callable(writer) for writer in audit_writers.values()):
        raise CommandError("INVALID_REQUEST", "every Core component must expose an audit writer")

    def routed_audit_writer(context, result):
        owner = command_owners.get(context.command_name)
        writer = audit_writers.get(owner)
        if writer is None:
            raise CommandError("INTERNAL_ERROR", "command audit owner is not registered")
        return writer(context, result)

    repository_bundle_factory = first.repository_bundle_factory
    if repository_bundle_factory is None:
        raise CommandError("INVALID_REQUEST", "shared repository bundle factory is required")
    if not callable(getattr(repository_bundle_factory, "for_write", None)) or not callable(
        getattr(repository_bundle_factory, "for_read", None)
    ):
        raise CommandError("INVALID_REQUEST", "repository bundle factory is incomplete")

    return build_ci_application(
        command_definitions=tuple(command_definitions.values()),
        query_definitions=tuple(query_definitions.values()),
        unit_of_work_factory=first.unit_of_work_factory,
        read_only_session_factory=first.read_only_session_factory,
        authorization_resolver=first.authorization_resolver,
        lock_backend_factory=first.lock_backend_factory,
        audit_writer=routed_audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )
