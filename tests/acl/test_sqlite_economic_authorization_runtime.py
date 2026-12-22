"""SQLite integration tests for production economic authorization wiring."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-21T12:00:00.000000Z"

from tools.command_layer.core import ActorContext, CommandError, CommandExecutionPipeline, LockBackend
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_economic_authorization import SQLiteEconomicAuthorizationResolver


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


class SQLiteEconomicAuthorizationRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "economic-auth.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.user, self.workspace, self.project = uid(101), uid(102), uid(103)
        self.member, self.participant = uid(104), uid(105)
        self.role, self.assignment = uid(106), uid(107)
        self.db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Economic authorization workspace", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO projects(project_id,workspace_id,name,status,created_at)
               VALUES(?,?,?,?,?)""",
            (self.project, self.workspace, "Economic authorization project", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.participant, self.project, self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            (self.role, "CONTRIBUTOR", "Contributor"),
        )
        self.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,?,?)""",
            (self.assignment, self.participant, self.role,
             "2026-12-01T00:00:00.000000Z", None, self.user),
        )
        self.db.commit()
        self.actor = ActorContext(self.user)
        self.pipeline = CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db))
        self.authorization = SQLiteEconomicAuthorizationResolver(clock=lambda: NOW)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def dispatch(self, permission_code):
        return self.pipeline.execute(
            actor=self.actor, project_id=self.project, permission_code=permission_code,
            project_ids=[self.project], resources=None,
            authorization_resolver=self.authorization,
            lock_backend_factory=lambda uow: NoopLocks(),
            handler=lambda context: "AUTHORIZED",
            audit_writer=lambda context, value: None,
        )

    def test_persisted_role_assignment_resolves_only_canonical_approved_grant(self):
        self.assertEqual(self.dispatch("evidence.view"), "AUTHORIZED")

    def test_economic_command_matrix_resolves_only_exact_approved_role_grants(self):
        candidate = json.loads(
            (ROOT / "config/acl/economic-application-candidate.v1.json").read_text(encoding="utf-8")
        )
        extension = json.loads(
            (ROOT / "config/acl/economic-application-acl-extension.v1.json").read_text(encoding="utf-8")
        )
        manifest = json.loads(
            (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
        )
        permission_codes = {
            item["permission_code"] for item in candidate["command_permissions"].values()
        } | {item["code"] for item in extension["permissions"]}
        approved = {
            (row["permission_code"], row["role_code"])
            for row in manifest["approval_policy"]["approved_grants"]
        }
        role_codes = ("FOUNDER", "PROJECT_MANAGER", "CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT")
        checked = 0
        for role_code in role_codes:
            self.db.execute(
                "UPDATE project_roles SET code=? WHERE project_role_id=?",
                (role_code, self.role),
            )
            self.db.commit()
            for permission_code in sorted(permission_codes):
                with self.subTest(role=role_code, permission=permission_code):
                    if (permission_code, role_code) in approved:
                        self.assertEqual(self.dispatch(permission_code), "AUTHORIZED")
                    else:
                        with self.assertRaises(CommandError) as denied:
                            self.dispatch(permission_code)
                        self.assertEqual(denied.exception.code, "FORBIDDEN")
                    checked += 1
        self.assertGreaterEqual(checked, 100)

    def test_project_manager_assignment_overrides_contributor_economic_grants(self):
        manager_role, manager_assignment = uid(108), uid(109)
        self.db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'PROJECT_MANAGER','Project Manager')",
            (manager_role,),
        )
        self.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            (manager_assignment,self.participant,manager_role,"2026-12-01T00:00:00.000000Z",self.user),
        )
        self.db.commit()
        for permission in ("work_log.record","settlement.confirm"):
            with self.subTest(permission=permission):
                with self.assertRaises(CommandError) as denied:
                    self.dispatch(permission)
                self.assertEqual(denied.exception.code,"FORBIDDEN")
        self.assertEqual(self.dispatch("work_item.create"),"AUTHORIZED")

    def test_expired_persisted_role_assignment_is_denied(self):
        self.db.execute(
            "UPDATE project_role_assignments SET valid_to=? WHERE role_assignment_id=?",
            ("2026-12-21T12:00:00.000000Z", self.assignment),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as denied:
            self.dispatch("evidence.view")
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_inactive_project_participant_is_denied(self):
        self.db.execute(
            "UPDATE project_participants SET status='INACTIVE',left_at=? WHERE project_participant_id=?",
            (NOW, self.participant),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as denied:
            self.dispatch("evidence.view")
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_unknown_permission_fails_closed(self):
        with self.assertRaises(CommandError) as denied:
            self.dispatch("unregistered.permission")
        self.assertEqual(denied.exception.code, "FORBIDDEN")


if __name__ == "__main__":
    unittest.main()