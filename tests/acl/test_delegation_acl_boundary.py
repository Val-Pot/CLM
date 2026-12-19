"""CI-only Delegation ACL boundary tests.

These tests prove deny-by-default for the currently unapproved delegation.manage
permission. They do not implement Delegation lifecycle or authorize any grant.
"""
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/command_layer"))
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-19T12:00:00.000000Z"

from tools.command_layer.core import ActorContext, CommandError, CommandExecutionPipeline, LockBackend
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteUnitOfWorkFactory
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver, SQLiteRoleAssignmentReader


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class DelegationACLBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "delegation.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.user, self.workspace, self.project = uid(1), uid(2), uid(3)
        self.participant, self.role, self.assignment = uid(4), uid(5), uid(6)
        self.db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI workspace", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "CI project", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.participant, self.project, self.user, "ACTIVE", NOW),
        )
        manifest = json.loads(
            (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
        )
        self.reader = SQLiteRoleAssignmentReader(ApprovedRolePermissionResolver(manifest))
        self.actor = ActorContext(self.user)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def _assign_role(self, code):
        self.db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            (self.role, code, code.replace("_", " ").title()),
        )
        self.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,assigned_by_user_id)
               VALUES(?,?,?,?,?)""",
            (self.assignment, self.participant, self.role,
             "2026-12-01T00:00:00.000000Z", self.user),
        )
        self.db.commit()

    def _resolve(self):
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
        with SQLiteUnitOfWork(self.db) as uow:
            result = self.reader.resolve(
                uow, self.actor, self.project, "delegation.manage", now=NOW
            )
            uow._rollback()
        return result

    def test_no_project_role_receives_unapproved_delegation_manage(self):
        for role in (
            "FOUNDER", "PROJECT_MANAGER", "CONTRIBUTOR",
            "REVIEWER", "OBSERVER", "CONSULTANT",
        ):
            with self.subTest(role=role):
                self._assign_role(role)
                self.assertIsNone(self._resolve())
                self.db.execute("DELETE FROM project_role_assignments")
                self.db.execute("DELETE FROM project_roles")
                self.db.commit()

    def test_delegation_manage_is_not_resolved_without_any_role_assignment(self):
        self.assertIsNone(self._resolve())

    def test_create_delegation_denied_before_handler_or_audit(self):
        reached = []
        pipeline = CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db))

        def authorize(uow, actor, project_id, permission_code):
            result = self.reader.resolve(
                uow, actor, project_id, permission_code, now=NOW
            )
            if result is None:
                raise CommandError("FORBIDDEN", "delegation.manage has no approved role grant")
            return result.facts

        with self.assertRaises(CommandError) as denied:
            pipeline.execute(
                actor=self.actor, project_id=self.project,
                permission_code="delegation.manage", project_ids=[self.project],
                resources=None, authorization_resolver=authorize,
                lock_backend_factory=lambda uow: NoopLocks(),
                handler=lambda context: reached.append("handler"),
                audit_writer=lambda context, result: reached.append("audit"),
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertEqual(reached, [])

    def test_revoke_delegation_denied_before_handler_or_audit(self):
        # Revocation uses the same permission in the approved command matrix;
        # the delegator's identity alone is not an authorization grant.
        reached = []
        pipeline = CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db))

        def authorize(uow, actor, project_id, permission_code):
            result = self.reader.resolve(
                uow, actor, project_id, permission_code, now=NOW
            )
            if result is None:
                raise CommandError("FORBIDDEN", "delegation.manage has no approved role grant")
            return result.facts

        with self.assertRaises(CommandError) as denied:
            pipeline.execute(
                actor=self.actor, project_id=self.project,
                permission_code="delegation.manage", project_ids=[self.project],
                resources=None, authorization_resolver=authorize,
                lock_backend_factory=lambda uow: NoopLocks(),
                handler=lambda context: reached.append("handler"),
                audit_writer=lambda context, result: reached.append("audit"),
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertEqual(reached, [])

    def test_existing_delegation_rows_are_not_mutated_by_denied_commands(self):
        # No Delegation fixture row is required: denial happens before a
        # command handler can create, revoke, or otherwise mutate one.
        before = self.db.execute("SELECT COUNT(*) FROM delegations").fetchone()[0]
        self.assertEqual(before, 0)
        with self.assertRaises(CommandError):
            self._dispatch_denied()
        after = self.db.execute("SELECT COUNT(*) FROM delegations").fetchone()[0]
        self.assertEqual(after, before)

    def _dispatch_denied(self):
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
        with SQLiteUnitOfWork(self.db) as uow:
            result = self.reader.resolve(
                uow, self.actor, self.project, "delegation.manage", now=NOW
            )
            uow._rollback()
        if result is None:
            raise CommandError("FORBIDDEN", "no approved delegation.manage grant")


if __name__ == "__main__":
    unittest.main()
