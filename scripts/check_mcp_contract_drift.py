"""Fail CI when MCP implementation changes omit contract and test updates."""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import PurePosixPath


CONTRACT = "docs/MCP_PROTOCOL_CONTRACT.md"
MCP_TEST_PREFIXES = ("tests/mcp/", "tests/acl/")
MCP_IMPLEMENTATION_PREFIXES = ("tools/mcp_server/",)
MCP_IMPLEMENTATION_FILES = {
    "scripts/mcp_auth_smoke.py",
    "requirements-mcp-pilot.txt",
    "requirements-server-pilot.txt",
}
MCP_CATALOG_FILES = {
    "docs/mcp_tool_catalog.v1.json",
    "tools/mcp_server/operation_dto_contracts.py",
}


def changed_paths(base: str) -> set[str]:
    result = subprocess.run(
        ["git", "diff", "--name-only", "--diff-filter=ACMR", f"{base}...HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return {line.strip() for line in result.stdout.splitlines() if line.strip()}


def check(paths: set[str]) -> list[str]:
    implementation_changed = any(
        path.startswith(MCP_IMPLEMENTATION_PREFIXES) or path in MCP_IMPLEMENTATION_FILES
        for path in paths
    )
    catalogue_changed = any(path in MCP_CATALOG_FILES for path in paths)
    errors: list[str] = []

    if implementation_changed and CONTRACT not in paths:
        errors.append(f"MCP implementation changed without updating {CONTRACT}")

    if (implementation_changed or catalogue_changed) and not any(
        path.startswith(MCP_TEST_PREFIXES) for path in paths
    ):
        errors.append("MCP implementation/catalogue changed without an MCP contract test update")

    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", required=True, help="Git ref to compare with HEAD")
    args = parser.parse_args()

    try:
        paths = changed_paths(args.base)
    except subprocess.CalledProcessError as exc:
        print(exc.stderr or str(exc), file=sys.stderr)
        return 2

    errors = check(paths)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        print("MCP contract drift check: FAIL")
        return 1

    print(f"MCP contract drift check: PASS ({len(paths)} changed paths inspected)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
