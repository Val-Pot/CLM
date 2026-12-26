"""Authenticated MCP composition for the protected SQLite pilot.

This is a pilot transport composition, not a production deployment root.
It publishes only the protected contract path plus self-service
ContributionInput creation, and keeps authentication outside client DTOs.
"""
from __future__ import annotations

from collections.abc import Mapping

from tools.command_layer.core import CommandError
from tools.command_layer.economic_application import SQLiteEconomicApplication
from tools.command_layer.pilot_guard import (
    PILOT_COMMANDS,
    PILOT_QUERIES,
    GuardedCommandEndpoint,
    build_pilot_application,
    build_pilot_input_application,
)
from tools.command_layer.contribution_input_application import CREATE_OWN
from tools.mcp_server.catalog_business_server import register_pilot_contribution_input_tool
from tools.mcp_server.contract_business_server import (
    CONTRACT_TOOL_OPERATIONS,
    create_ci_contract_business_server,
)
from tools.mcp_server.runtime import create_authenticated_streamable_http_app


_PILOT_OPERATIONS = PILOT_COMMANDS | PILOT_QUERIES
PILOT_CONTRACT_TOOL_ALLOWLIST = frozenset(
    tool_name
    for tool_name, operation in CONTRACT_TOOL_OPERATIONS.items()
    if operation in _PILOT_OPERATIONS
)
_MAPPED_PILOT_OPERATIONS = frozenset(
    operation for operation in CONTRACT_TOOL_OPERATIONS.values()
    if operation in _PILOT_OPERATIONS
)
if _MAPPED_PILOT_OPERATIONS != _PILOT_OPERATIONS:
    raise RuntimeError(
        "pilot MCP contract catalogue does not map every published pilot command/query"
    )


def create_authenticated_pilot_mcp_app(
    *,
    economic_application: SQLiteEconomicApplication,
    contribution_input_application,
    token_verifier,
    identity_resolver,
    required_scope: str = "clm:mcp",
    project_registration_service=None,
    registration_scope: str = "clm:register",
    onboarding_service=None,
    onboarding_query_endpoint=None,
    transport_security=None,
):
    """Create authenticated pilot MCP and an optional verified registration route."""
    if not isinstance(economic_application, SQLiteEconomicApplication):
        raise CommandError("INVALID_REQUEST", "protected SQLite pilot economic application is required")
    if economic_application.command_allowlist != PILOT_COMMANDS:
        raise CommandError("FORBIDDEN", "economic application is not composed with the exact pilot command allow-list")
    if economic_application.query_allowlist != PILOT_QUERIES:
        raise CommandError("FORBIDDEN", "economic application is not composed with the exact pilot query allow-list")
    if not isinstance(economic_application.command_endpoint, GuardedCommandEndpoint):
        raise CommandError("FORBIDDEN", "economic application is missing the pilot command guard and journal")

    input_registry = getattr(contribution_input_application, "command_registry", None)
    input_endpoint = getattr(contribution_input_application, "command_endpoint", None)
    if not getattr(input_registry, "frozen", False) or CREATE_OWN not in input_registry.definitions:
        raise CommandError("INVALID_REQUEST", "pilot ContributionInput create-own application is required")
    if not isinstance(input_endpoint, GuardedCommandEndpoint):
        raise CommandError("FORBIDDEN", "ContributionInput application is missing the pilot command guard and journal")

    server = create_ci_contract_business_server(
        command_endpoint=economic_application.command_endpoint,
        query_endpoint=economic_application.query_endpoint,
        tool_allowlist=PILOT_CONTRACT_TOOL_ALLOWLIST,
        server_name="CLM Protected Pilot",
    )
    register_pilot_contribution_input_tool(
        server,
        application=contribution_input_application,
    )
    return create_authenticated_streamable_http_app(
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        server=server,
        required_scope=required_scope,
        project_registration_service=project_registration_service,
        registration_scope=registration_scope,
        onboarding_service=onboarding_service,
        onboarding_query_endpoint=onboarding_query_endpoint,
        transport_security=transport_security,
    )


def build_pilot_mcp_application(
    *,
    journal_path,
    economic_application_kwargs: Mapping[str, object],
    contribution_input_application_kwargs: Mapping[str, object],
    token_verifier,
    identity_resolver,
    required_scope: str = "clm:mcp",
    project_registration_service=None,
    registration_scope: str = "clm:register",
    onboarding_service=None,
    onboarding_query_endpoint=None,
    transport_security=None,
):
    """Build guarded SQLite pilot applications and optionally expose registration.

    The economic and ContributionInput adapters must point to the same canonical
    SQLite database. Their command journals are separate instances on the same
    journal path, so both command families remain observable in one pilot log.
    """
    if not isinstance(economic_application_kwargs, Mapping):
        raise CommandError("INVALID_REQUEST", "economic_application_kwargs must be a mapping")
    if not isinstance(contribution_input_application_kwargs, Mapping):
        raise CommandError("INVALID_REQUEST", "contribution_input_application_kwargs must be a mapping")

    economic_kwargs = dict(economic_application_kwargs)
    input_kwargs = dict(contribution_input_application_kwargs)
    shared_adapters = (
        "unit_of_work_factory",
        "read_only_session_factory",
        "authorization_resolver",
        "lock_backend_factory",
        "clock",
    )
    if any(
        name not in economic_kwargs
        or name not in input_kwargs
        or economic_kwargs[name] is not input_kwargs[name]
        for name in shared_adapters
    ):
        raise CommandError(
            "INVALID_REQUEST",
            "economic and ContributionInput pilot applications must share the same database and security adapters",
        )

    economic_application = build_pilot_application(
        journal_path=journal_path,
        **economic_kwargs,
    )
    contribution_input_application = build_pilot_input_application(
        journal_path=journal_path,
        **input_kwargs,
    )
    return create_authenticated_pilot_mcp_app(
        economic_application=economic_application,
        contribution_input_application=contribution_input_application,
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        required_scope=required_scope,
        project_registration_service=project_registration_service,
        registration_scope=registration_scope,
        onboarding_service=onboarding_service,
        onboarding_query_endpoint=onboarding_query_endpoint,
        transport_security=transport_security,
    )
