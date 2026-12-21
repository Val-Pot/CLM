"""Production MCP ACL E2E with persisted SQLite roles and an explicitly allowlisted test harness."""
from contextlib import asynccontextmanager
import unittest
import uuid

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tests.contract_lifecycle_application_e2e_test import ContractLifecycleE2ETests, uid
from tools.command_layer.economic_application import build_sqlite_economic_application
from tools.command_layer.sqlite_economic_authorization import SQLiteEconomicAuthorizationResolver
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.production_contract_application import create_authenticated_contract_business_app


NOW = "2026-12-20T12:00:00.000000Z"


def uuid7(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuid.UUID(bytes=bytes(raw)))


class PersistedRoleVerifier:
    def verify(self, token):
        if token not in {"founder", "executor"}:
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://economic-ci.example", token),
            frozenset({"clm:mcp"}),
        )


class PersistedRoleResolver:
    def __init__(self, founder_user, executor_user):
        self.users = {"founder": founder_user, "executor": executor_user}

    def resolve(self, identity):
        from tools.command_layer.core import ActorContext, CommandError
        user_id = self.users.get(identity.subject)
        if user_id is None:
            raise CommandError("FORBIDDEN", "unmapped CI identity")
        return ActorContext(user_id)


class ProductionEconomicMCPDenyE2ETests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = ContractLifecycleE2ETests()
        self.fixture.prepare_agreement = False
        self.fixture.setUp()
        self._seed_persisted_roles()
        self.authorization = SQLiteEconomicAuthorizationResolver(clock=lambda: NOW)
        self.application = build_sqlite_economic_application(
            unit_of_work_factory=self.fixture.app.unit_of_work_factory,
            read_only_session_factory=self.fixture.app.read_only_session_factory,
            authorization_resolver=self.authorization,
            lock_backend_factory=self.fixture.app.lock_backend_factory,
            audit_event_id_factory=iter(uid(8000 + i) for i in range(100)).__next__,
            id_factory=iter(uid(9000 + i) for i in range(100)).__next__,
            clock=lambda: NOW,
            command_allowlist=frozenset({"agreement.create", "work_log.record"}),
            query_allowlist=frozenset(),
        )
        self.app = create_authenticated_contract_business_app(
            economic_application=self.application,
            token_verifier=PersistedRoleVerifier(),
            identity_resolver=PersistedRoleResolver(
                self.fixture.founder_user, self.fixture.executor_user,
            ),
            tool_allowlist=frozenset({
                "clm.agreement.create", "clm.work_log.record",
            }),
        )

    async def asyncTearDown(self):
        self.fixture.tearDown()

    def _seed_persisted_roles(self):
        role_rows = {
            row[0]: row[1] for row in self.fixture.db.execute(
                "SELECT code,project_role_id FROM project_roles WHERE code IN ('FOUNDER','CONTRIBUTOR')"
            ).fetchall()
        }
        for code, fallback_id, name in (
            ("FOUNDER", uid(8100), "Founder"),
            ("CONTRIBUTOR", uid(8101), "Contributor"),
        ):
            if code not in role_rows:
                self.fixture.db.execute(
                    "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
                    (fallback_id, code, name),
                )
                role_rows[code] = fallback_id
        founder_role, contributor_role = role_rows["FOUNDER"], role_rows["CONTRIBUTOR"]
        self.fixture.db.executemany(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,
                valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,?,?)""",
            (
                (uid(8110), self.fixture.founder_pp, founder_role,
                 "2026-12-01T00:00:00.000000Z", None, self.fixture.founder_user),
                (uid(8111), self.fixture.executor_pp, contributor_role,
                 "2026-12-01T00:00:00.000000Z", None, self.fixture.founder_user),
            ),
        )
        self.fixture.db.commit()

    @asynccontextmanager
    async def client(self, token):
        # The app lifespan is owned once by the test; each caller gets its own
        # HTTP transport and MCP session under the same running server manager.
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://127.0.0.1:8765",
            headers={"Authorization": f"Bearer {token}"},
        ) as http_client:
            async with Client(streamable_http_client(
                "http://127.0.0.1:8765/mcp", http_client=http_client,
            )) as client:
                yield client

    async def test_approved_founder_grant_is_effective_and_unapproved_contributor_work_log_is_denied(self):
        async with self.app.router.lifespan_context(self.app):
            async with self.client("founder") as founder, self.client("executor") as executor:
                listed = await founder.list_tools()
                self.assertEqual(
                    {tool.name for tool in listed.tools},
                    {"clm.agreement.create", "clm.work_log.record"},
                )
                founder_result = await founder.call_tool(
                    "clm.agreement.create",
                    {"project_id": str(uuid.UUID(bytes=self.fixture.project)),
                     "payload": {"agreement_id": uuid7(8200), "agreement_type": "SERVICE"}},
                )
                executor_result = await executor.call_tool(
                    "clm.work_log.record",
                    {"project_id": str(uuid.UUID(bytes=self.fixture.project)),
                     "payload": {
                         "agreement_id": uuid7(8201),
                         "work_item_id": uuid7(8202),
                         "work_log_id": uuid7(8203),
                         "contribution_input_id": str(uuid.UUID(bytes=self.fixture.inputs[0])),
                         "started_at": NOW,
                         "ended_at": None,
                         "quantity": "1.00",
                         "unit": "HOUR",
                         "description": "Candidate grant denial probe",
                     }},
                )
                self.assertFalse(founder_result.is_error, founder_result.content)
                self.assertTrue(executor_result.is_error, executor_result.content)

        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM agreements").fetchone()[0], 1)
        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM work_logs").fetchone()[0], 0)
        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM audit_events WHERE action_code='agreement.create' AND result='SUCCESS'").fetchone()[0], 1)
        self.assertEqual(
            self.fixture.db.execute("SELECT COUNT(*) FROM command_idempotency_receipts").fetchone()[0],
            1,
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
