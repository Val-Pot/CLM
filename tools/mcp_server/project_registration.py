"""Self-service bootstrap for a verified person creating their first CLM Project.

This is a SQLite reference adapter. A deployment must inject a provider-backed
AccessTokenVerifier; request JSON is never trusted for issuer or subject.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone

from tools.command_layer.core import CommandError
from tools.mcp_server.auth import VerifiedPrincipal


def _uuid7_bytes() -> bytes:
    """Generate a UUIDv7 without depending on Python 3.14's uuid.uuid7()."""
    millis = int(time.time() * 1000) & ((1 << 48) - 1)
    random_bits = int.from_bytes(secrets.token_bytes(10), "big") & ((1 << 74) - 1)
    value = (millis << 80) | (0x7 << 76) | (((random_bits >> 62) & 0xFFF) << 64)
    value |= 0x2 << 62
    value |= random_bits & ((1 << 62) - 1)
    return value.to_bytes(16, "big")


def _canonical_id(value: object, field: str) -> bytes:
    try:
        parsed = uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        raise CommandError("INVALID_REQUEST", f"{field} must be a UUIDv7") from None
    if parsed.version != 7:
        raise CommandError("INVALID_REQUEST", f"{field} must be a UUIDv7")
    return parsed.bytes


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _text(value: object, field: str, *, maximum: int, required: bool = True) -> str:
    if value is None and not required:
        return ""
    if not isinstance(value, str):
        raise CommandError("INVALID_REQUEST", f"{field} must be text")
    normalized = value.strip()
    if (required and not normalized) or len(normalized) > maximum:
        raise CommandError("INVALID_REQUEST", f"{field} is empty or too long")
    return normalized


