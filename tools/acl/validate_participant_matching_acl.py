#!/usr/bin/env python3
"""Static validator for the candidate Participant Matching ACL extension.

The extension is intentionally inert: it does not seed permissions or authorize
commands. It is checked independently of the base ACL manifest so the existing
57/58-permission catalogue and its approved grants remain unchanged.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


PROJECT_ROLES = (
    "FOUNDER", "PROJECT_MANAGER", "PROJECT_ADMIN", "CONTRIBUTOR",
    "REVIEWER", "OBSERVER", "CONSULTANT",
)
PLATFORM_PRINCIPALS = ("CLM_ADMIN", "CLM_CATALOG_AUTHOR")

EXPECTED = {
    "matching.candidate_profile.manage": {
        "scope": "PROJECT",
        "actor_policy": "OWNING_PROJECT_PARTICIPANT_OR_ACTIVE_OBJECT_SCOPED_DELEGATE",
        "role_grants": {},
        "platform_principal_grants": {},
        "delegable": True,
        "delegation_object_type": "PROJECT_PARTICIPANT",
    },
    "matching.candidate_profile.view_own": {
        "scope": "PROJECT",
        "actor_policy": "OWNING_PROJECT_PARTICIPANT",
        "role_grants": {},
        "platform_principal_grants": {},
        "delegable": False,
        "delegation_object_type": None,
    },
    "matching.candidate_profile.view_selection": {
        "scope": "PROJECT",
        "actor_policy": "PROJECT_SELECTION_SCOPE",
        "role_grants": {
            "FOUNDER": "AUTO", "PROJECT_MANAGER": "EXPLICIT", "REVIEWER": "EXPLICIT",
        },
        "platform_principal_grants": {},
        "delegable": False,
        "delegation_object_type": None,
    },
    "matching.candidate_source.view": {
        "scope": "PROJECT",
        "actor_policy": "PROJECT_SELECTION_SCOPE_AND_SOURCE_VISIBILITY",
        "role_grants": {
            "FOUNDER": "EXPLICIT", "PROJECT_MANAGER": "EXPLICIT", "REVIEWER": "EXPLICIT",
        },
        "platform_principal_grants": {},
        "delegable": False,
        "delegation_object_type": None,
    },
    "matching.requirement.manage": {
        "scope": "PROJECT",
        "actor_policy": "PROJECT_ROLE_ASSIGNMENT",
        "role_grants": {"FOUNDER": "AUTO", "PROJECT_MANAGER": "EXPLICIT"},
        "platform_principal_grants": {},
        "delegable": False,
        "delegation_object_type": None,
    },
    "matching.session.manage": {
        "scope": "PROJECT",
        "actor_policy": "PROJECT_ROLE_ASSIGNMENT",
        "role_grants": {"FOUNDER": "AUTO", "PROJECT_MANAGER": "EXPLICIT"},
        "platform_principal_grants": {},
        "delegable": False,
        "delegation_object_type": None,
    },
    "matching.session.view": {
        "scope": "PROJECT",
        "actor_policy": "PROJECT_ROLE_ASSIGNMENT",
        "role_grants": {
            "FOUNDER": "AUTO", "PROJECT_MANAGER": "EXPLICIT", "REVIEWER": "EXPLICIT",
        },
        "platform_principal_grants": {},
        "delegable": False,
        "delegation_object_type": None,
    },
    "matching.property_definition.manage_project": {
        "scope": "PROJECT",
        "actor_policy": "PROJECT_FOUNDER_OR_AUTHORIZED_PROJECT_DELEGATE",
        "role_grants": {"FOUNDER": "AUTO"},
        "platform_principal_grants": {},
        "delegable": True,
        "delegation_object_type": None,
    },
    "matching.catalog.author": {
        "scope": "PLATFORM",
        "actor_policy": "PLATFORM_PRINCIPAL_ASSIGNMENT",
        "role_grants": {},
        "platform_principal_grants": {"CLM_CATALOG_AUTHOR": "EXPLICIT"},
        "delegable": False,
        "delegation_object_type": None,
    },
    "matching.catalog.publish": {
        "scope": "PLATFORM",
        "actor_policy": "PLATFORM_PRINCIPAL_ASSIGNMENT",
        "role_grants": {},
        "platform_principal_grants": {"CLM_ADMIN": "EXPLICIT"},
        "delegable": False,
        "delegation_object_type": None,
    },
}


def _mapping(row: Any, field: str, code: str, errors: list[str]) -> dict[str, Any]:
    value = row.get(field)
    if not isinstance(value, dict):
        errors.append(f"{code}: {field} must be an object")
        return {}
    return value


def validate_extension(extension: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if extension.get("extension_id") != "clm-participant-matching-acl":
        errors.append("invalid extension_id")
    if extension.get("extension_version") != "1.0.0":
        errors.append("unsupported extension_version")
    if extension.get("parent_manifest") != "config/acl/acl-manifest.v1.json":
        errors.append("invalid parent_manifest")
    if extension.get("parent_manifest_version") != "1.0.0":
        errors.append("unsupported parent_manifest_version")
    if extension.get("status") != "CANDIDATE_NOT_APPROVED":
        errors.append("extension must remain CANDIDATE_NOT_APPROVED")
    if extension.get("effective_authorization") is not False:
        errors.append("candidate extension must not authorize commands")

    role_codes = extension.get("role_codes")
    if not isinstance(role_codes, dict):
        errors.append("role_codes must be an object")
        role_codes = {}
    if tuple(role_codes.get("project_roles", ())) != PROJECT_ROLES:
        errors.append("project role inventory differs from the base ACL")
    if tuple(role_codes.get("platform_principals", ())) != PLATFORM_PRINCIPALS:
        errors.append("platform principal inventory must be CLM_ADMIN and CLM_CATALOG_AUTHOR only")
    if "PLATFORM_OPERATOR" in role_codes.get("platform_principals", ()):
        errors.append("PLATFORM_OPERATOR cannot be a Matching business principal")

    rows = extension.get("permissions")
    if not isinstance(rows, list):
        errors.append("permissions must be an array")
        rows = []
    actual_codes = [row.get("code") for row in rows if isinstance(row, dict)]
    if len(rows) != len(EXPECTED) or set(actual_codes) != set(EXPECTED) or len(actual_codes) != len(set(actual_codes)):
        errors.append("permission inventory must contain each of the ten exact Matching codes once")

    for row in rows:
        if not isinstance(row, dict):
            errors.append("permission row must be an object")
            continue
        code = row.get("code")
        expected = EXPECTED.get(code)
        if expected is None:
            errors.append(f"unknown Matching permission: {code}")
            continue
        for field in ("scope", "actor_policy", "delegable", "delegation_object_type"):
            if row.get(field) != expected[field]:
                errors.append(f"{code}: invalid {field}")
        role_grants = _mapping(row, "role_grants", code, errors)
        platform_grants = row.get("platform_principal_grants", {})
        if not isinstance(platform_grants, dict):
            errors.append(f"{code}: platform_principal_grants must be an object")
            platform_grants = {}
        actual_roles = {
            role: grant.get("grant_type")
            for role, grant in role_grants.items()
            if isinstance(grant, dict)
        }
        actual_platform = {
            role: grant.get("grant_type")
            for role, grant in platform_grants.items()
            if isinstance(grant, dict)
        }
        if actual_roles != expected["role_grants"]:
            errors.append(f"{code}: project role grants differ from the approved candidate matrix")
        if actual_platform != expected["platform_principal_grants"]:
            errors.append(f"{code}: platform principal grants differ from the candidate matrix")
        if role_grants and platform_grants:
            errors.append(f"{code}: project roles and platform principals cannot share one permission grant map")
        for role, grant in list(role_grants.items()) + list(platform_grants.items()):
            if not isinstance(grant, dict):
                errors.append(f"{code}: malformed grant for {role}")
                continue
            if grant.get("approval_status") != "candidate":
                errors.append(f"{code}: every grant must remain candidate")
            if role in PLATFORM_PRINCIPALS and grant.get("grant_type") != "EXPLICIT":
                errors.append(f"{code}: platform principal grants must be explicit")

    expected_pm_allowlist = [
        "matching.candidate_profile.view_selection",
        "matching.candidate_source.view",
        "matching.requirement.manage",
        "matching.session.manage",
        "matching.session.view",
    ]
    if extension.get("project_manager_command_allowlist_additions") != expected_pm_allowlist:
        errors.append("Project Manager Matching command allowlist must exclude property catalog management")

    delegation = extension.get("delegation")
    if not isinstance(delegation, dict):
        errors.append("delegation must be an object")
        delegation = {}
    if delegation.get("transferable_permission_codes") != ["matching.candidate_profile.manage", "matching.property_definition.manage_project"]:
        errors.append("only candidate-profile and project property-definition management may be delegated")
    if delegation.get("object_scoped_delegation_permissions") != {
        "matching.candidate_profile.manage": "PROJECT_PARTICIPANT"
    }:
        errors.append("candidate-profile delegation must be scoped to one ProjectParticipant")
    if delegation.get("project_scoped_delegation_permissions") != ["matching.property_definition.manage_project"]:
        errors.append("project property-definition delegation must be scoped to the whole Project")
    for key in (
        "subdelegation_allowed", "self_delegation_allowed", "scope_may_be_widened",
    ):
        if delegation.get(key) is not False:
            errors.append(f"delegation.{key} must be false")
    for key in (
        "delegator_must_hold_permission_directly",
        "validity_must_be_checked_on_each_use",
        "subject_must_equal_delegator_participant",
    ):
        if delegation.get(key) is not True:
            errors.append(f"delegation.{key} must be true")

    identity = extension.get("platform_identity")
    if not isinstance(identity, dict):
        errors.append("platform_identity must be an object")
        identity = {}
    expected_identity = {
        "principal_type": "REGISTERED_USER",
        "assignment_source": "TRUSTED_PLATFORM_IDENTITY_PROVISIONING",
        "project_role_inheritance": False,
        "workspace_role_inheritance": False,
        "platform_operator_equivalence": False,
        "self_assignment_allowed": False,
        "assignment_audit_required": True,
        "active_user_required": True,
        "valid_interval_required": True,
        "per_version_separation_of_duties": True,
    }
    for key, value in expected_identity.items():
        if identity.get(key) != value:
            errors.append(f"platform_identity.{key} must be {value!r}")

    approval = extension.get("approval_policy")
    if not isinstance(approval, dict):
        errors.append("approval_policy must be an object")
        approval = {}
    if approval.get("approved_grants") != []:
        errors.append("Matching extension must not introduce approved grants")
    if approval.get("all_role_mappings_candidate") is not True:
        errors.append("all Matching grants must remain candidate")
    if approval.get("seed_generation_enabled") is not False:
        errors.append("Matching seed generation must remain disabled")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--root", type=Path, default=Path(__file__).resolve().parents[2],
        help="CLM repository root",
    )
    args = parser.parse_args()
    path = args.root / "config/acl/participant-matching-acl-extension.v1.json"
    extension = json.loads(path.read_text(encoding="utf-8"))
    errors = validate_extension(extension)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(
        "Participant Matching ACL extension valid: "
        f"{len(EXPECTED)} permissions, "
        f"{len(PLATFORM_PRINCIPALS)} distinct platform principals, "
        "candidate-only; authorization and seed generation disabled."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
