"""Server-side Core Auth exchange and CLM-owned bearer credentials.

This module is intentionally independent of OIDC. Core credentials are accepted
only by the login endpoint, exchanged server-to-server over HTTPS, and never
forwarded to MCP. Mapped identities receive MCP access; an unmapped verified identity receives
registration-only access so the first Project can atomically establish its CLM mapping.
"""
from __future__ import annotations

import asyncio
import json
import os
import time
import http.cookiejar
import threading
from typing import Mapping
from urllib.parse import urlencode, urlparse
from urllib.request import Request, build_opener, HTTPCookieProcessor, HTTPRedirectHandler

import jwt

from .auth import VerifiedExternalIdentity, VerifiedPrincipal
from .core_auth import CoreAuthUnavailable
from tools.command_layer.core import CommandError


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise CoreAuthUnavailable("Core Auth redirect is not permitted")


class CoreHTTPFormTransport:
    """Bounded HTTPS form transport for the existing Core Auth API."""

    def __init__(self, base_url: str, *, timeout_seconds: float = 5.0):
        parsed = urlparse(base_url)
        if parsed.scheme != "https" or not parsed.netloc or parsed.query or parsed.fragment:
            raise ValueError("Core Auth base URL must be an absolute HTTPS URL")
        if not 1 <= timeout_seconds <= 30:
            raise ValueError("Core Auth timeout must be between 1 and 30 seconds")
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        # Core's legacy PHP auth flow may bind the challenge/token exchange to
        # a session cookie. Keep one isolated cookie jar per calling thread so
        # concurrent agents never share Core sessions.
        self._local = threading.local()

    def reset(self) -> None:
        """Start a fresh isolated Core PHP session for the next agent login."""
        self._local.opener = None

    def post_form(self, endpoint: str, data: Mapping[str, str]) -> Mapping[str, object]:
        if endpoint not in {"/auth", "/token", "/user/authorized", "/logout"}:
            raise CoreAuthUnavailable("unsupported Core Auth endpoint")
        body = urlencode(dict(data)).encode("utf-8")
        request = Request(
            self.base_url + endpoint,
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded",
                     "Accept": "application/json"},
            method="POST",
        )
        try:
            opener = getattr(self._local, "opener", None)
            if opener is None:
                jar = http.cookiejar.CookieJar()
                opener = build_opener(HTTPCookieProcessor(jar), _NoRedirect())
                self._local.opener = opener
            with opener.open(request, timeout=self.timeout_seconds) as response:
                if response.status != 200:
                    raise CoreAuthUnavailable("Core Auth service rejected the exchange")
                raw = response.read(65537)
            if len(raw) > 65536:
                raise CoreAuthUnavailable("Core Auth response exceeds the allowed size")
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise CoreAuthUnavailable("Core Auth response is malformed")
            return payload
        except CoreAuthUnavailable:
            raise
        except Exception as exc:
            raise CoreAuthUnavailable("Core Auth service is unavailable") from exc


class CLMHMACAccessTokenVerifier:
    """Issue and verify narrowly-scoped CLM access tokens using a shared secret."""

    def __init__(self, *, secret: str, issuer: str, audience: str, lifetime_seconds: int = 900):
        if not isinstance(secret, str) or len(secret.encode("utf-8")) < 32:
            raise ValueError("CLM token signing secret must contain at least 32 bytes")
        if not issuer or not audience:
            raise ValueError("CLM token issuer and audience are required")
        if isinstance(lifetime_seconds, bool) or not 60 <= lifetime_seconds <= 3600:
            raise ValueError("CLM token lifetime must be between 60 and 3600 seconds")
        self._secret, self.issuer, self.audience = secret, issuer, audience
        self.lifetime_seconds = lifetime_seconds

    @classmethod
    def from_env(cls, environ=None):
        values = os.environ if environ is None else environ
        return cls(
            secret=values.get("CLM_TOKEN_SIGNING_SECRET", ""),
            issuer=values.get("CLM_TOKEN_ISSUER", "https://clm.invalid"),
            audience=values.get("CLM_TOKEN_AUDIENCE", "clm-agent-api"),
            lifetime_seconds=int(values.get("CLM_TOKEN_TTL_SECONDS", "900")),
        )

    def issue(self, identity: VerifiedExternalIdentity, *, scopes=frozenset({"clm:mcp", "clm:register"})) -> str:
        allowed_scopes = frozenset({"clm:mcp", "clm:register", "clm:onboarding"})
        if not isinstance(scopes, (set, frozenset)) or not scopes or not scopes.issubset(allowed_scopes):
            raise ValueError("CLM token scopes are invalid")
        now = int(time.time())
        return jwt.encode(
            {"iss": self.issuer, "aud": self.audience, "sub": identity.subject,
             "identity_provider": identity.issuer, "scope": " ".join(sorted(scopes)),
             "iat": now, "nbf": now, "exp": now + self.lifetime_seconds,
             "jti": jwt.utils.base64url_encode(os.urandom(18)).decode("ascii")},
            self._secret, algorithm="HS256",
        )

    def verify(self, token: str) -> VerifiedPrincipal | None:
        if not isinstance(token, str) or not token or len(token) > 16384:
            return None
        try:
            claims = jwt.decode(
                token, self._secret, algorithms=["HS256"], issuer=self.issuer,
                audience=self.audience, options={"require": ["iss", "aud", "sub", "iat", "nbf", "exp", "jti"]},
                leeway=10,
            )
            subject, provider = claims.get("sub"), claims.get("identity_provider")
            scope_claim = claims.get("scope")
            parsed_scopes = scope_claim.split() if isinstance(scope_claim, str) else []
            if (not isinstance(subject, str) or not subject or
                    not isinstance(provider, str) or not provider or
                    not parsed_scopes or
                    len(set(parsed_scopes)) != len(parsed_scopes) or
                    not set(parsed_scopes).issubset({"clm:mcp", "clm:register", "clm:onboarding"})):
                return None
            return VerifiedPrincipal(
                identity=VerifiedExternalIdentity(provider, subject),
                scopes=frozenset(parsed_scopes),
            )
        except Exception:
            return None