class SQLiteSelfServiceProjectRegistration:
    """Atomic SQLite bootstrap; no platform-level Founder role is created."""

    def __init__(
        self,
        *,
        connection_factory: Callable[[], sqlite3.Connection],
        id_factory: Callable[[], bytes] = _uuid7_bytes,
        clock: Callable[[], str] = _utc_now,
        initial_project_status: str = "DRAFT",
        max_projects_per_user: int = 10,
    ):
        if not callable(connection_factory) or not callable(id_factory) or not callable(clock):
            raise ValueError("registration dependencies must be callable")
        if initial_project_status not in {"DRAFT", "ACTIVE"}:
            raise ValueError("initial_project_status must be DRAFT or ACTIVE")
        if isinstance(max_projects_per_user, bool) or not isinstance(max_projects_per_user, int) or not 1 <= max_projects_per_user <= 1000:
            raise ValueError("max_projects_per_user must be an integer between 1 and 1000")
        self._connection_factory = connection_factory
        self._id_factory = id_factory
        self._clock = clock
        self._initial_project_status = initial_project_status
        self._max_projects_per_user = max_projects_per_user

    def _id(self) -> bytes:
        value = self._id_factory()
        if isinstance(value, uuid.UUID):
            value = value.bytes
        if not isinstance(value, bytes) or len(value) != 16:
            raise CommandError("INTERNAL_ERROR", "identifier factory must return 16 UUID bytes")
        parsed = uuid.UUID(bytes=value)
        if parsed.version != 7:
            raise CommandError("INTERNAL_ERROR", "identifier factory must return UUIDv7 values")
        return value

    def create_project(
        self,
        *,
        principal: VerifiedPrincipal,
        idempotency_key: str,
        project_name: str,
        workspace_name: str | None = None,
        project_description: str = "",
    ) -> dict[str, object]:
        if not isinstance(principal, VerifiedPrincipal):
            raise CommandError("FORBIDDEN", "provider-verified principal is required")
        if "clm:register" not in principal.scopes:
            raise CommandError("FORBIDDEN", "verified project registration scope is required")
        issuer = principal.identity.issuer
        subject = principal.identity.subject
        key_bytes = _canonical_id(idempotency_key, "Idempotency-Key")
        key = str(uuid.UUID(bytes=key_bytes))
        project_name = _text(project_name, "project_name", maximum=200)
        workspace_name = _text(
            workspace_name if workspace_name is not None else project_name,
            "workspace_name", maximum=200,
        )
        description = _text(project_description, "project_description", maximum=4000, required=False)
        fingerprint = hashlib.sha256(json.dumps(
            {"project_name": project_name, "workspace_name": workspace_name,
             "project_description": description},
            ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        ).encode("utf-8")).digest()
        now = self._clock()
        if not isinstance(now, str) or len(now) != 27 or not now.endswith("Z"):
            raise CommandError("INTERNAL_ERROR", "clock must return canonical UTC")

        connection = self._connection_factory()
        if not isinstance(connection, sqlite3.Connection):
            raise CommandError("INTERNAL_ERROR", "connection factory returned an invalid connection")
        try:
            connection.execute("PRAGMA foreign_keys=ON")
            connection.execute("BEGIN IMMEDIATE")

            # Re-check current identity eligibility before idempotent replay.
            # A previously issued token must not disclose a prior registration
            # after its mapping or CLM User has been disabled.
            mapping = connection.execute(
                """SELECT m.user_id,m.status,u.status
                     FROM external_identity_mappings m
                     JOIN users u ON u.user_id=m.user_id
                    WHERE m.issuer=? COLLATE BINARY AND m.subject=? COLLATE BINARY""",
                (issuer, subject),
            ).fetchall()
            if len(mapping) > 1:
                raise CommandError("INTERNAL_ERROR", "external identity uniqueness invariant failed")
            if mapping and (mapping[0][1] != "ACTIVE" or mapping[0][2] != "ACTIVE"):
                raise CommandError("FORBIDDEN", "verified identity is disabled")

            prior = connection.execute(
                """SELECT request_hash,user_id,workspace_id,project_id,
                          project_participant_id,created_user
                     FROM self_service_project_registrations
                    WHERE issuer=? COLLATE BINARY AND subject=? COLLATE BINARY
                      AND idempotency_key=?""",
                (issuer, subject, key),
            ).fetchone()
            if prior is not None:
                if not mapping or mapping[0][0] != prior[1]:
                    raise CommandError("FORBIDDEN", "verified identity is no longer linked to this registration")
                if prior[0] != fingerprint:
                    raise CommandError("STATE_CONFLICT", "Idempotency-Key was already used with a different request")
                connection.commit()
                return {
                    "user_id": prior[1], "workspace_id": prior[2], "project_id": prior[3],
                    "project_participant_id": prior[4], "role_code": "FOUNDER",
                    "created_user": bool(prior[5]), "replayed": True,
                }
            created_user = False
            if mapping:
                user_id, mapping_status, user_status = mapping[0]
                if mapping_status != "ACTIVE" or user_status != "ACTIVE":
                    raise CommandError("FORBIDDEN", "verified identity is disabled")
            else:
                user_id = self._id()
                connection.execute(
                    "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
                    (user_id, now),
                )
                connection.execute(
                    """INSERT INTO external_identity_mappings
                       (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
                       VALUES(?,?,?,?,'ACTIVE',?,?)""",
                    (self._id(), issuer, subject, user_id, now, user_id),
                )
                created_user = True

            project_count = connection.execute(
                """SELECT COUNT(*) FROM self_service_project_registrations
                    WHERE issuer=? COLLATE BINARY AND subject=? COLLATE BINARY""",
                (issuer, subject),
            ).fetchone()[0]
            if project_count >= self._max_projects_per_user:
                raise CommandError("FORBIDDEN", "project registration limit reached for this identity")

            # FOUNDER is a Project role catalogue entry, not a platform role.
            # Seed the shared catalogue row on demand; the assignment itself is
            # created only for this user's newly created Project.
            connection.execute(
                "INSERT OR IGNORE INTO project_roles(project_role_id,code,name) VALUES(?,'FOUNDER','Founder')",
                (self._id(),),
            )
            founder_role = connection.execute(
                "SELECT project_role_id FROM project_roles WHERE code='FOUNDER'"
            ).fetchall()
            if len(founder_role) != 1:
                raise CommandError("INTERNAL_ERROR", "canonical FOUNDER project role catalogue is invalid")

            workspace_id, project_id = self._id(), self._id()
            participant_id, role_assignment_id = self._id(), self._id()
            profile_id, transition_id, audit_id = self._id(), self._id(), self._id()
            registration_id = self._id()

            connection.execute(
                "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,'ACTIVE',?)",
                (workspace_id, workspace_name, now),
            )
            connection.execute(
                """INSERT INTO projects(project_id,workspace_id,name,description,status,created_at)
                   VALUES(?,?,?,?,?,?)""",
                (project_id, workspace_id, project_name, description or None, self._initial_project_status, now),
            )
            connection.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,'ACTIVE',?,NULL)""",
                (participant_id, project_id, user_id, now),
            )
            # This is the sole creation-time Founder assignment. Ordinary role
            # assignment commands still cannot self-assign Founder.
            connection.execute(
                """INSERT INTO project_role_assignments
                   (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
                   VALUES(?,?,?, ?,NULL,?)""",
                (role_assignment_id, participant_id, founder_role[0][0], now, user_id),
            )
            connection.execute(
                """INSERT INTO project_status_transitions
                   (project_status_transition_id,project_id,from_status,to_status,
                    changed_by_user_id,changed_at,reason)
                   VALUES(?,?,NULL,?,?,?,'Initial self-service project creation')""",
                (transition_id, project_id, self._initial_project_status, user_id, now),
            )
            connection.execute(
                """INSERT INTO project_process_profile_versions
                   (project_process_profile_version_id,project_id,version_no,profile_code,
                    specification_revision,profile_config_json,valid_from,created_by_user_id,
                    created_at,reason)
                   VALUES(?,?,1,'BASIC','1.0','{}',?,?,?,'Initial project setup')""",
                (profile_id, project_id, now, user_id, now),
            )
            connection.execute(
                """INSERT INTO audit_events
                   (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                    object_type,object_id,occurred_at,result,context_reference)
                   VALUES(?,?,?,?,'PROJECT_SELF_SERVICE_CREATED','Project',?,?,'SUCCESS',?)""",
                (audit_id, workspace_id, project_id, user_id, project_id, now, key),
            )
            connection.execute(
                """INSERT INTO self_service_project_registrations
                   (registration_id,issuer,subject,idempotency_key,request_hash,user_id,
                    workspace_id,project_id,project_participant_id,created_user,created_at)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
                (registration_id, issuer, subject, key, fingerprint, user_id,
                 workspace_id, project_id, participant_id, int(created_user), now),
            )
            connection.commit()
            return {
                "user_id": user_id, "workspace_id": workspace_id, "project_id": project_id,
                "project_participant_id": participant_id, "role_code": "FOUNDER",
                "project_status": self._initial_project_status, "created_user": created_user, "replayed": False,
            }
        except sqlite3.IntegrityError as exc:
            connection.rollback()
            raise CommandError("STATE_CONFLICT", "project registration conflicted with existing data") from exc
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


