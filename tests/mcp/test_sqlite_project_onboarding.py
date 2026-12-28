"""SQLite end-to-end tests for Project invitation and first-claim onboarding."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver, SQLiteRoleAssignmentReader
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.command_layer.onboarding import SQLiteProjectOnboardingService
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal


ROOT = Path(__file__).resolve().parents[2]
NOW = "2026-12-21T12:00:00.000000Z"
EXPIRY = "2027-01-01T00:00:00.000000Z"


def uid(n: int) -> bytes:
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class SQLiteProjectOnboardingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "onboarding.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))

        self.founder = uid(1)
        self.admin = uid(2)
        self.existing_user = uid(3)
        self.mapped_user = uid(4)
        self.workspace = uid(10)
        self.project = uid(11)
        self.founder_participant = uid(20)
        self.admin_participant = uid(21)
        self.existing_participant = uid(22)

        self.db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            [(self.founder, NOW), (self.admin, NOW), (self.existing_user, NOW), (self.mapped_user, NOW)],
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Workspace", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO projects(project_id,workspace_id,name,status,created_at)
               VALUES(?,?,?,?,?)""",
            (self.project, self.workspace, "Project", "ACTIVE", NOW),
        )
        roles = [
            (uid(30), "FOUNDER", "Founder"),
            (uid(31), "PROJECT_ADMIN", "Project Admin"),
            (uid(32), "PROJECT_MANAGER", "Project Manager"),
            (uid(33), "CONTRIBUTOR", "Contributor"),
            (uid(34), "REVIEWER", "Reviewer"),
            (uid(35), "OBSERVER", "Observer"),
            (uid(36), "CONSULTANT", "Consultant"),
        ]
        self.role_ids = {code: role_id for role_id, code, _ in roles}
        self.db.executemany(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)", roles
        )
        self.db.executemany(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            [
                (self.founder_participant, self.project, self.founder, NOW),
                (self.admin_participant, self.project, self.admin, NOW),
                (self.existing_participant, self.project, self.existing_user, NOW),
            ],
        )
        self.db.executemany(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,assigned_by_user_id)
               VALUES(?,?,?,?,?)""",
            [
                (uid(40), self.founder_participant, self.role_ids["FOUNDER"], "2026-12-20T12:00:00.000000Z", self.founder),
                (uid(41), self.admin_participant, self.role_ids["PROJECT_ADMIN"], "2026-12-20T12:00:00.000000Z", self.founder),
                (uid(42), self.existing_participant, self.role_ids["CONTRIBUTOR"], "2026-12-20T12:00:00.000000Z", self.founder),
            ],
        )
        self.db.execute(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,'ACTIVE',?,?)""",
            (uid(50), "https://issuer.example", "existing-sub", self.mapped_user, NOW, self.founder),
        )
        self.db.commit()

        self.current_time = NOW
        self.counter = 100
        self.token_counter = 0
        def next_token():
            self.token_counter += 1
            return f"one-time-secret-token-{self.token_counter}"

        def next_id():
            self.counter += 1
            return uid(self.counter)

        self.service = SQLiteProjectOnboardingService(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            role_assignment_reader=SQLiteRoleAssignmentReader(
                ApprovedRolePermissionResolver(json.loads(
                    (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
                ))
            ),
            acl_manifest=json.loads(
                (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
            ),
            clock=lambda: self.current_time,
            id_factory=next_id,
            token_factory=next_token,
        )
        self.founder_actor = ActorContext(self.founder)
        self.admin_actor = ActorContext(self.admin)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def principal(self, subject, scopes=("clm:onboarding",), email=None, email_verified=False):
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://issuer.example", subject),
            frozenset(scopes), email=email, email_verified=email_verified,
        )

    def invite(self, role="CONTRIBUTOR", actor=None):
        return self.service.create_invitation(
            actor=actor or self.founder_actor,
            project_id=self.project,
            target_role_code=role,
            expires_at=EXPIRY,
        )

    def test_founder_can_issue_and_revoke_lower_role_invitation(self):
        invitation = self.invite()
        self.assertEqual(invitation["target_role_code"], "CONTRIBUTOR")
        self.assertEqual(invitation["token"], "one-time-secret-token-1")
        stored_hash = self.db.execute(
            "SELECT token_hash FROM project_invitations WHERE invitation_id=?",
            (invitation["invitation_id"],),
        ).fetchone()[0]
        self.assertEqual(stored_hash, hashlib.sha256(invitation["token"].encode()).digest())
        self.assertNotEqual(stored_hash, invitation["token"].encode())
        self.service.revoke_invitation(
            actor=self.founder_actor, project_id=self.project,
            invitation_id=invitation["invitation_id"],
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM project_invitations WHERE invitation_id=?",
                (invitation["invitation_id"],),
            ).fetchone()[0],
            "REVOKED",
        )

    def test_project_admin_cannot_invite_another_project_admin(self):
        with self.assertRaises(CommandError) as denied:
            self.invite(role="PROJECT_ADMIN", actor=self.admin_actor)
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_invitations").fetchone()[0], 0
        )

    def test_founder_can_invite_project_admin(self):
        invitation = self.invite(role="PROJECT_ADMIN")
        self.assertEqual(invitation["target_role_code"], "PROJECT_ADMIN")

    def test_new_identity_claim_creates_pending_request_until_founder_approval(self):
        invitation = self.invite()
        result = self.service.claim_invitation(
            principal=self.principal("new-subject"),
            invitation_token=invitation["token"],
        )
        self.assertTrue(result["created_user"])
        self.assertEqual(result["status"], "PENDING")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_participants WHERE user_id=?",
                            (result["user_id"],)).fetchone()[0],
            0,
        )
        self.service.review_join_request(
            actor=self.founder_actor, project_id=self.project,
            join_request_id=result["join_request_id"], decision="APPROVE",
            reason="Founder approved",
        )
        self.assertEqual(
            self.db.execute("SELECT status FROM project_participants WHERE user_id=?",
                            (result["user_id"],)).fetchone()[0],
            "ACTIVE",
        )

    def test_rejoining_user_reactivates_existing_participant_and_preserves_role_history(self):
        # Establish an external identity mapping for the existing project member.
        self.db.execute(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,'ACTIVE',?,?)""",
            (uid(51), "https://issuer.example", "returning-member", self.existing_user, NOW, self.founder),
        )
        self.db.commit()
        original_participant_id = self.existing_participant

        self.service.remove_participant(
            actor=self.founder_actor, project_id=self.project,
            participant_id=original_participant_id,
        )
        left_state = self.db.execute(
            "SELECT status,left_at FROM project_participants WHERE project_participant_id=?",
            (original_participant_id,),
        ).fetchone()
        self.assertEqual(left_state[0], "LEFT")
        self.assertIsNotNone(left_state[1])
        invitation = self.invite()
        claim = self.service.claim_invitation(
            principal=self.principal("returning-member"),
            invitation_token=invitation["token"],
        )
        approved = self.service.review_join_request(
            actor=self.founder_actor, project_id=self.project,
            join_request_id=claim["join_request_id"], decision="APPROVE",
            reason="Reactivation approved",
        )
        self.assertEqual(approved["project_participant_id"], original_participant_id)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM project_participants WHERE project_id=? AND user_id=?",
                (self.project, self.existing_user),
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status,left_at FROM project_participants WHERE project_participant_id=?",
                (original_participant_id,),
            ).fetchone(),
            ("ACTIVE", None),
        )
        role_rows = self.db.execute(
            """SELECT pr.code,pra.valid_to FROM project_role_assignments pra
                 JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                WHERE pra.project_participant_id=? ORDER BY (pra.valid_to IS NULL),pra.valid_from,pr.code""",
            (original_participant_id,),
        ).fetchall()
        self.assertEqual(len(role_rows), 2)
        self.assertEqual(role_rows[0][0], "CONTRIBUTOR")
        self.assertIsNotNone(role_rows[0][1])
        self.assertEqual(role_rows[1], ("CONTRIBUTOR", None))

    def test_project_user_participant_identity_is_unique(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,'ACTIVE',?,NULL)""",
                (uid(99), self.project, self.existing_user, NOW),
            )

    def test_founder_can_reject_join_request_without_granting_project_access(self):
        invitation = self.invite()
        claim = self.service.claim_invitation(
            principal=self.principal("rejected-applicant"),
            invitation_token=invitation["token"],
        )
        self.service.review_join_request(
            actor=self.founder_actor, project_id=self.project,
            join_request_id=claim["join_request_id"], decision="REJECT",
            reason="Founder declined the request",
        )
        self.assertEqual(
            self.db.execute("SELECT status FROM project_join_requests WHERE join_request_id=?",
                            (claim["join_request_id"],)).fetchone()[0],
            "REJECTED",
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_participants WHERE user_id=?",
                            (claim["user_id"],)).fetchone()[0],
            0,
        )

    def test_project_admin_cannot_approve_join_request(self):
        invitation = self.invite()
        claim = self.service.claim_invitation(
            principal=self.principal("admin-cannot-approve"),
            invitation_token=invitation["token"],
        )
        with self.assertRaises(CommandError) as denied:
            self.service.review_join_request(
                actor=self.admin_actor, project_id=self.project,
                join_request_id=claim["join_request_id"], decision="APPROVE",
                reason="Must be Founder only",
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertEqual(
            self.db.execute("SELECT status FROM project_join_requests WHERE join_request_id=?",
                            (claim["join_request_id"],)).fetchone()[0],
            "PENDING",
        )

    def test_personal_invitation_requires_verified_matching_email(self):
        invitation = self.service.create_invitation(
            actor=self.founder_actor, project_id=self.project,
            target_role_code="CONTRIBUTOR", expires_at=EXPIRY,
            invitation_type="PERSONAL", target_email="Person@Example.com",
        )
        stored_salt, stored_hash = self.db.execute(
            "SELECT target_email_salt,target_email_hash FROM project_invitations WHERE invitation_id=?",
            (invitation["invitation_id"],),
        ).fetchone()
        self.assertEqual(len(stored_salt), 16)
        self.assertEqual(len(stored_hash), 32)
        self.assertNotIn(b"Person@Example.com", stored_salt + stored_hash)

        # A matching address is not enough: the trusted provider must assert verification.
        with self.assertRaises(CommandError) as unverified:
            self.service.claim_invitation(
                principal=self.principal("unverified-email", email="person@example.com", email_verified=False),
                invitation_token=invitation["token"],
            )
        self.assertEqual(unverified.exception.code, "FORBIDDEN")

        with self.assertRaises(CommandError) as mismatch:
            self.service.claim_invitation(
                principal=self.principal("wrong-email", email="other@example.com", email_verified=True),
                invitation_token=invitation["token"],
            )
        self.assertEqual(mismatch.exception.code, "FORBIDDEN")

        result = self.service.claim_invitation(
            principal=self.principal("matching-email", email="PERSON@example.com", email_verified=True),
            invitation_token=invitation["token"],
        )
        self.assertEqual(result["status"], "PENDING")
        self.assertEqual(
            self.db.execute(
                "SELECT status,claimed_by_user_id FROM project_invitations WHERE invitation_id=?",
                (invitation["invitation_id"],),
            ).fetchone(),
            ("CLAIMED", result["user_id"]),
        )
        with self.assertRaises(CommandError) as replay:
            self.service.claim_invitation(
                principal=self.principal("matching-email", email="person@example.com", email_verified=True),
                invitation_token=invitation["token"],
            )
        self.assertEqual(replay.exception.code, "STATE_CONFLICT")

    def test_existing_identity_claim_reuses_user_without_creating_duplicate(self):
        invitation = self.invite()
        result = self.service.claim_invitation(
            principal=self.principal("existing-sub"),
            invitation_token=invitation["token"],
        )
        self.assertFalse(result["created_user"])
        self.assertEqual(result["user_id"], self.mapped_user)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 4
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM external_identity_mappings WHERE subject='existing-sub'"
            ).fetchone()[0],
            1,
        )

    def test_public_invitation_replay_by_same_identity_does_not_duplicate_request(self):
        invitation = self.invite()
        principal = self.principal("one-time-sub")
        self.service.claim_invitation(principal=principal, invitation_token=invitation["token"])
        with self.assertRaises(CommandError) as denied:
            self.service.claim_invitation(principal=principal, invitation_token=invitation["token"])
        self.assertEqual(denied.exception.code, "STATE_CONFLICT")
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM project_join_requests WHERE user_id=(SELECT user_id FROM external_identity_mappings WHERE subject='one-time-sub')"
            ).fetchone()[0],
            1,
        )

    def test_missing_onboarding_scope_and_unverified_principal_are_rejected(self):
        invitation = self.invite()
        with self.assertRaises(CommandError):
            self.service.claim_invitation(
                principal=self.principal("scope-less", scopes=("clm:mcp",)),
                invitation_token=invitation["token"],
            )
        with self.assertRaises(CommandError):
            self.service.claim_invitation(principal=object(), invitation_token=invitation["token"])
        self.assertEqual(
            self.db.execute("SELECT status FROM project_invitations").fetchone()[0], "PENDING"
        )


    def test_project_manager_cannot_create_invitation(self):
        self.db.execute(
            "UPDATE project_role_assignments SET project_role_id=? WHERE role_assignment_id=?",
            (self.role_ids["PROJECT_MANAGER"], uid(42)),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as denied:
            self.invite(actor=ActorContext(self.existing_user))
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_founder_can_revoke_project_admin_role(self):
        self.service.revoke_role(
            actor=self.founder_actor, project_id=self.project,
            participant_id=self.admin_participant, target_role_code="PROJECT_ADMIN",
        )
        self.assertEqual(
            self.db.execute(
                "SELECT valid_to FROM project_role_assignments WHERE role_assignment_id=?",
                (uid(41),),
            ).fetchone()[0],
            NOW,
        )

    def test_project_admin_cannot_assign_project_admin_but_founder_can(self):
        with self.assertRaises(CommandError) as denied:
            self.service.assign_role(
                actor=self.admin_actor, project_id=self.project,
                participant_id=self.existing_participant, target_role_code="PROJECT_ADMIN",
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        result = self.service.assign_role(
            actor=self.founder_actor, project_id=self.project,
            participant_id=self.existing_participant, target_role_code="PROJECT_ADMIN",
        )
        self.assertIn("role_assignment_id", result)

    def test_project_admin_cannot_revoke_project_admin_role(self):
        with self.assertRaises(CommandError) as denied:
            self.service.revoke_role(
                actor=self.admin_actor, project_id=self.project,
                participant_id=self.admin_participant, target_role_code="PROJECT_ADMIN",
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_project_admin_cannot_remove_another_project_admin_but_founder_can(self):
        with self.assertRaises(CommandError) as denied:
            self.service.remove_participant(
                actor=self.admin_actor, project_id=self.project,
                participant_id=self.admin_participant,
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.service.remove_participant(
            actor=self.founder_actor, project_id=self.project,
            participant_id=self.admin_participant,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM project_participants WHERE project_participant_id=?",
                (self.admin_participant,),
            ).fetchone()[0],
            "LEFT",
        )

    def test_expired_invitation_cannot_be_claimed(self):
        invitation = self.invite()
        self.current_time = "2027-01-02T00:00:00.000000Z"
        with self.assertRaises(CommandError) as denied:
            self.service.claim_invitation(
                principal=self.principal("expired-sub"),
                invitation_token=invitation["token"],
            )
        self.assertEqual(denied.exception.code, "STATE_CONFLICT")
        self.assertEqual(
            self.db.execute("SELECT status FROM project_invitations").fetchone()[0],
            "PENDING",
        )

    def test_project_admin_can_remove_contributor_but_not_founder(self):
        self.service.remove_participant(
            actor=self.admin_actor, project_id=self.project,
            participant_id=self.existing_participant,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM project_participants WHERE project_participant_id=?",
                (self.existing_participant,),
            ).fetchone()[0],
            "LEFT",
        )
        with self.assertRaises(CommandError) as denied:
            self.service.remove_participant(
                actor=self.admin_actor, project_id=self.project,
                participant_id=self.founder_participant,
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE action_code='PROJECT_PARTICIPANT_REMOVED'"
            ).fetchone()[0],
            1,
        )



    def test_revoked_invitation_cannot_be_claimed(self):
        invitation = self.invite()
        self.service.revoke_invitation(
            actor=self.founder_actor, project_id=self.project,
            invitation_id=invitation["invitation_id"],
        )
        with self.assertRaises(CommandError) as denied:
            self.service.claim_invitation(
                principal=self.principal("revoked-sub"),
                invitation_token=invitation["token"],
            )
        self.assertEqual(denied.exception.code, "STATE_CONFLICT")
        self.assertEqual(
            self.db.execute(
                "SELECT status FROM project_invitations WHERE invitation_id=?",
                (invitation["invitation_id"],),
            ).fetchone()[0], "REVOKED",
        )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 4)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM external_identity_mappings WHERE subject='revoked-sub'"
            ).fetchone()[0], 0,
        )

    def test_claim_failure_during_audit_rolls_back_every_onboarding_write(self):
        invitation = self.invite()
        self.db.execute(
            """CREATE TRIGGER reject_onboarding_claim_audit
               BEFORE INSERT ON audit_events
               WHEN NEW.action_code='PROJECT_JOIN_REQUEST_SUBMITTED'
               BEGIN SELECT RAISE(ABORT, 'injected onboarding audit failure'); END"""
        )
        self.db.commit()
        with self.assertRaises(sqlite3.IntegrityError):
            self.service.claim_invitation(
                principal=self.principal("rollback-sub"),
                invitation_token=invitation["token"],
            )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 4)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM external_identity_mappings WHERE subject='rollback-sub'"
            ).fetchone()[0], 0,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_participants WHERE project_id=?",
                            (self.project,)).fetchone()[0], 3,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_role_assignments").fetchone()[0], 3
        )
        self.assertEqual(
            self.db.execute(
                "SELECT status,claimed_by_user_id FROM project_invitations WHERE invitation_id=?",
                (invitation["invitation_id"],),
            ).fetchone(), ("PENDING", None),
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE action_code='PROJECT_JOIN_REQUEST_SUBMITTED'"
            ).fetchone()[0], 0,
        )

    def test_two_independent_connections_can_claim_same_public_invitation(self):
        import threading
        from concurrent.futures import ThreadPoolExecutor
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory

        invitation = self.invite()
        database_path = Path(self.temp.name) / "onboarding.sqlite"
        counter_lock = threading.Lock()
        counter = [1000]

        def next_id():
            with counter_lock:
                counter[0] += 1
                return uid(counter[0])

        def claim_racer(subject, gate):
            connection = sqlite3.connect(database_path, timeout=10)
            try:
                service = SQLiteProjectOnboardingService(
                    unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: connection),
                    role_assignment_reader=self.service._role_reader,
                    acl_manifest=self.service._manifest,
                    clock=lambda: self.current_time,
                    id_factory=next_id,
                    token_factory=lambda: "unused",
                )
                gate.wait(timeout=5)
                try:
                    result = service.claim_invitation(
                        principal=self.principal(subject), invitation_token=invitation["token"],
                    )
                    return ("SUCCESS", result)
                except CommandError as error:
                    return (error.code, None)
            finally:
                connection.close()

        gate = threading.Barrier(2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [
                pool.submit(claim_racer, "race-subject-a", gate),
                pool.submit(claim_racer, "race-subject-b", gate),
            ]
            outcomes = [future.result(timeout=15) for future in futures]

        self.assertEqual(sum(status == "SUCCESS" for status, _ in outcomes), 2, outcomes)
        self.assertEqual(sum(result is not None for _, result in outcomes), 2)
        self.assertEqual(
            self.db.execute("SELECT status FROM project_invitations WHERE invitation_id=?",
                            (invitation["invitation_id"],)).fetchone()[0],
            "PENDING",
        )
        self.assertEqual(
            self.db.execute("""SELECT COUNT(*) FROM external_identity_mappings
                WHERE subject IN ('race-subject-a','race-subject-b')""").fetchone()[0],
            2,
        )
        self.assertEqual(
            self.db.execute("""SELECT COUNT(*) FROM project_join_requests
                WHERE project_id=? AND user_id IN
                  (SELECT user_id FROM external_identity_mappings
                   WHERE subject IN ('race-subject-a','race-subject-b'))""",
                (self.project,)).fetchone()[0],
            2,
        )
        self.assertEqual(
            self.db.execute("""SELECT COUNT(*) FROM project_participants
                WHERE project_id=? AND user_id IN
                  (SELECT user_id FROM external_identity_mappings
                   WHERE subject IN ('race-subject-a','race-subject-b'))""",
                (self.project,)).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("""SELECT COUNT(*) FROM audit_events
                WHERE action_code='PROJECT_JOIN_REQUEST_SUBMITTED' AND project_id=?""",
                (self.project,)).fetchone()[0],
            2,
        )


if __name__ == "__main__":
    unittest.main()
