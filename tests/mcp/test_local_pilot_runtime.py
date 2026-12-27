"""Real MCP SDK smoke test for the standalone local pilot launcher."""
from __future__ import annotations
from contextlib import AsyncExitStack, asynccontextmanager, closing
import os
from pathlib import Path
import tempfile
import unittest
import secrets
import sqlite3
import time
import uuid

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from types import SimpleNamespace

from tools.mcp_server.local_pilot import (
    _query_access,
    build_local_pilot_app,
    initialize_pilot_database,
)
from tools.mcp_server.pilot_application import PILOT_CONTRACT_TOOL_ALLOWLIST


def new_uuid7():
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    value = (ms << 80) | (0x7 << 76) | (secrets.randbits(12) << 64) | (0b10 << 62) | secrets.randbits(62)
    return str(uuid.UUID(int=value))


class LocalPilotMCPClientTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = self.root / "pilot.sqlite"
        self.journal = self.root / "journal.sqlite"
        self.profile = initialize_pilot_database(self.database)
        self._old_env = dict(os.environ)
        os.environ.update({
            "CLM_PILOT_LOCAL_AUTH": "1",
            "CLM_ENV": "local",
            "CLM_PILOT_FOUNDER_TOKEN": "founder-" + "f" * 48,
            "CLM_PILOT_CONTRIBUTOR_TOKEN": "contributor-" + "c" * 48,
        })
        self.app = build_local_pilot_app(self.database, self.journal)

    async def asyncTearDown(self):
        os.environ.clear()
        os.environ.update(self._old_env)
        self.temp.cleanup()

    async def test_two_real_mcp_clients_get_scoped_identity_and_tool_catalogue(self):
        project_id = self.profile["project_id"]
        contribution_type_id = self.profile["contribution_type_id"]
        async with self.app.router.lifespan_context(self.app):
            async with AsyncExitStack() as stack:
                founder = await stack.enter_async_context(self._client(stack, "founder"))
                contributor = await stack.enter_async_context(self._client(stack, "contributor"))
                founder_tools = await founder.list_tools()
                names = {item.name for item in founder_tools.tools}
                self.assertEqual(names, set(PILOT_CONTRACT_TOOL_ALLOWLIST) | {
                    "clm.contribution_input.create_own",
                })

                created = await contributor.call_tool(
                    "clm.contribution_input.create_own",
                    {
                        "project_id": project_id,
                        "payload": {
                            "contribution_type_id": contribution_type_id,
                            "input_kind": "WORK_RESULT",
                            "description": "Created by the Contributor MCP identity",
                        },
                    },
                )
                self.assertFalse(created.is_error, str(created.content))
                self.assertEqual(
                    created.structured_content["project_participant_id"],
                    self.profile["contributor_participant_id"],
                )

                denied = await contributor.call_tool(
                    "clm.agreement.create",
                    {"project_id": project_id, "payload": {
                        "agreement_id": new_uuid7(),
                        "agreement_type": "SERVICE",
                    }},
                )
                self.assertTrue(denied.is_error)

                allowed = await founder.call_tool(
                    "clm.agreement.create",
                    {"project_id": project_id, "payload": {
                        "agreement_id": new_uuid7(),
                        "agreement_type": "SERVICE",
                    }},
                )
                self.assertFalse(allowed.is_error, str(allowed.content))

    async def test_query_access_denies_non_active_project(self):
        actor = SimpleNamespace(
            actor_user_id=uuid.UUID(self.profile["founder_user_id"]).bytes,
        )
        project_id = uuid.UUID(self.profile["project_id"]).bytes

        active = _query_access(
            self.database, actor, project_id, "contract.agreement.summary",
        )
        self.assertTrue(active.query_allowed)

        with closing(sqlite3.connect(self.database)) as db:
            db.execute(
                "UPDATE projects SET status='PAUSED' WHERE project_id=?",
                (project_id,),
            )
            db.commit()

        paused = _query_access(
            self.database, actor, project_id, "contract.agreement.summary",
        )
        self.assertFalse(paused.query_allowed)

    @asynccontextmanager
    async def _client(self, stack, role):
        token = os.environ[f"CLM_PILOT_{role.upper()}_TOKEN"]
        http = await stack.enter_async_context(httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://127.0.0.1:8765",
            headers={"Authorization": f"Bearer {token}"},
        ))
        async with Client(streamable_http_client(
            "http://127.0.0.1:8765/mcp", http_client=http,
        )) as client:
            yield client


if __name__ == "__main__":
    unittest.main()
