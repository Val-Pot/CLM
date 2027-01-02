from __future__ import annotations

import unittest

from tools.mcp_server.auth import VerifiedExternalIdentity
from tools.mcp_server.ppam_gateway import PPAMApplicationGateway
from tools.mcp_server.ppam_internal_client import PPAMClientError


class FakeClient:
    def __init__(self):
        self.calls = []

    async def call(self, route, payload, identity, *, idempotency_key=None):
        self.calls.append((route, dict(payload), identity, idempotency_key))
        return {"accepted": True}


class FakeContext:
    def __init__(self, identity):
        self.request_context = type("RequestContext", (), {})()
        self.request_context.request = type("Request", (), {})()
        self.request_context.request.scope = {
            "state": {"clm_verified_identity": identity}
        }


class PPAMGatewayTests(unittest.IsolatedAsyncioTestCase):
    async def test_matching_negotiation_and_draft_use_verified_context(self):
        identity = VerifiedExternalIdentity("https://issuer.example/", "subject-1")
        fake = FakeClient()
        gateway = PPAMApplicationGateway(fake)
        ctx = FakeContext(identity)

        await gateway.create_matching_run(
            role_assignment_id="role-1",
            requirement_profile_id="requirements-1",
            requirement_profile_version=2,
            evaluation_instant="2026-12-28T10:00:00Z",
            idempotency_key="matching-1",
            ctx=ctx,
        )
        await gateway.create_matching_batch(
            role_assignment_ids=["role-1", "role-2"],
            requirement_profile_id="requirements-1",
            requirement_profile_version=2,
            evaluation_instant="2026-12-28T10:00:00Z",
            idempotency_key="batch-1",
            ctx=ctx,
        )
        await gateway.rank_matching_runs(
            matching_run_ids=["matching-1"],
            ranking_profile={
                "profileId": "ranking-1",
                "version": 1,
                "requirementProfileId": "requirements-1",
                "requirementProfileVersion": 2,
                "minimumCoverageBasisPoints": 10000,
                "rules": [{
                    "propertyId": "p-language",
                    "weight": 100,
                    "matchScoreBasisPoints": 10000,
                    "mismatchScoreBasisPoints": 0,
                    "missingTreatment": "SCORE",
                    "missingScoreBasisPoints": 0,
                }],
            },
            idempotency_key="ranking-1",
            ctx=ctx,
        )
        await gateway.get_ranking_run(run_id="ranking-1", ctx=ctx)
        await gateway.start_negotiation(
            ranking_run_id="ranking-1", matching_run_id="matching-1",
            idempotency_key="start-1", ctx=ctx
        )
        await gateway.negotiation_command(
            action="propose", session_id="session-1",
            idempotency_key="propose-1", ctx=ctx,
            propertyId="rate", value=30, expectedPropertyRevision=0,
        )
        await gateway.compose_draft(
            session_id="session-1", draft_id="draft-1",
            draft_version=1, idempotency_key="draft-1", ctx=ctx,
        )
        await gateway.get_draft_inclusion(
            session_id="session-1", draft_version=1, ctx=ctx,
        )
        await gateway.decide_draft_inclusion(
            session_id="session-1", draft_version=1, property_id="p-language",
            decision="INCLUDE", expected_revision=1,
            idempotency_key="inclusion-1", ctx=ctx,
        )

        self.assertEqual(
            [call[0] for call in fake.calls],
            ["matching/run", "matching/batch", "ranking/run", "ranking/get", "negotiations/start",
             "negotiations/propose", "drafts/compose", "drafts/inclusion/get", "drafts/inclusion/decide"],
        )
        self.assertTrue(all(call[2] is identity for call in fake.calls))
        self.assertEqual(fake.calls[0][1]["roleAssignmentId"], "role-1")
        self.assertEqual(fake.calls[3][1], {"runId": "ranking-1"})
        self.assertEqual(fake.calls[4][1], {"rankingRunId": "ranking-1", "matchingRunId": "matching-1"})
        self.assertEqual(fake.calls[5][1]["sessionId"], "session-1")
        self.assertEqual(fake.calls[6][1]["draftVersion"], 1)
        self.assertEqual(fake.calls[7][1], {"sessionId": "session-1", "draftVersion": 1})
        self.assertEqual(fake.calls[8][1], {"sessionId": "session-1", "draftVersion": 1, "propertyId": "p-language", "decision": "INCLUDE", "expectedRevision": 1, "reason": None})
        self.assertEqual(fake.calls[8][3], "inclusion-1")

    async def test_draft_inclusion_rejects_invalid_decision_and_revision_before_transport(self):
        fake = FakeClient()
        gateway = PPAMApplicationGateway(fake)
        ctx = FakeContext(VerifiedExternalIdentity("https://issuer.example/", "subject-1"))
        for decision, revision in (("MAYBE", 1), ("INCLUDE", 0), ("EXCLUDE", True)):
            with self.subTest(decision=decision, revision=revision):
                with self.assertRaises(PPAMClientError) as caught:
                    await gateway.decide_draft_inclusion(
                        session_id="session-1", draft_version=1, property_id="p-1",
                        decision=decision, expected_revision=revision,
                        idempotency_key="bad", ctx=ctx,
                    )
                self.assertEqual(caught.exception.code, "INVALID_REQUEST")
        self.assertEqual(fake.calls, [])

    async def test_missing_verified_identity_fails_closed(self):
        fake = FakeClient()
        gateway = PPAMApplicationGateway(fake)
        ctx = FakeContext(None)
        with self.assertRaises(PPAMClientError) as caught:
            await gateway.get_negotiation(session_id="session-1", ctx=ctx)
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(fake.calls, [])

    async def test_command_payload_must_match_exact_action_contract(self):
        fake = FakeClient()
        gateway = PPAMApplicationGateway(fake)
        ctx = FakeContext(VerifiedExternalIdentity("https://issuer.example/", "subject-1"))
        with self.assertRaises(PPAMClientError) as caught:
            await gateway.negotiation_command(
                action="complete", session_id="session-1",
                idempotency_key="complete-1", ctx=ctx,
                expectedSessionRevision=3, actorId="forged",
            )
        self.assertEqual(caught.exception.code, "INVALID_REQUEST")
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
