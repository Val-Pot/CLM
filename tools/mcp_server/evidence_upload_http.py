"""Authenticated CI-only HTTP transport for staged Evidence uploads.

The route is deliberately opt-in and uses injected CI adapters. It is not a
production storage deployment or a production MCP tool registration.
"""
from __future__ import annotations

import json
import logging
import uuid
from urllib.parse import unquote_to_bytes

from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.evidence_upload import (
    EvidenceUploadError,
    MAX_EVIDENCE_BYTES,
    UploadCleanupError,
)

logger = logging.getLogger(__name__)
_MAX_REGISTRATION_BODY = 4096


def _project_id(value: str) -> bytes:
    try:
        parsed = uuid.UUID(value)
    except (TypeError, ValueError, AttributeError):
        raise CommandError("INVALID_REQUEST", "Project identifier is invalid") from None
    if parsed.version != 7:
        raise CommandError("INVALID_REQUEST", "Project identifier is invalid")
    return parsed.bytes


def _actor(request: Request) -> ActorContext:
    actor = getattr(request.state, "clm_actor", None)
    if not isinstance(actor, ActorContext):
        raise CommandError("FORBIDDEN", "Authenticated actor is unavailable")
    return actor


def _single_header(request: Request, name: bytes) -> str:
    values = [value for key, value in request.scope.get("headers", []) if key.lower() == name]
    if len(values) != 1:
        raise CommandError("INVALID_REQUEST", "Required upload header is invalid")
    raw = values[0]
    try:
        if raw[:7].lower() == b"utf-8''":
            value = unquote_to_bytes(raw[7:]).decode("utf-8")
        else:
            value = raw.decode("utf-8")
    except (UnicodeDecodeError, ValueError):
        raise CommandError("INVALID_REQUEST", "Required upload header is invalid") from None
    if not value or value.strip() != value or any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise CommandError("INVALID_REQUEST", "Required upload header is invalid")
    return value


async def _read_limited_body(request: Request, limit: int) -> bytes:
    raw_length = request.headers.get("content-length")
    if raw_length is not None:
        if not raw_length.isdecimal() or int(raw_length) > limit:
            raise EvidenceUploadError("request body exceeds the allowed size")
    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > limit:
            raise EvidenceUploadError("request body exceeds the allowed size")
        chunks.append(chunk)
    return b"".join(chunks)


def _error_response(error: Exception) -> JSONResponse:
    if isinstance(error, CommandError):
        status = {
            "INVALID_REQUEST": 400,
            "FORBIDDEN": 403,
            "NOT_FOUND": 404,
            "STATE_CONFLICT": 409,
            "DOMAIN_INVARIANT": 422,
        }.get(error.code, 500)
        message = "Request is not authorized" if status == 403 else "Request is invalid" if status < 500 else "Upload operation failed"
        return JSONResponse({"error": error.code, "message": message}, status_code=status,
                            headers={"Cache-Control": "no-store"})
    if isinstance(error, EvidenceUploadError):
        return JSONResponse({"error": "INVALID_UPLOAD", "message": "Upload is invalid"},
                            status_code=400, headers={"Cache-Control": "no-store"})
    if isinstance(error, UploadCleanupError):
        logger.error("Evidence upload cleanup failed; operator reconciliation is required")
    else:
        logger.exception("Evidence upload HTTP operation failed", exc_info=error)
    return JSONResponse({"error": "UPLOAD_FAILED", "message": "Upload operation failed"},
                        status_code=500, headers={"Cache-Control": "no-store"})


class EvidenceUploadHTTPAdapter:
    """Mount authenticated stage/register routes around injected Core callbacks.

    authorize(actor, project_id) must perform the exact evidence.upload ACL
    check. register(actor, project_id, receipt) must dispatch the trusted receipt
    through the Core Evidence registration command and its audit transaction.
    """

    def __init__(self, *, capability_service, authorize, register):
        if not callable(getattr(capability_service, "stage_and_issue", None)):
            raise TypeError("EvidenceUploadCapabilityService is required")
        if not callable(getattr(capability_service, "consume_and_register", None)):
            raise TypeError("capability service must support atomic consume/register cleanup")
        if not callable(authorize) or not callable(register):
            raise TypeError("Evidence upload authorization and registration callbacks are required")
        self._service = capability_service
        self._authorize = authorize
        self._register = register

    def routes(self):
        async def stage(request: Request):
            try:
                actor = _actor(request)
                project_id = _project_id(request.path_params["project_id"])
                filename = _single_header(request, b"x-evidence-filename")
                content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
                if content_type != "application/octet-stream":
                    raise CommandError("INVALID_REQUEST", "Binary upload content type is required")
                content = await _read_limited_body(request, MAX_EVIDENCE_BYTES)
                capability = self._service.stage_and_issue(
                    actor=actor, project_id=project_id, filename=filename,
                    content=content, authorize=self._authorize,
                )
                return JSONResponse({"capability": capability}, status_code=201,
                                    headers={"Cache-Control": "no-store"})
            except Exception as error:
                return _error_response(error)

        async def register(request: Request):
            try:
                actor = _actor(request)
                project_id = _project_id(request.path_params["project_id"])
                body = await _read_limited_body(request, _MAX_REGISTRATION_BODY)
                try:
                    payload = json.loads(body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    raise CommandError("INVALID_REQUEST", "Registration payload is invalid") from None
                if not isinstance(payload, dict) or set(payload) != {"capability"} or not isinstance(payload["capability"], str):
                    raise CommandError("INVALID_REQUEST", "Registration payload is invalid")
                result = self._service.consume_and_register(
                    capability=payload["capability"], actor=actor,
                    project_id=project_id, register=self._register,
                )
                evidence_id = getattr(result, "evidence_id", None)
                if not isinstance(evidence_id, bytes) or len(evidence_id) != 16:
                    raise CommandError("INTERNAL_ERROR", "Evidence registration result is invalid")
                return JSONResponse(
                    {"ok": True, "evidence_id": str(uuid.UUID(bytes=evidence_id))},
                    status_code=201, headers={"Cache-Control": "no-store"},
                )
            except Exception as error:
                return _error_response(error)

        return [
            Route("/evidence/uploads/{project_id}", stage, methods=["POST"]),
            Route("/evidence/uploads/{project_id}/register", register, methods=["POST"]),
        ]


def mount_evidence_upload_http_routes(app, adapter: EvidenceUploadHTTPAdapter):
    """Attach the opt-in authenticated upload routes to an existing ASGI app."""
    if not callable(app) or not isinstance(adapter, EvidenceUploadHTTPAdapter):
        raise TypeError("ASGI app and EvidenceUploadHTTPAdapter are required")
    app.router.routes.extend(adapter.routes())
    return app
