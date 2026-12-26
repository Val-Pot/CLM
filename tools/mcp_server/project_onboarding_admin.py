"""Authenticated HTTP boundary for Founder-managed Project invitations and join decisions.

The route is opt-in and separate from ordinary MCP tools. It accepts only verified
provider principals; identity, actor, Project role, and authorization scope are never
accepted from request JSON.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from urllib.parse import parse_qs

from tools.command_layer.core import CommandError
from tools.command_layer.query import QueryRequest
from tools.mcp_server.auth import VerifiedPrincipal


logger = logging.getLogger(__name__)
_MAX_BODY_BYTES = 8192
_PROJECT_INVITES = re.compile(r"^/projects/([0-9a-fA-F-]{36})/invitations$")
_PROJECT_INVITATION_REVOKE = re.compile(r"^/projects/([0-9a-fA-F-]{36})/invitations/([0-9a-fA-F-]{36})$")
_PROJECT_REQUESTS = re.compile(r"^/projects/([0-9a-fA-F-]{36})/join-requests$")
_PROJECT_DECISION = re.compile(r"^/projects/([0-9a-fA-F-]{36})/join-requests/([0-9a-fA-F-]{36})/decision$")


def _uuid7(value: str) -> bytes:
    try:
        parsed = uuid.UUID(value)
    except (ValueError, TypeError, AttributeError):
        raise CommandError("INVALID_REQUEST", "identifier must be UUIDv7") from None
    if parsed.version != 7:
        raise CommandError("INVALID_REQUEST", "identifier must be UUIDv7")
    return parsed.bytes


def _json_value(value):
    if isinstance(value, bytes) and len(value) == 16:
        return str(uuid.UUID(bytes=value))
    if isinstance(value, dict):
        return {key: _json_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_value(item) for item in value]
    return value


async def _respond(send, status: int, payload: dict):
    body = json.dumps(_json_value(payload), separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    headers = [
        (b"content-type", b"application/json; charset=utf-8"),
        (b"content-length", str(len(body)).encode("ascii")),
        (b"cache-control", b"no-store"),
        (b"pragma", b"no-cache"),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})


class ProjectOnboardingAdminASGI:
    def __init__(self, *, token_verifier, identity_resolver, onboarding_service,
                 query_endpoint=None, required_scope="clm:mcp"):
        if not callable(getattr(token_verifier, "verify", None)):
            raise TypeError("token_verifier.verify is required")
        if not callable(getattr(identity_resolver, "resolve", None)):
            raise TypeError("identity_resolver.resolve is required")
        if not callable(getattr(onboarding_service, "create_invitation", None)):
            raise TypeError("onboarding_service is required")
        self._verifier = token_verifier
        self._resolver = identity_resolver
        self._service = onboarding_service
        self._queries = query_endpoint
        self._scope = required_scope

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return
        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        invite_match = _PROJECT_INVITES.fullmatch(path)
        revoke_match = _PROJECT_INVITATION_REVOKE.fullmatch(path)
        requests_match = _PROJECT_REQUESTS.fullmatch(path)
        decision_match = _PROJECT_DECISION.fullmatch(path)
        if not (invite_match or revoke_match or requests_match or decision_match):
            await _respond(send, 404, {"error": "not_found"})
            return
        if ((invite_match and method != "POST")
                or (revoke_match and method != "DELETE")
                or (requests_match and method != "GET")
                or (decision_match and method != "POST")):
            await _respond(send, 405, {"error": "method_not_allowed"})
            return

        values = [v.decode("latin-1") for k, v in scope.get("headers", []) if k.lower() == b"authorization"]
        if len(values) != 1:
            await _respond(send, 401, {"error": "invalid_token"})
            return
        scheme, sep, token = values[0].partition(" ")
        if scheme.lower() != "bearer" or not sep or not token or token.strip() != token or any(c.isspace() for c in token):
            await _respond(send, 401, {"error": "invalid_token"})
            return
        try:
            principal = self._verifier.verify(token)
        except Exception:
            principal = None
        if not isinstance(principal, VerifiedPrincipal):
            await _respond(send, 401, {"error": "invalid_token"})
            return
        if self._scope not in principal.scopes:
            await _respond(send, 403, {"error": "insufficient_scope"})
            return
        try:
            actor = self._resolver.resolve(principal.identity)
        except CommandError as error:
            await _respond(send, 403 if error.code == "FORBIDDEN" else 503,
                           {"error": "access_denied" if error.code == "FORBIDDEN" else "server_error"})
            return
        except Exception:
            await _respond(send, 503, {"error": "server_error"})
            return

        try:
            if invite_match:
                project_id = _uuid7(invite_match.group(1))
                payload = await self._read_json(receive)
                if not isinstance(payload, dict) or set(payload) - {"target_role_code", "expires_at", "invitation_type", "target_email"}:
                    raise CommandError("INVALID_REQUEST", "invitation request fields are invalid")
                if not {"target_role_code", "expires_at", "invitation_type"}.issubset(payload):
                    raise CommandError("INVALID_REQUEST", "invitation request fields are incomplete")
                result = self._service.create_invitation(
                    actor=actor, project_id=project_id,
                    target_role_code=payload["target_role_code"],
                    expires_at=payload["expires_at"],
                    invitation_type=payload["invitation_type"],
                    target_email=payload.get("target_email"),
                )
                await _respond(send, 201, result)
                return
            if revoke_match:
                project_id = _uuid7(revoke_match.group(1))
                invitation_id = _uuid7(revoke_match.group(2))
                result = self._service.revoke_invitation(
                    actor=actor, project_id=project_id, invitation_id=invitation_id,
                )
                await _respond(send, 200, result)
                return
            if decision_match:
                project_id = _uuid7(decision_match.group(1))
                request_id = _uuid7(decision_match.group(2))
                payload = await self._read_json(receive)
                if not isinstance(payload, dict) or set(payload) != {"decision", "reason"}:
                    raise CommandError("INVALID_REQUEST", "decision request fields are invalid")
                result = self._service.review_join_request(
                    actor=actor, project_id=project_id, join_request_id=request_id,
                    decision=payload["decision"], reason=payload["reason"],
                )
                await _respond(send, 200, result)
                return
            if self._queries is None:
                await _respond(send, 503, {"error": "query_service_unavailable"})
                return
            project_id = _uuid7(requests_match.group(1))
            raw_query = scope.get("query_string", b"").decode("ascii", "ignore")
            parsed = parse_qs(raw_query, keep_blank_values=False)
            if set(parsed) - {"status", "limit", "offset"} or any(len(v) != 1 for v in parsed.values()):
                raise CommandError("INVALID_REQUEST", "query filters are invalid")
            filters = {}
            for key, values in parsed.items():
                filters[key] = int(values[0]) if key in {"limit", "offset"} else values[0]
            result = self._queries.handle(
                QueryRequest("project.onboarding.join_requests.list", project_id, filters),
                actor,
            )
            await _respond(send, 200, result.data)
        except CommandError as error:
            status = {"INVALID_REQUEST": 400, "NOT_FOUND": 404, "FORBIDDEN": 403,
                      "STATE_CONFLICT": 409}.get(error.code, 500)
            await _respond(send, status, {"error": error.code.lower() if status < 500 else "internal_error"})
        except (ValueError, TypeError):
            await _respond(send, 400, {"error": "invalid_request"})
        except Exception:
            logger.exception("Project onboarding administration request failed")
            await _respond(send, 500, {"error": "internal_error"})

    @staticmethod
    async def _read_json(receive):
        chunks = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                raise CommandError("INVALID_REQUEST", "request disconnected")
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > _MAX_BODY_BYTES:
                raise CommandError("INVALID_REQUEST", "request body is too large")
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        try:
            return json.loads(b"".join(chunks).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise CommandError("INVALID_REQUEST", "request JSON is invalid") from None


def create_project_onboarding_admin_app(**kwargs):
    return ProjectOnboardingAdminASGI(**kwargs)
