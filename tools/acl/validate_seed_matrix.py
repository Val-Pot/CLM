#!/usr/bin/env python3
"""Static validator for the CLM ACL role-permission design matrix.

This validates documentation artifacts only. It does not connect to MySQL,
create seed rows, or prove runtime authorization behavior.
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROLE_COLUMNS = (
    "Workspace Administrator",
    "Founder",
    "Project Manager",
    "Contributor",
    "Reviewer",
    "Observer",
    "Consultant",
    "Platform Operator",
)
ROLE_CODES = {
    "WORKSPACE_ADMINISTRATOR",
    "FOUNDER",
    "PROJECT_MANAGER",
    "CONTRIBUTOR",
    "REVIEWER",
    "OBSERVER",
    "CONSULTANT",
}
CELL_VALUES = {"AUTO", "OWN", "EXPLICIT", "—"}
ELEVATED = {
    "audit.view",
    "ledger.adjust",
    "delegation.manage",
    "project.restore",
    "project.export",
}
MATRIX_ROW = re.compile(
    r"^\|\s*\x60(?P<code>[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)\x60\s*\|"
    r"\s*(?P<scope>WORKSPACE|PROJECT|BOTH)\s*\|(?P<tail>.*)$"
)
CATALOG_CODE = re.compile(r"^- ([a-z][a-z0-9_]*(?:\.[a-z0-9_]+)+)$")
TEST_ID = re.compile(r"ACL-SEED-(\d{3})")


def read_inputs(root: Path) -> tuple[str, str, str]:
    matrix_path = root / "docs/CLM_ROLE_PERMISSION_SEED_MATRIX.md"
    catalog_path = root / "docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md"
    tests_path = root / "docs/CLM_ACL_SEED_VALIDATION_AND_TESTS.md"
    return (
        matrix_path.read_text(encoding="utf-8"),
        catalog_path.read_text(encoding="utf-8"),
        tests_path.read_text(encoding="utf-8"),
    )


def parse_matrix(source: str) -> list[dict[str, str]]:
    rows = []
    for line in source.splitlines():
        match = MATRIX_ROW.match(line)
        if not match:
            continue
        tail = [cell.strip() for cell in match.group("tail").split("|")]
        # tail begins with Workspace Administrator and ends with a trailing
        # separator after the rationale cell.
        if len(tail) < 9:
            raise ValueError(f"Malformed permission row: {line}")
        role_values = tail[:8]
        if len(role_values) != 8:
            raise ValueError(f"Expected 8 role/principal cells: {line}")
        rows.append({
            "code": match.group("code"),
            "scope": match.group("scope"),
            **{f"role_{i}": role_values[i] for i in range(8)},
        })
    return rows


def parse_catalog(source: str) -> list[str]:
    start = source.find("### 17.1. Состав permission-каталога")
    end = source.find("### 17.2.", start)
    if start < 0 or end < 0:
        raise ValueError("Physical ACL catalog sections 17.1/17.2 not found")
    section = source[start:end]
    return [
        match.group(1)
        for line in section.splitlines()
        if (match := CATALOG_CODE.match(line))
    ]


def validate(root: Path) -> tuple[list[str], dict[str, object]]:
    matrix_text, catalog_text, tests_text = read_inputs(root)
    errors: list[str] = []
    rows = parse_matrix(matrix_text)
    catalog_codes = parse_catalog(catalog_text)
    codes = [row["code"] for row in rows]
    by_code = {row["code"]: row for row in rows}

    if len(catalog_codes) != 57 or len(set(catalog_codes)) != 57:
        errors.append(
            f"Physical catalog must contain 57 unique codes; got "
            f"{len(catalog_codes)} entries / {len(set(catalog_codes))} unique"
        )
    if len(rows) != 57 or len(set(codes)) != 57:
        errors.append(
            f"Matrix must contain 57 unique rows; got {len(rows)} rows / "
            f"{len(set(codes))} unique"
        )
    if set(catalog_codes) != set(codes):
        errors.append(
            "Catalog/matrix mismatch: "
            f"missing={sorted(set(catalog_codes) - set(codes))}; "
            f"extra={sorted(set(codes) - set(catalog_codes))}"
        )

    for row in rows:
        for i in range(8):
            value = row[f"role_{i}"]
            if value not in CELL_VALUES:
                errors.append(f"{row['code']}: invalid cell value {value!r}")
        # Scope compatibility applies to every grant type, including EXPLICIT.
        ws_value = row["role_0"]
        if row["scope"] == "PROJECT" and ws_value != "—":
            errors.append(f"{row['code']}: Workspace Administrator cannot receive a Project-scope grant")
        for i in range(1, 7):
            value = row[f"role_{i}"]
            if row["scope"] == "WORKSPACE" and value != "—":
                errors.append(f"{row['code']}: ProjectRole column {i} cannot receive a Workspace-scope grant")
        if row["scope"] == "BOTH":
            if row["code"] != "audit.view":
                errors.append(f"{row['code']}: BOTH is not in the allowlist")
            if any(row[f"role_{i}"] in {"AUTO", "OWN"} for i in range(8)):
                errors.append("audit.view/BOTH must never be a base AUTO/OWN grant")

    # Platform Operator is column 7; it is a technical principal, not a role.
    if any(row["role_7"] != "—" for row in rows):
        errors.append("Platform Operator has a business grant in the matrix")
    # Consultant is column 6 and receives no base grants.
    if any(row["role_6"] in {"AUTO", "OWN"} for row in rows):
        errors.append("Consultant has an AUTO/OWN base grant")
    # PM is column 2: project.view is the only base grant.
    pm_base = {
        row["code"] for row in rows
        if row["role_2"] in {"AUTO", "OWN"}
    }
    if pm_base != {"project.view"}:
        errors.append(f"PM base grants must equal {{project.view}}; got {sorted(pm_base)}")
    # Founder is column 1: own-only operational rights require the Contributor role.
    if any(row["role_1"] == "OWN" for row in rows):
        errors.append("Founder inherits OWN grants; require Contributor role or explicit grant")
    # Approved CON-01: Contributor receives OWN evidence.view, guarded at runtime by owner/parent/project/membership checks.\n    evidence_view = by_code.get("evidence.view")\n    if evidence_view and evidence_view["role_3"] != "OWN":\n        errors.append("evidence.view must grant Contributor OWN per approved CON-01")\n    # Access Model requires explicit work_log.view_project for Observer.
    observer_worklog = by_code.get("work_log.view_project")
    if observer_worklog and observer_worklog["role_5"] != "EXPLICIT":
        errors.append("Observer work_log.view_project must be EXPLICIT per Access Model")
    # Access Model role table marks these project-wide reads as conditional.
    conditional_reads = {
        "contribution_input.view_project": (4, 5),
        "measurement.view": (4, 5),
        "ledger.view_project": (4, 5),
        "project.decision.view": (3, 4, 5),
        "governance.decision.view": (3, 4, 5),
    }
    for code, role_indices in conditional_reads.items():
        row = by_code.get(code)
        if row:
            for role_index in role_indices:
                if row[f"role_{role_index}"] != "EXPLICIT":
                    errors.append(f"{code}: conditional project-wide read must be EXPLICIT")
    for code in ELEVATED:
        row = by_code.get(code)
        if row is None:
            errors.append(f"Elevated permission missing: {code}")
        elif any(row[f"role_{i}"] in {"AUTO", "OWN"} for i in range(8)):
            errors.append(f"{code} must not have AUTO/OWN base grants")

    if not ROLE_CODES.issubset(set(re.findall(r"\b[A-Z][A-Z_]{2,}\b", matrix_text))):
        errors.append("Matrix does not state all seven normative role codes")
    test_ids = sorted(set(TEST_ID.findall(tests_text)))
    if test_ids != [f"{i:03d}" for i in range(1, 89)]:
        errors.append(f"Expected ACL-SEED-001..088; found {test_ids}")

    report = {
        "catalog_entries": len(catalog_codes),
        "catalog_unique": len(set(catalog_codes)),
        "matrix_rows": len(rows),
        "matrix_unique": len(set(codes)),
        "role_codes": sorted(ROLE_CODES),
        "test_cases": len(test_ids),
        "pm_base_grants": sorted(pm_base),
        "errors": errors,
    }
    return errors, report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    try:
        errors, report = validate(args.root)
    except (OSError, ValueError) as exc:
        report = {"errors": [str(exc)]}
        errors = report["errors"]
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print("ACL design validation: " + ("PASS" if not errors else "FAIL"))
        for key, value in report.items():
            if key != "errors":
                print(f"- {key}: {value}")
        for error in errors:
            print(f"ERROR: {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
