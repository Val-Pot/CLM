"""CI contracts for Evidence OWN ownership and Workspace role reader boundaries.

Uses the canonical SQLite schema fixture and the existing approved ACL manifest.
No production adapter, grant approval, DDL or InnoDB concurrency claim is implied.
"""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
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


class CaptureResolver:
    def __init__(self):
        self.calls = []

    def resolve(self, **kwargs):
        self.calls.append(kwargs)
        return {"resolved": True}


class ACLObjectAndWorkspaceReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "acl.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.user, self.other_user = uid(1), uid(8)
        self.workspace, self.project = uid(2), uid(3)
        self.member, self.participant = uid(4), uid(5)
        self.other_participant = uid(9)
        self.project_role, self.project_assignment = uid(6), uid(7)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                        (self.user, "ACTIVE", NOW))
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                        (self.other_user, "ACTIVE", NOW))
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
                        (self.workspace, "CI workspace", "ACTIVE", NOW))
        self.db.execute("""INSERT INTO projects(project_id,workspace_id,name,status,created_at)
                           VALUES(?,?,?,?,?)""",
                        (self.project, self.workspace, "CI project", "ACTIVE", NOW))
        for participant, user in ((self.participant, self.user),
                                  (self.other_participant, self.other_user)):
            self.db.execute("""INSERT INTO project_participants
                (project_participant_id,project_id,user_id,status,joined_at)
                VALUES(?,?,?,?,?)""", (participant, self.project, user, "ACTIVE", NOW))
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
                        (self.project_role, "CONTRIBUTOR", "Contributor"))
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,assigned_by_user_id)
            VALUES(?,?,?,?,?)""",
            (self.project_assignment, self.participant, self.project_role,
             "2026-12-01T00:00:00.000000Z", self.user))
        manifest = json.loads((ROOT / "config/acl/acl-manifest.v1.json").read_text())
        self.reader = SQLiteRoleAssignmentReader(ApprovedRolePermissionResolver(manifest))
        self.actor = ActorContext(self.user)
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def _insert_evidence(self, evidence_id, owner):
        self.db.execute("""INSERT INTO evidence
            (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
             uri_or_storage_key,created_at)
            VALUES(?,?,?,?,?,?,?)""",
            (evidence_id, self.project, owner, "DOCUMENT", "CI", "key:" + evidence_id.hex(), NOW))
        self.db.commit()

    def _dispatch_evidence_view(self, evidence_id):
        pipeline = CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db))

        def authorize(uow, actor, project_id, permission_code):
            resolution = self.reader.resolve(uow, actor, project_id, permission_code, now=NOW)
            if resolution is None:
                raise CommandError("FORBIDDEN", "no approved role grant")
            return resolution.facts

        def evidence_owner_participant(uow, actor, project_id):
            row = uow.execute("""SELECT pp.project_participant_id
                FROM evidence e JOIN project_participants pp
                  ON pp.project_id=e.project_id AND pp.user_id=e.owner_user_id
                 AND pp.status='ACTIVE' AND pp.left_at IS NULL
                WHERE e.evidence_id=? AND e.project_id=?""",
                (evidence_id, project_id)).fetchone()
            if row is None:
                raise CommandError("NOT_FOUND", "Evidence or active owner participant not found")
            return row[0]

        return pipeline.execute(
            actor=self.actor, project_id=self.project,
            permission_code="evidence.view", project_ids=[self.project], resources=None,
            authorization_resolver=authorize,
            lock_backend_factory=lambda uow: NoopLocks(),
            subject_participant_id_resolver=evidence_owner_participant,
            own_subject_only=True,
            handler=lambda context: "EVIDENCE_VISIBLE",
            audit_writer=lambda context, result: None,
        )

    def test_evidence_owner_can_view_own_evidence(self):
        evidence_id = uid(20)
        self._insert_evidence(evidence_id, self.user)
        self.assertEqual(self._dispatch_evidence_view(evidence_id), "EVIDENCE_VISIBLE")

    def test_evidence_owner_cannot_view_another_participants_evidence(self):
        evidence_id = uid(21)
        self._insert_evidence(evidence_id, self.other_user)
        with self.assertRaises(CommandError) as denied:
            self._dispatch_evidence_view(evidence_id)
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_missing_evidence_is_not_found_before_handler(self):
        with self.assertRaises(CommandError) as denied:
            self._dispatch_evidence_view(uid(22))
        self.assertEqual(denied.exception.code, "NOT_FOUND")

    def _workspace_reader(self):
        capture = CaptureResolver()
        reader = SQLiteRoleAssignmentReader(capture)
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
        with SQLiteUnitOfWork(self.db) as uow:
            result = reader.resolve(uow, self.actor, self.project, "workspace.view", now=NOW)
            uow._rollback()
        return result, capture

    def _insert_workspace_role_assignment(self, member_id, status="ACTIVE", left_at=None):
        role_id, assignment_id = uid(30), uid(31)
        self.db.execute("INSERT INTO workspace_roles(workspace_role_id,code,name) VALUES(?,?,?)",
                        (role_id, "WORKSPACE_ADMINISTRATOR", "Workspace Administrator"))
        self.db.execute("""INSERT INTO workspace_members
            (workspace_member_id,workspace_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,?,?,?)""",
            (member_id, self.workspace, self.user, status, NOW, left_at))
        self.db.execute("""INSERT INTO workspace_role_assignments
            (workspace_role_assignment_id,workspace_member_id,workspace_role_id,
             valid_from,assigned_by_user_id)
            VALUES(?,?,?,?,?)""",
            (assignment_id, member_id, role_id, "2026-12-01T00:00:00.000000Z", self.user))
        self.db.commit()

    def test_active_workspace_membership_supplies_workspace_assignment(self):
        self._insert_workspace_role_assignment(self.member)
        result, capture = self._workspace_reader()
        self.assertEqual(result, {"resolved": True})
        self.assertEqual(len(capture.calls), 1)
        args = capture.calls[0]
        self.assertTrue(args["workspace_member_active"])
        self.assertIn("WORKSPACE_ADMINISTRATOR", [a.role_code for a in args["assignments"]])
        self.assertEqual(args["assignments"][-1].scope_type, "WORKSPACE")
        # The real approved resolver still denies this candidate mapping; capture
        # verifies the reader's trusted row-to-assignment projection only.

    def test_active_workspace_candidate_role_still_has_no_approved_permission(self):
        self._insert_workspace_role_assignment(self.member)
        manifest = json.loads((ROOT / "config/acl/acl-manifest.v1.json").read_text())
        real_reader = SQLiteRoleAssignmentReader(ApprovedRolePermissionResolver(manifest))
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
        with SQLiteUnitOfWork(self.db) as uow:
            result = real_reader.resolve(
                uow, self.actor, self.project, "workspace.view", now=NOW
            )
            uow._rollback()
        self.assertIsNone(result)

    def test_inactive_workspace_membership_does_not_supply_roles(self):
        self._insert_workspace_role_assignment(self.member, status="INACTIVE")
        result, capture = self._workspace_reader()
        self.assertEqual(result, {"resolved": True})
        args = capture.calls[0]
        self.assertFalse(args["workspace_member_active"])
        self.assertEqual([a for a in args["assignments"] if a.scope_type == "WORKSPACE"], [])

    def test_left_workspace_membership_does_not_supply_roles(self):
        self._insert_workspace_role_assignment(self.member, status="ACTIVE", left_at=NOW)
        result, capture = self._workspace_reader()
        self.assertEqual(result, {"resolved": True})
        args = capture.calls[0]
        self.assertFalse(args["workspace_member_active"])
        self.assertEqual([a for a in args["assignments"] if a.scope_type == "WORKSPACE"], [])

    def test_missing_workspace_membership_does_not_supply_roles(self):
        result, capture = self._workspace_reader()
        self.assertEqual(result, {"resolved": True})
        args = capture.calls[0]
        self.assertFalse(args["workspace_member_active"])
        self.assertEqual([a for a in args["assignments"] if a.scope_type == "WORKSPACE"], [])


    def _resolve_real(self, permission):
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
        with SQLiteUnitOfWork(self.db) as uow:
            result = self.reader.resolve(
                uow, self.actor, self.project, permission, now=NOW
            )
            uow._rollback()
        return result

    def _assign_project_role(self, code, role_id, assignment_id):
        self.db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            (role_id, code, code.replace("_", " ").title()),
        )
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,assigned_by_user_id)
            VALUES(?,?,?,?,?)""",
            (assignment_id, self.participant, role_id,
             "2026-12-01T00:00:00.000000Z", self.user))
        self.db.commit()

    def test_workspace_membership_alone_does_not_grant_project_view(self):
        self._insert_workspace_role_assignment(self.member)
        self.assertIsNone(self._resolve_real("project.view"))

    def test_contributor_project_role_does_not_grant_project_view(self):
        self.assertIsNone(self._resolve_real("project.view"))

    def test_founder_project_view_is_approved_but_project_creation_is_not(self):
        self._assign_project_role("FOUNDER", uid(40), uid(41))
        for permission in ("project.create", "project.metadata.manage"):
            with self.subTest(permission=permission):
                self.assertIsNone(self._resolve_real(permission))
        self.assertIsNotNone(self._resolve_real("project.view"))

    def test_workspace_administrator_candidate_does_not_grant_workspace_operations(self):
        self._insert_workspace_role_assignment(self.member)
        for permission in ("workspace.view", "workspace.manage", "project.create"):
            with self.subTest(permission=permission):
                self.assertIsNone(self._resolve_real(permission))

    def test_duplicate_workspace_membership_fails_closed(self):
        self._insert_workspace_role_assignment(self.member)
        self.db.execute("""INSERT INTO workspace_members
            (workspace_member_id,workspace_id,user_id,status,joined_at)
            VALUES(?,?,?,?,?)""",
            (uid(32), self.workspace, self.user, "ACTIVE", NOW))
        self.db.commit()
        result, capture = self._workspace_reader()
        self.assertIsNone(result)
        self.assertEqual(capture.calls, [])


if __name__ == "__main__":
    unittest.main()
