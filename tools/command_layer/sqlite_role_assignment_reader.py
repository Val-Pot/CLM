"""SQLite CI adapter for trusted role-assignment reads."""
from __future__ import annotations

from .core import ActorContext, CommandError
from .role_permissions import ApprovedRolePermissionResolver, RoleAssignment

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

