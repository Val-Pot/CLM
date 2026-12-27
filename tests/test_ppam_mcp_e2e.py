"""Real MCP client/server E2E against the CI-only PPAM PHP HTTP service."""
from __future__ import annotations

import asyncio
import json
import os

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


MCP_URL = os.environ.get("PPAM_MCP_URL", "http://127.0.0.1:8765/mcp")


def unpack(result):
    if result.isError:
        messages = [
            item.text for item in (result.content or [])
            if getattr(item, "type", None) == "text"
        ]
        return {"_error": True, "message": " ".join(messages)}
    structured = getattr(result, "structuredContent", None)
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


async def connect(token: str):
    http_client = httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=10.0,
    )
    transport = streamable_http_client(MCP_URL, http_client=http_client)
    streams = await transport.__aenter__()
    session = ClientSession(streams[0], streams[1])
    await session.__aenter__()
    await session.initialize()
    return transport, session, http_client


async def call(session, name: str, arguments: dict | None = None):
    result = await session.call_tool(name, arguments or {})
    return unpack(result)


async def run():
    project_transport, project, project_http = await connect("project-token")
    candidate_transport, candidate, candidate_http = await connect("candidate-token")
    unknown_transport, unknown, unknown_http = await connect("unmapped-ppam-token")
    try:
        # CLM authenticates this identity, but PPAM's own identity mapping denies it.
        denied = await call(unknown, "ppam.negotiation.get")
        assert denied.get("_error") is True, denied
        assert "FORBIDDEN" in denied.get("message", ""), denied

        started = await call(
            project,
            "ppam.negotiation.start",
            {"idempotency_key": "e2e-start-001"},
        )
        assert started["status"] == "OPEN", started
        assert started["eventCount"] == 0, started

        rate_args = {
            "property_id": "p-rate",
            "value": 30.0,
            "expected_property_revision": 0,
            "idempotency_key": "e2e-rate-propose-001",
        }
        proposed = await call(candidate, "ppam.negotiation.propose", rate_args)
        assert proposed["properties"]["p-rate"]["status"] == "PROPOSED", proposed

        # Same key and exact payload must replay the same event, not append another.
        replayed = await call(candidate, "ppam.negotiation.propose", rate_args)
        assert replayed["eventCount"] == proposed["eventCount"] == 1, replayed

        stale = await call(
            project,
            "ppam.negotiation.accept",
            {
                "property_id": "p-rate",
                "proposal_revision": 9,
                "expected_property_revision": 1,
                "idempotency_key": "e2e-rate-stale-001",
            },
        )
        assert stale.get("_error") is True, stale
        assert "STATE_CONFLICT" in stale.get("message", ""), stale

        accepted = await call(
            project,
            "ppam.negotiation.accept",
            {
                "property_id": "p-rate",
                "proposal_revision": 1,
                "expected_property_revision": 1,
                "idempotency_key": "e2e-rate-accept-001",
            },
        )
        assert accepted["properties"]["p-rate"]["status"] == "AGREED", accepted

        hours = await call(
            project,
            "ppam.negotiation.propose",
            {
                "property_id": "p-hours",
                "value": 20.0,
                "expected_property_revision": 0,
                "idempotency_key": "e2e-hours-propose-001",
            },
        )
        assert hours["properties"]["p-hours"]["status"] == "PROPOSED", hours

        hours_accepted = await call(
            candidate,
            "ppam.negotiation.accept",
            {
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
                "expected_session_revision": 4,
                "idempotency_key": "e2e-complete-001",
            },
        )
        assert completed["status"] == "COMPLETE", completed
        assert completed["eventCount"] == 5, completed

        draft = await call(
            project,
            "ppam.draft.compose",
            {
                "draft_id": "e2e-draft-001",
                "draft_version": 1,
                "idempotency_key": "e2e-draft-compose-001",
            },
        )
        assert draft["status"] == "COMPLETE", draft
        assert len(draft["terms"]) == 2, draft
        assert len(draft["qualifications"]) == 1, draft
        assert "Non-binding PPAM draft" in draft["bindingNotice"], draft

        read_back = await call(candidate, "ppam.draft.get")
        assert read_back["contentHash"] == draft["contentHash"], read_back
        assert read_back["projectPrincipalId"] != read_back["candidatePrincipalId"], read_back

        print("PASS: real MCP client/server -> CLM auth/runtime -> Python PPAM adapter -> PHP 8.2 domain core")
        print("PASS: two independent identities, PPAM authorization denial, negotiation, stale revision, idempotency, draft")
    finally:
        await project.__aexit__(None, None, None)
        await project_transport.__aexit__(None, None, None)
        await candidate.__aexit__(None, None, None)
        await candidate_transport.__aexit__(None, None, None)
        await unknown.__aexit__(None, None, None)
        await unknown_transport.__aexit__(None, None, None)
        await project_http.aclose()
        await candidate_http.aclose()
        await unknown_http.aclose()


if __name__ == "__main__":
    asyncio.run(run())
