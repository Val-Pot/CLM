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
    "Project Admin",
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
    "PROJECT_ADMIN",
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
        if len(tail) < 10:
            raise ValueError(f"Malformed permission row: {line}")
        role_values = tail[:9]
        if len(role_values) != 9:
            raise ValueError(f"Expected 8 role/principal cells: {line}")
        rows.append({
            "code": match.group("code"),
            "scope": match.group("scope"),
            **{f"role_{i}": role_values[i] for i in range(9)},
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



def read_manifest(root: Path) -> dict[str, object]:
    manifest_path = root / "config/acl/acl-manifest.v1.json"
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def read_manifest_schema(root: Path) -> dict[str, object]:
    schema_path = root / "config/acl/acl-manifest.schema.json"
    return json.loads(schema_path.read_text(encoding="utf-8"))


def read_acl_extension(root: Path) -> dict[str, object]:
    extension_path = root / "config/acl/economic-application-acl-extension.v1.json"
    return json.loads(extension_path.read_text(encoding="utf-8"))


def validate_manifest(manifest: dict[str, object], rows: list[dict[str, str]], catalog_codes: list[str], extension: dict[str, object] | None = None) -> list[str]:
    errors: list[str] = []
    if manifest.get("$schema") != "./acl-manifest.schema.json":
        errors.append("Manifest must reference the checked-in JSON schema")
    if manifest.get("manifest_id") != "clm-acl":
        errors.append("Manifest id must be clm-acl")
    if manifest.get("manifest_version") != "1.0.0":
        errors.append("Unsupported ACL manifest version")
    if manifest.get("manifest_status") != "candidate":
        errors.append("Manifest must remain candidate until all role grants are approved")
    if manifest.get("effective_seed_generation") is not False:
        errors.append("Seed generation must remain disabled while grants are candidate")

    permissions = manifest.get("permissions")
    if not isinstance(permissions, list):
        errors.append("Manifest permissions must be an array")
        permissions = []
    manifest_codes = [item.get("code") for item in permissions if isinstance(item, dict)]
    if len(manifest_codes) != len(permissions) or len(set(manifest_codes)) != len(manifest_codes):
        errors.append("Manifest permission codes must be valid and unique")
    if set(manifest_codes) != set(catalog_codes):
        errors.append("Manifest/physical catalog mismatch")

    row_by_code = {row["code"]: row for row in rows}
    manifest_by_code = {item.get("code"): item for item in permissions if isinstance(item, dict)}
    role_code_by_column = {
        0: "WORKSPACE_ADMINISTRATOR",
        1: "FOUNDER",
        2: "PROJECT_MANAGER",
        3: "PROJECT_ADMIN",
        4: "CONTRIBUTOR",
        5: "REVIEWER",
        6: "OBSERVER",
        7: "CONSULTANT",
        8: "PLATFORM_OPERATOR",
    }
    candidate_count = 0
    candidate_base_count = 0
    candidate_explicit_count = 0
    approved_grants = []
    for code, row in row_by_code.items():
        item = manifest_by_code.get(code)
        if not isinstance(item, dict):
            errors.append(f"Manifest permission missing or malformed: {code}")
            continue
        if item.get("scope") != row["scope"]:
            errors.append(f"{code}: manifest scope differs from role matrix")
        grants = item.get("role_grants", {})
        if not isinstance(grants, dict):
            errors.append(f"{code}: role_grants must be an object")
            continue
        expected_roles = set()
        for column, role_code in role_code_by_column.items():
            cell = row[f"role_{column}"]
            grant = grants.get(role_code)
            if cell == "—":
                if grant is not None:
                    errors.append(f"{code}: unexpected manifest mapping for {role_code}")
                continue
            expected_roles.add(role_code)
            if not isinstance(grant, dict):
                errors.append(f"{code}: missing manifest mapping for {role_code}")
                continue
            if grant.get("grant_type") != cell:
                errors.append(f"{code}: grant type mismatch for {role_code}")
            approval = grant.get("approval_status")
            if approval not in {"approved", "candidate"}:
                errors.append(f"{code}: invalid approval status for {role_code}")
            elif approval == "candidate":
                candidate_count += 1
                if grant.get("grant_type") in {"AUTO", "OWN"}:
                    candidate_base_count += 1
                elif grant.get("grant_type") == "EXPLICIT":
                    candidate_explicit_count += 1
            else:
                approved_grants.append({
                    "permission_code": code,
                    "role_code": role_code,
                    "grant_type": cell,
                })
        if set(grants) != expected_roles:
            errors.append(f"{code}: manifest role mapping set differs from matrix")

    approval_policy = manifest.get("approval_policy", {})
    if not isinstance(approval_policy, dict):
        errors.append("approval_policy must be an object")
        approval_policy = {}
    if approval_policy.get("pending_mapping_count") != candidate_count:
        errors.append("approval_policy.pending_mapping_count does not match manifest")
    if approval_policy.get("candidate_base_seed_mapping_count") != candidate_base_count:
        errors.append("approval_policy.candidate_base_seed_mapping_count does not match manifest")
    if approval_policy.get("candidate_explicit_mapping_count") != candidate_explicit_count:
        errors.append("approval_policy.candidate_explicit_mapping_count does not match manifest")
    approved_declared = approval_policy.get("approved_grants", [])
    if extension is not None:
        extension_permissions = extension.get("permissions", [])
        if not isinstance(extension_permissions, list):
            errors.append("Economic ACL extension permissions must be an array")
            extension_permissions = []
        for permission in extension_permissions:
            if not isinstance(permission, dict) or permission.get("scope") != "PROJECT":
                errors.append("Economic ACL extension contains an invalid permission row")
                continue
            role_grants = permission.get("role_grants", {})
            if not isinstance(role_grants, dict):
                errors.append(f"{permission.get('code')}: extension role_grants must be an object")
                continue
            for role_code, grant in role_grants.items():
                if not isinstance(grant, dict) or grant.get("approval_status") != "candidate":
                    errors.append(f"{permission.get('code')}: extension source rows must remain candidate")
                    continue
                key = (permission.get("code"), role_code, grant.get("grant_type"))
                if any(
                    isinstance(row, dict)
                    and (row.get("permission_code"), row.get("role_code"), row.get("grant_type")) == key
                    for row in approved_declared
                ):
                    approved_grants.append({
                        "permission_code": permission["code"],
                        "role_code": role_code,
                        "grant_type": grant["grant_type"],
                    })
    approved_actual = sorted(approved_grants, key=lambda x: (x["permission_code"], x["role_code"]))
    approved_expected = sorted(
        [
            {"permission_code": x.get("permission_code"), "role_code": x.get("role_code"), "grant_type": x.get("grant_type")}
            for x in approved_declared if isinstance(x, dict)
        ],
        key=lambda x: (x["permission_code"], x["role_code"]),
    )
    if approved_actual != approved_expected:
        errors.append("approval_policy.approved_grants does not match approved role mappings")

    role_codes = manifest.get("role_codes", {})
    if not isinstance(role_codes, dict) or set(role_codes.get("workspace_roles", [])) != {"WORKSPACE_ADMINISTRATOR"} or set(role_codes.get("project_roles", [])) != {"FOUNDER", "PROJECT_MANAGER", "PROJECT_ADMIN", "CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT"} or set(role_codes.get("technical_principals", [])) != {"PLATFORM_OPERATOR"}:
        errors.append("Manifest normative role codes are incomplete or unexpected")
    allowlists = manifest.get("role_assignment_allowlists", {})
    expected_allowlists = {
        "FOUNDER": ["PROJECT_MANAGER", "PROJECT_ADMIN", "CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT"],
        "PROJECT_MANAGER": ["CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT"],
        "PROJECT_ADMIN": ["PROJECT_MANAGER", "CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT"],
        "REVIEWER": [], "CONTRIBUTOR": [], "OBSERVER": [], "CONSULTANT": [],
    }
    if allowlists != expected_allowlists:
        errors.append("Role assignment allowlists differ from approved FND-01 decision")
    reviewer = manifest.get("reviewer_assignment", {})
    if (
        not isinstance(reviewer, dict)
        or reviewer.get("entity") != "WorkLogCorrectionReviewerAssignment"
        or reviewer.get("table") != "work_log_correction_reviewer_assignments"
        or reviewer.get("permission_code") != "contribution.review.work"
        or reviewer.get("command_guard") != "ASSIGN_REVIEWER"
        or reviewer.get("assigner_role_codes") != ["FOUNDER", "PROJECT_MANAGER"]
        or reviewer.get("target_role_code") != "REVIEWER"
        or reviewer.get("scope") != "WORK_LOG_CORRECTION"
        or reviewer.get("max_active_assignments_per_correction") != 1
        or reviewer.get("co02_recheck_on_each_item_decision") is not True
        or reviewer.get("reassignment_atomic") is not True
        or reviewer.get("same_project_required") is not True
        or reviewer.get("active_project_participant_required") is not True
        or reviewer.get("active_reviewer_role_required") is not True
        or reviewer.get("close_assignment_on_role_or_membership_loss") is not True
        or reviewer.get("not_applicable_review_allowed") is not False
        or reviewer.get("assignment_reason_required") is not True
        or reviewer.get("revocation_reason_required") is not True
        or reviewer.get("audit_event_required") is not True
        or reviewer.get("project_anchor_lock_required") is not True
        or reviewer.get("lock_order") != ["PROJECT","CONTRIBUTION_INPUT","CONTRIBUTION_INPUT_VALUE","WORK_LOG","MEASUREMENT_RECORD","VERIFICATION_RECORD","ACCEPTANCE","CONTRIBUTION","CONTRIBUTION_VALUATION","LEDGER_ENTRY","WORK_LOG_CORRECTION","WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT","WORK_LOG_CORRECTION_REVIEW_ITEM","REVIEW_LOCK_REGISTRY","PROJECT_PARTICIPANT","PROJECT_ROLE_ASSIGNMENT"]
        or reviewer.get("role_loss_closes_assignment_atomically") is not True
        or reviewer.get("assignment_record_immutable_except_revocation") is not True
        or reviewer.get("previous_item_decisions_preserved_on_reassignment") is not True
        or reviewer.get("review_action_actor_must_match_assignment") is not True
    ):
        errors.append("Reviewer assignment constraints differ from approved REV-01 decision")
    delegation = manifest.get("delegation", {})
    if (
        not isinstance(delegation, dict)
        or delegation.get("transferable_permission_codes") != ["contribution_input.create_for_other"]
        or delegation.get("subdelegation_allowed") is not False
        or delegation.get("self_delegation_allowed") is not False
        or delegation.get("delegator_must_hold_permission_directly") is not True
        or delegation.get("scope_may_be_widened") is not False
        or delegation.get("validity_must_be_checked_on_each_use") is not True
    ):
        errors.append("Delegation constraints differ from approved DEL-01 decision")
    constraints = manifest.get("constraints", {})
    if (
        not isinstance(constraints, dict)
        or constraints.get("platform_operator_business_grants_allowed") is not False
        or constraints.get("founder_self_assignment_allowed") is not False
        or constraints.get("founder_role_changes_require_collective_project_decision") is not True
        or constraints.get("unknown_permission_or_role_fails_validation") is not True
    ):
        errors.append("Manifest global ACL constraints differ from approved decisions")
    return errors

def validate(root: Path) -> tuple[list[str], dict[str, object]]:
    matrix_text, catalog_text, tests_text = read_inputs(root)
    errors: list[str] = []
    rows = parse_matrix(matrix_text)
    catalog_codes = parse_catalog(catalog_text)
    manifest = read_manifest(root)
    extension = read_acl_extension(root)
    errors.extend(validate_manifest(manifest, rows, catalog_codes, extension))
    codes = [row["code"] for row in rows]
    by_code = {row["code"]: row for row in rows}

    if len(catalog_codes) != 58 or len(set(catalog_codes)) != 58:
        errors.append(
            f"Physical catalog must contain 58 unique codes; got "
            f"{len(catalog_codes)} entries / {len(set(catalog_codes))} unique"
        )
    if len(rows) != 58 or len(set(codes)) != 58:
        errors.append(
            f"Matrix must contain 58 unique rows; got {len(rows)} rows / "
            f"{len(set(codes))} unique"
        )
    if set(catalog_codes) != set(codes):
        errors.append(
            "Catalog/matrix mismatch: "
            f"missing={sorted(set(catalog_codes) - set(codes))}; "
            f"extra={sorted(set(codes) - set(catalog_codes))}"
        )

    for row in rows:
        for i in range(9):
            value = row[f"role_{i}"]
            if value not in CELL_VALUES:
                errors.append(f"{row['code']}: invalid cell value {value!r}")
        # Scope compatibility applies to every grant type, including EXPLICIT.
        ws_value = row["role_0"]
        if row["scope"] == "PROJECT" and ws_value != "—":
            errors.append(f"{row['code']}: Workspace Administrator cannot receive a Project-scope grant")
        for i in range(1, 8):
            value = row[f"role_{i}"]
            if row["scope"] == "WORKSPACE" and value != "—":
                errors.append(f"{row['code']}: ProjectRole column {i} cannot receive a Workspace-scope grant")
        if row["scope"] == "BOTH":
            if row["code"] != "audit.view":
                errors.append(f"{row['code']}: BOTH is not in the allowlist")
            if any(row[f"role_{i}"] in {"AUTO", "OWN"} for i in range(8)):
                errors.append("audit.view/BOTH must never be a base AUTO/OWN grant")

    # Platform Operator is column 7; it is a technical principal, not a role.
    if any(row["role_8"] != "—" for row in rows):
        errors.append("Platform Operator has a business grant in the matrix")
    # Consultant is column 6 and receives no base grants.
    if any(row["role_7"] in {"AUTO", "OWN"} for row in rows):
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
    # Approved CON-01: Contributor receives OWN evidence.view, guarded at runtime by owner/parent/project/membership checks.
    evidence_view = by_code.get("evidence.view")
    if evidence_view and evidence_view["role_4"] != "OWN":
        errors.append("evidence.view must grant Contributor OWN per approved CON-01")
    # Access Model requires explicit work_log.view_project for Observer.
    observer_worklog = by_code.get("work_log.view_project")
    if observer_worklog and observer_worklog["role_6"] != "EXPLICIT":
        errors.append("Observer work_log.view_project must be EXPLICIT per Access Model")
    # Access Model role table marks these project-wide reads as conditional.
    conditional_reads = {
        "contribution_input.view_project": (5, 6),
        "measurement.view": (5, 6),
        "ledger.view_project": (5, 6),
        "project.decision.view": (4, 5, 6),
        "governance.decision.view": (4, 5, 6),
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
    if test_ids != [f"{i:03d}" for i in range(1, 94)]:
        errors.append(f"Expected ACL-SEED-001..093; found {test_ids}")

    report = {
        "catalog_entries": len(catalog_codes),
        "catalog_unique": len(set(catalog_codes)),
        "matrix_rows": len(rows),
        "matrix_unique": len(set(codes)),
        "role_codes": sorted(ROLE_CODES),
        "test_cases": len(test_ids),
        "manifest_version": manifest.get("manifest_version"),
        "manifest_status": manifest.get("manifest_status"),
        "seed_generation_enabled": manifest.get("effective_seed_generation"),
        "manifest_permissions": len(manifest.get("permissions", [])),
        "pending_role_mappings": manifest.get("approval_policy", {}).get("pending_mapping_count"),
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
