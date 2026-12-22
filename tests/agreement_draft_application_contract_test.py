"""Contract tests for Agreement draft lifecycle application."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandError, CommandRequest, LockBackend,
)
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.command_layer.agreement_draft_application import (
    AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, build_agreement_draft_ci_application,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T12:00:00.000000Z"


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


class AgreementDraftApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "agreement.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(3)
        self.actor_id, self.other_id = uid(4), uid(5)
        self.actor_pp, self.other_pp, self.outsider_pp = uid(6), uid(7), uid(8)
        for user_id in (self.actor_id, self.other_id):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user_id, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        for project_id, name in ((self.project, "A"), (self.other_project, "B")):
            self.db.execute(
                "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                (project_id, self.workspace, name, "ACTIVE", NOW),
            )
        for pp_id, project_id, user_id in (
            (self.actor_pp, self.project, self.actor_id),
            (self.other_pp, self.project, self.other_id),
            (self.outsider_pp, self.other_project, self.other_id),
        ):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,?,?,NULL)""",
                (pp_id, project_id, user_id, "ACTIVE", NOW),
            )
        founder_role_id, founder_assignment_id = uid(50), uid(51)
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'FOUNDER','Founder')",
                        (founder_role_id,))
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
            VALUES(?,?,?,?,NULL,?)""",
            (founder_assignment_id,self.actor_pp,founder_role_id,NOW,self.actor_id))
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.grants = {self.actor_id: {AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT}}

        def authorize(uow, actor, project_id, permission):
            row = uow.execute(
                """SELECT pp.project_participant_id,pp.project_id,u.status
                   FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                   WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'
                     AND pp.left_at IS NULL""",
                (actor.actor_user_id, project_id),
            ).fetchone()
            if row is None:
                return AuthorizationFacts(
                    False, False, uid(90), actor.actor_user_id, project_id,
                    False, project_id, permission,
                )
            return AuthorizationFacts(
                row[2] == "ACTIVE", True, row[0], actor.actor_user_id, row[1],
                permission in self.grants.get(actor.actor_user_id, set()),
                project_id, permission,
            )

        self.app = build_agreement_draft_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(self.path),
            authorization_resolver=authorize,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_event_id_factory=iter(uid(n) for n in range(1000, 1100)).__next__,
            id_factory=iter(uid(n) for n in range(1100, 1200)).__next__,
            clock=lambda: NOW,
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def call(self, name, payload, project=None):
        return self.app.command_endpoint.handle(
            CommandRequest(name, project or self.project, payload), self.actor
        )

    def create_agreement(self, agreement_id=None):
        agreement_id = agreement_id or uid(20)
        result = self.call(
            AGREEMENT_CREATE,
            {"agreement_id": agreement_id, "agreement_type": "COLLABORATION"},
        )
        self.assertEqual(result.object_id, agreement_id)
        return agreement_id

    def add_party(self, agreement_id, participant_id=None, party_id=None, role="CONTRIBUTOR"):
        return self.call(
            "agreement.party.add",
            {
                "agreement_id": agreement_id,
                "agreement_party_id": party_id or uid(30),
                "project_participant_id": participant_id or self.actor_pp,
                "party_role": role,
            },
        )


    def test_agreement_application_handlers_do_not_execute_sql_directly(self):
        source = (ROOT / "tools/command_layer/agreement_draft_application.py").read_text(encoding="utf-8")
        self.assertNotIn("UnitOfWorkRepository", source)
        self.assertNotIn("repo.execute(", source)
        self.assertNotIn("SELECT ", source)
        self.assertNotIn("INSERT INTO ", source)
        self.assertNotIn("DELETE FROM ", source)

    def test_create_agreement_is_draft_and_audited_atomically(self):
        agreement_id = uid(21)
        result = self.call(
            AGREEMENT_CREATE,
            {"agreement_id": agreement_id, "agreement_type": "COLLABORATION"},
        )
        self.assertEqual(result.object_type, "AGREEMENT")
        self.assertEqual(
            self.db.execute(
                "SELECT status,created_by_user_id FROM agreements WHERE agreement_id=?",
                (agreement_id,),
            ).fetchone(),
            ("DRAFT", self.actor_id),
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE object_id=? AND action_code=? AND result='SUCCESS'",
                (agreement_id, AGREEMENT_CREATE),
            ).fetchone()[0],
            1,
        )

    def test_add_party_requires_active_participant_in_same_project(self):
        agreement_id = self.create_agreement()
        party_id = uid(31)
        self.add_party(agreement_id, party_id=party_id)
        self.assertEqual(
            self.db.execute(
                "SELECT project_participant_id,party_role FROM agreement_parties WHERE agreement_party_id=?",
                (party_id,),
            ).fetchone(),
            (self.actor_pp, "CONTRIBUTOR"),
        )
        with self.assertRaises(CommandError) as failure:
            self.add_party(agreement_id, participant_id=self.outsider_pp, party_id=uid(32))
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_party_removal_is_limited_to_own_project_draft_agreement(self):
        agreement_id = self.create_agreement()
        party_id = uid(33)
        self.add_party(agreement_id, party_id=party_id)
        result = self.call(
            "agreement.party.remove",
            {"agreement_id": agreement_id, "agreement_party_id": party_id},
        )
        self.assertEqual(result.object_id, party_id)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM agreement_parties WHERE agreement_party_id=?", (party_id,)
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE object_id=? AND action_code=?",
                (party_id, AGREEMENT_EDIT_DRAFT),
            ).fetchone()[0],
            2,
        )

    def test_draft_version_stores_both_texts_dates_and_hashes(self):
        agreement_id = self.create_agreement()
        self.add_party(agreement_id)
        version_id = uid(40)
        result = self.call(
            "agreement.version.create_draft",
            {
                "agreement_id": agreement_id,
                "agreement_version_id": version_id,
                "valid_from": "2027-01-01",
                "valid_to": "2027-12-31",
                "raw_agreed_text": "The parties agree to {{rate}}.",
                "parameterized_agreed_text": "The parties agree to 100 MAD per hour.",
                "change_reason": "Initial draft",
            },
        )
        self.assertEqual(result.object_id, version_id)
        row = self.db.execute(
            """SELECT version_no,status,valid_from,valid_to,raw_agreed_text,
                      parameterized_agreed_text,raw_text_hash,parameterized_text_hash
               FROM agreement_versions WHERE agreement_version_id=?""",
            (version_id,),
        ).fetchone()
        self.assertEqual(row[:6], (
            1, "DRAFT", "2027-01-01", "2027-12-31",
            "The parties agree to {{rate}}.",
            "The parties agree to 100 MAD per hour.",
        ))
        self.assertEqual(len(row[6]), 32)
        self.assertEqual(len(row[7]), 32)

    def test_version_requires_party_and_valid_period(self):
        agreement_id = self.create_agreement()
        payload = {
            "agreement_id": agreement_id, "agreement_version_id": uid(41),
            "valid_from": "2027-02-01", "valid_to": "2027-01-01",
            "raw_agreed_text": "Raw", "parameterized_agreed_text": "Final",
            "change_reason": None,
        }
        with self.assertRaises(CommandError):
            self.call("agreement.version.create_draft", payload)
        payload["valid_to"] = None
        with self.assertRaises(CommandError) as failure:
            self.call("agreement.version.create_draft", payload)
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_draft_party_cannot_be_changed_after_non_draft_version(self):
        agreement_id = self.create_agreement()
        self.add_party(agreement_id)
        version_id = uid(42)
        self.call(
            "agreement.version.create_draft",
            {
                "agreement_id": agreement_id, "agreement_version_id": version_id,
                "valid_from": "2027-01-01", "valid_to": None,
                "raw_agreed_text": "Raw", "parameterized_agreed_text": "Final",
                "change_reason": None,
            },
        )
        self.db.execute(
            "UPDATE agreement_versions SET status='PUBLISHED' WHERE agreement_version_id=?",
            (version_id,),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.add_party(agreement_id, participant_id=self.other_pp, party_id=uid(43))
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_exact_permission_and_unknown_agreement_scope_are_denied(self):
        self.grants[self.actor_id].remove(AGREEMENT_EDIT_DRAFT)
        agreement_id = self.create_agreement()
        with self.assertRaises(CommandError) as failure:
            self.add_party(agreement_id)
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.grants[self.actor_id].add(AGREEMENT_EDIT_DRAFT)
        with self.assertRaises(CommandError):
            self.call(
                "agreement.party.add",
                {
                    "agreement_id": agreement_id,
                    "agreement_party_id": uid(44),
                    "project_participant_id": self.other_pp,
                    "party_role": "CONTRIBUTOR",
                },
                project=self.other_project,
            )

    def test_audit_failure_rolls_back_agreement_creation(self):
        app = build_agreement_draft_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(self.path),
            authorization_resolver=lambda uow, actor, project_id, permission: AuthorizationFacts(
                True, True, self.actor_pp, actor.actor_user_id, project_id, True,
                project_id, permission,
            ),
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_event_id_factory=lambda: uid(1099),
            id_factory=lambda: uid(1199),
            clock=lambda: NOW,
        )
        # Force the trusted audit insert to fail on a duplicate audit identifier.
        self.db.execute(
            """INSERT INTO audit_events
               (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                object_type,object_id,occurred_at,result,context_reference)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (uid(1099), self.workspace, self.project, self.actor_id,
             "existing", "AGREEMENT", uid(90), NOW, "SUCCESS", "CI_REFERENCE"),
        )
        self.db.commit()
        agreement_id = uid(91)
        with self.assertRaises(CommandError):
            app.command_endpoint.handle(
                CommandRequest(
                    AGREEMENT_CREATE, self.project,
                    {"agreement_id": agreement_id, "agreement_type": "COLLABORATION"},
                ),
                self.actor,
            )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM agreements WHERE agreement_id=?", (agreement_id,)
            ).fetchone()[0],
            0,
        )


    def test_all_agreement_mutations_reject_foreign_project_object_ids(self):
        foreign_agreement = uid(70)
        foreign_party = uid(71)
        self.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,?,'DRAFT',?,?)""",
            (foreign_agreement, self.other_project, "COLLABORATION", NOW, self.other_id),
        )
        self.db.execute(
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,?)""",
            (foreign_party, self.other_project, foreign_agreement,
             self.outsider_pp, "CONTRIBUTOR"),
        )
        self.db.commit()

        with self.assertRaises(CommandError) as add_failure:
            self.call(
                "agreement.party.add",
                {
                    "agreement_id": foreign_agreement,
                    "agreement_party_id": uid(72),
                    "project_participant_id": self.actor_pp,
                    "party_role": "CONTRIBUTOR",
                },
            )
        self.assertEqual(add_failure.exception.code, "DOMAIN_INVARIANT")

        with self.assertRaises(CommandError) as remove_failure:
            self.call(
                "agreement.party.remove",
                {
                    "agreement_id": foreign_agreement,
                    "agreement_party_id": foreign_party,
                },
            )
        self.assertEqual(remove_failure.exception.code, "DOMAIN_INVARIANT")

        with self.assertRaises(CommandError) as version_failure:
            self.call(
                "agreement.version.create_draft",
                {
                    "agreement_id": foreign_agreement,
                    "agreement_version_id": uid(73),
                    "valid_from": "2027-01-01",
                    "valid_to": None,
                    "raw_agreed_text": "Foreign raw text",
                    "parameterized_agreed_text": "Foreign parameterized text",
                    "change_reason": None,
                },
            )
        self.assertEqual(version_failure.exception.code, "DOMAIN_INVARIANT")

        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM agreement_parties WHERE agreement_id=?",
                (foreign_agreement,),
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM agreement_versions WHERE agreement_id=?",
                (foreign_agreement,),
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE object_id IN (?,?)",
                (foreign_agreement, foreign_party),
            ).fetchone()[0],
            0,
        )


if __name__ == "__main__":
    unittest.main()
