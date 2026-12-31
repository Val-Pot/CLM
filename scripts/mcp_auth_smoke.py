""""Read-only authenticated MCP handshake smoke test for the deployed CLM pilot."""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys

from httpx2 import AsyncClient, HTTPStatusError
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.exceptions import MCPError


def describe_failure(exc: BaseException) -> str:
    """Return safe diagnostic details without request headers or response bodies."""
    if isinstance(exc, BaseExceptionGroup):
        return "; ".join(describe_failure(item) for item in exc.exceptions)
    if isinstance(exc, HTTPStatusError):
        return f"HTTPStatusError(status={exc.response.status_code})"
    if isinstance(exc, MCPError):
        error = getattr(exc, "error", None)
        code = getattr(error, "code", None)
        message = getattr(error, "message", None)
        if isinstance(message, str):
            safe = re.sub(r"(?i)bearer\\s+[^\\s,;]+", "Bearer [REDACTED]", message)
            safe = re.sub(r"eyJ[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+", "[REDACTED_JWT]", safe)
            safe = re.sub(r"(?i)(token|secret|authorization)(\\s*[=:]\\s*)[^\\s,;]+", r"\\1\\2[REDACTED]", safe)
            safe = " ".join(safe.split())[:240]
            if isinstance(code, int):
                return f"MCPError(code={code}, message={safe!r})"
            return f"MCPError(message={safe!r})"
        if isinstance(code, int):
            return f"MCPError(code={code})"
        return "MCPError"
    return type(exc).__name__


async def check(label: str, endpoint: str, token: str) -> bool:
    if not token:
        print(f"FAIL {label}: GitHub secret is empty or unavailable")
        return False

    try:
        async def report_response(response):
            request = response.request
            print(f"HTTP {label}: {request.method} {request.url.path} -> {response.status_code}")
            if response.status_code in (401, 403):
                # The CLM auth boundary emits a small JSON error envelope.
                # Read and log only its two documented, non-secret fields.
                try:
                    payload = json.loads(await response.aread())
                    if isinstance(payload, dict):
                        error = payload.get("error")
                        description = payload.get("error_description")
                        if isinstance(error, str) and isinstance(description, str):
                            safe_description = " ".join(description.split())[:160]
                            if error in {"invalid_token", "insufficient_scope", "access_denied"}:
                                print(f"AUTH {label}: {error}: {safe_description}")
                except (ValueError, TypeError):
                    pass

        async with AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=30.0,
            event_hooks={"response": [report_response]},
        ) as http_client:
            async with streamable_http_client(
                endpoint,
                http_client=http_client,
            ) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    names = sorted(tool.name for tool in tools.tools)
                    print(
                        f"PASS {label}: MCP initialize succeeded; "
                        f"tools/list returned {len(names)} tools"
                    )
                    for name in names:
                        print(f"  tool: {name}")
                    return True
    except Exception as exc:
        print(f"FAIL {label}: {describe_failure(exc)}")
        return False


async def main() -> int:
    endpoint = os.environ.get("MCP_ENDPOINT", "").strip()
    if not endpoint.startswith("https://") or not endpoint.endswith("/mcp"):
        print("FAIL configuration: endpoint must be an HTTPS URL ending in /mcp")
        return 2

    founder_ok = await check(
        "Founder",
        endpoint,
        os.environ.get("CLM_TEST_FOUNDER_TOKEN", ""),
    )
    contributor_ok = await check(
        "Contributor",
        endpoint,
        os.environ.get("CLM_TEST_CONTRIBUTOR_TOKEN", ""),
    )
    if founder_ok and contributor_ok:
        print("RESULT: both bearer tokens passed the authenticated MCP handshake.")
        print("NOTE: this smoke test does not yet prove Project-level ACL differences.")
        return 0

    print("RESULT: one or more authenticated MCP handshakes failed.")
    return 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
