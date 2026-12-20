"""Read-only permission-code/scope adapter for the candidate ACL manifest.

This validates command declarations against the registered catalog only.
It does not activate candidate role grants or perform runtime authorization.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Protocol

from .handler import CommandError


class PermissionCatalog(Protocol):
    def require(self, permission: str, scope: str) -> None: ...


class ManifestPermissionCatalog:
    """Exact, case-sensitive permission lookup from the versioned ACL manifest."""

    def __init__(self, permissions: dict[str, str]) -> None:
        self._permissions = dict(permissions)

    @classmethod
    def from_path(cls, path: Path) -> "ManifestPermissionCatalog":
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("manifest_id") != "clm-acl":
            raise ValueError("Invalid CLM ACL manifest")
        entries = data.get("permissions")
        if not isinstance(entries, list):
            raise ValueError("ACL manifest permissions must be an array")
        permissions: dict[str, str] = {}
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError("ACL manifest permission entry must be an object")
            code, scope = entry.get("code"), entry.get("scope")
            if not isinstance(code, str) or not isinstance(scope, str):
                raise ValueError("ACL manifest permission code/scope must be strings")
            if code in permissions:
                raise ValueError(f"Duplicate ACL permission code: {code}")
            if scope not in {"WORKSPACE", "PROJECT", "BOTH"}:
                raise ValueError(f"Invalid ACL scope for {code}: {scope}")
            permissions[code] = scope
        return cls(permissions)

    def require(self, permission: str, scope: str) -> None:
        registered_scope = self._permissions.get(permission)
        if registered_scope is None:
            raise CommandError("FORBIDDEN", "permission is not registered")
        if scope not in {"WORKSPACE", "PROJECT"}:
            raise CommandError("INVALID_REQUEST", "unsupported command scope")
        if registered_scope not in {scope, "BOTH"}:
            raise CommandError("FORBIDDEN", "permission scope does not match command scope")
