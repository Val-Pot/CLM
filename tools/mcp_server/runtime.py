"""Local MCP runtime for the CLM protocol server.

This runtime is deliberately loopback-only until production authentication and
deployment policy are approved. It registers no business tools.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
import os
import re
from typing import Mapping

from mcp.server import MCPServer


_DEFAULT_PORT = 8765
_ALLOWED_LOG_LEVELS = frozenset({"critical", "error", "warning", "info", "debug"})
_PORT_PATTERN = re.compile(r"^[0-9]{1,5}$")


@dataclass(frozen=True)
class MCPRuntimeConfig:
    """Validated local-only HTTP runtime configuration."""

    port: int = _DEFAULT_PORT
    log_level: str = "info"

    def __post_init__(self) -> None:
        if isinstance(self.port, bool) or not isinstance(self.port, int):
            raise ValueError("MCP port must be an integer")
        if not 1 <= self.port <= 65535:
            raise ValueError("MCP port must be between 1 and 65535")
        if self.log_level not in _ALLOWED_LOG_LEVELS:
            raise ValueError("unsupported MCP log level")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "MCPRuntimeConfig":
        values = os.environ if environ is None else environ
        raw_port = values.get("CLM_MCP_PORT", str(_DEFAULT_PORT))
        if not _PORT_PATTERN.fullmatch(raw_port):
            raise ValueError("CLM_MCP_PORT must be a decimal TCP port")
        return cls(
            port=int(raw_port),
            log_level=values.get("CLM_MCP_LOG_LEVEL", "info").lower(),
        )


def create_local_mcp_server() -> MCPServer:
    """Create a local protocol server with an intentionally empty tool registry."""
    return MCPServer("CLM MCP Server (local; no business tools)")


def create_local_streamable_http_app(server: MCPServer | None = None):
    """Create the SDK Streamable HTTP ASGI app with managed SDK lifecycle."""
    selected_server = server or create_local_mcp_server()
    app = selected_server.streamable_http_app(stateless_http=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with selected_server.session_manager.run():
            yield

    app.router.lifespan_context = lifespan
    return app


class _AuthenticatedMCPWithOnboarding:
    """Route the exact claim path before ordinary mapped-identity middleware."""

    def __init__(self, mcp_app, claim_app):
        self._mcp_app = mcp_app
        self._claim_app = claim_app

    @property
    def router(self):
        """Expose the underlying Starlette router for opt-in route/lifespan mounts."""
        return self._mcp_app.router

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") == "/onboarding/claim":
            await self._claim_app(scope, receive, send)
            return
        await self._mcp_app(scope, receive, send)


def create_authenticated_streamable_http_app(
    *,
    token_verifier,
    identity_resolver,
    server: MCPServer | None = None,
    required_scope: str = "clm:mcp",
    onboarding_service=None,
):
    """Compose authenticated MCP and, optionally, the separate invite-claim route.

    Ordinary MCP requests always pass through the mapped-identity middleware.
    Only the exact /onboarding/claim path is routed to the dedicated verifier +
    one-time invitation boundary, which requires clm:onboarding. The verifier
    must perform full provider token validation; this factory selects no provider.
    """
    from .auth import BearerTokenAuthMiddleware

    app = create_local_streamable_http_app(server)
    app.add_middleware(
        BearerTokenAuthMiddleware,
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        required_scope=required_scope,
    )
    if onboarding_service is None:
        return app
    from .onboarding_claim import create_invitation_claim_app

    claim_app = create_invitation_claim_app(
        token_verifier=token_verifier,
        onboarding_service=onboarding_service,
    )
    return _AuthenticatedMCPWithOnboarding(app, claim_app)


def run_local_server(config: MCPRuntimeConfig | None = None) -> None:
    """Run the unauthenticated, empty-tool server on loopback only."""
    selected = config or MCPRuntimeConfig.from_env()
    import uvicorn

    app = create_local_streamable_http_app()
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=selected.port,
        log_level=selected.log_level,
        access_log=False,
    )


def main() -> None:
    run_local_server()
