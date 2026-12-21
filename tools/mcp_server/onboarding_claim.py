"""Dedicated ASGI bootstrap endpoint for one-time Project invitation claims.

This endpoint is deliberately separate from the ordinary authenticated MCP app:
unknown external identities must not pass the normal identity resolver, and this
route requires both a trusted VerifiedPrincipal and a one-time invitation token.
"""
from __future__ import annotations

import json
import logging
from typing import Callable

from tools.command_layer.core import CommandError
from tools.mcp_server.auth import VerifiedPrincipal


logger = logging.getLogger(__name__)
_MAX_BODY_BYTES = 8192


def _response(send, status: int, payload: dict[str, object]):
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    headers = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
        (b"pragma", b"no-cache"),
    ]
    async def emit():
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})
    return emit()


class InvitationClaimASGI:
    """POST /onboarding/claim with verifier-produced principal and one-time token."""

    def __init__(self, *, token_verifier, onboarding_service):
        if not callable(getattr(token_verifier, "verify", None)):
            raise TypeError("trusted token_verifier.verify is required")
        if not callable(getattr(onboarding_service, "claim_invitation", None)):
            raise TypeError("onboarding_service.claim_invitation is required")
        self._verifier = token_verifier
        self._service = onboarding_service

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            await _response(send, 404, {"error": "not_found"})()
            return
        path = scope.get("path")
        method = scope.get("method", "GET").upper()
        if path != "/onboarding/claim":
            await _response(send, 404, {"error": "not_found"})()
            return
        if method != "POST":
            await _response(send, 405, {"error": "method_not_allowed"})()
            return

        auth_values = [
            value.decode("latin-1")
            for name, value in scope.get("headers", [])
            if name.lower() == b"authorization"
        ]
        if len(auth_values) != 1:
            await _response(send, 401, {"error": "invalid_token"})()
            return
        scheme, separator, token = auth_values[0].partition(" ")
        if (
            scheme.lower() != "bearer" or not separator or not token
            or token.strip() != token or any(char.isspace() for char in token)
        ):
            await _response(send, 401, {"error": "invalid_token"})()
            return
        try:
            principal = self._verifier.verify(token)
        except Exception:
            principal = None
        if not isinstance(principal, VerifiedPrincipal):
            await _response(send, 401, {"error": "invalid_token"})()
            return
        if "clm:onboarding" not in principal.scopes:
            await _response(send, 403, {"error": "insufficient_scope"})()
            return

        chunks = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > _MAX_BODY_BYTES:
                await _response(send, 413, {"error": "payload_too_large"})()
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        try:
            payload = json.loads(b"".join(chunks).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            await _response(send, 400, {"error": "invalid_request"})()
            return
        if (
            not isinstance(payload, dict)
            or set(payload) != {"invitation_token"}
            or not isinstance(payload.get("invitation_token"), str)
        ):
            await _response(send, 400, {"error": "invalid_request"})()
            return
        try:
            result = self._service.claim_invitation(
                principal=principal,
                invitation_token=payload["invitation_token"],
            )
        except CommandError as error:
            status_by_code = {
                "INVALID_REQUEST": 400,
                "NOT_FOUND": 404,
                "FORBIDDEN": 403,
                "STATE_CONFLICT": 409,
            }
            status = status_by_code.get(error.code, 500)
            public_code = error.code.lower() if status < 500 else "internal_error"
            await _response(send, status, {"error": public_code})()
            return
        except Exception:
            logger.exception("Project invitation claim failed")
            await _response(send, 500, {"error": "internal_error"})()
            return

        body = {
            key: str(__import__("uuid").UUID(bytes=value)) if isinstance(value, bytes) and len(value) == 16 else value
            for key, value in result.items()
        }
        await _response(send, 201, body)()


def create_invitation_claim_app(*, token_verifier, onboarding_service) -> InvitationClaimASGI:
    """Build the separately mounted onboarding bootstrap ASGI app."""
    return InvitationClaimASGI(
        token_verifier=token_verifier,
        onboarding_service=onboarding_service,
    )
