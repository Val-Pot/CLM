"""SQLite read models for governed Project onboarding.

These are QueryEndpoint-only reference queries. They do not register MCP tools
or expose invitation secrets, identity mappings, or write capabilities.
"""
from __future__ import annotations

from datetime import datetime, timezone
import uuid
from typing import Callable, Mapping

from .core import ActorContext, CommandError, canonical_uuid_bytes
from .query import (
    QueryAccessFacts,
    QueryDefinition,
    QueryDispatcher,
    QueryEndpoint,
    QueryRegistry,
    ReadModel,
)
from .role_permissions import ApprovedRolePermissionResolver, RoleAssignment


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _now(clock: Callable[[], str]) -> str:
    value = clock()
    if (not isinstance(value, str) or len(value) != 27 or not value.endswith("Z")):
        raise CommandError("INTERNAL_ERROR", "clock must return canonical UTC timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise CommandError("INTERNAL_ERROR", "clock timestamp is invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise CommandError("INTERNAL_ERROR", "clock timestamp must be UTC")
    return value


def _page(filters: Mapping[str, object]) -> tuple[int, int]:
    limit = filters.get("limit", 50)
    offset = filters.get("offset", 0)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise CommandError("INVALID_REQUEST", "limit must be an integer between 1 and 100")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 1_000_000:
        raise CommandError("INVALID_REQUEST", "offset must be a non-negative integer")
    return limit, offset


def _uuid7_filter(value: object, field: str) -> bytes:
    if not isinstance(value, str):
        raise CommandError("INVALID_REQUEST", f"{field} must be a UUIDv7 string")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError, TypeError):
        raise CommandError("INVALID_REQUEST", f"{field} must be a UUIDv7 string") from None
    if parsed.version != 7:
        raise CommandError("INVALID_REQUEST", f"{field} must be a UUIDv7 string")
    return canonical_uuid_bytes(parsed.bytes)


def _validate_filters(filters: Mapping[str, object], allowed: set[str]) -> None:
    unknown = set(filters) - allowed
    if unknown:
        raise CommandError("INVALID_REQUEST", "query contains unsupported filters")


