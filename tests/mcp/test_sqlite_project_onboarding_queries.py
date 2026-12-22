"""SQLite read-only query contracts for Project onboarding lists and details."""
from __future__ import annotations

import json
import sqlite3
import unittest
import uuid
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.onboarding_queries import SQLiteProjectOnboardingQueries
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver
from tools.command_layer.query import QueryRequest
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tests.mcp.test_sqlite_project_onboarding import SQLiteProjectOnboardingTests, uid


ROOT = Path(__file__).resolve().parents[2]


class SQLiteProjectOnboardingQueryTests(unittest.TestCase):
    def setUp(self):
        self.fixture = SQLiteProjectOnboardingTests()
        self.fixture.setUp()
        self.project = self.fixture.project
        self.founder = ActorContext(self.fixture.founder)
        self.admin = ActorContext(self.fixture.admin)
        self.contributor = ActorContext(self.fixture.existing_user)
        self.sessions = SQLiteReadOnlySessionFactory(
            Path(self.fixture.temp.name) / "onboarding.sqlite"
        )
        manifest = json.loads(
            (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
        )
        self.queries = SQLiteProjectOnboardingQueries(
            session_factory=self.sessions,
            acl_resolver=ApprovedRolePermissionResolver(manifest),
            clock=lambda: self.fixture.current_time,
        ).build_endpoint()

    def tearDown(self):
        self.fixture.tearDown()

    def request(self, name, filters=None, project_id=None):
        return QueryRequest(name, project_id or self.project, filters or {})

    def test_founder_can_list_pending_invitations_without_secret_material(self):
        first = self.fixture.invite()
        self.fixture.current_time = "2026-12-22T12:00:00.000000Z"
        second = self.fixture.invite()
        result = self.queries.handle(
            self.request(
                SQLiteProjectOnboardingQueries.INVITATION_LIST,
                {"status": "PENDING", "limit": 1},
            ),
            self.founder,
        )
        self.assertEqual(result.data["limit"], 1)
        self.assertEqual(result.data["offset"], 0)
        self.assertTrue(result.data["has_more"])
        self.assertEqual(len(result.data["items"]), 1)
        item = result.data["items"][0]
        self.assertEqual(item["invitation_id"], second["invitation_id"])
        self.assertNotIn("token", item)
        self.assertNotIn("token_hash", item)
        self.assertNotIn(first["token"], repr(result.data))
        self.assertNotIn(second["token"], repr(result.data))

    def test_project_admin_can_read_invitation_details_and_participant_roles(self):
        invitation = self.fixture.invite()
        detail = self.queries.handle(
            self.request(
                SQLiteProjectOnboardingQueries.INVITATION_GET,
                {"invitation_id": str(uuid.UUID(bytes=invitation["invitation_id"]))},
            ),
            self.admin,
        )
        self.assertEqual(detail.data["invitation"]["status"], "PENDING")
        self.assertEqual(detail.data["invitation"]["target_role_code"], "CONTRIBUTOR")
        participants = self.queries.handle(
            self.request(SQLiteProjectOnboardingQueries.PARTICIPANT_LIST),
            self.admin,
        )
        self.assertEqual(len(participants.data["items"]), 3)
        existing = next(
            row for row in participants.data["items"]
            if row["project_participant_id"] == self.fixture.existing_participant
        )
        self.assertEqual(existing["active_role_codes"], ["CONTRIBUTOR"])
        self.assertNotIn("issuer", repr(participants.data))
        self.assertNotIn("subject", repr(participants.data))

    def test_project_view_acl_denies_contributor_and_cross_project_reads(self):
        with self.assertRaises(CommandError) as denied:
            self.queries.handle(
                self.request(SQLiteProjectOnboardingQueries.INVITATION_LIST),
                self.contributor,
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        with self.assertRaises(CommandError) as cross_project:
            self.queries.handle(
                self.request(
                    SQLiteProjectOnboardingQueries.PARTICIPANT_LIST,
                    project_id=self.fixture.workspace,
                ),
                self.admin,
            )
        self.assertEqual(cross_project.exception.code, "FORBIDDEN")

    def test_invitation_detail_is_project_scoped(self):
        invitation = self.fixture.invite()
        other_project_id = uid(12)
        with self.assertRaises(CommandError) as missing:
            self.queries.handle(
                self.request(
                    SQLiteProjectOnboardingQueries.INVITATION_GET,
                    {"invitation_id": str(__import__("uuid").UUID(bytes=invitation["invitation_id"]))},
                    project_id=other_project_id,
                ),
                self.founder,
            )
        self.assertEqual(missing.exception.code, "FORBIDDEN")

    def test_participant_list_supports_role_filter_and_pagination(self):
        invitation = self.fixture.invite()
        self.fixture.service.claim_invitation(
            principal=self.fixture.principal("second-contributor"),
            invitation_token=invitation["token"],
        )
        result = self.queries.handle(
            self.request(
                SQLiteProjectOnboardingQueries.PARTICIPANT_LIST,
                {"role_code": "CONTRIBUTOR", "limit": 1, "offset": 0},
            ),
            self.founder,
        )
        self.assertEqual(len(result.data["items"]), 1)
        self.assertTrue(result.data["has_more"])
        self.assertEqual(result.data["items"][0]["active_role_codes"], ["CONTRIBUTOR"])

    def test_invalid_filters_are_rejected(self):
        with self.assertRaises(CommandError) as invalid_status:
            self.queries.handle(
                self.request(
                    SQLiteProjectOnboardingQueries.INVITATION_LIST,
                    {"status": "UNKNOWN"},
                ),
                self.founder,
            )
        self.assertEqual(invalid_status.exception.code, "INVALID_REQUEST")
        with self.assertRaises(CommandError) as invalid_uuid:
            self.queries.handle(
                self.request(
                    SQLiteProjectOnboardingQueries.INVITATION_GET,
                    {"invitation_id": "not-a-uuid"},
                ),
                self.founder,
            )
        self.assertEqual(invalid_uuid.exception.code, "INVALID_REQUEST")

    def test_read_session_rejects_mutating_sql(self):
        with self.sessions.open() as session:
            with self.assertRaises(CommandError) as denied:
                session.fetch_one(
                    "UPDATE project_invitations SET status='REVOKED'"
                )
        self.assertEqual(denied.exception.code, "FORBIDDEN")


    def test_candidate_and_onboarding_case_read_models_are_project_scoped(self):
        candidate_id, case_id = uid(900), uid(901)
        self.fixture.db.execute(
            """INSERT INTO project_candidates
               (candidate_id,project_id,display_label,contact_reference,status,
                linked_user_id,created_by_user_id,created_at,linked_at)
               VALUES(?,?,?,'contact-ref','OPEN',NULL,?,?,NULL)""",
            (candidate_id,self.project,"Candidate A",self.fixture.founder,self.fixture.current_time),
        )
        self.fixture.db.execute(
            """INSERT INTO onboarding_cases
               (onboarding_case_id,project_id,candidate_id,agreement_id,current_version_id,
                status,expires_at,initiated_by_user_id,created_at,updated_at,terminal_reason)
               VALUES(?,?,?,NULL,NULL,'NEGOTIATING',NULL,?,?,?,NULL)""",
            (case_id,self.project,candidate_id,self.fixture.founder,
             self.fixture.current_time,self.fixture.current_time),
        )
        self.fixture.db.execute(
            """INSERT INTO onboarding_case_events
               (onboarding_case_event_id,project_id,onboarding_case_id,from_status,to_status,
                event_type,actor_user_id,occurred_at,reason,payload_json)
               VALUES(?,?,?,'OPEN','NEGOTIATING','TERMS_DISCUSSION',?,?,NULL,'{}')""",
            (uid(902),self.project,case_id,self.fixture.founder,self.fixture.current_time),
        )
        self.fixture.db.commit()
        candidates = self.queries.handle(
            self.request(SQLiteProjectOnboardingQueries.CANDIDATE_LIST), self.founder,
        )
        self.assertEqual(candidates.data["items"][0]["candidate_id"], candidate_id.hex())
        cases = self.queries.handle(
            self.request(SQLiteProjectOnboardingQueries.CASE_LIST, {"status":"NEGOTIATING"}),
            self.founder,
        )
        self.assertEqual(cases.data["items"][0]["onboarding_case_id"], case_id.hex())
        detail = self.queries.handle(
            self.request(SQLiteProjectOnboardingQueries.CASE_GET, {
                "onboarding_case_id": str(uuid.UUID(bytes=case_id)),
            }), self.founder,
        )
        self.assertEqual(detail.data["case"]["events"][0]["event_type"], "TERMS_DISCUSSION")

    def test_agreement_read_model_rejects_confirmation_for_foreign_agreement_party(self):
        agreement_a, version_a, party_a = uid(920), uid(921), uid(922)
        agreement_b, party_b = uid(923), uid(924)
        project_b, participant_b = uid(925), uid(926)
        self.fixture.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (project_b, self.fixture.workspace, "Foreign agreement project", self.fixture.current_time),
        )
        self.fixture.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (participant_b, project_b, self.fixture.existing_user, self.fixture.current_time),
        )
        for agreement_id, project_id in ((agreement_a, self.project), (agreement_b, project_b)):
            self.fixture.db.execute(
                """INSERT INTO agreements
                   (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
                   VALUES(?,?,?,'ACTIVE',?,?)""",
                (agreement_id, project_id, "SERVICE", self.fixture.current_time, self.fixture.founder),
            )
        self.fixture.db.execute(
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,'FOUNDER')""",
            (party_a, self.project, agreement_a, self.fixture.founder_participant),
        )
        self.fixture.db.execute(
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,'FOUNDER')""",
            (party_b, project_b, agreement_b, participant_b),
        )
        self.fixture.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'ACTIVE','2026-12-21','Terms','{}',?,?)""",
            (version_a, agreement_a, self.fixture.current_time, self.fixture.founder),
        )
        # The individual foreign keys permit a confirmation to combine a
        # Project-A AgreementVersion with a Project-B AgreementParty.
        self.fixture.db.execute(
            """INSERT INTO agreement_version_confirmations
               (agreement_version_id,agreement_party_id,party_role,raw_text_hash,
                parameterized_text_hash,confirmed_by_user_id,confirmed_at)
               VALUES(?,?,'FOUNDER',?,?,?,?)""",
            (version_a, party_b, b"r" * 32, b"p" * 32,
             self.fixture.founder, self.fixture.current_time),
        )
        self.fixture.db.commit()

        # The canonical SQLite schema has a trigger that rejects this
        # cross-Agreement confirmation at write time. Keep this regression
        # test at the physical boundary; the query handler also validates
        # ownership defensively for databases without that trigger.
        with self.assertRaises(sqlite3.IntegrityError) as failure:
            self.fixture.db.execute(
                """INSERT INTO agreement_version_confirmations
                   (agreement_version_id,agreement_party_id,party_role,raw_text_hash,
                    parameterized_text_hash,confirmed_by_user_id,confirmed_at)
                   VALUES(?,?,'FOUNDER',?,?,?,?)""",
                (version_a, party_b, b"r" * 32, b"p" * 32,
                 self.fixture.founder, self.fixture.current_time),
            )
        self.assertIn("matching agreement party", str(failure.exception))
        self.fixture.db.rollback()
        detail = self.queries.handle(
            self.request(SQLiteProjectOnboardingQueries.AGREEMENT_GET, {
                "agreement_id": str(uuid.UUID(bytes=agreement_a)),
            }),
            self.founder,
        )
        self.assertEqual(detail.data["agreement"]["versions"][0]["confirmations"], ())

    def test_agreement_read_model_returns_versions_and_party_roles(self):
        agreement_id, version_id = uid(910), uid(911)
        self.fixture.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (agreement_id,self.project,"SERVICE",self.fixture.current_time,self.fixture.founder),
        )
        self.fixture.db.execute(
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,'FOUNDER')""",
            (uid(912),self.project,agreement_id,self.fixture.founder_participant),
        )
        self.fixture.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'ACTIVE','2026-12-21',NULL,'Terms','{}',?,?)""",
            (version_id,agreement_id,self.fixture.current_time,self.fixture.founder),
        )
        self.fixture.db.commit()
        listed = self.queries.handle(
            self.request(SQLiteProjectOnboardingQueries.AGREEMENT_LIST), self.founder,
        )
        self.assertEqual(listed.data["items"][0]["agreement_id"], agreement_id.hex())
        detail = self.queries.handle(
            self.request(SQLiteProjectOnboardingQueries.AGREEMENT_GET, {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
            }), self.founder,
        )
        self.assertEqual(detail.data["agreement"]["versions"][0]["version_no"], 1)
        self.assertEqual(detail.data["agreement"]["parties"][0]["party_role"], "FOUNDER")


if __name__ == "__main__":
    unittest.main()
