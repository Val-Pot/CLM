"""Real CLM MCP client/server E2E against the durable PPAM private HTTP application."""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import AsyncExitStack

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


MCP_URL = os.environ.get("PPAM_MCP_URL", "http://127.0.0.1:8765/mcp")
ROLE_ASSIGNMENT_ID = os.environ.get("PPAM_CI_ROLE_ASSIGNMENT_ID", "")
REQUIREMENT_PROFILE_ID = os.environ.get("PPAM_CI_REQUIREMENT_PROFILE_ID", "")
EVALUATION_INSTANT = os.environ.get("PPAM_CI_EVALUATION_INSTANT", "")


def unpack(result):
    if getattr(result, "is_error", getattr(result, "isError", False)):
        messages = [
            item.text for item in (result.content or [])
            if getattr(item, "type", None) == "text"
        ]
        return {"_error": True, "message": " ".join(messages)}
    structured = getattr(result, "structured_content", getattr(result, "structuredContent", None))
    if isinstance(structured, dict):
        return structured
    for item in result.content or []:
        if getattr(item, "type", None) == "text":
            try:
                parsed = json.loads(item.text)
                if isinstance(parsed, dict):
                    return parsed
            except (ValueError, TypeError):
                pass
    raise AssertionError("MCP tool returned no structured JSON result")


async def connect(stack: AsyncExitStack, token: str):
    http_client = httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=10.0,
    )
    await stack.enter_async_context(http_client)
    streams = await stack.enter_async_context(
        streamable_http_client(MCP_URL, http_client=http_client)
    )
    session = await stack.enter_async_context(ClientSession(streams[0], streams[1]))
    await session.initialize()
    return session

async def call(session, name: str, arguments: dict | None = None):
    result = await session.call_tool(name, arguments or {})
    return unpack(result)


