"""SQLite command probes for VerificationRecord and Acceptance.

This is a test-only command model. Permission grants are explicit inputs; this
module does not invent role-to-permission mappings or implement production ACL.
"""
import sqlite3
import unittest
from pathlib import Path

DDL = Path("db/sqlite/schema.sql").read_text(encoding="utf-8")
T0 = "2026-01-01T00:00:00.000000Z"


class CommandDenied(Exception):
    pass


def _authorized(permission_codes, required):
    if required not in permission_codes:
        raise CommandDenied(f"missing permission: {required}")


def _actor_in_project(db, project_id, actor_participant_id, actor_user_id):
    row = db.execute(
        """SELECT status, user_id FROM project_participants
           WHERE project_id=? AND project_participant_id=?""",
        (project_id, actor_participant_id),
    ).fetchone()
    if row is None or row[0] != "ACTIVE" or row[1] != actor_user_id:
        raise CommandDenied("actor must be an active ProjectParticipant in this Project")


def _input_owner(db, contribution_input_id):
    row = db.execute(
        """SELECT project_id, project_participant_id
           FROM contribution_inputs WHERE contribution_input_id=?""",
        (contribution_input_id,),
    ).fetchone()
    if row is None:
        raise CommandDenied("ContributionInput does not exist")
    return row


def create_verification(
    db, *, contribution_input_id, actor_participant_id, actor_user_id,
    result, verified_at, permission_codes,
):
    _authorized(permission_codes, "contribution_input.verify")
    if result not in {"VERIFIED", "NOT_VERIFIED", "NEEDS_CLARIFICATION"}:
        raise CommandDenied("unsupported VerificationRecord result")
    project_id, owner_participant_id = _input_owner(db, contribution_input_id)
    _actor_in_project(db, project_id, actor_participant_id, actor_user_id)
    if actor_participant_id == owner_participant_id:
        raise CommandDenied("self-verification is forbidden")

    verification_id = db.execute(
        "SELECT randomblob(16)"
    ).fetchone()[0]
    db.execute(
        """INSERT INTO verification_records
           (verification_record_id, contribution_input_id, result, record_status,
            verified_by_participant_id, verified_by_user_id, verified_at,
            comment, supersedes_verification_id)
           VALUES (?, ?, ?, 'CURRENT', ?, ?, ?, NULL, NULL)""",
        (verification_id, contribution_input_id, result, actor_participant_id,
         actor_user_id, verified_at),
    )
    return verification_id


def create_acceptance(
    db, *, contribution_input_id, actor_participant_id, actor_user_id,
    decision, decided_at, permission_codes,
):
    _authorized(permission_codes, "acceptance.decide")
    if decision not in {"ACCEPTED", "REJECTED"}:
        raise CommandDenied("unsupported Acceptance decision")
    project_id, owner_participant_id = _input_owner(db, contribution_input_id)
    _actor_in_project(db, project_id, actor_participant_id, actor_user_id)
    if actor_participant_id == owner_participant_id:
        raise CommandDenied("self-acceptance is forbidden")

    acceptance_id = db.execute("SELECT randomblob(16)").fetchone()[0]
    db.execute(
        """INSERT INTO acceptances
           (acceptance_id, contribution_input_id, decision, record_status,
            decided_by_participant_id, decided_by_user_id, decided_at,
            comment, supersedes_acceptance_id, parameters_json)
           VALUES (?, ?, ?, 'CURRENT', ?, ?, ?, NULL, NULL, '{}')""",
        (acceptance_id, contribution_input_id, decision, actor_participant_id,
         actor_user_id, decided_at),
    )
    return acceptance_id


class ContributionReviewCommandTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace = bytes([1]) * 16
        self.project = bytes([2]) * 16
        self.owner_user = bytes([3]) * 16
        self.reviewer_user = bytes([4]) * 16
        self.other_project_user = bytes([5]) * 16
        self.owner = bytes([6]) * 16
        self.reviewer = bytes([7]) * 16
        self.other_project_participant = bytes([8]) * 16
        self.contribution_type = bytes([9]) * 16
        self.input_id = bytes([10]) * 16

        for user_id in (self.owner_user, self.reviewer_user, self.other_project_user):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user_id, "ACTIVE", T0),
            )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Workspace", "ACTIVE", T0),
        )
        self.db.execute(
            """INSERT INTO projects(project_id,workspace_id,name,description,status,created_at)
               VALUES(?,?,?,?,?,?)""",
            (self.project, self.workspace, "Project", None, "ACTIVE", T0),
        )
        for participant_id, user_id in (
            (self.owner, self.owner_user),
            (self.reviewer, self.reviewer_user),
        ):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,?,?,NULL)""",
                (participant_id, self.project, user_id, "ACTIVE", T0),
            )
        other_project = bytes([11]) * 16
        self.db.execute(
            """INSERT INTO projects(project_id,workspace_id,name,description,status,created_at)
               VALUES(?,?,?,?,?,?)""",
            (other_project, self.workspace, "Other project", None, "ACTIVE", T0),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,?,?,NULL)""",
            (self.other_project_participant, other_project, self.other_project_user, "ACTIVE", T0),
        )
        self.db.execute(
            """INSERT INTO contribution_types
               (contribution_type_id,code,name,description,status)
               VALUES(?,?,?,?,?)""",
            (self.contribution_type, "TEST", "Test contribution", None, "ACTIVE"),
        )
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,
                agreement_contribution_rule_id,contribution_type_id,input_kind,
                description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (self.input_id, self.project, self.owner, None, self.contribution_type,
             "TEST", "Test input", T0, T0, self.owner_user, "REGISTERED", "{}"),
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def test_verification_requires_exact_permission(self):
        with self.assertRaises(CommandDenied):
            create_verification(
                self.db, contribution_input_id=self.input_id,
                actor_participant_id=self.reviewer, actor_user_id=self.reviewer_user,
                result="VERIFIED", verified_at=T0, permission_codes=set(),
            )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM verification_records").fetchone()[0], 0)

    def test_verification_allows_other_active_project_participant(self):
        record_id = create_verification(
            self.db, contribution_input_id=self.input_id,
            actor_participant_id=self.reviewer, actor_user_id=self.reviewer_user,
            result="VERIFIED", verified_at=T0,
            permission_codes={"contribution_input.verify"},
        )
        row = self.db.execute(
            """SELECT result, verified_by_participant_id, verified_by_user_id
               FROM verification_records WHERE verification_record_id=?""",
            (record_id,),
        ).fetchone()
        self.assertEqual(row, ("VERIFIED", self.reviewer, self.reviewer_user))

    def test_verification_forbidden_for_input_owner_even_with_permission(self):
        with self.assertRaisesRegex(CommandDenied, "self-verification"):
            create_verification(
                self.db, contribution_input_id=self.input_id,
                actor_participant_id=self.owner, actor_user_id=self.owner_user,
                result="VERIFIED", verified_at=T0,
                permission_codes={"contribution_input.verify"},
            )

    def test_verification_rejects_participant_from_another_project(self):
        with self.assertRaisesRegex(CommandDenied, "active ProjectParticipant"):
            create_verification(
                self.db, contribution_input_id=self.input_id,
                actor_participant_id=self.other_project_participant,
                actor_user_id=self.other_project_user, result="VERIFIED",
                verified_at=T0, permission_codes={"contribution_input.verify"},
            )

    def test_acceptance_requires_exact_permission(self):
        with self.assertRaises(CommandDenied):
            create_acceptance(
                self.db, contribution_input_id=self.input_id,
                actor_participant_id=self.reviewer, actor_user_id=self.reviewer_user,
                decision="ACCEPTED", decided_at=T0, permission_codes=set(),
            )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances").fetchone()[0], 0)

    def test_acceptance_allows_other_active_project_participant(self):
        record_id = create_acceptance(
            self.db, contribution_input_id=self.input_id,
            actor_participant_id=self.reviewer, actor_user_id=self.reviewer_user,
            decision="ACCEPTED", decided_at=T0,
            permission_codes={"acceptance.decide"},
        )
        row = self.db.execute(
            """SELECT decision, decided_by_participant_id, decided_by_user_id
               FROM acceptances WHERE acceptance_id=?""",
            (record_id,),
        ).fetchone()
        self.assertEqual(row, ("ACCEPTED", self.reviewer, self.reviewer_user))

    def test_self_acceptance_forbidden_even_with_permission(self):
        with self.assertRaisesRegex(CommandDenied, "self-acceptance"):
            create_acceptance(
                self.db, contribution_input_id=self.input_id,
                actor_participant_id=self.owner, actor_user_id=self.owner_user,
                decision="ACCEPTED", decided_at=T0,
                permission_codes={"acceptance.decide"},
            )

    def test_acceptance_delegation_does_not_replace_permission(self):
        with self.assertRaises(CommandDenied):
            create_acceptance(
                self.db, contribution_input_id=self.input_id,
                actor_participant_id=self.reviewer, actor_user_id=self.reviewer_user,
                decision="ACCEPTED", decided_at=T0, permission_codes=set(),
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
