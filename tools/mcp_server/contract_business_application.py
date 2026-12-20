"""Authenticated CI-only composition for the contract business MCP tools."""
from __future__ import annotations

from tools.command_layer.core import CommandEndpoint, CommandError
from tools.command_layer.query import QueryEndpoint
from tools.mcp_server.auth import AccessTokenVerifier, CLMIdentityResolver
from tools.mcp_server.contract_business_server import create_ci_contract_business_server
from tools.mcp_server.runtime import create_authenticated_streamable_http_app


def create_ci_authenticated_contract_business_app(
    *,
    command_endpoint: CommandEndpoint,
    query_endpoint: QueryEndpoint,
    token_verifier: AccessTokenVerifier,
    identity_resolver: CLMIdentityResolver,
    required_scope: str = "clm:mcp",
):
    """Expose only fixed contract business tools behind request-scoped trusted auth."""
    if not isinstance(command_endpoint, CommandEndpoint):
        raise CommandError("INVALID_REQUEST", "CommandEndpoint is required")
    if not isinstance(query_endpoint, QueryEndpoint):
        raise CommandError("INVALID_REQUEST", "QueryEndpoint is required")
    server = create_ci_contract_business_server(
        command_endpoint=command_endpoint, query_endpoint=query_endpoint,
    )
    return create_authenticated_streamable_http_app(
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        server=server,
        required_scope=required_scope,
    )
