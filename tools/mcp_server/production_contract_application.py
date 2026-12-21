"""Authenticated, allow-listed MCP composition for the economic application."""
from __future__ import annotations

from tools.command_layer.core import CommandError
from tools.command_layer.economic_application import SQLiteEconomicApplication
from tools.mcp_server.contract_business_server import (
    CONTRACT_TOOL_OPERATIONS,
    CONTRACT_QUERY_OPERATIONS,
    create_production_contract_business_server,
)
from tools.mcp_server.runtime import create_authenticated_streamable_http_app


def create_authenticated_contract_business_app(
    *,
    economic_application: SQLiteEconomicApplication,
    token_verifier,
    identity_resolver,
    tool_allowlist: frozenset[str] = frozenset(),
    required_scope: str = "clm:mcp",
):
    """Expose only tools whose Core operation is enabled by both application gates.

    Authentication and external-subject mapping are injected. The factory does
    not trust actor IDs, party roles or permission codes supplied by MCP callers.
    """
    if not isinstance(economic_application, SQLiteEconomicApplication):
        raise CommandError("INVALID_REQUEST", "SQLiteEconomicApplication is required")
    if not isinstance(tool_allowlist, frozenset):
        raise CommandError("INVALID_REQUEST", "tool_allowlist must be an immutable frozenset")
    unknown = tool_allowlist.difference(CONTRACT_TOOL_OPERATIONS)
    if unknown:
        raise CommandError("INVALID_REQUEST", "MCP tool allow-list contains an unknown tool")

    for tool_name in tool_allowlist:
        operation = CONTRACT_TOOL_OPERATIONS[tool_name]
        if operation in CONTRACT_QUERY_OPERATIONS:
            if operation in economic_application.query_allowlist:
                continue
        elif operation in economic_application.command_allowlist:
            continue
        raise CommandError(
            "FORBIDDEN",
            "MCP tool is not enabled by the economic application command/query allow-list",
        )

    server = create_production_contract_business_server(
        command_endpoint=economic_application.command_endpoint,
        query_endpoint=economic_application.query_endpoint,
        tool_allowlist=tool_allowlist,
    )
    return create_authenticated_streamable_http_app(
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        server=server,
        required_scope=required_scope,
    )
