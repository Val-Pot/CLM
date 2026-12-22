"""CI integration: canonical SQLite role rows -> approved resolver -> Command Layer.

The SQLite database is the existing schema fixture only. This is not a production
DB adapter or evidence of MySQL/InnoDB locking behavior.
"""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-19T12:00:00.000000Z"

import sys
sys.path.insert(0, str(ROOT / "tools/command_layer"))

from tools.command_layer.core import (
    ActorContext, CommandError, CommandExecutionPipeline, LockBackend,
)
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


class SQLiteRoleAssignmentReaderIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "acl.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.user, self.workspace, self.project = uid(1), uid(2), uid(3)
        self.member, self.participant = uid(4), uid(5)
        self.role, self.assignment = uid(6), uid(7)
        self.db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI workspace", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO projects(project_id,workspace_id,name,status,created_at)
               VALUES(?,?,?,?,?)""",
            (self.project, self.workspace, "CI project", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.participant, self.project, self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_roles(project_role_id,code,name)
               VALUES(?,?,?)""",
            (self.role, "CONTRIBUTOR", "Contributor"),
        )
        self.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,?,?)""",
            (self.assignment, self.participant, self.role,
             "2026-12-01T00:00:00.000000Z", None, self.user),
        )
        manifest = json.loads(
            (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
        )
        self.db.commit()  # leave the connection ready for the command-owned transaction
        self.reader = SQLiteRoleAssignmentReader(ApprovedRolePermissionResolver(manifest))
        self.actor = ActorContext(self.user)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def _dispatch(self, permission="evidence.view"):
        pipeline = CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db))
        seen = []

        def authorize(uow, actor, project_id, permission_code):
            result = self.reader.resolve(
                uow, actor, project_id, permission_code, now=NOW
            )
            if result is None:
                raise CommandError("FORBIDDEN", "no approved role grant")
            seen.append(result)
            return result.facts

        def subject(uow, actor, project_id):
            row = uow.execute(
                """SELECT project_participant_id FROM project_participants
                   WHERE project_id=? AND user_id=? AND status='ACTIVE'
                     AND left_at IS NULL""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            if row is None:
                raise CommandError("FORBIDDEN", "active own participant is required")
            return row[0]

        result = pipeline.execute(
            actor=self.actor,
            project_id=self.project,
            permission_code=permission,
            project_ids=[self.project],
            resources=None,
            authorization_resolver=authorize,
            lock_backend_factory=lambda uow: NoopLocks(),
            subject_participant_id_resolver=subject,
            own_subject_only=True,
            handler=lambda context: "AUTHORIZED",
            audit_writer=lambda context, value: None,
        )
        return result, seen

    def test_database_role_assignment_reaches_shared_command_layer(self):
        result, resolutions = self._dispatch()
        self.assertEqual(result, "AUTHORIZED")
        self.assertEqual(len(resolutions), 1)
        self.assertEqual(resolutions[0].source_role_codes, ("CONTRIBUTOR",))
        self.assertEqual(resolutions[0].grant_type, "OWN")
        self.assertTrue(resolutions[0].own_only)

    def test_candidate_role_mapping_does_not_authorize_command(self):
        self.db.execute(
            "UPDATE project_roles SET code='FOUNDER' WHERE project_role_id=?",
            (self.role,),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as denied:
            self._dispatch("project.decision.create")
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_candidate_project_role_mappings_never_authorize_commands(self):
        manifest = json.loads(
            (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
        )
        project_roles = ("FOUNDER", "PROJECT_MANAGER", "PROJECT_ADMIN", "CONTRIBUTOR",
                         "REVIEWER", "OBSERVER", "CONSULTANT")
        checked = 0
        for role_code in project_roles:
            self.db.execute(
                "UPDATE project_roles SET code=? WHERE project_role_id=?",
                (role_code, self.role),
            )
            self.db.commit()
            for permission in manifest["permissions"]:
                grant = permission.get("role_grants", {}).get(role_code)
                if grant is None or grant["approval_status"] != "candidate":
                    continue
                checked += 1
                with self.subTest(role=role_code, permission=permission["code"]):
                    with self.assertRaises(CommandError) as denied:
                        self._dispatch(permission["code"])
                    self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertGreater(checked, 100)

    def test_reader_requires_active_unit_of_work(self):
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
        uow = SQLiteUnitOfWork(self.db)
        with self.assertRaises(CommandError) as denied:
            self.reader.resolve(uow, self.actor, self.project, "evidence.view", now=NOW)
        self.assertEqual(denied.exception.code, "STATE_CONFLICT")

    def test_expired_database_assignment_does_not_authorize(self):
        self.db.execute(
            """UPDATE project_role_assignments SET valid_to=?
               WHERE role_assignment_id=?""",
            ("2026-12-19T12:00:00.000000Z", self.assignment),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as denied:
            self._dispatch()
        self.assertEqual(denied.exception.code, "FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
