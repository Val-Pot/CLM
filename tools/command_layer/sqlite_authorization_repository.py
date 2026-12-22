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


class SQLiteDelegationRepository:
    """SQLite CI adapter for persisted Delegation use facts."""

    def __init__(self, unit_of_work):
        if not getattr(unit_of_work, "active", False) or not hasattr(unit_of_work, "execute"):
            raise CommandError("STATE_CONFLICT", "Delegation repository requires an active write Unit of Work")
        self._uow = unit_of_work

    def get_delegation_use_facts(self, delegation_id):
        return self._uow.execute(
            """
            SELECT d.delegation_id, d.project_id, d.delegator_participant_id,
                   d.delegate_user_id, d.permission_code, d.object_type, d.object_id,
                   d.valid_from, d.valid_to, d.status, d.revoked_at,
                   pp.project_id, pp.user_id, pp.status, pp.left_at,
                   delegate.status
              FROM delegations d
              JOIN project_participants pp
                ON pp.project_id = d.project_id
               AND pp.project_participant_id = d.delegator_participant_id
              JOIN users delegate ON delegate.user_id = d.delegate_user_id
             WHERE d.delegation_id = ?
            """,
            (delegation_id,),
        ).fetchone()

    def get_delegation_query_access(self, project_id, user_id):
        return self._uow.execute(
            """SELECT u.status,
                      EXISTS(
                        SELECT 1 FROM delegations d
                        JOIN project_participants pp
                          ON pp.project_id=d.project_id
                         AND pp.project_participant_id=d.delegator_participant_id
                        WHERE d.project_id=?
                          AND (d.delegate_user_id=? OR pp.user_id=?)
                      )
                 FROM users u WHERE u.user_id=?""",
            (project_id, user_id, user_id, user_id),
        ).fetchone()

    def has_visible_delegation(self, project_id, user_id, delegation_id=None):
        sql = """SELECT 1 FROM delegations d
                   JOIN project_participants pp
                     ON pp.project_id=d.project_id
                    AND pp.project_participant_id=d.delegator_participant_id
                  WHERE d.project_id=?
                    AND (d.delegate_user_id=? OR pp.user_id=?)"""
        params = [project_id, user_id, user_id]
        if delegation_id is not None:
            sql += " AND d.delegation_id=?"
            params.append(delegation_id)
        return self._uow.execute(sql + " LIMIT 1", tuple(params)).fetchone() is not None

    def list_visible_delegations(self, project_id, user_id, *, include_project=False):
        sql = self._visible_delegation_select() + " WHERE d.project_id=?"
        params = [project_id]
        if not include_project:
            sql += " AND (d.delegate_user_id=? OR pp.user_id=?)"
            params.extend((user_id, user_id))
        sql += " ORDER BY d.created_at,d.delegation_id"
        return tuple(self._uow.execute(sql, tuple(params)).fetchall())

    def get_visible_delegation(self, project_id, delegation_id, user_id, *, include_project=False):
        sql = self._visible_delegation_select() + " WHERE d.project_id=? AND d.delegation_id=?"
        params = [project_id, delegation_id]
        if not include_project:
            sql += " AND (d.delegate_user_id=? OR pp.user_id=?)"
            params.extend((user_id, user_id))
        return self._uow.execute(sql, tuple(params)).fetchone()

    @staticmethod
    def _visible_delegation_select():
        return """SELECT d.delegation_id,d.delegator_participant_id,pp.user_id,
                         d.delegate_user_id,d.permission_code,d.object_type,d.object_id,
                         d.valid_from,d.valid_to,d.status,d.created_at,d.revoked_at,
                         d.reason,d.created_by_user_id
                    FROM delegations d
                    JOIN project_participants pp
                      ON pp.project_id=d.project_id
                     AND pp.project_participant_id=d.delegator_participant_id"""


    def get_delegation_creation_facts(self, project_id, delegator_participant_id, delegate_user_id):
        return self._uow.execute(
            """SELECT pp.project_id, pp.user_id, pp.status, pp.left_at, delegate.status
                 FROM project_participants pp
                 JOIN users delegate ON delegate.user_id=?
                WHERE pp.project_id=? AND pp.project_participant_id=?""",
            (delegate_user_id, project_id, delegator_participant_id),
        ).fetchone()

    def create_delegation(self, record):
        self._uow.execute(
            """INSERT INTO delegations
               (delegation_id,project_id,delegator_participant_id,delegate_user_id,
                permission_code,object_type,object_id,valid_from,valid_to,status,
                created_at,revoked_at,reason,created_by_user_id)
               VALUES(?,?,?,?,?,?,?,?,?,'ACTIVE',?,NULL,?,?)""",
            (record["id"], record["project_id"], record["delegator_participant_id"],
             record["delegate_user_id"], record["permission_code"], record["object_type"],
             record["object_id"], record["valid_from"], record["valid_to"],
             record["created_at"], record["reason"], record["created_by_user_id"]),
        )

    def get_delegation_management_facts(self, project_id, delegation_id):
        return self._uow.execute(
            """SELECT d.delegation_id,d.delegator_participant_id,pp.user_id,
                      d.status,d.revoked_at
                 FROM delegations d
                 JOIN project_participants pp
                   ON pp.project_id=d.project_id
                  AND pp.project_participant_id=d.delegator_participant_id
                WHERE d.project_id=? AND d.delegation_id=?""",
            (project_id, delegation_id),
        ).fetchone()

    def revoke_delegation(self, project_id, delegation_id, delegator_participant_id, revoked_at):
        return self._uow.execute(
            """UPDATE delegations SET status='REVOKED',revoked_at=?
                 WHERE project_id=? AND delegation_id=?
                   AND delegator_participant_id=? AND status='ACTIVE' AND revoked_at IS NULL""",
            (revoked_at, project_id, delegation_id, delegator_participant_id),
        ).rowcount

