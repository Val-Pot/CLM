from __future__ import annotations
import json, sqlite3, tempfile, time, uuid, unittest
from pathlib import Path
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from contextlib import AsyncExitStack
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
        self.client=httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="https://clm.example.test",
            headers={"Host":"clm.example.test"},
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.temp.cleanup()

    async def test_external_host_mcp_registration_invitation_claim_and_type_catalog(self):
        founder_registration=await self.client.post(
            "/registration/project",
            headers={"Authorization":"Bearer founder","Idempotency-Key":uuid7_text()},
            json={"project_name":"Freelancer A Project"},
        )
        self.assertEqual(founder_registration.status_code,201,founder_registration.text)
        project=founder_registration.json()["project_id"]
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

        contribution_type_id=types.json()["items"][0]["contribution_type_id"]
        project_id=project
        agreement_id=uuid7_text()
        version_id=uuid7_text()
        work_item_id=uuid7_text()
        contribution_input_id=uuid7_text()
        obligation_id=uuid7_text()
        income_event_id=uuid7_text()
        settlement_id=uuid7_text()
        async with self.app.app._mcp_app.router.lifespan_context(self.app.app._mcp_app):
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

            async with AsyncExitStack() as stack:
                founder_http=await stack.enter_async_context(httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=self.app),base_url="https://clm.example.test",
                    headers={"Host":"clm.example.test","Authorization":"Bearer founder"},
                ))
                member_http=await stack.enter_async_context(httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=self.app),base_url="https://clm.example.test",
                    headers={"Host":"clm.example.test","Authorization":"Bearer member"},
                ))
                founder=await stack.enter_async_context(Client(streamable_http_client(
                    "https://clm.example.test/mcp",http_client=founder_http,
                )))
                member=await stack.enter_async_context(Client(streamable_http_client(
                    "https://clm.example.test/mcp",http_client=member_http,
                )))
                async def call(client,name,payload):
                    if name == "clm.agreement.confirm_version":
                        summary = await client.call_tool("clm.agreement.get_summary", {
                            "project_id": project_id, "filters": {"agreement_id": payload["agreement_id"]},
                        })
                        self.assertFalse(summary.is_error, f"agreement summary: {summary.content}")
                        payload = {**payload, "snapshot_hash": summary.structured_content["data"]["snapshot_hash"]}
                    # Publication is a Founder action after both parties have confirmed;
                    # it must not require a second party-consent snapshot token.
                    result=await client.call_tool(name,{"project_id":project_id,"payload":payload})
                    self.assertFalse(result.is_error,f"{name}: {result.content}")
                    return result.structured_content
                await call(founder,"clm.agreement.create",{
                    "agreement_id":agreement_id,"agreement_type":"SERVICE",
                })
                await call(founder,"clm.agreement.add_party",{
                    "agreement_id":agreement_id,"agreement_party_id":uuid7_text(),
                    "project_participant_id":founder_registration.json()["project_participant_id"],
                    "party_role":"FOUNDER",
                })
                await call(founder,"clm.agreement.add_party",{
                    "agreement_id":agreement_id,"agreement_party_id":uuid7_text(),
                    "project_participant_id":decision.json()["project_participant_id"],
                    "party_role":"EXECUTOR",
                })
                await call(founder,"clm.agreement.create_draft_version",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                    "valid_from":"2026-12-20","valid_to":None,
                    "raw_agreed_text":"One accepted work result repaid from project income.",
                    "parameterized_agreed_text":"Principal=1000 TST; allocation=50% of positive net income.",
                    "change_reason":None,
                })
                await call(founder,"clm.contract.configure_repayment_policy",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                    "currency":"TST","principal":"1000.00",
                })
                await call(founder,"clm.project.configure_repayment_policy",{
                    "currency":"TST","allocation_rate":"0.50",
                })
                await call(founder,"clm.agreement.add_contribution_rule",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                    "agreement_contribution_rule_id":uuid7_text(),
                    "contribution_type_id":contribution_type_id,"method_version_id":None,
                    "measurement_required":False,"acceptance_required":True,
                    "valuation_required":False,"shared_result_allocation_required":False,
                    "allocation_unit_or_currency":None,"allocation_value_role":None,
                    "full_allocation_required":False,"rule_parameters":{},
                })
                await call(founder,"clm.agreement.confirm_version",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                })
                await call(member,"clm.agreement.confirm_version",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                })
                await call(founder,"clm.agreement.publish_version",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                })
                await call(founder,"clm.work_item.create",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                    "work_item_id":work_item_id,"title":"QA report","description":"HTTP MCP acceptance",
                })
                input_result=await member.call_tool("clm.contribution_input.create_own",{
                    "project_id":project_id,"payload":{
                        "contribution_type_id":contribution_type_id,"input_kind":"WORK_RESULT",
                        "description":"Work evidence for settlement",
                    }
                })
                self.assertFalse(input_result.is_error,str(input_result.content))
                input_id=input_result.structured_content["contribution_input_id"]
                await call(member,"clm.work_log.record",{
                    "agreement_id":agreement_id,"work_item_id":work_item_id,
                    "work_log_id":uuid7_text(),"contribution_input_id":input_id,
                    "started_at":"2026-12-20T10:00:00.000000Z",
                    "ended_at":"2026-12-20T11:00:00.000000Z",
                    "quantity":"1.00","unit":"DELIVERABLE","description":"QA report",
                })
                await call(founder,"clm.work.verify",{
                    "agreement_id":agreement_id,"contribution_input_id":input_id,"comment":"Verified",
                })
                await call(founder,"clm.work.accept",{
                    "agreement_id":agreement_id,"contribution_input_id":input_id,"comment":"Accepted",
                })
                await call(founder,"clm.work.recognize",{
                    "agreement_id":agreement_id,"sources":[{"contribution_input_id":input_id,"source_role":"DELIVERABLE"}],
                })
                await call(founder,"clm.work_item.complete",{
                    "agreement_id":agreement_id,"work_item_id":work_item_id,
                })
                await call(founder,"clm.compensation.create_obligation",{
                    "agreement_id":agreement_id,"agreement_version_id":version_id,
                    "obligation_id":obligation_id,
                    "executor_participant_id":decision.json()["project_participant_id"],
                    "principal":"1000.00","source_contribution_input_ids":[input_id],
                })
                await call(founder,"clm.project_income.record",{
                    "income_event_id":income_event_id,"currency":"TST",
                    "income_amount":"600.00","eligible_expenses":"100.00",
                    "occurred_at":"2026-12-20T12:00:00.000000Z","source_reference":"HTTP-MCP-ACCEPTANCE",
                })
                await call(founder,"clm.repayment.allocate_and_settle",{
                    "agreement_id":agreement_id,"obligation_id":obligation_id,
                    "income_event_id":income_event_id,"allocation_id":uuid7_text(),
                    "settlement_id":settlement_id,
                })
                await call(founder,"clm.settlement.confirm",{
                    "agreement_id":agreement_id,"settlement_id":settlement_id,
                })
                await call(member,"clm.settlement.confirm",{
                    "agreement_id":agreement_id,"settlement_id":settlement_id,
                })
                summary=await founder.call_tool("clm.compensation.get_summary",{
                    "project_id":project_id,"filters":{"agreement_id":agreement_id},
                })
                self.assertFalse(summary.is_error,str(summary.content))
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
