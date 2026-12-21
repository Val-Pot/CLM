"""Load the economic ACL extension without mutating the canonical base ACL manifest.

The extension only registers command permission codes and candidate role mappings.
Candidate rows remain inert because ApprovedRolePermissionResolver activates only
rows explicitly present in the base manifest's approved_grants register.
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
    combined = list(base_permissions)
    codes = {item.get("code") for item in combined if isinstance(item, Mapping)}
    for item in extension_permissions:
        if not isinstance(item, Mapping):
            raise ValueError("economic ACL permission entry is invalid")
        code = item.get("code")
        grants = item.get("role_grants")
        if not isinstance(code, str) or code in codes:
            raise ValueError("economic ACL permission code is invalid or duplicated")
        if item.get("scope") != "PROJECT" or not isinstance(grants, Mapping) or not grants:
            raise ValueError("economic ACL permission must be Project-scoped with role candidates")
        for role, grant in grants.items():
            if not isinstance(role, str) or not isinstance(grant, Mapping):
                raise ValueError("economic ACL role candidate is invalid")
            if grant.get("approval_status") != "candidate":
                raise ValueError("economic ACL extension cannot contain approved grants")
            if grant.get("grant_type") not in {"AUTO", "OWN", "EXPLICIT"}:
                raise ValueError("economic ACL grant type is invalid")
        codes.add(code)
        combined.append(dict(item))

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
