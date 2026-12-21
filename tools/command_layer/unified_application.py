"""Unified CI application surface over reviewed Core application slices.

The facade presents one frozen command registry and one Query/Command endpoint
to transports. Each command is delegated to its owning reviewed application;
all component builders must be composed with the same persistence, ACL, lock,
clock and identifier adapters. This is an integration boundary, not a claim
that commands from different slices share a cross-command transaction.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from .core import CommandError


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


def compose_ci_application_surfaces(*, applications: Mapping[str, object], query_names):
    """Expose reviewed component applications through one closed Core surface.

    Duplicate command/query names fail closed. The caller supplies the complete
    query-name inventory because QueryRegistry intentionally has no enumeration
    API. No new command definition, permission or handler is synthesized here.
    """
    if not isinstance(applications, Mapping) or not applications:
        raise CommandError("INVALID_REQUEST", "component applications are required")
    selected = dict(applications)
    command_definitions = {}
    command_owners = {}
    for owner, application in selected.items():
        registry = getattr(application, "command_registry", None)
        endpoint = getattr(application, "command_endpoint", None)
        if not callable(getattr(endpoint, "handle", None)):
            raise CommandError("INVALID_REQUEST", "component CommandEndpoint is required")
        definitions = getattr(registry, "definitions", None)
        if not isinstance(definitions, Mapping):
            raise CommandError("INVALID_REQUEST", "component command registry is invalid")
        for name, definition in definitions.items():
            if name in command_definitions:
                raise CommandError("STATE_CONFLICT", "duplicate command across Core components")
            command_definitions[name] = definition
            command_owners[name] = owner

    query_owners = {}
    for name in query_names:
        if not isinstance(name, str) or not name:
            raise CommandError("INVALID_REQUEST", "query name inventory is invalid")
        owners = []
        for owner, application in selected.items():
            try:
                application.query_registry.get(name)
                owners.append(owner)
            except CommandError:
                continue
        if len(owners) != 1:
            raise CommandError(
                "STATE_CONFLICT" if owners else "INVALID_REQUEST",
                "query must be registered by exactly one Core component",
            )
        query_owners[name] = owners[0]

    return UnifiedCIApplication(
        command_registry=UnifiedCommandRegistry(command_definitions),
        query_registry=UnifiedQueryRegistry(selected),
        command_endpoint=UnifiedCommandEndpoint(selected, command_owners),
        query_endpoint=UnifiedQueryEndpoint(selected, query_owners),
        component_applications=MappingProxyType(selected),
    )
