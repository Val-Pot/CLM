"""Provider-neutral MCP bearer authentication and CLM identity boundary.

This module deliberately does not implement JWT/OAuth cryptography or a
persistent identity mapping. Those adapters require an approved provider,
issuer, token profile, and mapping-store decision. The middleware accepts only
a verifier-produced principal and resolves it to a fresh request ActorContext.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Protocol

from tools.command_layer.core import ActorContext, CommandError


@dataclass(frozen=True)
class VerifiedExternalIdentity:
    """Exact issuer/subject pair returned only by a trusted verifier."""

    issuer: str
    subject: str

    def __post_init__(self) -> None:
        for name, value in (("issuer", self.issuer), ("subject", self.subject)):
            if not isinstance(value, str) or not value or len(value) > 2048:
                raise ValueError(f"verified identity {name} is invalid")


@dataclass(frozen=True)
class VerifiedPrincipal:
    """Verified token assertion; never construct this from request data."""

    identity: VerifiedExternalIdentity
    scopes: frozenset[str]
    email: str | None = None
    email_verified: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.identity, VerifiedExternalIdentity):
            raise TypeError("verified external identity is required")
        if not isinstance(self.scopes, frozenset):
            raise TypeError("verified scopes must be a frozenset")
        if any(not isinstance(scope, str) or not scope or len(scope) > 128
               for scope in self.scopes):
            raise ValueError("verified scopes contain an invalid value")
        if self.email is not None and (not isinstance(self.email, str) or len(self.email) > 320):
            raise ValueError("verified email is invalid")
        if not isinstance(self.email_verified, bool):
            raise ValueError("email_verified must be boolean")
        if self.email_verified and not self.email:
            raise ValueError("verified email is required when email_verified is true")


class AccessTokenVerifier(Protocol):
    """Adapter contract for an approved cryptographic/introspection verifier."""

    def verify(self, token: str) -> VerifiedPrincipal | None:
        """Return a verified principal or None; never return unverified claims."""
        ...


class CLMIdentityResolver(Protocol):
    """Resolve exact external identity to one eligible internal CLM User."""

    def resolve(self, identity: VerifiedExternalIdentity) -> ActorContext:
        """Return a fresh actor or raise CommandError(FORBIDDEN) for no mapping."""
        ...


class BearerTokenAuthMiddleware:
    """Fail-closed, per-request Bearer boundary for the MCP ASGI resource."""

    def __init__(
        self,
        app,
        *,
        token_verifier: AccessTokenVerifier,
        identity_resolver: CLMIdentityResolver,
        required_scope: str = "clm:mcp",
    ):
        if not callable(getattr(token_verifier, "verify", None)):
            raise TypeError("token_verifier.verify is required")
        if not callable(getattr(identity_resolver, "resolve", None)):
            raise TypeError("identity_resolver.resolve is required")
        if not isinstance(required_scope, str) or not required_scope:
            raise ValueError("required transport scope is required")
        self.app = app
        self.token_verifier = token_verifier
        self.identity_resolver = identity_resolver
        self.required_scope = required_scope

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        values = [
            value.decode("latin-1")
            for name, value in scope.get("headers", [])
            if name.lower() == b"authorization"
        ]
        if len(values) != 1:
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        scheme, separator, credential = values[0].partition(" ")
        if (
            scheme.lower() != "bearer"
            or not separator
            or not credential
            or credential.strip() != credential
            or any(ch.isspace() for ch in credential)
        ):
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        try:
            principal = self.token_verifier.verify(credential)
        except Exception:
            principal = None
        if not isinstance(principal, VerifiedPrincipal):
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return
        if self.required_scope not in principal.scopes:
            await self._reject(send, 403, "insufficient_scope", "Insufficient transport scope")
            return

        try:
            actor = self.identity_resolver.resolve(principal.identity)
        except CommandError as exc:
            if exc.code == "FORBIDDEN":
                await self._reject(send, 403, "access_denied", "Identity is not eligible")
            else:
                await self._reject(send, 503, "server_error", "Authentication service unavailable")
            return
        except Exception:
            await self._reject(send, 503, "server_error", "Authentication service unavailable")
            return

        if not isinstance(actor, ActorContext):
            await self._reject(send, 503, "server_error", "Authentication service unavailable")
            return

        # ASGI scope is request-local. Do not store identity on middleware/server state.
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
