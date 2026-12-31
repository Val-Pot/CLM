"""Authenticated MCP handshake smoke test with idempotent test-identity bootstrap."""
from __future__ import annotations

import asyncio
import os
import sys
from urllib.parse import urlsplit, urlunsplit

import httpx
import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


# Stable UUIDv7 key: registration replays the same test project on every run.
CONTRIBUTOR_REGISTRATION_KEY = "0190a000-0000-7000-8000-000000000002"


async def provision_test_identity(endpoint: str, token: str) -> bool:
    """Ensure the second test identity is mapped before ordinary MCP auth.

    The registration endpoint creates an independent test project. It does not
    add this identity to the Founder's project and does not test Contributor ACL.
    """
    if not token:
        print("FAIL Contributor bootstrap: GitHub secret is empty or unavailable")
        return False

    parts = urlsplit(endpoint)
    registration_url = urlunsplit((parts.scheme, parts.netloc, "/registration/project", "", ""))
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(
                registration_url,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Idempotency-Key": CONTRIBUTOR_REGISTRATION_KEY,
                    "Content-Type": "application/json",
                },
                json={
                    "workspace_name": "CLM MCP auth smoke",
                    "project_name": "Contributor auth smoke identity",
                    "project_description": "Dedicated identity bootstrap for MCP authentication smoke tests.",
                },
            )
        if response.status_code not in (200, 201):
            error_code = "unknown"
            try:
                payload = response.json()
                candidate = payload.get("error") if isinstance(payload, dict) else None
                if isinstance(candidate, str) and candidate.isascii() and len(candidate) <= 64:
                    error_code = candidate
            except (ValueError, TypeError):
                pass
            print(
                f"FAIL Contributor bootstrap: registration returned HTTP "
                f"{response.status_code} (error={error_code})"
            )
            return False
        print(
            "PASS Contributor bootstrap: verified identity is mapped "
            "(idempotent independent test project)"
        )
        return True
    except httpx.HTTPError as exc:
        print(f"FAIL Contributor bootstrap: {type(exc).__name__}")
        return False


async def check(label: str, endpoint: str, token: str) -> bool:
    if not token:
        print(f"FAIL {label}: GitHub secret is empty or unavailable")
        return False

    try:
        # MCP SDK 2.4.1 accepts a configured httpx2 client; transport-level
        # headers and timeout keyword arguments were removed from its API.
        async with httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx2.Timeout(15.0, read=30.0),
        ) as http_client:
            async with streamable_http_client(
                endpoint,
                http_client=http_client,
            ) as (read_stream, write_stream, _get_session_id):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    names = sorted(tool.name for tool in tools.tools)
                    print(f"PASS {label}: MCP initialize succeeded; tools/list returned {len(names)} tools")
                    for name in names:
                        print(f"  tool: {name}")
                    return True
    except Exception as exc:
        # Keep credentials and response bodies out of CI logs while preserving
        # the concrete SDK/client error needed to diagnose future failures.
        def describe(error: BaseException) -> str:
            if isinstance(error, BaseExceptionGroup):
                return "; ".join(describe(child) for child in error.exceptions[:3])
            return f"{type(error).__name__}: {str(error).replace(chr(10), ' ')[:180]}"

        print(f"FAIL {label}: {describe(exc)[:500]}")
        return False


async def main() -> int:
    endpoint = os.environ.get("MCP_ENDPOINT", "").strip()
    if not endpoint.startswith("https://") or not endpoint.endswith("/mcp"):
        print("FAIL configuration: endpoint must be an HTTPS URL ending in /mcp")
        return 2

    founder_token = os.environ.get("CLM_TEST_FOUNDER_TOKEN", "")
    contributor_token = os.environ.get("CLM_TEST_CONTRIBUTOR_TOKEN", "")

    # The deployed SQLite database initially contains only the Founder mapping.
    # Bootstrap the second verified identity through the public registration
    # boundary; never write to the server database directly.
    contributor_ready = await provision_test_identity(endpoint, contributor_token)
    founder_ok = await check("Founder", endpoint, founder_token)
    contributor_ok = (
        await check("Contributor test identity", endpoint, contributor_token)
        if contributor_ready else False
    )

    if founder_ok and contributor_ok:
        print("RESULT: both bearer identities passed the authenticated MCP handshake.")
        print(
            "NOTE: Contributor token is a separately registered test identity "
            "with its own project; this smoke test does not prove Project-level ACL differences."
        )
        return 0

    print("RESULT: one or more authenticated MCP handshakes failed.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
