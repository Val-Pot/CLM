"""CI-only composition of authenticated MCP transport and CLM endpoints.

This is an integration harness for the existing SQLite CI reference endpoints.
It does not create a production server, expose business operations, or select a
production persistence/authentication adapter.
"""
from __future__ import annotations

from mcp.server import MCPServer

from tools.command_layer.core import CommandEndpoint, CommandError
from tools.command_layer.query import QueryEndpoint
from tools.mcp_server.auth import AccessTokenVerifier, CLMIdentityResolver
from tools.mcp_server.ci_server import create_ci_endpoint_test_server
from tools.mcp_server.runtime import create_authenticated_streamable_http_app


def create_ci_authenticated_application_app(
    *,
    command_endpoint: CommandEndpoint,
    query_endpoint: QueryEndpoint,
    token_verifier: AccessTokenVerifier,
    identity_resolver: CLMIdentityResolver,
    required_scope: str = "clm:mcp",
):
    """Compose the CI MCP endpoint bridge, auth boundary and SDK HTTP runtime.

    The only registered tools are ci_test.* probes supplied by the CI bridge.
    """
    if not isinstance(command_endpoint, CommandEndpoint):
        raise CommandError("INVALID_REQUEST", "CommandEndpoint is required")
    if not isinstance(query_endpoint, QueryEndpoint):
        raise CommandError("INVALID_REQUEST", "QueryEndpoint is required")
    server: MCPServer = create_ci_endpoint_test_server(
        command_endpoint=command_endpoint,
        query_endpoint=query_endpoint,
    )
    return create_authenticated_streamable_http_app(
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        server=server,
        required_scope=required_scope,
    )
