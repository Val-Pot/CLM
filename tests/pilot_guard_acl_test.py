"""The whole pilot suite again, with the production economic ACL resolver."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT)]

# Module import only: importing the class by name would collect its tests twice.
import pilot_guard_e2e_test as pilot
from tools.command_layer.sqlite_economic_authorization import SQLiteEconomicAuthorizationResolver

uid, NOW, CREATE_OWN = pilot.uid, pilot.NOW, pilot.CREATE_OWN
MANIFEST = json.loads((ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8"))
CREATE_OWN_APPROVED = any(
    row["permission_code"] == CREATE_OWN and row["role_code"] == "CONTRIBUTOR"
    for row in MANIFEST["approval_policy"]["approved_grants"]
)


class PilotAclE2ETest(pilot.PilotPathE2ETest):
    def setUp(self):
        self.real_acl = SQLiteEconomicAuthorizationResolver(clock=lambda: NOW)
        super().setUp()
        self._ensure_role(self.founder_pp, "FOUNDER", 950)
        self._ensure_role(self.executor_pp, "CONTRIBUTOR", 960)
        self.db.commit()

    def authorize(self, unit_of_work, actor, project_id, permission_code):
        # Until the grant is approved, only this one permission uses the fixture.
        if permission_code == CREATE_OWN and not CREATE_OWN_APPROVED:
            return super().authorize(unit_of_work, actor, project_id, permission_code)
        return self.real_acl(unit_of_work, actor, project_id, permission_code)

    def _ensure_role(self, participant, code, number):
        found = self.db.execute(
            "SELECT project_role_id FROM project_roles WHERE code=?", (code,)).fetchone()
        role = found[0] if found else uid(number)
        if not found:
            self.db.execute(
                "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
                (role, code, code))
        if not self.db.execute(
            """SELECT 1 FROM project_role_assignments
               WHERE project_participant_id=? AND project_role_id=?""",
            (participant, role)).fetchone():
            self.db.execute(
                """INSERT INTO project_role_assignments
                   (role_assignment_id,project_participant_id,project_role_id,
                    valid_from,valid_to,assigned_by_user_id)
                   VALUES(?,?,?,'2026-12-01T00:00:00.000000Z',NULL,?)""",
                (uid(number + 1), participant, role, self.founder_user))

    def test_each_side_is_denied_the_other_sides_commands(self):
        for call, command in (
            (self.executor, "agreement.create"),
            (self.executor, "project_income.record"),
            (self.executor, "contract.work.accept"),
            (self.executor, "agreement.close"),
            (self.founder, "work_log.record"),
        ):
            with self.subTest(command=command):
                with self.assertRaises(pilot.CommandError) as denied:
                    call(command, {})
                self.assertEqual(denied.exception.code, "FORBIDDEN")

    @unittest.skipIf(CREATE_OWN_APPROVED, "grant approved: the whole suite uses the real ACL")
    def test_contributor_cannot_create_input_until_grant_is_approved(self):
        with self.assertRaises(pilot.CommandError) as denied:
            self._create_input_with_real_acl()
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def _create_input_with_real_acl(self):
        input_app = pilot.build_pilot_input_application(
            journal_path=self.journal,
            unit_of_work_factory=pilot.SQLiteUnitOfWorkFactory(lambda: self.db),
            read_only_session_factory=pilot.SQLiteReadOnlySessionFactory(self.path),
            authorization_resolver=self.real_acl,
            lock_backend_factory=lambda uow: pilot.base.NoopLocks(),
            query_access_resolver=lambda actor, project, permission: pilot.QueryAccessFacts(
                True, True, actor.actor_user_id, project, True),
            audit_event_id_factory=iter([uid(7000)]).__next__,
            id_factory=iter([uid(7001), uid(7002)]).__next__,
            clock=lambda: NOW,
        )
        input_app.command_endpoint.handle(
            pilot.base.CommandRequest(CREATE_OWN, self.project, {
                "contribution_type_id": self.contribution_type,
                "input_kind": "WORK_RESULT", "description": "Pilot deliverable"}),
            pilot.base.ActorContext(self.executor_user))


if __name__ == "__main__":
    unittest.main()
