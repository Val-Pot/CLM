"""SQLite CI authorization repository adapter; candidate ACL grants stay inert."""
from __future__ import annotations
import json
from pathlib import Path
from .core import ActorContext, CommandError, DelegationFacts
from .role_permissions import ApprovedRolePermissionResolver, SQLiteRoleAssignmentReader
from .delegation_policy import SQLiteDelegationUseReader


class _Rows:
    def __init__(self, rows):
        self._rows = rows
    def fetchall(self):
        return self._rows


class _SessionUowView:
    def __init__(self, session):
        self._session = session
        self.active = session.active
    def execute(self, sql, params=()):
        if not self.active:
            raise CommandError("STATE_CONFLICT", "authorization session is closed")
        return _Rows(self._session.fetch_all(sql, params))


class SQLiteAuthorizationRepository:
    """Resolve ACL facts using one active UnitOfWork or read-only session."""
    def __init__(self, persistence_scope):
        if not getattr(persistence_scope, "active", False):
            raise CommandError("STATE_CONFLICT", "active authorization scope is required")
        self._scope = persistence_scope
        self._uow = persistence_scope if hasattr(persistence_scope, "execute") else _SessionUowView(persistence_scope)
        manifest_path = Path(__file__).resolve().parents[2] / "config" / "acl" / "acl-manifest.v1.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self._role_reader = SQLiteRoleAssignmentReader(ApprovedRolePermissionResolver(manifest))
        self._now_for_delegation = None

        def direct_permission(*, uow, delegator_user_id, project_id, permission_code):
            result = self._role_reader.resolve(
                uow, ActorContext(delegator_user_id), project_id, permission_code,
                now=self._now_for_delegation,
            )
            return result is not None

        self._delegation_reader = SQLiteDelegationUseReader(direct_permission)

    def _resolve_direct(self, actor_user_id, project_id, permission_code, now):
        if not getattr(self._scope, "active", False):
            raise CommandError("STATE_CONFLICT", "authorization scope is not active")
        if not isinstance(permission_code, str) or not permission_code:
            raise CommandError("INVALID_REQUEST", "exact permission code is required")
        result = self._role_reader.resolve(
            self._uow, ActorContext(actor_user_id), project_id, permission_code, now=now
        )
        return None if result is None else result.facts

    def resolve_command_facts(self, actor_user_id, project_id, permission_code, *, now):
        return self._resolve_direct(actor_user_id, project_id, permission_code, now)

    def resolve_query_facts(self, actor_user_id, project_id, permission_code, *, now):
        return self._resolve_direct(actor_user_id, project_id, permission_code, now)

    def resolve_delegation(
        self, actor_user_id, project_id, permission_code, delegation_id,
        subject_participant_id, object_type, object_id, *, now
    ):
        if not hasattr(self._scope, "execute") or not getattr(self._scope, "active", False):
            raise CommandError("STATE_CONFLICT", "delegation resolution requires an active write Unit of Work")
        self._now_for_delegation = now
        try:
            decision = self._delegation_reader.resolve(
                self._scope, actor_user_id=actor_user_id, delegation_id=delegation_id,
                permission_code=permission_code, project_id=project_id,
                subject_participant_id=subject_participant_id,
                object_type=object_type, object_id=object_id, now=now,
            )
        finally:
            self._now_for_delegation = None
        row = self._scope.execute(
            """SELECT pp.user_id FROM delegations d
                 JOIN project_participants pp
                   ON pp.project_id=d.project_id
                  AND pp.project_participant_id=d.delegator_participant_id
                WHERE d.delegation_id=?""", (decision.delegation_id,)
        ).fetchone()
        if row is None:
            raise CommandError("FORBIDDEN", "Delegation not found or ambiguous")
        return DelegationFacts(
            delegation_id=decision.delegation_id, delegator_user_id=row[0],
            delegate_user_id=decision.actor_user_id, project_id=decision.project_id,
            permission_code=decision.permission_code, object_id=decision.object_id,
            active=True, source_grant_valid=True,
        )