class ProjectRegistrationASGI:
    """POST /registration/project; identity comes only from a verified bearer token."""

    def __init__(self, *, token_verifier, registration_service, required_scope: str = "clm:register"):
        if not callable(getattr(token_verifier, "verify", None)):
            raise TypeError("trusted token_verifier.verify is required")
        if not callable(getattr(registration_service, "create_project", None)):
            raise TypeError("registration_service.create_project is required")
        if not isinstance(required_scope, str) or not required_scope:
            raise ValueError("registration scope is required")
        self._verifier = token_verifier
        self._service = registration_service
        self._scope = required_scope

    async def __call__(self, scope, receive, send):
        async def respond(status: int, payload: Mapping[str, object]):
            body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            await send({"type": "http.response.start", "status": status, "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode("ascii")),
                (b"cache-control", b"no-store"), (b"pragma", b"no-cache"),
            ]})
            await send({"type": "http.response.body", "body": body})

        if scope.get("type") != "http":
            return
        if scope.get("path") != "/registration/project":
            await respond(404, {"error": "not_found"})
            return
        if scope.get("method", "GET").upper() != "POST":
            await respond(405, {"error": "method_not_allowed"})
            return
        auth = [v.decode("latin-1") for n, v in scope.get("headers", []) if n.lower() == b"authorization"]
        keys = [v.decode("latin-1") for n, v in scope.get("headers", []) if n.lower() == b"idempotency-key"]
        if len(auth) != 1 or len(keys) != 1:
            await respond(401 if not auth else 400, {"error": "invalid_token" if not auth else "idempotency_key_required"})
            return
        scheme, separator, token = auth[0].partition(" ")
        if scheme.lower() != "bearer" or not separator or not token or token.strip() != token or any(c.isspace() for c in token):
            await respond(401, {"error": "invalid_token"})
            return
        try:
            principal = self._verifier.verify(token)
        except Exception:
            principal = None
        if not isinstance(principal, VerifiedPrincipal):
            await respond(401, {"error": "invalid_token"})
            return
        if self._scope not in principal.scopes:
            await respond(403, {"error": "insufficient_scope"})
            return

        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > 8192:
                await respond(413, {"error": "payload_too_large"})
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        try:
            payload = json.loads(b"".join(chunks).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            await respond(400, {"error": "invalid_request"})
            return
        if not isinstance(payload, dict) or set(payload) - {"project_name", "workspace_name", "project_description"}:
            await respond(400, {"error": "invalid_request"})
            return
        try:
            result = self._service.create_project(
                principal=principal, idempotency_key=keys[0],
                project_name=payload.get("project_name"),
                workspace_name=payload.get("workspace_name"),
                project_description=payload.get("project_description", ""),
            )
        except CommandError as error:
            status = {"INVALID_REQUEST": 400, "FORBIDDEN": 403, "NOT_FOUND": 404, "STATE_CONFLICT": 409}.get(error.code, 500)
            await respond(status, {"error": error.code.lower() if status < 500 else "internal_error"})
            return
        except Exception:
            await respond(500, {"error": "internal_error"})
            return
        body = {
            key: str(uuid.UUID(bytes=value)) if isinstance(value, bytes) and len(value) == 16 else value
            for key, value in result.items()
        }
        await respond(200 if result.get("replayed") else 201, body)


def create_project_registration_app(*, token_verifier, registration_service, required_scope: str = "clm:register"):
    return ProjectRegistrationASGI(
        token_verifier=token_verifier,
        registration_service=registration_service,
        required_scope=required_scope,
    )
