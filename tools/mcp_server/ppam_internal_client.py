"""Authenticated service client for the private PPAM application API.

This module is deliberately not registered in the public MCP tool catalogue.
The caller must supply an identity obtained from CLM's verified request context.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import uuid
from urllib.parse import urlsplit
from dataclasses import dataclass
from typing import Any, Mapping

import httpx

from .auth import VerifiedExternalIdentity


class PPAMClientError(RuntimeError):
    """Safe, bounded PPAM integration error."""

    def __init__(self, code: str, message: str, *, retryable: bool = False):
        self.code = code
        self.retryable = retryable
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class PPAMClientConfig:
    base_url: str
    service_token: str
    identity_hmac_secret: bytes
    timeout_seconds: float = 3.0
    connect_timeout_seconds: float = 1.0
    max_response_bytes: int = 4_194_304

    def __post_init__(self) -> None:
        parsed = urlsplit(self.base_url)
        loopback_http = parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "::1"}
        private_compose_http = (
            parsed.scheme == "http"
            and parsed.hostname == "ppam"
            and parsed.port == 8080
        )
        if (
            parsed.scheme not in {"https", "http"}
            or (parsed.scheme == "http" and not (loopback_http or private_compose_http))
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError(
                "PPAM base URL must use HTTPS, loopback HTTP tests, or the fixed "
                "http://ppam:8080 private Compose endpoint"
            )
        if len(self.service_token) < 32:
            raise ValueError("PPAM service token must contain at least 32 characters")
        if len(self.identity_hmac_secret) < 32:
            raise ValueError("PPAM identity HMAC secret must contain at least 32 bytes")
        if (
            not 0.1 <= self.timeout_seconds <= 60
            or not 0.1 <= self.connect_timeout_seconds <= 10
            or self.connect_timeout_seconds > self.timeout_seconds
        ):
            raise ValueError("PPAM client timeouts are outside the supported bounds")
        if not 1024 <= self.max_response_bytes <= 4_194_304:
            raise ValueError("PPAM response limit is outside the supported range")


class PPAMApplicationClient:
    """Typed transport boundary for the PPAM private JSON API.

    Commands are never automatically retried: a timeout can happen after the
    remote transaction committed. The caller may retry explicitly with the
    same idempotency key only after resolving that ambiguity.
    """

    ALLOWED_ROUTES = frozenset({
        "matching/run", "matching/batch", "matching/get", "ranking/run",
        "negotiations/start", "negotiations/get", "ranking/get",
        "negotiations/propose", "negotiations/counterpropose",
        "negotiations/accept", "negotiations/reject",
        "negotiations/withdraw", "negotiations/complete",
        "drafts/compose", "drafts/get", "drafts/inclusion/decide", "drafts/inclusion/get",
    })
    QUERY_ROUTES = frozenset({"matching/get", "ranking/get", "negotiations/get", "drafts/get", "drafts/inclusion/get"})

    def __init__(
        self,
        config: PPAMClientConfig,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.config = config
        self._owns_client = http_client is None
        self._http = http_client or httpx.AsyncClient(
            timeout=httpx.Timeout(
                config.timeout_seconds,
                connect=config.connect_timeout_seconds,
            ),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            follow_redirects=False,
            trust_env=False,
        )

    @classmethod
    def from_environment(cls, *, http_client: httpx.AsyncClient | None = None):
        base_url = os.environ.get("PPAM_INTERNAL_URL", "").rstrip("/")
        token = os.environ.get("PPAM_SERVICE_TOKEN", "")
        secret = os.environ.get("PPAM_IDENTITY_HMAC_SECRET", "")
        if not base_url or not token or not secret:
            raise RuntimeError("PPAM_INTERNAL_URL, PPAM_SERVICE_TOKEN and PPAM_IDENTITY_HMAC_SECRET are required")
        try:
            timeout_seconds = float(os.environ.get("PPAM_TIMEOUT_SECONDS", "3"))
            connect_timeout_seconds = float(os.environ.get("PPAM_CONNECT_TIMEOUT_SECONDS", "1"))
        except ValueError:
            raise RuntimeError("PPAM timeout configuration must be numeric") from None
        if (
            not 0.1 <= timeout_seconds <= 60
            or not 0.1 <= connect_timeout_seconds <= 10
            or connect_timeout_seconds > timeout_seconds
        ):
            raise RuntimeError("PPAM timeout configuration is outside the supported bounds")
        return cls(
            PPAMClientConfig(
                base_url, token, secret.encode("utf-8"),
                timeout_seconds=timeout_seconds,
                connect_timeout_seconds=connect_timeout_seconds,
            ),
            http_client=http_client,
        )

    async def aclose(self) -> None:
        if self._owns_client:
            await self._http.aclose()

    async def call(
        self,
        route: str,
        payload: Mapping[str, Any],
        identity: VerifiedExternalIdentity,
        *,
        idempotency_key: str | None = None,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if route not in self.ALLOWED_ROUTES:
            raise PPAMClientError("INVALID_REQUEST", "Unsupported PPAM route")
        if not isinstance(identity, VerifiedExternalIdentity):
            raise PPAMClientError("FORBIDDEN", "A CLM-verified identity is required")
        if not isinstance(payload, Mapping) or not payload:
            raise PPAMClientError("INVALID_REQUEST", "A non-empty object payload is required")
        if route not in self.QUERY_ROUTES:
            if not isinstance(idempotency_key, str) or not idempotency_key.strip() or len(idempotency_key) > 200:
                raise PPAMClientError("INVALID_REQUEST", "A valid idempotency key is required")
        elif idempotency_key is not None:
            raise PPAMClientError("INVALID_REQUEST", "Read requests must not carry an idempotency key")

        correlation_id = request_id or str(uuid.uuid4())
        try:
            uuid.UUID(correlation_id)
        except (ValueError, TypeError, AttributeError):
            raise PPAMClientError("INVALID_REQUEST", "Request ID must be a UUID") from None

        envelope: dict[str, Any] = {
            "schema_version": "1",
            "request_id": correlation_id,
            "verified_identity": {
                "issuer": identity.issuer,
                "subject": identity.subject,
            },
            "payload": dict(payload),
        }
        if idempotency_key is not None:
            envelope["idempotency_key"] = idempotency_key

        try:
            raw = json.dumps(
                envelope,
                ensure_ascii=False,
                separators=(",", ":"),
                sort_keys=True,
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError):
            raise PPAMClientError("INVALID_REQUEST", "Payload is not valid JSON data") from None

        signature = hmac.new(
            self.config.identity_hmac_secret,
            raw,
            hashlib.sha256,
        ).hexdigest()
        url = f"{self.config.base_url}/internal/v1/{route}"
        try:
            response = await self._http.post(
                url,
                content=raw,
                headers={
                    "Authorization": f"Bearer {self.config.service_token}",
                    "Content-Type": "application/json",
                    "X-Request-Id": correlation_id,
                    "X-CLM-Signature": f"sha256={signature}",
                },
            )
        except httpx.TimeoutException as error:
            raise PPAMClientError(
                "OUTCOME_UNKNOWN",
                f"PPAM response timed out ({type(error).__name__}); the command may have committed",
                retryable=False,
            ) from None
        except httpx.HTTPError as error:
            raise PPAMClientError(
                "OUTCOME_UNKNOWN",
                f"PPAM transport failed ({type(error).__name__}); the command may have committed",
                retryable=False,
            ) from None

        if len(response.content) > self.config.max_response_bytes:
            raise PPAMClientError("INVALID_RESPONSE", "PPAM response exceeded the configured limit")
        try:
            body = response.json()
        except (ValueError, json.JSONDecodeError):
            raise PPAMClientError("INVALID_RESPONSE", "PPAM returned invalid JSON") from None
        if not isinstance(body, dict) or body.get("schema_version") != "1":
            raise PPAMClientError("INVALID_RESPONSE", "PPAM response schema version is unsupported")
        if body.get("request_id") != correlation_id:
            raise PPAMClientError("INVALID_RESPONSE", "PPAM response correlation ID does not match")
        if body.get("ok") is True and 200 <= response.status_code < 300:
            data = body.get("data")
            if not isinstance(data, dict):
                raise PPAMClientError("INVALID_RESPONSE", "PPAM response data must be an object")
            return data

        error = body.get("error")
        if not isinstance(error, dict):
            raise PPAMClientError("INVALID_RESPONSE", "PPAM error envelope is invalid")
        code = error.get("code")
        if not isinstance(code, str) or not code or len(code) > 64:
            raise PPAMClientError("INVALID_RESPONSE", "PPAM error code is invalid")
        messages = {
            "INVALID_REQUEST": "PPAM rejected the request envelope",
            "SERVICE_UNAUTHENTICATED": "PPAM service authentication failed",
            "FORBIDDEN": "The identity is not authorized in PPAM",
            "NOT_FOUND": "The PPAM resource was not found",
            "STATE_CONFLICT": "The PPAM state has changed",
            "IDEMPOTENCY_CONFLICT": "The idempotency key was used for a different command",
            "DOMAIN_REJECTED": "PPAM rejected the domain operation",
            "INTERNAL_ERROR": "PPAM internal operation failed",
        }
        retryable = error.get("retryable") is True
        raise PPAMClientError(
            code,
            messages.get(code, "PPAM operation failed"),
            retryable=retryable,
        )
