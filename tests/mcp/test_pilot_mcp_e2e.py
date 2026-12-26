"""Authenticated MCP end-to-end coverage for the protected SQLite pilot."""
from contextlib import AsyncExitStack, asynccontextmanager
import sqlite3
import sys
import unittest
import uuid
from pathlib import Path

sys.path[:0] = [
    str(Path(__file__).resolve().parents[1]),
    str(Path(__file__).resolve().parents[2]),
]

import contract_lifecycle_application_e2e_test as base
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.contribution_input_application import CREATE_OWN
from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.pilot_guard import PILOT_COMMANDS
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.sqlite_adapters import (
    SQLiteReadOnlySessionFactory,
    SQLiteUnitOfWorkFactory,
)
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.pilot_application import (
    PILOT_CONTRACT_TOOL_ALLOWLIST,
    build_pilot_mcp_application,
)


uid, NOW = base.uid, base.NOW


class PilotVerifier:
    def verify(self, token):
        if token not in {"founder", "executor"}:
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://pilot-ci.example", token),
            frozenset({"clm:mcp"}),
        )


class PilotResolver:
    def __init__(self, founder_user, executor_user):
        self.users = {"founder": founder_user, "executor": executor_user}

    def resolve(self, identity):
        user_id = self.users.get(identity.subject)
        if user_id is None:
            raise CommandError("FORBIDDEN", "unmapped pilot identity")
        return ActorContext(user_id)


class PilotMCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = base.ContractLifecycleE2ETests()
        self.fixture.prepare_agreement = False
        self.fixture.setUp()

        # ContributionInput creation requires the project process profile seed.
        self.fixture.db.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'BASIC','PILOT',?,?,?,'Pilot MCP seed')""",
            (uid(900), self.fixture.project, NOW, self.fixture.founder_user, NOW),
        )
        contributor_role_id, contributor_assignment_id = uid(901), uid(902)
        self.fixture.db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'CONTRIBUTOR','Contributor')",
            (contributor_role_id,),
        )
        self.fixture.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            (contributor_assignment_id, self.fixture.executor_pp, contributor_role_id,
             NOW, self.fixture.founder_user),
        )
        self.fixture.db.commit()

        adapters = {
            "unit_of_work_factory": SQLiteUnitOfWorkFactory(lambda: self.fixture.db),
            "read_only_session_factory": SQLiteReadOnlySessionFactory(self.fixture.path),
            "authorization_resolver": self.fixture.authorize,
            "lock_backend_factory": lambda _uow: base.NoopLocks(),
            "clock": lambda: NOW,
        }
        journal_path = Path(self.fixture.temp.name) / "pilot-mcp-journal.sqlite"
        self.app = build_pilot_mcp_application(
            journal_path=journal_path,
            economic_application_kwargs={
                **adapters,
                "audit_event_id_factory": iter(uid(3000 + i) for i in range(300)).__next__,
                "id_factory": iter(uid(4000 + i) for i in range(300)).__next__,
            },
            contribution_input_application_kwargs={
                **adapters,
                "query_access_resolver": lambda actor, project, permission: QueryAccessFacts(
                    True, True, actor.actor_user_id, project, True,
                ),
                "audit_event_id_factory": iter(uid(5000 + i) for i in range(50)).__next__,
                "id_factory": iter(uid(6000 + i) for i in range(50)).__next__,
            },
            token_verifier=PilotVerifier(),
            identity_resolver=PilotResolver(
                self.fixture.founder_user, self.fixture.executor_user,
            ),
        )

        # ACL grants are explicit in the fixture; the domain's real project-role
        # and agreement-party checks remain active.
        # The app factory owns the composed endpoints. The fixture grants the
        # same pilot permission codes that the production ACL resolver checks.
        # These are derived from the frozen command definitions, not client data.
        from tools.command_layer.pilot_guard import build_pilot_application

        pilot_core = build_pilot_application(
            journal_path=journal_path,
            **{
                **adapters,
                "audit_event_id_factory": iter(uid(7000 + i) for i in range(300)).__next__,
                "id_factory": iter(uid(8000 + i) for i in range(300)).__next__,
            },
        ).core_application
        permissions = {
            definition.permission_code
            for name, definition in pilot_core.command_registry.definitions.items()
            if name in PILOT_COMMANDS
        }
        self.fixture.grants[self.fixture.founder_user].update(permissions)
        self.fixture.grants[self.fixture.executor_user].update(permissions | {CREATE_OWN})

    async def asyncTearDown(self):
        self.fixture.tearDown()

    async def test_authenticated_pilot_tools_use_guarded_applications_and_real_actor(self):
        project_id = str(uuid.UUID(bytes=self.fixture.project))
        contribution_type_id = str(uuid.UUID(bytes=self.fixture.contribution_type))
        own_input_id = None

        async def scenario(client_founder, client_executor):
            nonlocal own_input_id
            founder_tools = await client_founder.list_tools()
            names = {tool.name for tool in founder_tools.tools}
            expected = set(PILOT_CONTRACT_TOOL_ALLOWLIST) | {
                "clm.contribution_input.create_own",
            }
            self.assertEqual(names, expected)
            self.assertIn("clm.settlement.cancel", names)
            self.assertNotIn("clm.agreement.remove_party", names)
            self.assertNotIn("clm.work.consultant.assign", names)

            contributor_role = self.fixture.db.execute(
                """SELECT r.code FROM project_role_assignments a
                   JOIN project_roles r ON r.project_role_id=a.project_role_id
                   WHERE a.project_participant_id=? AND a.valid_to IS NULL""",
                (self.fixture.executor_pp,),
            ).fetchone()
            self.assertEqual(contributor_role[0], "CONTRIBUTOR")

            created = await client_executor.call_tool(
                "clm.contribution_input.create_own",
                {
                    "project_id": project_id,
                    "payload": {
                        "contribution_type_id": contribution_type_id,
                        "input_kind": "WORK_RESULT",
                        "description": "Created through authenticated pilot MCP",
                    },
                },
            )
            self.assertFalse(created.is_error, str(created.content))
            self.assertEqual(
                created.structured_content["project_participant_id"],
                str(uuid.UUID(bytes=self.fixture.executor_pp)),
            )
            own_input_id = created.structured_content["contribution_input_id"]

            # An Executor cannot obtain Founder/Project Manager authority by
            # calling a published contract tool, even when the ACL grant exists.
            refused = await client_executor.call_tool(
                "clm.agreement.create",
                {
                    "project_id": project_id,
                    "payload": {
                        "agreement_id": str(uuid.UUID(bytes=uid(9100))),
                        "agreement_type": "SERVICE",
                    },
                },
            )
            self.assertTrue(refused.is_error)

            # Identity spoofing is rejected by the closed MCP argument schema.
            spoofed = await client_executor.call_tool(
                "clm.contribution_input.create_own",
                {
                    "project_id": project_id,
                    "payload": {
                        "contribution_type_id": contribution_type_id,
                        "input_kind": "WORK_RESULT",
                        "actor_user_id": str(uuid.UUID(bytes=self.fixture.founder_user)),
                    },
                },
            )
            self.assertTrue(spoofed.is_error)

            # The actual Founder can use the same contract tool.
            agreement = await client_founder.call_tool(
                "clm.agreement.create",
                {
                    "project_id": project_id,
                    "payload": {
                        "agreement_id": str(uuid.UUID(bytes=uid(9101))),
                        "agreement_type": "SERVICE",
                    },
                },
            )
            self.assertFalse(agreement.is_error, str(agreement.content))

        async with self.app.router.lifespan_context(self.app):
            async with AsyncExitStack() as stack:
                founder = await stack.enter_async_context(self._client_context("founder"))
                executor = await stack.enter_async_context(self._client_context("executor"))
                await scenario(founder, executor)

        self.assertIsNotNone(own_input_id)
        journal = sqlite3.connect(Path(self.fixture.temp.name) / "pilot-mcp-journal.sqlite")
        try:
            rows = journal.execute(
                "SELECT command,outcome FROM command_journal ORDER BY id",
            ).fetchall()
        finally:
            journal.close()
        self.assertIn((CREATE_OWN, "OK"), rows)
        self.assertIn(("agreement.create", "FORBIDDEN"), rows)
        self.assertIn(("agreement.create", "OK"), rows)

    @asynccontextmanager
    async def _client_context(self, token):
        async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": f"Bearer {token}"},
        ) as http_client:
            async with Client(streamable_http_client(
                "http://127.0.0.1:8765/mcp", http_client=http_client,
            )) as client:
                yield client


if __name__ == "__main__":
    unittest.main()
