"""Full SQLite Project onboarding lifecycle through real command, claim HTTP, and QueryEndpoint boundaries."""
from __future__ import annotations

import json
import sqlite3
import unittest
import uuid
from pathlib import Path

import httpx2
from mcp.server import MCPServer

from tools.command_layer.core import CommandError
from tools.command_layer.onboarding_queries import SQLiteProjectOnboardingQueries
from tools.command_layer.query import QueryRequest
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.runtime import create_authenticated_streamable_http_app
from tests.mcp.test_sqlite_project_onboarding import SQLiteProjectOnboardingTests


ROOT = Path(__file__).resolve().parents[2]
T0 = "2026-12-21T12:00:00.000000Z"


class OnboardingE2EVerifier:
    """Deterministic verifier double; VerifiedPrincipal remains verifier-owned."""

    def verify(self, token):
        if token == "new-member-token":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "e2e-new-member"),
                frozenset({"clm:onboarding"}),
            )
        return None


class RejectAllOrdinaryIdentityResolver:
    def resolve(self, identity):
        raise CommandError("FORBIDDEN", "ordinary login must not provision an unmapped identity")


class SQLiteProjectOnboardingE2ETests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = SQLiteProjectOnboardingTests()
        self.fixture.setUp()
        self.db = self.fixture.db
        self.service = self.fixture.service
        self.project = self.fixture.project
        self.founder = self.fixture.founder_actor
        self.admin = self.fixture.admin_actor
        self.new_user = None
        self.new_participant = None

        manifest = json.loads(
            (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
        )
        queries = SQLiteProjectOnboardingQueries(
            session_factory=SQLiteReadOnlySessionFactory(
                Path(self.fixture.temp.name) / "onboarding.sqlite"
            ),
            acl_resolver=ApprovedRolePermissionResolver(manifest),
            clock=lambda: self.fixture.current_time,
        )
        self.query_endpoint = queries.build_endpoint()

        self.app = create_authenticated_streamable_http_app(
            token_verifier=OnboardingE2EVerifier(),
            identity_resolver=RejectAllOrdinaryIdentityResolver(),
            server=MCPServer("CLM Project onboarding E2E"),
            onboarding_service=self.service,
        )
        self.client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://testserver",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.fixture.tearDown()

    def advance(self, second: int):
        self.fixture.current_time = f"2026-12-21T12:00:{second:02d}.000000Z"

    def query(self, name, actor, filters=None):
        return self.query_endpoint.handle(
            QueryRequest(name, self.project, filters or {}), actor
        ).data

    def invitation(self, invitation_id, actor):
        return self.query(
            SQLiteProjectOnboardingQueries.INVITATION_GET,
            actor,
            {"invitation_id": str(uuid.UUID(bytes=invitation_id))},
        )["invitation"]

    def participant(self, participant_id, actor):
        rows = self.query(
            SQLiteProjectOnboardingQueries.PARTICIPANT_LIST, actor
        )["items"]
        return next(row for row in rows if row["project_participant_id"] == participant_id)

    def assert_audit(self, action, actor_id, object_type):
        row = self.db.execute(
            """SELECT actor_user_id,object_type,result
                 FROM audit_events WHERE action_code=?
                 ORDER BY occurred_at DESC,audit_event_id DESC LIMIT 1""",
            (action,),
        ).fetchone()
        self.assertIsNotNone(row, action)
        self.assertEqual(bytes(row[0]), actor_id)
        self.assertEqual(row[1], object_type)
        self.assertEqual(row[2], "SUCCESS")

    async def test_founder_invite_claim_admin_read_role_change_revoke_invite_and_admin_revoke(self):
        # 1. Founder issues a one-time Contributor invitation.
        invite = self.service.create_invitation(
            actor=self.founder,
            project_id=self.project,
            target_role_code="CONTRIBUTOR",
            expires_at="2027-01-01T00:00:00.000000Z",
        )
        invitation_id = invite["invitation_id"]
        token = invite["token"]
        stored_hash = self.db.execute(
            "SELECT token_hash FROM project_invitations WHERE invitation_id=?",
            (invitation_id,),
        ).fetchone()[0]
        self.assertEqual(len(stored_hash), 32)
        self.assertNotEqual(stored_hash, token.encode("utf-8"))
        self.assertEqual(self.invitation(invitation_id, self.founder)["status"], "PENDING")
        self.assert_audit("PROJECT_INVITATION_CREATED", self.fixture.founder, "PROJECT_INVITATION")

        # 2. The unmapped identity claims through the actual composed ASGI route.
        response = await self.client.post(
            "/onboarding/claim",
            headers={"Authorization": "Bearer new-member-token"},
            json={"invitation_token": token},
        )
        self.assertEqual(response.status_code, 202, response.text)
        claim = response.json()
        self.new_user = uuid.UUID(claim["user_id"]).bytes
        self.join_request_id = uuid.UUID(claim["join_request_id"]).bytes
        self.assertTrue(claim["created_user"])
        self.assertEqual(claim["role_code"], "CONTRIBUTOR")
        self.assertEqual(claim["status"], "PENDING")
        self.assertEqual(
            self.db.execute("SELECT status FROM project_invitations WHERE invitation_id=?",
                            (invitation_id,)).fetchone()[0],
            "PENDING",
        )
        self.assertEqual(
            self.db.execute(
                "SELECT issuer,subject,status FROM external_identity_mappings WHERE user_id=?",
                (self.new_user,),
            ).fetchone(),
            ("https://issuer.example", "e2e-new-member", "ACTIVE"),
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_participants WHERE user_id=?",
                            (self.new_user,)).fetchone()[0],
            0,
        )
        self.assertEqual(self.invitation(invitation_id, self.admin)["status"], "PENDING")
        self.assert_audit("PROJECT_JOIN_REQUEST_SUBMITTED", self.new_user, "PROJECT_JOIN_REQUEST")
        self.advance(1)
        approved = self.service.review_join_request(
            actor=self.founder, project_id=self.project,
            join_request_id=self.join_request_id, decision="APPROVE",
            reason="Founder approved after review",
        )
        self.new_participant = approved["project_participant_id"]
        self.assertEqual(
            self.db.execute("SELECT status FROM project_participants WHERE project_participant_id=?",
                            (self.new_participant,)).fetchone()[0],
            "ACTIVE",
        )
        self.assert_audit("PROJECT_JOIN_REQUEST_APPROVED", self.fixture.founder, "PROJECT_JOIN_REQUEST")

        # 3. Project Admin sees the new member via the real read-only QueryEndpoint.
        listed = self.query(SQLiteProjectOnboardingQueries.PARTICIPANT_LIST, self.admin)
        visible = next(
            row for row in listed["items"]
            if row["project_participant_id"] == self.new_participant
        )
        self.assertEqual(visible["user_id"], self.new_user)
        self.assertEqual(visible["active_role_codes"], ["CONTRIBUTOR"])
        self.assertNotIn("issuer", repr(listed))
        self.assertNotIn("subject", repr(listed))
        self.assertNotIn(token, repr(listed))

        # 4. Admin adds REVIEWER, then revokes the initial Contributor role.
        self.advance(1)
        self.service.assign_role(
            actor=self.admin, project_id=self.project,
            participant_id=self.new_participant, target_role_code="REVIEWER",
        )
        self.assert_audit("PROJECT_ROLE_ASSIGNED", self.fixture.admin, "PROJECT_ROLE_ASSIGNMENT")
        self.assertEqual(
            self.participant(self.new_participant, self.admin)["active_role_codes"],
            ["CONTRIBUTOR", "REVIEWER"],
        )

        self.advance(2)
        self.service.revoke_role(
            actor=self.admin, project_id=self.project,
            participant_id=self.new_participant, target_role_code="CONTRIBUTOR",
        )
        self.assert_audit("PROJECT_ROLE_REVOKED", self.fixture.admin, "PROJECT_ROLE_ASSIGNMENT")
        self.assertEqual(
            self.participant(self.new_participant, self.admin)["active_role_codes"],
            ["REVIEWER"],
        )

        # 5. Founder issues and revokes a separate lower-role invitation.
        self.advance(3)
        second = self.service.create_invitation(
            actor=self.founder, project_id=self.project,
            target_role_code="OBSERVER",
            expires_at="2027-01-01T00:00:00.000000Z",
        )
        self.assert_audit("PROJECT_INVITATION_CREATED", self.fixture.founder, "PROJECT_INVITATION")
        self.assertEqual(self.invitation(second["invitation_id"], self.admin)["status"], "PENDING")

        self.advance(4)
        self.service.revoke_invitation(
            actor=self.founder, project_id=self.project,
            invitation_id=second["invitation_id"],
        )
        self.assert_audit("PROJECT_INVITATION_REVOKED", self.fixture.founder, "PROJECT_INVITATION")
        self.assertEqual(self.invitation(second["invitation_id"], self.founder)["status"], "REVOKED")
        self.assertNotIn(second["token"], repr(
            self.query(SQLiteProjectOnboardingQueries.INVITATION_LIST, self.founder)
        ))

        # 6. Founder revokes Project Admin; the former Admin loses command and query access.
        self.advance(5)
        self.service.revoke_role(
            actor=self.founder, project_id=self.project,
            participant_id=self.fixture.admin_participant,
            target_role_code="PROJECT_ADMIN",
        )
        self.assert_audit("PROJECT_ROLE_REVOKED", self.fixture.founder, "PROJECT_ROLE_ASSIGNMENT")
        with self.assertRaises(CommandError) as denied_query:
            self.query(SQLiteProjectOnboardingQueries.PARTICIPANT_LIST, self.admin)
        self.assertEqual(denied_query.exception.code, "FORBIDDEN")
        with self.assertRaises(CommandError) as denied_command:
            self.service.create_invitation(
                actor=self.admin, project_id=self.project,
                target_role_code="CONTRIBUTOR",
                expires_at="2027-01-01T00:00:00.000000Z",
            )
        self.assertEqual(denied_command.exception.code, "FORBIDDEN")

        # 7. Founder retains access; persisted membership, role history, invitation
        # states, and the complete audit trail agree with the lifecycle above.
        final_admin = self.participant(self.fixture.admin_participant, self.founder)
        self.assertEqual(final_admin["active_role_codes"], [])
        final_member = self.participant(self.new_participant, self.founder)
        self.assertEqual(final_member["active_role_codes"], ["REVIEWER"])
        self.assertEqual(
            self.db.execute(
                """SELECT valid_to FROM project_role_assignments
                    WHERE project_participant_id=? AND project_role_id=? AND valid_to IS NOT NULL""",
                (self.fixture.admin_participant, self.fixture.role_ids["PROJECT_ADMIN"]),
            ).fetchone()[0],
            self.fixture.current_time,
        )
        actions = {
            row[0] for row in self.db.execute(
                "SELECT action_code FROM audit_events WHERE project_id=?",
                (self.project,),
            ).fetchall()
        }
        self.assertTrue({
            "PROJECT_INVITATION_CREATED",
            "PROJECT_JOIN_REQUEST_SUBMITTED",
            "PROJECT_ROLE_ASSIGNED",
            "PROJECT_ROLE_REVOKED",
            "PROJECT_INVITATION_REVOKED",
        }.issubset(actions))
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM project_invitations WHERE project_id=?",
                (self.project,),
            ).fetchone()[0],
            2,
        )


if __name__ == "__main__":
    unittest.main()