class CoreAuthLoginASGI:
    """Expose POST /auth/core/login and leave every other route unchanged."""

    def __init__(self, app, *, core_adapter, identity_resolver, token_issuer):
        if not callable(getattr(core_adapter, "authenticate", None)):
            raise TypeError("Core Auth adapter is required")
        if not callable(getattr(identity_resolver, "resolve", None)):
            raise TypeError("CLM identity resolver is required")
        if not callable(getattr(token_issuer, "issue", None)):
            raise TypeError("CLM token issuer is required")
        self.app, self.core_adapter = app, core_adapter
        self.identity_resolver, self.token_issuer = identity_resolver, token_issuer

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("path") != "/auth/core/login":
            await self.app(scope, receive, send)
            return
        if scope.get("method", "").upper() != "POST":
            await self._reply(send, 405, {"error": "method_not_allowed"})
            return
        headers = [v for k, v in scope.get("headers", []) if k.lower() == b"content-type"]
        if len(headers) != 1 or headers[0].split(b";", 1)[0].strip().lower() != b"application/json":
            await self._reply(send, 415, {"error": "unsupported_media_type"})
            return
        chunks, size = [], 0
        while True:
            event = await receive()
            if event["type"] == "http.disconnect":
                return
            if event["type"] != "http.request":
                continue
            chunk = event.get("body", b"")
            size += len(chunk)
            if size > 8192:
                await self._reply(send, 413, {"error": "request_too_large"})
                return
            chunks.append(chunk)
            if not event.get("more_body", False):
                break
        try:
            payload = json.loads(b"".join(chunks).decode("utf-8"))
            if not isinstance(payload, dict) or set(payload) - {"login", "password", "type"}:
                raise ValueError()
            login, password = payload.get("login"), payload.get("password")
            login_type = payload.get("type", "e-mail")
            if not all(isinstance(x, str) and x and len(x) <= 2048 for x in (login, password, login_type)):
                raise ValueError()
        except Exception:
            await self._reply(send, 400, {"error": "invalid_request"})
            return
        try:
            identity = await asyncio.to_thread(
                self.core_adapter.authenticate,
                login=login, password=password, login_type=login_type,
            )
            # Existing active mappings receive MCP access. An unmapped identity
            # receives registration-only access; registration itself atomically
            # creates the CLM User and exact external identity mapping. Disabled
            # mappings also reach registration-only scope, where the registration
            # transaction rejects them without changing data.
            try:
                self.identity_resolver.resolve(identity)
                # Invitation claim creates only a pending request; Founder approval remains the activation boundary.
                scopes = frozenset({"clm:mcp", "clm:register", "clm:onboarding"})
            except CommandError as mapping_error:
                if mapping_error.code != "FORBIDDEN":
                    raise
                scopes = frozenset({"clm:register"})
            token = self.token_issuer.issue(identity, scopes=scopes)
        except Exception:
            # Do not disclose whether Core credentials, mapping, or user status failed.
            await self._reply(send, 401, {"error": "authentication_failed"})
            return
        await self._reply(send, 200, {
            "access_token": token, "token_type": "Bearer",
            "expires_in": self.token_issuer.lifetime_seconds, "scope": " ".join(sorted(scopes)),
        })

    @staticmethod
    async def _reply(send, status, payload):
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"cache-control", b"no-store"),
            (b"pragma", b"no-cache"),
        ]})
        await send({"type": "http.response.body", "body": body})
