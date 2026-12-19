"""CI-only MCP SDK server and HTTP authentication boundary fixtures.

This module is test/reference code. It contains no production OAuth provider,
token-validation implementation, business tools, or production identity source.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Mapping, Protocol

from mcp.server import MCPServer

from tools.command_layer.core import ActorContext, CommandError, canonical_uuid_bytes


@dataclass(frozen=True)
class VerifiedExternalIdentity:
    """Identity assertion returned by a trusted token verifier."""

    issuer: str
    subject: str


@dataclass(frozen=True)
class CITestPrincipal:
    """CI-only verified principal with transport-level scopes."""

    identity: VerifiedExternalIdentity
    scopes: frozenset[str]


class TokenVerifier(Protocol):
    """Trusted boundary expected to verify token signature, issuer, audience and time."""

    def verify(self, token: str) -> CITestPrincipal | None:
        """Return a verified principal, or None for an invalid token."""
        ...


class CIIdentityMapper:
    """CI-only issuer/subject mapper to an internal CLM ActorContext.

    This mapper does not parse or validate bearer tokens and is not production
    authentication code.
    """

    def __init__(self, identities: Mapping[tuple[str, str], bytes]):
        self.__identities = dict(identities)
        if not self.__identities:
            raise ValueError("at least one CI identity mapping is required")
        for (issuer, subject), user_id in self.__identities.items():
            if not issuer or not subject:
                raise ValueError("issuer and subject must be non-empty")
            canonical_uuid_bytes(user_id)

    def resolve(self, identity: VerifiedExternalIdentity) -> ActorContext:
        if not isinstance(identity, VerifiedExternalIdentity):
            raise CommandError("FORBIDDEN", "verified external identity is required")
        user_id = self.__identities.get((identity.issuer, identity.subject))
        if user_id is None:
            raise CommandError("FORBIDDEN", "external identity is not mapped to a CLM User")
        return ActorContext(user_id)


class CIBearerAuthMiddleware:
    """CI-only ASGI middleware enforcing bearer authentication on every HTTP request.

    The verifier is injected and must return a verified principal. This middleware
    does not implement JWT/OAuth cryptography. The authenticated ActorContext is
    stored on the individual ASGI request scope, never in shared server state.
    """

    def __init__(
        self,
        app,
        *,
        token_verifier: TokenVerifier,
        identity_mapper: CIIdentityMapper,
        required_scope: str = "clm:mcp",
    ):
        if not callable(getattr(token_verifier, "verify", None)):
            raise TypeError("token_verifier.verify is required")
        if not isinstance(identity_mapper, CIIdentityMapper):
            raise TypeError("CIIdentityMapper is required")
        if not required_scope:
            raise ValueError("required transport scope is required")
        self.app = app
        self.token_verifier = token_verifier
        self.identity_mapper = identity_mapper
        self.required_scope = required_scope

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        authorization = [
            value.decode("latin-1")
            for name, value in scope.get("headers", [])
            if name.lower() == b"authorization"
        ]
        if len(authorization) != 1:
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        scheme, separator, token = authorization[0].partition(" ")
        if scheme.lower() != "bearer" or not separator or not token.strip():
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        try:
            principal = self.token_verifier.verify(token.strip())
        except Exception:
            principal = None
        if not isinstance(principal, CITestPrincipal):
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        if self.required_scope not in principal.scopes:
            await self._reject(send, 403, "insufficient_scope", "Insufficient transport scope")
            return

        try:
            actor = self.identity_mapper.resolve(principal.identity)
        except CommandError:
            await self._reject(send, 403, "insufficient_scope", "Identity is not mapped")
            return

        # ASGI scope is per request. Copy state before adding trusted identity data.
        request_scope = dict(scope)
        request_scope["state"] = dict(scope.get("state", {}))
        request_scope["state"]["clm_verified_identity"] = principal.identity
        request_scope["state"]["clm_actor"] = actor
        await self.app(request_scope, receive, send)

    @staticmethod
    async def _reject(send, status: int, error: str, description: str):
        body = json.dumps(
            {"error": error, "error_description": description},
            separators=(",", ":"),
        ).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"cache-control", b"no-store"),
        ]
        if status == 401:
            headers.append((b"www-authenticate", b'Bearer error="invalid_token"'))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})


def create_ci_mcp_server() -> MCPServer:
    """Return an official-SDK MCP server with an intentionally empty tool registry."""
    return MCPServer("CLM CI MCP Boundary")


def create_ci_streamable_http_app(server: MCPServer | None = None):
    """Build the SDK Streamable HTTP ASGI app, optionally from a supplied test server."""
    selected_server = server or create_ci_mcp_server()
    return selected_server.streamable_http_app(stateless_http=True)


def create_ci_authenticated_streamable_http_app(
    server: MCPServer,
    *,
    token_verifier: TokenVerifier,
    identity_mapper: CIIdentityMapper,
):
    """Wrap the SDK app in the CI-only per-request bearer authentication boundary."""
    protocol_app = create_ci_streamable_http_app(server)
    return CIBearerAuthMiddleware(
        protocol_app,
        token_verifier=token_verifier,
        identity_mapper=identity_mapper,
    )