class SQLiteProjectOnboardingQueries:
    """Build a frozen QueryEndpoint for invitation and participant read models."""

    INVITATION_LIST = "project.onboarding.invitations.list"
    INVITATION_GET = "project.onboarding.invitations.get"
    PARTICIPANT_LIST = "project.onboarding.participants.list"

    def __init__(self, *, session_factory, acl_resolver: ApprovedRolePermissionResolver,
                 clock: Callable[[], str] = _utc_now):
        if not callable(getattr(session_factory, "open", None)):
            raise CommandError("INVALID_REQUEST", "read-only session factory is required")
        if not isinstance(acl_resolver, ApprovedRolePermissionResolver):
            raise CommandError("INVALID_REQUEST", "approved ACL resolver is required")
        self._sessions = session_factory
        self._acl = acl_resolver
        self._clock = clock

    def _access_facts(self, actor: ActorContext, project_id: bytes) -> QueryAccessFacts:
        now = _now(self._clock)
        with self._sessions.open() as session:
            rows = session.fetch_all(
                """SELECT u.status,pp.project_participant_id,pp.user_id,pp.project_id,
                          p.workspace_id,pp.status,pp.left_at
                     FROM project_participants pp
                     JOIN users u ON u.user_id=pp.user_id
                     JOIN projects p ON p.project_id=pp.project_id
                    WHERE pp.project_id=? AND pp.user_id=?""",
                (project_id, actor.actor_user_id),
            )
            if len(rows) != 1:
                return QueryAccessFacts(
                    user_active=False, participant_active=False,
                    participant_user_id=actor.actor_user_id,
                    participant_project_id=project_id, query_allowed=False,
                )
            user_status, participant_id, user_id, participant_project_id, workspace_id, participant_status, left_at = rows[0]
            participant_active = participant_status == "ACTIVE" and left_at is None
            project_roles = session.fetch_all(
                """SELECT pr.code,pra.valid_from,pra.valid_to
                     FROM project_role_assignments pra
                     JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                    WHERE pra.project_participant_id=?""",
                (participant_id,),
            )
            assignments = [
                RoleAssignment(code, "PROJECT", project_id, valid_from, valid_to)
                for code, valid_from, valid_to in project_roles
            ]
            workspace_members = session.fetch_all(
                """SELECT workspace_member_id FROM workspace_members
                    WHERE workspace_id=? AND user_id=?
                      AND status='ACTIVE' AND left_at IS NULL""",
                (workspace_id, actor.actor_user_id),
            )
            workspace_member_active = len(workspace_members) == 1
            if len(workspace_members) > 1:
                workspace_member_active = False
            if workspace_member_active:
                workspace_roles = session.fetch_all(
                    """SELECT wr.code,wra.valid_from,wra.valid_to
                         FROM workspace_role_assignments wra
                         JOIN workspace_roles wr ON wr.workspace_role_id=wra.workspace_role_id
                        WHERE wra.workspace_member_id=?""",
                    (workspace_members[0][0],),
                )
                assignments.extend(
                    RoleAssignment(code, "WORKSPACE", workspace_id, valid_from, valid_to)
                    for code, valid_from, valid_to in workspace_roles
                )
            resolved = None
            if user_status == "ACTIVE" and participant_active:
                resolved = self._acl.resolve(
                    actor=actor,
                    project_id=project_id,
                    workspace_id=workspace_id,
                    participant_id=participant_id,
                    participant_user_id=user_id,
                    participant_project_id=participant_project_id,
                    user_active=True,
                    participant_active=True,
                    workspace_member_active=workspace_member_active,
                    permission_code="project.view",
                    assignments=assignments,
                    now=now,
                )
            return QueryAccessFacts(
                user_active=(user_status == "ACTIVE"),
                participant_active=participant_active,
                participant_user_id=user_id,
                participant_project_id=participant_project_id,
                query_allowed=resolved is not None,
            )

    @staticmethod
    def _invitation_row(row, now: str) -> dict[str, object]:
        return {
            "invitation_id": bytes(row[0]),
            "target_role_code": row[1],
            "status": row[2],
            "expires_at": row[3],
            "created_at": row[4],
            "created_by_user_id": bytes(row[5]),
            "claimed_at": row[6],
            "claimed_by_user_id": bytes(row[7]) if row[7] is not None else None,
            "revoked_at": row[8],
            "revoked_by_user_id": bytes(row[9]) if row[9] is not None else None,
            "is_expired": row[2] == "PENDING" and row[3] <= now,
        }

    def _list_invitations(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"status", "limit", "offset"})
        status = filters.get("status")
        if status is not None and (not isinstance(status, str) or status not in {"PENDING", "CLAIMED", "REVOKED"}):
            raise CommandError("INVALID_REQUEST", "invitation status is invalid")
        limit, offset = _page(filters)
        sql = """SELECT invitation_id,target_role_code,status,expires_at,created_at,
                        created_by_user_id,claimed_at,claimed_by_user_id,revoked_at,revoked_by_user_id
                   FROM project_invitations WHERE project_id=?"""
        params: list[object] = [project_id]
        if status is not None:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY created_at DESC,invitation_id DESC LIMIT ? OFFSET ?"
        params.extend([limit + 1, offset])
        rows = repo.fetch_all(sql, tuple(params))
        now = _now(self._clock)
        items = [self._invitation_row(row, now) for row in rows[:limit]]
        return ReadModel({"items": items, "limit": limit, "offset": offset,
                          "has_more": len(rows) > limit})

    def _get_invitation(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"invitation_id"})
        invitation_id = _uuid7_filter(filters.get("invitation_id"), "invitation_id")
        row = repo.fetch_one(
            """SELECT invitation_id,target_role_code,status,expires_at,created_at,
                      created_by_user_id,claimed_at,claimed_by_user_id,revoked_at,revoked_by_user_id
                 FROM project_invitations
                WHERE project_id=? AND invitation_id=?""",
            (project_id, invitation_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "Project invitation was not found")
        return ReadModel({"invitation": self._invitation_row(row, _now(self._clock))})

    def _list_participants(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"status", "role_code", "limit", "offset"})
        status = filters.get("status", "ACTIVE")
        if not isinstance(status, str) or status not in {"ACTIVE", "LEFT", "ALL"}:
            raise CommandError("INVALID_REQUEST", "participant status is invalid")
        role_code = filters.get("role_code")
        if role_code is not None and (
            not isinstance(role_code, str) or not role_code or len(role_code) > 64
            or not role_code.isascii()
        ):
            raise CommandError("INVALID_REQUEST", "role_code is invalid")
        limit, offset = _page(filters)
        now = _now(self._clock)
        sql = """SELECT pp.project_participant_id,pp.user_id,pp.status,pp.joined_at,pp.left_at,
                        GROUP_CONCAT(DISTINCT pr.code)
                   FROM project_participants pp
                   LEFT JOIN project_role_assignments pra
                     ON pra.project_participant_id=pp.project_participant_id
                    AND pra.valid_from<=? AND (pra.valid_to IS NULL OR pra.valid_to>?)
                   LEFT JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                  WHERE pp.project_id=?"""
        params: list[object] = [now, now, project_id]
        if status != "ALL":
            sql += " AND pp.status=?"
            params.append(status)
        if role_code is not None:
            sql += """ AND EXISTS (
                SELECT 1 FROM project_role_assignments r2
                JOIN project_roles p2 ON p2.project_role_id=r2.project_role_id
                WHERE r2.project_participant_id=pp.project_participant_id
                  AND p2.code=? COLLATE BINARY AND r2.valid_from<=?
                  AND (r2.valid_to IS NULL OR r2.valid_to>?)
            )"""
            params.extend([role_code, now, now])
        sql += """ GROUP BY pp.project_participant_id,pp.user_id,pp.status,pp.joined_at,pp.left_at
                   ORDER BY pp.joined_at DESC,pp.project_participant_id DESC
                   LIMIT ? OFFSET ?"""
        params.extend([limit + 1, offset])
        rows = repo.fetch_all(sql, tuple(params))
        items = [
            {
                "project_participant_id": bytes(row[0]),
                "user_id": bytes(row[1]),
                "status": row[2],
                "joined_at": row[3],
                "left_at": row[4],
                "active_role_codes": sorted(row[5].split(",")) if row[5] else [],
            }
            for row in rows[:limit]
        ]
        return ReadModel({"items": items, "limit": limit, "offset": offset,
                          "has_more": len(rows) > limit})

    def build_endpoint(self) -> QueryEndpoint:
        registry = QueryRegistry()
        for name, handler in (
            (self.INVITATION_LIST, self._list_invitations),
            (self.INVITATION_GET, self._get_invitation),
            (self.PARTICIPANT_LIST, self._list_participants),
        ):
            registry.register(QueryDefinition(
                name=name,
                access_resolver=lambda actor, project_id, filters: self._access_facts(actor, project_id),
                handler=handler,
            ))
        registry.freeze()
        return QueryEndpoint(QueryDispatcher(registry, self._sessions))
