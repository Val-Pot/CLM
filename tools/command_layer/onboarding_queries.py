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
    JOIN_REQUEST_LIST = "project.onboarding.join_requests.list"
    CANDIDATE_LIST = "project.onboarding.candidates.list"
    CASE_LIST = "project.onboarding.cases.list"
    CASE_GET = "project.onboarding.cases.get"
    AGREEMENT_LIST = "project.agreements.list"
    AGREEMENT_GET = "project.agreements.get"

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

    def _founder_access_facts(self, actor: ActorContext, project_id: bytes) -> QueryAccessFacts:
        base = self._access_facts(actor, project_id)
        if not base.query_allowed:
            return base
        now = _now(self._clock)
        with self._sessions.open() as session:
            rows = session.fetch_all(
                """SELECT pr.code
                     FROM project_participants pp
                     JOIN project_role_assignments pra
                       ON pra.project_participant_id=pp.project_participant_id
                     JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                    WHERE pp.project_id=? AND pp.user_id=? AND pp.status='ACTIVE'
                      AND pp.left_at IS NULL AND pra.valid_from<=?
                      AND (pra.valid_to IS NULL OR pra.valid_to>?)""",
                (project_id, actor.actor_user_id, now, now),
            )
        return QueryAccessFacts(
            user_active=base.user_active,
            participant_active=base.participant_active,
            participant_user_id=base.participant_user_id,
            participant_project_id=base.participant_project_id,
            query_allowed=any(row[0] == 'FOUNDER' for row in rows),
        )

    @staticmethod
    def _invitation_row(row, now: str) -> dict[str, object]:
        return {
            "invitation_id": bytes(row[0]),
            "target_role_code": row[1],
            "invitation_type": row[2],
            "status": row[3],
            "expires_at": row[4],
            "created_at": row[5],
            "created_by_user_id": bytes(row[6]),
            "claimed_at": row[7],
            "claimed_by_user_id": bytes(row[8]) if row[8] is not None else None,
            "revoked_at": row[9],
            "revoked_by_user_id": bytes(row[10]) if row[10] is not None else None,
            "is_expired": row[3] == "PENDING" and row[4] <= now,
        }

    def _list_invitations(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"status", "limit", "offset"})
        status = filters.get("status")
        if status is not None and (not isinstance(status, str) or status not in {"PENDING", "CLAIMED", "REVOKED"}):
            raise CommandError("INVALID_REQUEST", "invitation status is invalid")
        limit, offset = _page(filters)
        sql = """SELECT invitation_id,target_role_code,invitation_type,status,expires_at,created_at,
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
            """SELECT invitation_id,target_role_code,invitation_type,status,expires_at,created_at,
                      created_by_user_id,claimed_at,claimed_by_user_id,revoked_at,revoked_by_user_id
                 FROM project_invitations
                WHERE project_id=? AND invitation_id=?""",
            (project_id, invitation_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "Project invitation was not found")
        return ReadModel({"invitation": self._invitation_row(row, _now(self._clock))})

    def _list_join_requests(self, repo, actor, project_id, filters):
        _validate_filters(filters, {'status', 'limit', 'offset'})
        status = filters.get('status', 'PENDING')
        if not isinstance(status, str) or status not in {'PENDING', 'APPROVED', 'REJECTED', 'ALL'}:
            raise CommandError('INVALID_REQUEST', 'join request status is invalid')
        limit, offset = _page(filters)
        rows = repo.fetch_all(
            """SELECT join_request_id,invitation_id,user_id,target_role_code,status,
                      requested_at,reviewed_at,reviewed_by_user_id,decision_reason
                 FROM project_join_requests WHERE project_id=?
                   AND (?='ALL' OR status=?)
                 ORDER BY requested_at DESC,join_request_id DESC LIMIT ? OFFSET ?""",
            (project_id,status,status,limit+1,offset),
        )
        items = [{
            'join_request_id': bytes(r[0]), 'invitation_id': bytes(r[1]),
            'user_id': bytes(r[2]), 'target_role_code': r[3], 'status': r[4],
            'requested_at': r[5], 'reviewed_at': r[6],
            'reviewed_by_user_id': bytes(r[7]) if r[7] is not None else None,
            'decision_reason': r[8],
        } for r in rows[:limit]]
        return ReadModel({'items': items, 'limit': limit, 'offset': offset,
                          'has_more': len(rows) > limit})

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

    @staticmethod
    def _hex(value):
        return bytes(value).hex() if value is not None else None

    def _list_candidates(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"status", "limit", "offset"})
        status = filters.get("status")
        if status is not None and status not in {"OPEN", "LINKED", "WITHDRAWN", "REJECTED"}:
            raise CommandError("INVALID_REQUEST", "candidate status is invalid")
        limit, offset = _page(filters)
        sql = """SELECT candidate_id,display_label,contact_reference,status,
                        linked_user_id,created_by_user_id,created_at,linked_at
                   FROM project_candidates WHERE project_id=?"""
        params = [project_id]
        if status is not None:
            sql += " AND status=?"
            params.append(status)
        sql += " ORDER BY created_at DESC,candidate_id DESC LIMIT ? OFFSET ?"
        params.extend([limit + 1, offset])
        rows = repo.fetch_all(sql, tuple(params))
        items = [{
            "candidate_id": self._hex(r[0]), "display_label": r[1],
            "contact_reference": r[2], "status": r[3],
            "linked_user_id": self._hex(r[4]), "created_by_user_id": self._hex(r[5]),
            "created_at": r[6], "linked_at": r[7],
        } for r in rows[:limit]]
        return ReadModel({"items": items, "limit": limit, "offset": offset,
                          "has_more": len(rows) > limit})

    def _list_cases(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"status", "candidate_id", "limit", "offset"})
        status = filters.get("status")
        if status is not None and status not in {
            "OPEN", "NEGOTIATING", "TERMS_READY", "AWAITING_ACCEPTANCE",
            "ACTIVATION_READY", "ACTIVATED", "REJECTED", "WITHDRAWN",
            "EXPIRED", "CANCELLED", "TERMINATION_PENDING", "TERMINATED", "CLOSED",
        }:
            raise CommandError("INVALID_REQUEST", "onboarding case status is invalid")
        candidate_id = filters.get("candidate_id")
        candidate_bytes = _uuid7_filter(candidate_id, "candidate_id") if candidate_id is not None else None
        limit, offset = _page(filters)
        sql = """SELECT c.onboarding_case_id,c.candidate_id,pc.display_label,
                        c.agreement_id,c.current_version_id,c.status,c.expires_at,
                        c.initiated_by_user_id,c.created_at,c.updated_at,c.terminal_reason
                   FROM onboarding_cases c
                   JOIN project_candidates pc
                     ON pc.project_id=c.project_id AND pc.candidate_id=c.candidate_id
                  WHERE c.project_id=?"""
        params = [project_id]
        if status is not None:
            sql += " AND c.status=?"
            params.append(status)
        if candidate_bytes is not None:
            sql += " AND c.candidate_id=?"
            params.append(candidate_bytes)
        sql += " ORDER BY c.updated_at DESC,c.onboarding_case_id DESC LIMIT ? OFFSET ?"
        params.extend([limit + 1, offset])
        rows = repo.fetch_all(sql, tuple(params))
        items = [{
            "onboarding_case_id": self._hex(r[0]), "candidate_id": self._hex(r[1]),
            "candidate_label": r[2], "agreement_id": self._hex(r[3]),
            "current_version_id": self._hex(r[4]), "status": r[5],
            "expires_at": r[6], "initiated_by_user_id": self._hex(r[7]),
            "created_at": r[8], "updated_at": r[9], "terminal_reason": r[10],
        } for r in rows[:limit]]
        return ReadModel({"items": items, "limit": limit, "offset": offset,
                          "has_more": len(rows) > limit})

    def _get_case(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"onboarding_case_id"})
        case_id = _uuid7_filter(filters.get("onboarding_case_id"), "onboarding_case_id")
        row = repo.fetch_one(
            """SELECT c.onboarding_case_id,c.candidate_id,pc.display_label,
                      c.agreement_id,c.current_version_id,c.status,c.expires_at,
                      c.initiated_by_user_id,c.created_at,c.updated_at,c.terminal_reason
                 FROM onboarding_cases c
                 JOIN project_candidates pc
                   ON pc.project_id=c.project_id AND pc.candidate_id=c.candidate_id
                WHERE c.project_id=? AND c.onboarding_case_id=?""",
            (project_id, case_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "Onboarding case was not found")
        events = repo.fetch_all(
            """SELECT event_type,from_status,to_status,actor_user_id,occurred_at,reason
                 FROM onboarding_case_events
                WHERE project_id=? AND onboarding_case_id=?
                ORDER BY occurred_at,onboarding_case_event_id""",
            (project_id, case_id),
        )
        return ReadModel({"case": {
            "onboarding_case_id": self._hex(row[0]), "candidate_id": self._hex(row[1]),
            "candidate_label": row[2], "agreement_id": self._hex(row[3]),
            "current_version_id": self._hex(row[4]), "status": row[5],
            "expires_at": row[6], "initiated_by_user_id": self._hex(row[7]),
            "created_at": row[8], "updated_at": row[9], "terminal_reason": row[10],
            "events": tuple({
                "event_type": e[0], "from_status": e[1], "to_status": e[2],
                "actor_user_id": self._hex(e[3]), "occurred_at": e[4], "reason": e[5],
            } for e in events),
        }})

    def _list_agreements(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"status", "limit", "offset"})
        status = filters.get("status")
        if status is not None and status not in {"DRAFT", "ACTIVE", "TERMINATED", "CLOSED"}:
            raise CommandError("INVALID_REQUEST", "agreement status is invalid")
        limit, offset = _page(filters)
        sql = """SELECT a.agreement_id,a.agreement_type,a.status,a.created_at,
                        (SELECT av.agreement_version_id FROM agreement_versions av
                          WHERE av.agreement_id=a.agreement_id
                          ORDER BY av.version_no DESC LIMIT 1),
                        (SELECT av.version_no FROM agreement_versions av
                          WHERE av.agreement_id=a.agreement_id
                          ORDER BY av.version_no DESC LIMIT 1)
                   FROM agreements a WHERE a.project_id=?"""
        params = [project_id]
        if status is not None:
            sql += " AND a.status=?"
            params.append(status)
        sql += " ORDER BY a.created_at DESC,a.agreement_id DESC LIMIT ? OFFSET ?"
        params.extend([limit + 1, offset])
        rows = repo.fetch_all(sql, tuple(params))
        items = [{
            "agreement_id": self._hex(r[0]), "agreement_type": r[1],
            "status": r[2], "created_at": r[3],
            "latest_version_id": self._hex(r[4]), "latest_version_no": r[5],
        } for r in rows[:limit]]
        return ReadModel({"items": items, "limit": limit, "offset": offset,
                          "has_more": len(rows) > limit})

    def _get_agreement(self, repo, actor, project_id, filters):
        _validate_filters(filters, {"agreement_id"})
        agreement_id = _uuid7_filter(filters.get("agreement_id"), "agreement_id")
        agreement = repo.fetch_one(
            """SELECT agreement_id,agreement_type,status,created_at,created_by_user_id
                 FROM agreements WHERE project_id=? AND agreement_id=?""",
            (project_id, agreement_id),
        )
        if agreement is None:
            raise CommandError("NOT_FOUND", "Agreement was not found")
        parties = repo.fetch_all(
            """SELECT ap.agreement_party_id,ap.project_participant_id,ap.party_role,
                      pp.user_id
                 FROM agreement_parties ap
                 JOIN project_participants pp
                   ON pp.project_id=ap.project_id
                  AND pp.project_participant_id=ap.project_participant_id
                WHERE ap.project_id=? AND ap.agreement_id=?
                ORDER BY ap.party_role,ap.agreement_party_id""",
            (project_id, agreement_id),
        )
        versions = repo.fetch_all(
            """SELECT agreement_version_id,version_no,status,valid_from,valid_to,
                      raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id
                 FROM agreement_versions WHERE agreement_id=?
                ORDER BY version_no""",
            (agreement_id,),
        )
        version_items = []
        for v in versions:
            confirmations = repo.fetch_all(
                """SELECT c.agreement_party_id,c.party_role,c.confirmed_by_user_id,c.confirmed_at,
                          ap.agreement_id,ap.party_role
                     FROM agreement_version_confirmations c
                     LEFT JOIN agreement_parties ap
                       ON ap.agreement_party_id=c.agreement_party_id
                    WHERE c.agreement_version_id=? ORDER BY c.party_role,c.agreement_party_id""",
                (v[0],),
            )
            for confirmation in confirmations:
                if confirmation[4] != agreement_id or confirmation[1] != confirmation[5]:
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "AgreementVersion confirmation must reference a party of the same Agreement with a matching role",
                    )
            version_items.append({
                "agreement_version_id": self._hex(v[0]), "version_no": v[1],
                "status": v[2], "valid_from": v[3], "valid_to": v[4],
                "raw_agreed_text": v[5], "parameterized_agreed_text": v[6],
                "created_at": v[7], "created_by_user_id": self._hex(v[8]),
                "confirmations": tuple({
                    "agreement_party_id": self._hex(c[0]), "party_role": c[1],
                    "confirmed_by_user_id": self._hex(c[2]), "confirmed_at": c[3],
                } for c in confirmations),
            })
        handoffs = repo.fetch_all(
            """SELECT execution_handoff_id,agreement_version_id,status,created_at,created_by_user_id
                 FROM execution_handoffs
                WHERE project_id=? AND agreement_id=?
                ORDER BY created_at,execution_handoff_id""",
            (project_id, agreement_id),
        )
        return ReadModel({"agreement": {
            "agreement_id": self._hex(agreement[0]), "agreement_type": agreement[1],
            "status": agreement[2], "created_at": agreement[3],
            "created_by_user_id": self._hex(agreement[4]),
            "parties": tuple({
                "agreement_party_id": self._hex(p[0]),
                "project_participant_id": self._hex(p[1]),
                "party_role": p[2], "user_id": self._hex(p[3]),
            } for p in parties),
            "versions": tuple(version_items),
            "execution_handoffs": tuple({
                "execution_handoff_id": self._hex(h[0]),
                "agreement_version_id": self._hex(h[1]), "status": h[2],
                "created_at": h[3], "created_by_user_id": self._hex(h[4]),
            } for h in handoffs),
        }})

    def build_endpoint(self) -> QueryEndpoint:
        registry = QueryRegistry()
        for name, handler in (
            (self.INVITATION_LIST, self._list_invitations),
            (self.INVITATION_GET, self._get_invitation),
            (self.PARTICIPANT_LIST, self._list_participants),
            (self.JOIN_REQUEST_LIST, self._list_join_requests),
            (self.CANDIDATE_LIST, self._list_candidates),
            (self.CASE_LIST, self._list_cases),
            (self.CASE_GET, self._get_case),
            (self.AGREEMENT_LIST, self._list_agreements),
            (self.AGREEMENT_GET, self._get_agreement),
        ):
            access = self._founder_access_facts if name == self.JOIN_REQUEST_LIST else self._access_facts
            registry.register(QueryDefinition(
                name=name,
                access_resolver=lambda actor, project_id, filters, resolver=access: resolver(actor, project_id),
                handler=handler,
            ))
        registry.freeze()
        return QueryEndpoint(QueryDispatcher(registry, self._sessions))