class SQLiteAuthorizationRepository:
    """Resolve ACL facts using one active UnitOfWork or read-only session."""
    def __init__(self, persistence_scope, *, delegation_repository=None, role_permission_resolver=None):
        if not getattr(persistence_scope, "active", False):
            raise CommandError("STATE_CONFLICT", "active authorization scope is required")
        self._scope = persistence_scope
        self._uow = persistence_scope if hasattr(persistence_scope, "execute") else _SessionUowView(persistence_scope)
        if role_permission_resolver is None:
            manifest_path = Path(__file__).resolve().parents[2] / "config" / "acl" / "acl-manifest.v1.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            role_permission_resolver = ApprovedRolePermissionResolver(manifest)
        if not isinstance(role_permission_resolver, ApprovedRolePermissionResolver):
            raise CommandError("INVALID_REQUEST", "an approved role permission resolver is required")
        self._role_reader = SQLiteRoleAssignmentReader(role_permission_resolver)
        self._now_for_delegation = None

        def direct_permission(*, uow, delegator_user_id, project_id, permission_code):
            result = self._role_reader.resolve(
                uow, ActorContext(delegator_user_id), project_id, permission_code,
                now=self._now_for_delegation,
            )
            return result is not None

        self._delegations = delegation_repository or (
            SQLiteDelegationRepository(persistence_scope)
            if hasattr(persistence_scope, "execute") else None
        )
        self._delegation_reader = SQLiteDelegationUseReader(
            delegation_repository_factory=lambda uow: (
                self._delegations if self._delegations is not None else SQLiteDelegationRepository(uow)
            ),
            direct_permission_resolver=direct_permission,
        )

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
        return DelegationFacts(
            delegation_id=decision.delegation_id, delegator_user_id=decision.delegator_user_id,
            delegate_user_id=decision.actor_user_id, project_id=decision.project_id,
            permission_code=decision.permission_code, object_id=decision.object_id,
            active=True, source_grant_valid=True,
        )
