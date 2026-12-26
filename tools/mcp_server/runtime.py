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


def create_local_streamable_http_app(server: MCPServer | None = None, *, transport_security=None):
    """Create the SDK Streamable HTTP ASGI app with managed SDK lifecycle."""
    selected_server = server or create_local_mcp_server()
    app = selected_server.streamable_http_app(stateless_http=True, transport_security=transport_security)

    @asynccontextmanager
    async def lifespan(_app):
        async with selected_server.session_manager.run():
            yield

    app.router.lifespan_context = lifespan
    return app


class _AuthenticatedMCPWithOnboarding:
    """Route the exact claim path before ordinary mapped-identity middleware."""

    def __init__(self, mcp_app, claim_app=None, registration_app=None, admin_app=None):
        self._mcp_app = mcp_app
        self._claim_app = claim_app
        self._registration_app = registration_app
        self._admin_app = admin_app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path")
            if path == "/onboarding/claim" and self._claim_app is not None:
                await self._claim_app(scope, receive, send)
                return
            if path == "/registration/project" and self._registration_app is not None:
                await self._registration_app(scope, receive, send)
                return
            if path.startswith("/projects/") and self._admin_app is not None:
                await self._admin_app(scope, receive, send)
                return
        await self._mcp_app(scope, receive, send)


def create_authenticated_streamable_http_app(
    *,
    token_verifier,
    identity_resolver,
    server: MCPServer | None = None,
    required_scope: str = "clm:mcp",
    onboarding_service=None,
    project_registration_service=None,
    registration_scope: str = "clm:register",
    onboarding_query_endpoint=None,
    transport_security=None,
):
    """Compose authenticated MCP, optional invite claim and self-service registration.

    Ordinary MCP requests always pass through the mapped-identity middleware.
    The exact onboarding and registration paths are routed to their dedicated
    verifier-backed bootstrap boundaries before mapped-identity resolution. The
    verifier must perform full provider token validation; no provider is selected.
    """
    from .auth import BearerTokenAuthMiddleware

    app = create_local_streamable_http_app(server, transport_security=transport_security)
    app.add_middleware(
        BearerTokenAuthMiddleware,
        token_verifier=token_verifier,
        identity_resolver=identity_resolver,
        required_scope=required_scope,
    )
    claim_app = None
    registration_app = None
    admin_app = None
    if onboarding_service is not None:
        from .onboarding_claim import create_invitation_claim_app
        claim_app = create_invitation_claim_app(
            token_verifier=token_verifier,
            onboarding_service=onboarding_service,
        )
        if (
            callable(getattr(onboarding_service, "create_invitation", None))
            and callable(getattr(onboarding_service, "review_join_request", None))
        ):
            from .project_onboarding_admin import create_project_onboarding_admin_app
            admin_app = create_project_onboarding_admin_app(
                token_verifier=token_verifier,
                identity_resolver=identity_resolver,
                onboarding_service=onboarding_service,
                query_endpoint=onboarding_query_endpoint,
                required_scope=required_scope,
            )
    if project_registration_service is not None:
        from .project_registration import create_project_registration_app
        registration_app = create_project_registration_app(
            token_verifier=token_verifier,
            registration_service=project_registration_service,
            required_scope=registration_scope,
        )
    if claim_app is None and registration_app is None and admin_app is None:
        return app
    return _AuthenticatedMCPWithOnboarding(
        app, claim_app=claim_app, registration_app=registration_app,
        admin_app=admin_app,
    )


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
