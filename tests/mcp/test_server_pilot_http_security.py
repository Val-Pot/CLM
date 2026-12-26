from __future__ import annotations
import json, sqlite3, tempfile, time, uuid, unittest
from pathlib import Path
import httpx2
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.server_pilot import initialize_database, build_server_pilot_app

class FakeOIDCVerifier:
    def verify(self, token):
        scopes={"founder":("clm:mcp","clm:register"),"member":("clm:mcp","clm:onboarding")}
        if token not in scopes: return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://issuer.example",token),
            frozenset(scopes[token]),
        )

def uuid7_text():
    ms=int(time.time()*1000)&((1<<48)-1)
    value=(ms<<80)|(0x7<<76)|(int(time.time_ns())&0xfff)<<64|(0b10<<62)|((time.time_ns()*7919)&((1<<62)-1))
    return str(uuid.UUID(int=value))

class ServerPilotExternalHostTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp=tempfile.TemporaryDirectory()
        root=Path(self.temp.name)
        self.db=root/"clm.sqlite"
        self.journal=root/"journal.sqlite"
        initialize_database(self.db)
        self.app=build_server_pilot_app(
            self.db,self.journal,token_verifier=FakeOIDCVerifier(),
            allowed_host="clm.example.test",max_projects_per_user=2,
        )
        self.mcp_app=self.app.app._mcp_app
        self.lifespan=self.mcp_app.router.lifespan_context(self.mcp_app)
        await self.lifespan.__aenter__()
        self.client=httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="https://clm.example.test",
            headers={"Host":"clm.example.test"},
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        await self.lifespan.__aexit__(None,None,None)
        self.temp.cleanup()

    async def test_external_host_mcp_registration_invitation_claim_and_type_catalog(self):
        founder_registration=await self.client.post(
            "/registration/project",
            headers={"Authorization":"Bearer founder","Idempotency-Key":uuid7_text()},
            json={"project_name":"Freelancer A Project"},
        )
        self.assertEqual(founder_registration.status_code,201,founder_registration.text)
        project=founder_registration.json()["project_id"]
        # The external Host header is the same value Caddy forwards to the MCP SDK.
        initialize=await self.client.post(
            "/mcp",
            headers={"Authorization":"Bearer founder","Content-Type":"application/json","Accept":"application/json, text/event-stream"},
            json={"jsonrpc":"2.0","id":1,"method":"initialize","params":{
                "protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"host-test","version":"1"}
            }},
        )
        self.assertNotEqual(initialize.status_code,421,initialize.text)
        self.assertEqual(initialize.status_code,200,initialize.text)

        invitation=await self.client.post(
            f"/projects/{project}/invitations",
            headers={"Authorization":"Bearer founder"},
            json={"target_role_code":"CONTRIBUTOR","expires_at":"2099-01-01T00:00:00.000000Z","invitation_type":"PUBLIC"},
        )
        self.assertEqual(invitation.status_code,201,invitation.text)
        claim=await self.client.post(
            "/onboarding/claim",
            headers={"Authorization":"Bearer member"},
            json={"invitation_token":invitation.json()["token"]},
        )
        self.assertEqual(claim.status_code,202,claim.text)
        decision=await self.client.post(
            f"/projects/{project}/join-requests/{claim.json()['join_request_id']}/decision",
            headers={"Authorization":"Bearer founder"},
            json={"decision":"APPROVE","reason":"HTTP external-host acceptance"},
        )
        self.assertEqual(decision.status_code,200,decision.text)
        types=await self.client.get(
            f"/projects/{project}/contribution-types",
            headers={"Authorization":"Bearer member"},
        )
        self.assertEqual(types.status_code,200,types.text)
        self.assertTrue(types.json()["items"])
        self.assertTrue(types.json()["items"][0]["contribution_type_id"])
        bad_host=await self.client.post(
            "/mcp",headers={"Host":"attacker.example","Authorization":"Bearer founder",
            "Content-Type":"application/json","Accept":"application/json, text/event-stream"},
            json={"jsonrpc":"2.0","id":2,"method":"initialize","params":{
                "protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"host-test","version":"1"}
            }},
        )
        self.assertEqual(bad_host.status_code,421)

    async def test_project_registration_has_per_identity_lifetime_cap(self):
        for n in range(2):
            response=await self.client.post(
                "/registration/project",
                headers={"Authorization":"Bearer founder","Idempotency-Key":uuid7_text()},
                json={"project_name":f"Project {n}"},
            )
            self.assertEqual(response.status_code,201,response.text)
        blocked=await self.client.post(
            "/registration/project",
            headers={"Authorization":"Bearer founder","Idempotency-Key":uuid7_text()},
            json={"project_name":"Over the limit"},
        )
        self.assertEqual(blocked.status_code,403,blocked.text)

if __name__=="__main__":
    unittest.main()
