"""SQLite reference lifecycle for governed Project invitations and participant roles.

Normal MCP authentication remains fail-closed. Only this explicit invitation-claim
operation may create a User, and only after a trusted verifier supplies a
VerifiedPrincipal and a one-time invitation token is consumed atomically.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import secrets
import time
import uuid
from typing import Callable, Mapping, Protocol

from .core import (
    ActorContext, CommandError, CommandExecutionPipeline, canonical_uuid_bytes,
)
from .persistence import UnitOfWorkAccess, UnitOfWorkFactory
from .role_permissions import SQLiteRoleAssignmentReader


class OnboardingPrincipal(Protocol):
    """Trusted principal shape supplied only by the MCP transport verifier."""

    identity: object
    scopes: frozenset[str]
    email: str | None
    email_verified: bool


def uuid7_bytes() -> bytes:
    """Generate an RFC 9562 UUIDv7 identifier without relying on newer uuid APIs."""
    timestamp_ms = time.time_ns() // 1_000_000
    random_bits = secrets.randbits(74)
    rand_a = random_bits >> 62
    rand_b = random_bits & ((1 << 62) - 1)
    value = (
        ((timestamp_ms & ((1 << 48) - 1)) << 80)
        | (0x7 << 76)
        | (rand_a << 64)
        | (0b10 << 62)
        | rand_b
    )
    return uuid.UUID(int=value).bytes


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _required_text(value: object, field: str, limit: int = 255) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise CommandError("INVALID_REQUEST", f"{field} is invalid")
    return value.strip()


def _email_digest(value: object, salt: bytes) -> bytes:
    if not isinstance(value, str) or len(value) > 320:
        raise CommandError("INVALID_REQUEST", "target_email is invalid")
    normalized = value.strip().casefold()
    if not normalized or normalized.count("@") != 1 or any(ch.isspace() for ch in normalized):
        raise CommandError("INVALID_REQUEST", "target_email is invalid")
    local, domain = normalized.rsplit("@", 1)
    if not local or not domain or "." not in domain or domain.startswith(".") or domain.endswith("."):
        raise CommandError("INVALID_REQUEST", "target_email is invalid")
    if not isinstance(salt, bytes) or len(salt) != 16:
        raise CommandError("INTERNAL_ERROR", "personal invitation email salt is invalid")
    return hashlib.pbkdf2_hmac("sha256", normalized.encode("utf-8"), salt, 200_000)


class SQLiteProjectAnchorLockBackend:
    """SQLite fixture lock adapter; BEGIN IMMEDIATE serializes writers globally."""

    def __init__(self, uow):
        self._uow = uow

    def lock_project_anchor(self, project_id: bytes) -> None:
        row = self._uow.execute(
            "SELECT project_id FROM projects WHERE project_id=?", (project_id,)
        ).fetchone()
        if row is None:
            raise CommandError("NOT_FOUND", "Project was not found")

    def lock_resource(self, resource_type: str, resource_id: bytes) -> None:
        # SQLite has no row-level FOR UPDATE; its write transaction is database-wide.
        return None


class SQLiteProjectOnboardingService:
    """Project invitation, first-claim registration, and participant role lifecycle.

    Administrative writes use the shared CommandExecutionPipeline and approved ACL
    resolver. Claim is a separate bootstrap transaction because the claimant has no
    ActorContext until the verified external identity has been linked or created.
    """

    def __init__(
        self,
        *,
        unit_of_work_factory: UnitOfWorkFactory,
        role_assignment_reader: SQLiteRoleAssignmentReader,
        acl_manifest: Mapping[str, object],
        clock: Callable[[], str] = _utc_now,
        id_factory: Callable[[], bytes] = uuid7_bytes,
        token_factory: Callable[[], str] = lambda: secrets.token_urlsafe(32),
        pipeline: CommandExecutionPipeline | None = None,
    ):
        if not isinstance(unit_of_work_factory, UnitOfWorkFactory):
            raise CommandError("INVALID_REQUEST", "UnitOfWorkFactory is required")
        if not callable(getattr(role_assignment_reader, "resolve", None)):
            raise CommandError("INVALID_REQUEST", "approved role assignment reader is required")
        if not isinstance(acl_manifest, Mapping):
            raise CommandError("INVALID_REQUEST", "canonical ACL manifest is required")
        self._uow_factory = unit_of_work_factory
        self._role_reader = role_assignment_reader
        self._manifest = acl_manifest
        self._clock = clock
        self._id = id_factory
        self._token = token_factory
        self._pipeline = pipeline or CommandExecutionPipeline(unit_of_work_factory)

    def _now(self) -> str:
        value = _required_text(self._clock(), "clock", 27)
        if len(value) != 27 or not value.endswith("Z"):
            raise CommandError("INTERNAL_ERROR", "clock must return canonical UTC timestamp")
        return value

    def _authorize(self, uow, actor, project_id, permission, extra_permissions=()):
        primary = self._role_reader.resolve(
            uow, actor, project_id, permission, now=self._now()
        )
        if primary is None:
            raise CommandError("FORBIDDEN", "approved Project permission is required")
        roles = set(primary.source_role_codes)
        for extra in extra_permissions:
            additional = self._role_reader.resolve(
                uow, actor, project_id, extra, now=self._now()
            )
            if additional is None:
                raise CommandError("FORBIDDEN", "additional Project permission is required")
            roles.update(additional.source_role_codes)
        return primary.facts, roles

    def _run(self, *, actor, project_id, permission, command_name, handler,
             extra_permissions=()):
        project_id = canonical_uuid_bytes(project_id)
        auth_state: dict[str, set[str]] = {}

        def authorize(uow, resolved_actor, resolved_project, permission_code):
            facts, roles = self._authorize(
                uow, resolved_actor, resolved_project, permission_code, extra_permissions
            )
            auth_state["roles"] = roles
            return facts

        def audit(context, result):
            uow = context.unit_of_work
            workspace = uow.execute(
                "SELECT workspace_id FROM projects WHERE project_id=?",
                (context.project_id,),
            ).fetchone()
            if workspace is None:
                raise CommandError("NOT_FOUND", "Project was not found")
            uow.execute(
                """INSERT INTO audit_events
                   (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                    object_type,object_id,occurred_at,result,context_reference)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (
                    canonical_uuid_bytes(self._id()), workspace[0], context.project_id,
                    context.actor.actor_user_id, result["action_code"],
                    result["object_type"], result["object_id"], self._now(),
                    "SUCCESS", command_name,
                ),
            )

        return self._pipeline.execute(
            actor=actor,
            project_id=project_id,
            permission_code=permission,
            project_ids=[project_id],
            resources=None,
            authorization_resolver=authorize,
            lock_backend_factory=lambda uow: SQLiteProjectAnchorLockBackend(uow),
            handler=lambda context: handler(context, auth_state),
            audit_writer=audit,
            command_name=command_name,
        )

    def _allowed_targets(self, source_roles: set[str]) -> set[str]:
        allowlists = self._manifest.get("role_assignment_allowlists", {})
        allowed: set[str] = set()
        for role in source_roles:
            targets = allowlists.get(role, [])
            if isinstance(targets, list):
                allowed.update(targets)
        return allowed

    def _close_reviewer_assignments(self, uow, *, project_id, reviewer_participant_id,
                                    actor_user_id, now, reason):
        actor_row = uow.execute(
            """SELECT project_participant_id FROM project_participants
                WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (project_id, actor_user_id),
        ).fetchone()
        if actor_row is None:
            raise CommandError("FORBIDDEN", "active actor Project membership is required")
        pending = uow.execute(
            """SELECT work_log_correction_reviewer_assignment_id,assigned_at
                 FROM work_log_correction_reviewer_assignments
                WHERE project_id=? AND reviewer_project_participant_id=?
                  AND revoked_at IS NULL""",
            (project_id, reviewer_participant_id),
        ).fetchall()
        if any(row[1] >= now for row in pending):
            raise CommandError("STATE_CONFLICT", "clock must advance beyond reviewer assignment time")
        if pending:
            uow.execute(
                """UPDATE work_log_correction_reviewer_assignments
                      SET revoked_at=?,revoked_by_project_participant_id=?,revocation_reason=?
                    WHERE project_id=? AND reviewer_project_participant_id=?
                      AND revoked_at IS NULL""",
                (now, actor_row[0], reason, project_id, reviewer_participant_id),
            )

    def create_invitation(self, *, actor, project_id, target_role_code, expires_at,
                          invitation_type="PUBLIC", target_email=None):
        target_role_code = _required_text(target_role_code, "target_role_code", 64)
        invitation_type = _required_text(invitation_type, "invitation_type", 16).upper()
        if invitation_type not in {"PUBLIC", "PERSONAL"}:
            raise CommandError("INVALID_REQUEST", "invitation_type must be PUBLIC or PERSONAL")
        target_email_salt = secrets.token_bytes(16) if invitation_type == "PERSONAL" else None
        target_email_hash = (
            _email_digest(target_email, target_email_salt)
            if invitation_type == "PERSONAL" else None
        )
        if invitation_type == "PUBLIC" and target_email is not None:
            raise CommandError("INVALID_REQUEST", "public invitations cannot have a target email")
        expires_at = _required_text(expires_at, "expires_at", 27)
        now = self._now()
        if len(expires_at) != 27 or not expires_at.endswith("Z") or expires_at <= now:
            raise CommandError("INVALID_REQUEST", "invitation expiry must be a future canonical UTC timestamp")
        token = _required_text(self._token(), "invitation token", 512)
        token_hash = hashlib.sha256(token.encode("utf-8")).digest()
        invitation_id = canonical_uuid_bytes(self._id())

        def handler(context, auth_state):
            if "FOUNDER" not in auth_state.get("roles", set()):
                raise CommandError("FORBIDDEN", "only the Project Founder may issue invitations")
            project = context.unit_of_work.execute(
                "SELECT status FROM projects WHERE project_id=?", (context.project_id,)
            ).fetchone()
            if project is None or project[0] not in {"FORMING", "ACTIVE"}:
                raise CommandError("STATE_CONFLICT", "Project is not accepting new invitations")
            if target_role_code not in self._allowed_targets(auth_state.get("roles", set())):
                raise CommandError("FORBIDDEN", "assigning role is outside the actor's Project role allowlist")
            role = context.unit_of_work.execute(
                "SELECT project_role_id FROM project_roles WHERE code=? COLLATE BINARY",
                (target_role_code,),
            ).fetchone()
            if role is None:
                raise CommandError("INVALID_REQUEST", "target Project role is not in the canonical role catalog")
            context.unit_of_work.execute(
                """INSERT INTO project_invitations
                   (invitation_id,project_id,token_hash,target_role_code,invitation_type,
                    target_email_salt,target_email_hash,status,expires_at,created_at,created_by_user_id)
                   VALUES(?,?,?,?,?,?,?,'PENDING',?,?,?)""",
                (invitation_id, context.project_id, token_hash, target_role_code,
                 invitation_type, target_email_salt, target_email_hash,
                 expires_at, now, context.actor.actor_user_id),
            )
            return {"action_code":"PROJECT_INVITATION_CREATED",
                    "object_type":"PROJECT_INVITATION","object_id":invitation_id,
                    "invitation_id":invitation_id,"token":token,"expires_at":expires_at,
                    "target_role_code":target_role_code,"invitation_type":invitation_type}

        return self._run(
            actor=actor, project_id=project_id, permission="project.role.assign",
            extra_permissions=("project.participant.manage",),
            command_name="project.invitation.create", handler=handler,
        )

    def revoke_invitation(self, *, actor, project_id, invitation_id):
        invitation_id = canonical_uuid_bytes(invitation_id)

        def handler(context, auth_state):
            if "FOUNDER" not in auth_state.get("roles", set()):
                raise CommandError("FORBIDDEN", "only the Project Founder may revoke invitations")
            cursor = context.unit_of_work.execute(
                """UPDATE project_invitations
                      SET status='REVOKED',revoked_at=?,revoked_by_user_id=?
                    WHERE invitation_id=? AND project_id=? AND status='PENDING'""",
                (self._now(), context.actor.actor_user_id, invitation_id, context.project_id),
            )
            if cursor.rowcount != 1:
                raise CommandError("STATE_CONFLICT", "pending invitation was not found")
            return {"action_code":"PROJECT_INVITATION_REVOKED",
                    "object_type":"PROJECT_INVITATION","object_id":invitation_id,
                    "invitation_id":invitation_id}

        return self._run(
            actor=actor, project_id=project_id, permission="project.participant.manage",
            command_name="project.invitation.revoke", handler=handler,
        )

    def claim_invitation(self, *, principal: OnboardingPrincipal, invitation_token: str):
        scopes = getattr(principal, "scopes", None)
        identity = getattr(principal, "identity", None)
        if not isinstance(scopes, (set, frozenset)) or identity is None:
            raise CommandError("FORBIDDEN", "trusted verified principal is required")
        if "clm:onboarding" not in scopes:
            raise CommandError("FORBIDDEN", "onboarding transport scope is required")
        invitation_token = _required_text(invitation_token, "invitation_token", 512)
        token_hash = hashlib.sha256(invitation_token.encode("utf-8")).digest()
        now = self._now()
        issuer = _required_text(getattr(identity, "issuer", None), "verified issuer", 2048)
        subject = _required_text(getattr(identity, "subject", None), "verified subject", 2048)

        with self._uow_factory.begin() as transaction:
            uow = UnitOfWorkAccess(transaction)
            invitation = uow.execute(
                """SELECT i.invitation_id,i.project_id,i.target_role_code,i.status,
                          i.expires_at,p.workspace_id,i.created_by_user_id,p.status,
                          i.invitation_type,i.target_email_salt,i.target_email_hash
                     FROM project_invitations i JOIN projects p ON p.project_id=i.project_id
                    WHERE i.token_hash=?""",
                (token_hash,),
            ).fetchall()
            if len(invitation) != 1:
                raise CommandError("NOT_FOUND", "valid invitation was not found")
            (invitation_id, project_id, role_code, status, expires_at, workspace_id,
             inviter_id, project_status, invitation_type, target_email_salt,
             target_email_hash) = invitation[0]
            if status != "PENDING":
                raise CommandError("STATE_CONFLICT", "invitation is no longer pending")
            if project_status not in {"FORMING", "ACTIVE"} or expires_at <= now:
                raise CommandError("STATE_CONFLICT", "Project invitation is unavailable or expired")
            if invitation_type == "PERSONAL":
                email = getattr(principal, "email", None)
                if getattr(principal, "email_verified", False) is not True or not isinstance(email, str):
                    raise CommandError("FORBIDDEN", "personal invitation requires a provider-verified email")
                if not secrets.compare_digest(
                    _email_digest(email, bytes(target_email_salt)), bytes(target_email_hash)
                ):
                    raise CommandError("FORBIDDEN", "verified email does not match the personal invitation")
            role = uow.execute(
                "SELECT project_role_id FROM project_roles WHERE code=? COLLATE BINARY",
                (role_code,),
            ).fetchone()
            if role is None:
                raise CommandError("INTERNAL_ERROR", "invitation references an unknown Project role")
            mappings = uow.execute(
                """SELECT m.user_id,m.status,u.status FROM external_identity_mappings m
                     JOIN users u ON u.user_id=m.user_id
                    WHERE m.issuer=? COLLATE BINARY AND m.subject=? COLLATE BINARY LIMIT 2""",
                (issuer, subject),
            ).fetchall()
            if len(mappings) > 1:
                raise CommandError("INTERNAL_ERROR", "external identity uniqueness invariant failed")
            created_user = not bool(mappings)
            if mappings:
                user_id, mapping_status, user_status = mappings[0]
                if mapping_status != "ACTIVE" or user_status != "ACTIVE":
                    raise CommandError("FORBIDDEN", "external identity is disabled or inactive")
                user_id = bytes(user_id)
            else:
                user_id = canonical_uuid_bytes(self._id())
                mapping_id = canonical_uuid_bytes(self._id())
                uow.execute(
                    "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
                    (user_id, now),
                )
                uow.execute(
                    """INSERT INTO external_identity_mappings
                       (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
                       VALUES(?,?,?,?,'ACTIVE',?,?)""",
                    (mapping_id, issuer, subject, user_id, now, inviter_id),
                )
            active = uow.execute(
                """SELECT 1 FROM project_participants
                    WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL""",
                (project_id, user_id),
            ).fetchone()
            if active:
                raise CommandError("STATE_CONFLICT", "User is already an active Project participant")
            pending = uow.execute(
                """SELECT 1 FROM project_join_requests
                    WHERE project_id=? AND user_id=? AND status='PENDING'""",
                (project_id, user_id),
            ).fetchone()
            if pending:
                raise CommandError("STATE_CONFLICT", "User already has a pending Project access request")
            request_id = canonical_uuid_bytes(self._id())
            uow.execute(
                """INSERT INTO project_join_requests
                   (join_request_id,invitation_id,project_id,user_id,target_role_code,status,requested_at)
                   VALUES(?,?,?,?,?,'PENDING',?)""",
                (request_id, invitation_id, project_id, user_id, role_code, now),
            )
            if invitation_type == "PERSONAL":
                updated = uow.execute(
                    """UPDATE project_invitations
                          SET status='CLAIMED',claimed_at=?,claimed_by_user_id=?
                        WHERE invitation_id=? AND status='PENDING' AND expires_at>?""",
                    (now, user_id, invitation_id, now),
                )
                if updated.rowcount != 1:
                    raise CommandError("STATE_CONFLICT", "invitation was concurrently consumed")
            uow.execute(
                """INSERT INTO audit_events
                   (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                    object_type,object_id,occurred_at,result,context_reference)
                   VALUES(?,?,?,?,?,?,?,?,?,?)""",
                (canonical_uuid_bytes(self._id()), workspace_id, project_id, user_id,
                 "PROJECT_JOIN_REQUEST_SUBMITTED", "PROJECT_JOIN_REQUEST", request_id,
                 now, "SUCCESS", "project.invitation.claim"),
            )
            transaction._commit()
            return {"invitation_id":invitation_id,"join_request_id":request_id,
                    "project_id":project_id,"user_id":user_id,"role_code":role_code,
                    "created_user":created_user,"status":"PENDING"}

    def review_join_request(self, *, actor, project_id, join_request_id, decision, reason):
        join_request_id = canonical_uuid_bytes(join_request_id)
        decision = _required_text(decision,"decision",16).upper()
        if decision not in {"APPROVE","REJECT"}:
            raise CommandError("INVALID_REQUEST", "decision must be APPROVE or REJECT")
        reason = _required_text(reason,"reason",500)

        def handler(context, auth_state):
            if "FOUNDER" not in auth_state.get("roles",set()):
                raise CommandError("FORBIDDEN", "only the Project Founder may approve or reject access")
            row = context.unit_of_work.execute(
                """SELECT user_id,target_role_code,status FROM project_join_requests
                    WHERE join_request_id=? AND project_id=?""",
                (join_request_id,context.project_id),
            ).fetchone()
            if row is None:
                raise CommandError("NOT_FOUND", "Project join request was not found")
            user_id,role_code,status = row
            if status != "PENDING":
                raise CommandError("STATE_CONFLICT", "Project join request is no longer pending")
            participant_id = None
            now = self._now()
            if decision == "APPROVE":
                if role_code not in self._allowed_targets(auth_state.get("roles",set())):
                    raise CommandError("FORBIDDEN", "requested role is outside the Founder role allowlist")
                project = context.unit_of_work.execute(
                    "SELECT status FROM projects WHERE project_id=?", (context.project_id,)
                ).fetchone()
                if project is None or project[0] not in {"FORMING","ACTIVE"}:
                    raise CommandError("STATE_CONFLICT", "Project cannot activate new participants")
                role = context.unit_of_work.execute(
                    "SELECT project_role_id FROM project_roles WHERE code=? COLLATE BINARY",
                    (role_code,),
                ).fetchone()
                if role is None:
                    raise CommandError("INTERNAL_ERROR", "join request references an unknown Project role")
                existing_participants = context.unit_of_work.execute(
                    """SELECT project_participant_id,status,left_at FROM project_participants
                        WHERE project_id=? AND user_id=?""",
                    (context.project_id,user_id),
                ).fetchall()
                if len(existing_participants) > 1:
                    raise CommandError("INTERNAL_ERROR", "Project/User participant uniqueness invariant is violated")
                if existing_participants:
                    existing_id, existing_status, existing_left_at = existing_participants[0]
                    if existing_status == "ACTIVE" and existing_left_at is None:
                        raise CommandError("STATE_CONFLICT", "User is already an active Project participant")
                    if existing_status != "LEFT" or existing_left_at is None:
                        raise CommandError("INTERNAL_ERROR", "existing Project participant has an invalid lifecycle state")
                    participant_id = bytes(existing_id)
                    reopened = context.unit_of_work.execute(
                        """UPDATE project_participants
                              SET status='ACTIVE',left_at=NULL
                            WHERE project_participant_id=? AND project_id=?
                              AND user_id=? AND status='LEFT' AND left_at IS NOT NULL""",
                        (participant_id,context.project_id,user_id),
                    )
                    if reopened.rowcount != 1:
                        raise CommandError("STATE_CONFLICT", "Project participant changed before reactivation")
                else:
                    participant_id = canonical_uuid_bytes(self._id())
                    context.unit_of_work.execute(
                        """INSERT INTO project_participants
                           (project_participant_id,project_id,user_id,status,joined_at,left_at)
                           VALUES(?,?,?,'ACTIVE',?,NULL)""",
                        (participant_id,context.project_id,user_id,now),
                    )
                assignment_id = canonical_uuid_bytes(self._id())
                context.unit_of_work.execute(
                    """INSERT INTO project_role_assignments
                       (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
                       VALUES(?,?,?,?,NULL,?)""",
                    (assignment_id,participant_id,role[0],now,context.actor.actor_user_id),
                )
            new_status = "APPROVED" if decision == "APPROVE" else "REJECTED"
            context.unit_of_work.execute(
                """UPDATE project_join_requests SET status=?,reviewed_at=?,
                       reviewed_by_user_id=?,decision_reason=?
                    WHERE join_request_id=? AND project_id=? AND status='PENDING'""",
                (new_status,now,context.actor.actor_user_id,reason,join_request_id,context.project_id),
            )
            return {"action_code":"PROJECT_JOIN_REQUEST_"+new_status,
                    "object_type":"PROJECT_JOIN_REQUEST","object_id":join_request_id,
                    "join_request_id":join_request_id,"status":new_status,
                    "project_participant_id":participant_id}

        return self._run(
            actor=actor,project_id=project_id,permission="project.participant.manage",
            extra_permissions=("project.role.assign",),
            command_name="project.join_request."+decision.lower(),handler=handler,
        )

    def assign_role(self, *, actor, project_id, participant_id, target_role_code):
        participant_id = canonical_uuid_bytes(participant_id)
        target_role_code = _required_text(target_role_code, "target_role_code", 64)

        def handler(context, auth_state):
            if target_role_code not in self._allowed_targets(auth_state.get("roles", set())):
                raise CommandError("FORBIDDEN", "assigning role is outside the actor's Project role allowlist")
            role = context.unit_of_work.execute(
                "SELECT project_role_id FROM project_roles WHERE code=? COLLATE BINARY",
                (target_role_code,),
            ).fetchone()
            if role is None:
                raise CommandError("INVALID_REQUEST", "target Project role is not in the canonical role catalog")
            target = context.unit_of_work.execute(
                """SELECT 1 FROM project_participants
                    WHERE project_participant_id=? AND project_id=?
                      AND status='ACTIVE' AND left_at IS NULL""",
                (participant_id, context.project_id),
            ).fetchone()
            if target is None:
                raise CommandError("NOT_FOUND", "active target Project participant was not found")
            duplicate = context.unit_of_work.execute(
                """SELECT 1 FROM project_role_assignments
                    WHERE project_participant_id=? AND project_role_id=? AND valid_to IS NULL""",
                (participant_id, role[0]),
            ).fetchone()
            if duplicate:
                raise CommandError("STATE_CONFLICT", "target role is already assigned")
            assignment_id = canonical_uuid_bytes(self._id())
            context.unit_of_work.execute(
                """INSERT INTO project_role_assignments
                   (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
                   VALUES(?,?,?,?,NULL,?)""",
                (assignment_id, participant_id, role[0], self._now(), context.actor.actor_user_id),
            )
            return {"action_code":"PROJECT_ROLE_ASSIGNED","object_type":"PROJECT_ROLE_ASSIGNMENT",
                    "object_id":assignment_id,"role_assignment_id":assignment_id}

        return self._run(
            actor=actor, project_id=project_id, permission="project.role.assign",
            command_name="project.participant.role.assign", handler=handler,
        )

    def revoke_role(self, *, actor, project_id, participant_id, target_role_code):
        participant_id = canonical_uuid_bytes(participant_id)
        target_role_code = _required_text(target_role_code, "target_role_code", 64)

        def handler(context, auth_state):
            if target_role_code == "FOUNDER":
                raise CommandError("FORBIDDEN", "Founder role changes require collective ProjectDecision")
            if target_role_code not in self._allowed_targets(auth_state.get("roles", set())):
                raise CommandError("FORBIDDEN", "revoking role is outside the actor's Project role allowlist")
            role = context.unit_of_work.execute(
                "SELECT project_role_id FROM project_roles WHERE code=? COLLATE BINARY",
                (target_role_code,),
            ).fetchone()
            if role is None:
                raise CommandError("INVALID_REQUEST", "target Project role is not in the canonical role catalog")
            target = context.unit_of_work.execute(
                """SELECT 1 FROM project_participants
                    WHERE project_participant_id=? AND project_id=?
                      AND status='ACTIVE' AND left_at IS NULL""",
                (participant_id, context.project_id),
            ).fetchone()
            if target is None:
                raise CommandError("NOT_FOUND", "active target Project participant was not found")
            active_assignments = context.unit_of_work.execute(
                """SELECT role_assignment_id FROM project_role_assignments
                    WHERE project_participant_id=? AND project_role_id=? AND valid_to IS NULL
                    LIMIT 2""",
                (participant_id, role[0]),
            ).fetchall()
            if len(active_assignments) != 1:
                raise CommandError("NOT_FOUND", "one active target role assignment is required")
            assignment_id = bytes(active_assignments[0][0])
            context.unit_of_work.execute(
                "UPDATE project_role_assignments SET valid_to=? WHERE role_assignment_id=? AND valid_to IS NULL",
                (self._now(), assignment_id),
            )
            if target_role_code == "REVIEWER":
                self._close_reviewer_assignments(
                    context.unit_of_work, project_id=context.project_id,
                    reviewer_participant_id=participant_id,
                    actor_user_id=context.actor.actor_user_id, now=self._now(),
                    reason="PROJECT_REVIEWER_ROLE_REVOKED",
                )
            return {"action_code":"PROJECT_ROLE_REVOKED","object_type":"PROJECT_ROLE_ASSIGNMENT",
                    "object_id":assignment_id}

        return self._run(
            actor=actor, project_id=project_id, permission="project.role.assign",
            command_name="project.participant.role.revoke", handler=handler,
        )

    def remove_participant(self, *, actor, project_id, participant_id):
        participant_id = canonical_uuid_bytes(participant_id)

        def handler(context, auth_state):
            target = context.unit_of_work.execute(
                """SELECT pp.user_id,pr.code
                     FROM project_participants pp
                     LEFT JOIN project_role_assignments pra
                       ON pra.project_participant_id=pp.project_participant_id
                      AND pra.valid_to IS NULL
                     LEFT JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                    WHERE pp.project_participant_id=? AND pp.project_id=?
                      AND pp.status='ACTIVE' AND pp.left_at IS NULL""",
                (participant_id, context.project_id),
            ).fetchall()
            if not target:
                raise CommandError("NOT_FOUND", "active Project participant was not found")
            if any(row[1] == "FOUNDER" for row in target):
                raise CommandError("FORBIDDEN", "Founder membership cannot be removed by ordinary participant administration")
            if any(row[1] == "PROJECT_ADMIN" for row in target) and "FOUNDER" not in auth_state.get("roles", set()):
                raise CommandError("FORBIDDEN", "only Founder may remove a Project Admin")
            now = self._now()
            context.unit_of_work.execute(
                """UPDATE project_role_assignments SET valid_to=?
                    WHERE project_participant_id=? AND valid_to IS NULL""",
                (now, participant_id),
            )
            self._close_reviewer_assignments(
                context.unit_of_work, project_id=context.project_id,
                reviewer_participant_id=participant_id,
                actor_user_id=context.actor.actor_user_id, now=now,
                reason="PROJECT_PARTICIPANT_REMOVED",
            )
            context.unit_of_work.execute(
                """UPDATE project_participants SET status='LEFT',left_at=?
                    WHERE project_participant_id=? AND project_id=? AND status='ACTIVE'""",
                (now, participant_id, context.project_id),
            )
            return {"action_code":"PROJECT_PARTICIPANT_REMOVED","object_type":"PROJECT_PARTICIPANT",
                    "object_id":participant_id}

        return self._run(
            actor=actor, project_id=project_id, permission="project.participant.manage",
            command_name="project.participant.remove", handler=handler,
        )
