"""CI reference resolver for explicitly approved role-to-permission mappings.

This module is a Python CI contract, not a production authorization adapter or seed generator.
It accepts role assignments already resolved from trusted server-side records.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Mapping

try:
    # Package import keeps the resolver on the same core class identities as
    # MCP/application code; direct CI scripts retain the legacy top-level import.
    from .core import ActorContext, AuthorizationFacts, CommandError
except ImportError:
    from core import ActorContext, AuthorizationFacts, CommandError


PROJECT_MANAGER_COMMAND_ALLOWLIST = frozenset({
    "project.view",
    "agreement.create",
    "agreement.edit_draft",
    "work_item.create",
    "work_item.complete",
    "project.process_profile.view",
    "project.process_profile.manage",
    "matching.candidate_profile.view_selection",
    "matching.candidate_source.view",
    "matching.requirement.manage",
    "matching.session.manage",
    "matching.session.view",
})


@dataclass(frozen=True)
class RoleAssignment:
    role_code: str
    scope_type: str
    scope_id: bytes
    valid_from: str
    valid_to: str | None = None


@dataclass(frozen=True)
class RolePermissionResolution:
    permission_code: str
    project_id: bytes
    grant_type: str
    source_role_codes: tuple[str, ...]
    own_only: bool
    facts: AuthorizationFacts


def _parse_utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise CommandError("FORBIDDEN", "role assignment validity timestamp is invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CommandError("FORBIDDEN", "role assignment validity timestamp is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise CommandError("FORBIDDEN", "role assignment timestamp must be UTC")
    return parsed


class ApprovedRolePermissionResolver:
    """Resolve only manifest mappings explicitly listed as approved.

    Candidate AUTO/EXPLICIT/OWN mappings are deliberately ignored, even when their
    role assignment is active. RoleAssignment values must come from trusted DB reads.
    """

    def __init__(self, manifest: Mapping[str, object]):
        self._manifest = manifest
        permissions = manifest.get("permissions")
        approved_rows = manifest.get("approval_policy", {}).get("approved_grants", [])
        if not isinstance(permissions, list) or not isinstance(approved_rows, list):
            raise ValueError("malformed ACL manifest")
        approved = {
            (row.get("permission_code"), row.get("role_code"), row.get("grant_type"))
            for row in approved_rows if isinstance(row, dict)
        }
        self._mapping: dict[tuple[str, str], str] = {}
        for permission in permissions:
            if not isinstance(permission, dict):
                raise ValueError("malformed permission entry")
            code = permission.get("code")
            grants = permission.get("role_grants", {})
            if not isinstance(code, str) or not isinstance(grants, dict):
                raise ValueError("malformed permission mapping")
            for role_code, grant in grants.items():
                if not isinstance(grant, dict):
                    raise ValueError("malformed role grant")
                grant_type = grant.get("grant_type")
                if grant.get("approval_status") == "approved" and (
                    code, role_code, grant_type
                ) in approved:
                    self._mapping[(code, role_code)] = grant_type

    @classmethod
    def from_file(cls, path: str | Path) -> "ApprovedRolePermissionResolver":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def resolve(
        self,
        *,
        actor: ActorContext,
        project_id: bytes,
        workspace_id: bytes,
        participant_id: bytes,
        participant_user_id: bytes,
        participant_project_id: bytes,
        user_active: bool,
        participant_active: bool,
        workspace_member_active: bool,
        permission_code: str,
        assignments: Iterable[RoleAssignment],
        now: str,
    ) -> RolePermissionResolution | None:
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted ActorContext is required")
        if not user_active or not participant_active:
            return None
        if participant_user_id != actor.actor_user_id or participant_project_id != project_id:
            return None
        instant = _parse_utc(now)
        approved_matches: dict[str, str] = {}
        active_role_codes: set[str] = set()
        for assignment in assignments:
            if not isinstance(assignment, RoleAssignment):
                raise CommandError("FORBIDDEN", "trusted role assignment records are required")
            if assignment.scope_type == "PROJECT":
                scope_matches = assignment.scope_id == project_id
            elif assignment.scope_type == "WORKSPACE":
                # Workspace role assignments require active Workspace membership.
                scope_matches = workspace_member_active and assignment.scope_id == workspace_id
            else:
                scope_matches = False
            if not scope_matches:
                continue
            start = _parse_utc(assignment.valid_from)
            end = _parse_utc(assignment.valid_to) if assignment.valid_to is not None else None
            if instant < start or (end is not None and instant >= end):
                continue
            active_role_codes.add(assignment.role_code)
            grant_type = self._mapping.get((permission_code, assignment.role_code))
            if grant_type is not None:
                approved_matches[assignment.role_code] = grant_type

        if "PROJECT_MANAGER" in active_role_codes:
            # Project Manager is operational-only. The one governance exception
            # below preserves a direct Founder grant when a participant also has
            # the PM role; it never grants the permission to PM by itself.
            if permission_code == "matching.property_definition.manage_project":
                approved_matches = {
                    role_code: grant_type
                    for role_code, grant_type in approved_matches.items()
                    if role_code == "FOUNDER"
                }
            else:
                if permission_code not in PROJECT_MANAGER_COMMAND_ALLOWLIST:
                    return None
                approved_matches = {
                    role_code: grant_type
                    for role_code, grant_type in approved_matches.items()
                    if role_code == "PROJECT_MANAGER"
                }
        if not approved_matches:
            return None
        # Conflicting approved grant types for one permission fail closed.
        grant_types = set(approved_matches.values())
        if len(grant_types) != 1:
            raise CommandError("FORBIDDEN", "conflicting approved role grants")
        grant_type = next(iter(grant_types))
        facts = AuthorizationFacts(
            user_active=True,
            participant_active=True,
            participant_id=participant_id,
            participant_user_id=participant_user_id,
            participant_project_id=participant_project_id,
            direct_grant_valid=True,
            grant_project_id=project_id,
            grant_permission_code=permission_code,
            grant_scope="PROJECT",
            grant_object_id=None,
        )
        return RolePermissionResolution(
            permission_code=permission_code,
            project_id=project_id,
            grant_type=grant_type,
            source_role_codes=tuple(sorted(approved_matches)),
            own_only=(grant_type == "OWN"),
            facts=facts,
        )

class SQLiteRoleAssignmentReader:
    """Read trusted role assignments from the canonical SQLite schema fixture.

    CI-only adapter. ACTIVE and NULL left_at are the fixture's membership
    predicates; this does not define production SQL or status policy.
    """

    def __init__(self, resolver: ApprovedRolePermissionResolver):
        self._resolver = resolver

    def resolve(self, uow, actor, project_id, permission_code, *, now):
        if not getattr(uow, "active", False):
            raise CommandError("STATE_CONFLICT", "role reader requires an active Unit of Work")

        participant = uow.execute(
            """
            SELECT u.status, pp.project_participant_id, pp.user_id,
                   pp.project_id, p.workspace_id
              FROM project_participants pp
              JOIN users u ON u.user_id = pp.user_id
              JOIN projects p ON p.project_id = pp.project_id
             WHERE pp.project_id = ? AND pp.user_id = ?
               AND pp.status = 'ACTIVE' AND pp.left_at IS NULL
               AND u.status = 'ACTIVE'
            """,
            (project_id, actor.actor_user_id),
        ).fetchall()
        if len(participant) != 1:
            return None
        user_status, participant_id, participant_user_id, participant_project_id, workspace_id = participant[0]

        project_roles = uow.execute(
            """
            SELECT pr.code, pra.valid_from, pra.valid_to
              FROM project_role_assignments pra
              JOIN project_roles pr ON pr.project_role_id = pra.project_role_id
             WHERE pra.project_participant_id = ?
            """,
            (participant_id,),
        ).fetchall()
        assignments = [
            RoleAssignment(code, "PROJECT", project_id, valid_from, valid_to)
            for code, valid_from, valid_to in project_roles
        ]

        workspace_member = uow.execute(
            """
            SELECT workspace_member_id
              FROM workspace_members
             WHERE workspace_id = ? AND user_id = ?
               AND status = 'ACTIVE' AND left_at IS NULL
            """,
            (workspace_id, actor.actor_user_id),
        ).fetchall()
        workspace_member_active = len(workspace_member) == 1
        if len(workspace_member) > 1:
            return None
        if workspace_member_active:
            workspace_roles = uow.execute(
                """
                SELECT wr.code, wra.valid_from, wra.valid_to
                  FROM workspace_role_assignments wra
                  JOIN workspace_roles wr ON wr.workspace_role_id = wra.workspace_role_id
                 WHERE wra.workspace_member_id = ?
                """,
                (workspace_member[0][0],),
            ).fetchall()
            assignments.extend(
                RoleAssignment(code, "WORKSPACE", workspace_id, valid_from, valid_to)
                for code, valid_from, valid_to in workspace_roles
            )

        resolved = self._resolver.resolve(
            actor=actor,
            project_id=project_id,
            workspace_id=workspace_id,
            participant_id=participant_id,
            participant_user_id=participant_user_id,
            participant_project_id=participant_project_id,
            user_active=(user_status == "ACTIVE"),
            participant_active=True,
            workspace_member_active=workspace_member_active,
            permission_code=permission_code,
            assignments=assignments,
            now=now,
        )
        return resolved

