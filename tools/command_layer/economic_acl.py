"""Load economic ACL permissions and apply only canonical-register approvals.

The extension remains a non-authorizing catalogue. Its candidate role rows are
promoted in the combined runtime view only when the canonical base manifest's
approved_grants register contains the exact permission, role, and grant type.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Mapping

from .acl_manifest import ManifestPermissionCatalog
from .role_permissions import ApprovedRolePermissionResolver


def load_economic_acl_manifest(
    base_manifest_path: str | Path,
    extension_path: str | Path,
) -> dict[str, object]:
    """Return an in-memory combined manifest for catalog and resolver use."""
    base = json.loads(Path(base_manifest_path).read_text(encoding="utf-8"))
    extension = json.loads(Path(extension_path).read_text(encoding="utf-8"))
    if base.get("manifest_id") != "clm-acl":
        raise ValueError("canonical CLM ACL manifest is invalid")
    if extension.get("extension_id") != "clm-economic-application-acl":
        raise ValueError("economic ACL extension is invalid")
    if extension.get("status") != "CANDIDATE_NOT_APPROVED" or extension.get("effective_authorization") is not False:
        raise ValueError("economic ACL extension must remain non-authorizing")
    if extension.get("parent_manifest_version") != base.get("manifest_version"):
        raise ValueError("economic ACL extension targets a different base manifest version")

    base_permissions = base.get("permissions")
    extension_permissions = extension.get("permissions")
    if not isinstance(base_permissions, list) or not isinstance(extension_permissions, list):
        raise ValueError("ACL permission arrays are invalid")
    approval_policy = base.get("approval_policy")
    approved_rows = approval_policy.get("approved_grants") if isinstance(approval_policy, Mapping) else None
    if not isinstance(approved_rows, list):
        raise ValueError("canonical ACL approved_grants register is invalid")
    approved = {}
    for row in approved_rows:
        if not isinstance(row, Mapping):
            raise ValueError("canonical ACL approval row is invalid")
        key = (row.get("permission_code"), row.get("role_code"))
        grant_type, decision = row.get("grant_type"), row.get("decision")
        if (not all(isinstance(value, str) and value for value in key)
                or grant_type not in {"AUTO", "OWN", "EXPLICIT"}
                or not isinstance(decision, str) or not decision):
            raise ValueError("canonical ACL approval row is incomplete")
        if key in approved:
            raise ValueError("canonical ACL approval register contains a duplicate row")
        approved[key] = (grant_type, decision)

    combined = [dict(item) for item in base_permissions]
    codes = {item.get("code") for item in combined if isinstance(item, Mapping)}
    base_grants = {}
    for permission in combined:
        for role, grant in permission.get("role_grants", {}).items():
            base_grants[(permission.get("code"), role)] = grant
    for key, (grant_type, _) in approved.items():
        if key[0] in codes:
            grant = base_grants.get(key)
            if not isinstance(grant, Mapping) or grant.get("grant_type") != grant_type:
                raise ValueError("canonical ACL approval row does not match a base permission mapping")
            # Keep the mapping's approval_status authoritative. A stale register
            # entry must not reactivate a mapping explicitly returned to candidate.

    matched_extension_approvals = set()
    for item in extension_permissions:
        if not isinstance(item, Mapping):
            raise ValueError("economic ACL permission entry is invalid")
        code = item.get("code")
        grants = item.get("role_grants")
        if not isinstance(code, str) or code in codes:
            raise ValueError("economic ACL permission code is invalid or duplicated")
        if item.get("scope") != "PROJECT" or not isinstance(grants, Mapping) or not grants:
            raise ValueError("economic ACL permission must be Project-scoped with role candidates")
        runtime_grants = {}
        for role, grant in grants.items():
            if not isinstance(role, str) or not isinstance(grant, Mapping):
                raise ValueError("economic ACL role candidate is invalid")
            if grant.get("approval_status") != "candidate":
                raise ValueError("economic ACL extension source must remain candidate-only")
            grant_type = grant.get("grant_type")
            if grant_type not in {"AUTO", "OWN", "EXPLICIT"}:
                raise ValueError("economic ACL grant type is invalid")
            runtime_grant = dict(grant)
            key = (code, role)
            approval = approved.get(key)
            if approval is not None:
                if approval[0] != grant_type:
                    raise ValueError("canonical ACL approval grant type does not match extension candidate")
                runtime_grant["approval_status"] = "approved"
                matched_extension_approvals.add(key)
            runtime_grants[role] = runtime_grant
        runtime_item = dict(item)
        runtime_item["role_grants"] = runtime_grants
        codes.add(code)
        combined.append(runtime_item)

    unknown_extension_approvals = {
        key for key in approved if key not in base_grants and key not in matched_extension_approvals
    }
    if unknown_extension_approvals:
        raise ValueError("canonical ACL approval register references an unknown extension grant")

    scoped = extension.get("object_scoped_delegation_permissions", {})
    if not isinstance(scoped, Mapping):
        raise ValueError("object-scoped Delegation permission map is invalid")
    for code, object_type in scoped.items():
        if code not in codes or object_type != "WORK_ITEM":
            raise ValueError("object-scoped Delegation permission must reference a known WorkItem permission")
    merged = dict(base)
    merged["permissions"] = combined
    merged["object_scoped_delegation_permissions"] = dict(scoped)
    return merged


def build_economic_permission_catalog(
    base_manifest_path: str | Path,
    extension_path: str | Path,
) -> ManifestPermissionCatalog:
    """Build the exact permission/scope catalog for the economic application."""
    manifest = load_economic_acl_manifest(base_manifest_path, extension_path)
    return ManifestPermissionCatalog({
        item["code"]: item["scope"] for item in manifest["permissions"]
    })


def build_economic_role_permission_resolver(
    base_manifest_path: str | Path,
    extension_path: str | Path,
) -> ApprovedRolePermissionResolver:
    """Build a resolver where extension candidates are registered but not grants."""
    return ApprovedRolePermissionResolver(
        load_economic_acl_manifest(base_manifest_path, extension_path)
    )
