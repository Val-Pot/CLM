"""SQLite read-only query contracts for Project onboarding lists and details."""
from __future__ import annotations

import json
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


if __name__ == "__main__":
    unittest.main()