async def run(*, include_counterproposal: bool = True):
    async with AsyncExitStack() as stack:
        project = await connect(stack, "project-token")
        candidate = await connect(stack, "candidate-token")
        unknown = await connect(stack, "unmapped-ppam-token")
        assert ROLE_ASSIGNMENT_ID and REQUIREMENT_PROFILE_ID and EVALUATION_INSTANT, (
            "Durable PPAM source fixture identifiers must be provided by the workflow."
        )
        matching = await call(
            project,
            "ppam.matching.run",
            {
                "role_assignment_id": ROLE_ASSIGNMENT_ID,
                "requirement_profile_id": REQUIREMENT_PROFILE_ID,
                "requirement_profile_version": 1,
                "evaluation_instant": EVALUATION_INSTANT,
                "idempotency_key": "e2e-matching-001",
            },
        )
        assert matching.get("_error") is not True, matching
        assert matching["eligibility"] == "ELIGIBLE", matching
        matching_run_id = matching["runId"]

        ranking = await call(
            project,
            "ppam.ranking.run",
            {
                "matching_run_ids": [matching_run_id],
                "ranking_profile": {
                    "profileId": "ci-ranking-profile-v1",
                    "version": 1,
                    "requirementProfileId": REQUIREMENT_PROFILE_ID,
                    "requirementProfileVersion": 1,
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
                "idempotency_key": "e2e-ranking-001",
            },
        )
        assert ranking.get("_error") is not True, ranking
        ranking_run_id = ranking["runId"]
        global MATCHING_RUN_ID, RANKING_RUN_ID
        MATCHING_RUN_ID = matching_run_id
        RANKING_RUN_ID = ranking_run_id

        ranked = await call(project, "ppam.ranking.get", {"run_id": ranking_run_id})
        assert ranked["runId"] == ranking_run_id, ranked
        assert any(candidate["matchingRunId"] == matching_run_id for candidate in ranked["candidates"]), ranked

        started = await call(
            project,
            "ppam.negotiation.start",
            {
                "ranking_run_id": ranking_run_id,
                "matching_run_id": matching_run_id,
                "idempotency_key": "e2e-start-001",
            },
        )
        assert started["status"] == "OPEN", started
        assert started["eventCount"] == 0, started
        # CLM authenticates this identity, but PPAM's own project membership denies it.
        denied = await call(unknown, "ppam.negotiation.get", {"session_id": started["sessionId"]})
        assert denied.get("_error") is True, denied
        assert "FORBIDDEN" in denied.get("message", ""), denied

        rate_args = {
            "session_id": started["sessionId"],
            "property_id": "p-rate",
            "value": 30.0,
            "expected_property_revision": 0,
            "idempotency_key": "e2e-rate-propose-001",
        }
        proposed = await call(candidate, "ppam.negotiation.propose", rate_args)
        assert proposed.get("_error") is not True, proposed
        assert proposed["properties"]["p-rate"]["status"] == "PROPOSED", proposed

        # Same key and exact payload must replay the same event, not append another.
        replayed = await call(candidate, "ppam.negotiation.propose", rate_args)
        assert replayed["eventCount"] == proposed["eventCount"] == 1, replayed

        if include_counterproposal:
            countered = await call(
                project,
                "ppam.negotiation.counterpropose",
                {
                    "session_id": started["sessionId"],
                    "property_id": "p-rate",
                    "value": 32.0,
                    "expected_property_revision": 1,
                    "idempotency_key": "e2e-rate-counter-001",
                },
            )
            assert countered.get("_error") is not True, f"counterproposal failed through MCP bridge: {countered}"
            counter_state = countered["properties"]["p-rate"]
            assert counter_state["status"] == "COUNTERPROPOSED", countered
            assert counter_state["activeProposalRevision"] == 2, countered
            assert counter_state["activeValue"] == 32.0, countered

            # The first offer was superseded: it must not be accepted after the counterproposal.
            stale = await call(
                candidate,
                "ppam.negotiation.accept",
                {
                    "session_id": started["sessionId"],
                    "property_id": "p-rate",
                    "proposal_revision": 1,
                    "expected_property_revision": 2,
                    "idempotency_key": "e2e-rate-old-offer-001",
                },
            )
            assert stale.get("_error") is True, stale
            assert "STATE_CONFLICT" in stale.get("message", ""), stale
            accepted_revision = 2
            accepted_property_revision = 2
            expected_session_revision = 5
            expected_event_count = 6
        else:
            # Compatibility path for the legacy bridge review pinned to the prior PPAM adapter.
            stale = await call(
                project,
                "ppam.negotiation.accept",
                {
                    "session_id": started["sessionId"],
                    "property_id": "p-rate",
                    "proposal_revision": 9,
                    "expected_property_revision": 1,
                    "idempotency_key": "e2e-rate-stale-001",
                },
            )
            assert stale.get("_error") is True, stale
            assert "STATE_CONFLICT" in stale.get("message", ""), stale
            accepted_revision = 1
            accepted_property_revision = 1
            expected_session_revision = 4
            expected_event_count = 5

        accepted = await call(
            candidate if include_counterproposal else project,
            "ppam.negotiation.accept",
            {
                "session_id": started["sessionId"],
                "property_id": "p-rate",
                "proposal_revision": accepted_revision,
                "expected_property_revision": accepted_property_revision,
                "idempotency_key": "e2e-rate-accept-002" if include_counterproposal else "e2e-rate-accept-001",
            },
        )
        assert accepted["properties"]["p-rate"]["status"] == "AGREED", accepted
        if include_counterproposal:
            assert accepted["properties"]["p-rate"]["agreedProposalRevision"] == 2, accepted
            assert accepted["properties"]["p-rate"]["agreedValue"] == 32.0, accepted

        hours = await call(
            project,
            "ppam.negotiation.propose",
            {
                "session_id": started["sessionId"],
                "property_id": "p-hours",
                "value": 20,
                "expected_property_revision": 0,
                "idempotency_key": "e2e-hours-propose-001",
            },
        )
        assert hours["properties"]["p-hours"]["status"] == "PROPOSED", hours

        hours_accepted = await call(
            candidate,
            "ppam.negotiation.accept",
            {
                "session_id": started["sessionId"],
                "property_id": "p-hours",
                "proposal_revision": 1,
                "expected_property_revision": 1,
                "idempotency_key": "e2e-hours-accept-001",
            },
        )
        assert hours_accepted["properties"]["p-hours"]["status"] == "AGREED", hours_accepted

        completed = await call(
            project,
            "ppam.negotiation.complete",
            {
                "session_id": started["sessionId"],
                "expected_session_revision": expected_session_revision,
                "idempotency_key": "e2e-complete-001",
            },
        )
        assert completed["status"] == "COMPLETE", completed
        assert completed["eventCount"] == expected_event_count, completed
        assert completed["properties"]["p-hours"]["status"] == "AGREED", completed
        assert completed["properties"]["p-hours"]["agreedProposalRevision"] == 1, completed
        if include_counterproposal:
            assert completed["properties"]["p-rate"]["agreedProposalRevision"] == 2, completed

        inclusion = await call(
            project,
            "ppam.draft.inclusion.get",
            {"session_id": started["sessionId"], "draft_version": 1},
        )
        candidate_inclusion = await call(
            candidate,
            "ppam.draft.inclusion.get",
            {"session_id": started["sessionId"], "draft_version": 1},
        )
        assert inclusion["revision"] == 1 and candidate_inclusion["hash"] == inclusion["hash"], (
            inclusion, candidate_inclusion
        )

        inclusion_command = {
            "session_id": started["sessionId"],
            "draft_version": 1,
            "property_id": "p-language",
            "decision": "INCLUDE",
            "expected_revision": 1,
            "reason": None,
            "idempotency_key": "e2e-draft-inclusion-001",
        }
        denied_inclusion = await call(candidate, "ppam.draft.inclusion.decide", inclusion_command)
        assert denied_inclusion.get("_error") is True, denied_inclusion
        assert "FORBIDDEN" in denied_inclusion.get("message", ""), denied_inclusion

        included = await call(project, "ppam.draft.inclusion.decide", inclusion_command)
        replayed_inclusion = await call(project, "ppam.draft.inclusion.decide", inclusion_command)
        stale_inclusion = await call(
            project,
            "ppam.draft.inclusion.decide",
            {**inclusion_command, "expected_revision": 1, "idempotency_key": "e2e-draft-inclusion-stale-001"},
        )
        assert included["revision"] == 2 and replayed_inclusion == included, (
            included, replayed_inclusion
        )
        assert stale_inclusion.get("_error") is True, stale_inclusion
        assert "STATE_CONFLICT" in stale_inclusion.get("message", ""), stale_inclusion

        draft = await call(
            project,
            "ppam.draft.compose",
            {
                "session_id": started["sessionId"],
                "draft_id": "e2e-draft-001",
                "draft_version": 1,
                "idempotency_key": "e2e-draft-compose-001",
            },
        )
        assert draft["status"] == "COMPLETE", draft
        assert len(draft["terms"]) == 2, draft
        assert len(draft["supplemental"]) == 1 and draft["supplemental"][0]["propertyId"] == "p-language", draft
        assert draft["draftInclusionSnapshot"]["revision"] == 2, draft
        assert len(draft["qualifications"]) == 1, draft
        assert "Non-binding PPAM draft" in draft["bindingNotice"], draft

        read_back = await call(candidate, "ppam.draft.get", {"draft_id": "e2e-draft-001", "draft_version": 1})
        assert read_back["contentHash"] == draft["contentHash"], read_back
        assert read_back["projectPrincipalId"] != read_back["candidatePrincipalId"], read_back

        print("PASS: real MCP client/server -> CLM auth/runtime -> signed PPAM client -> public/index.php -> durable SQLite")
        print("PASS: MatchingRun creation and RankingRun orchestration through MCP from persisted source snapshots")
        if include_counterproposal:
            print("PASS: bilateral participation negotiation: project counterproposal, superseded-offer rejection, exact revision acceptance")
        print("PASS: durable project-side draft inclusion, candidate read-only access, idempotent replay and stale-revision rejection")
        print("PASS: compensation and weekly-hours terms agreed independently; stale revision, idempotency, ACL and non-binding draft")



if __name__ == "__main__":
    asyncio.run(run())
