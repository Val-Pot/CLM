"""Trusted platform-principal authorization contract for Participant Matching.

This is a persistence-neutral adapter boundary, not a production identity store.
The source must be the trusted platform identity provisioning contour. Candidate
ACL grants remain inert unless an explicitly approved catalog is injected.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

TRUSTED_ASSIGNMENT_SOURCE = "TRUSTED_PLATFORM_IDENTITY_PROVISIONING"
PLATFORM_SCOPE = "PLATFORM"
PLATFORM_PRINCIPALS = frozenset({"CLM_ADMIN", "CLM_CATALOG_AUTHOR"})
PLATFORM_PERMISSION_PRINCIPALS = {
    "matching.catalog.author": "CLM_CATALOG_AUTHOR",
    "matching.catalog.publish": "CLM_ADMIN",
}

class PlatformAuthorizationError(Exception):
    """Fail-closed platform authorization failure."""

def _utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise PlatformAuthorizationError("platform assignment timestamp is invalid")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PlatformAuthorizationError("platform assignment timestamp is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise PlatformAuthorizationError("platform assignment timestamp must be UTC")
    return parsed

@dataclass(frozen=True)
class TrustedPlatformAssignment:
    user_id: bytes
    principal_code: str
    scope: str
    valid_from: str
    valid_to: str | None
    status: str
    revoked_at: str | None
    assigned_by_user_id: bytes
    source: str

@dataclass(frozen=True)
class TrustedPlatformIdentitySnapshot:
    user_id: bytes
    user_active: bool
    source: str
    assignments: tuple[TrustedPlatformAssignment, ...]

class PlatformIdentityProvider(Protocol):
    """Only a trusted provisioning adapter may implement this port."""
    def load_snapshot(self, user_id: bytes) -> TrustedPlatformIdentitySnapshot: ...

@dataclass(frozen=True)
class ApprovedPlatformPermission:
    permission_code: str
    principal_code: str
    grant_type: str = "EXPLICIT"

@dataclass(frozen=True)
class PlatformPermissionDecision:
    user_id: bytes
    permission_code: str
    principal_code: str
    scope: str = PLATFORM_SCOPE

class ApprovedPlatformPermissionResolver:
    """Resolve exact PLATFORM grants from an explicitly approved catalog.

    The approved_permissions input must come from a separately approved ACL
    source. A candidate extension with no approved grants naturally denies.
    """
    def __init__(self, identity_provider: PlatformIdentityProvider,
                 approved_permissions: tuple[ApprovedPlatformPermission, ...]):
        if not callable(getattr(identity_provider, "load_snapshot", None)):
            raise ValueError("trusted platform identity provider is required")
        self._identity_provider = identity_provider
        mapping = {}
        for row in approved_permissions:
            if not isinstance(row, ApprovedPlatformPermission):
                raise ValueError("approved platform permission rows are required")
            if row.principal_code not in PLATFORM_PRINCIPALS or row.grant_type != "EXPLICIT":
                raise ValueError("invalid approved platform permission grant")
            key = (row.permission_code, row.principal_code)
            if key in mapping:
                raise ValueError("duplicate approved platform permission grant")
            mapping[key] = True
        self._approved = mapping

    def resolve(self, *, user_id: bytes, permission_code: str, now: str):
        if not isinstance(user_id, bytes) or len(user_id) != 16:
            raise PlatformAuthorizationError("registered User identity is required")
        principal = PLATFORM_PERMISSION_PRINCIPALS.get(permission_code)
        if principal is None or (permission_code, principal) not in self._approved:
            return None
        instant = _utc(now)
        try:
            snapshot = self._identity_provider.load_snapshot(user_id)
        except Exception as exc:
            # An unavailable or failing authority source must never fall back to
            # project-local state or be interpreted as an absent/approved grant.
            raise PlatformAuthorizationError("trusted platform identity provider is unavailable") from exc
        if not isinstance(snapshot, TrustedPlatformIdentitySnapshot):
            raise PlatformAuthorizationError("trusted platform identity snapshot is required")
        if (
            not isinstance(snapshot.user_id, bytes) or len(snapshot.user_id) != 16
            or snapshot.user_id != user_id
            or not isinstance(snapshot.user_active, bool)
            or snapshot.source != TRUSTED_ASSIGNMENT_SOURCE
            or not isinstance(snapshot.assignments, tuple)
        ):
            raise PlatformAuthorizationError("untrusted or malformed platform identity snapshot")
        if not snapshot.user_active:
            return None
        matching = []
        seen = set()
        for assignment in snapshot.assignments:
            if not isinstance(assignment, TrustedPlatformAssignment):
                raise PlatformAuthorizationError("trusted platform assignment records are required")
            if not isinstance(assignment.user_id, bytes) or len(assignment.user_id) != 16 or assignment.user_id != user_id:
                raise PlatformAuthorizationError("platform assignment subject mismatch")
            if not isinstance(assignment.principal_code, str) or not isinstance(assignment.scope, str):
                raise PlatformAuthorizationError("platform assignment identity fields are invalid")
            if assignment.source != TRUSTED_ASSIGNMENT_SOURCE:
                raise PlatformAuthorizationError("untrusted platform assignment source")
            if assignment.scope != PLATFORM_SCOPE or assignment.principal_code not in PLATFORM_PRINCIPALS:
                raise PlatformAuthorizationError("invalid platform assignment scope or principal")
            if not isinstance(assignment.assigned_by_user_id, bytes) or len(assignment.assigned_by_user_id) != 16:
                raise PlatformAuthorizationError("platform assignment issuer identity is invalid")
            if assignment.status not in {"ACTIVE", "REVOKED"}:
                raise PlatformAuthorizationError("unknown platform assignment status")
            if assignment.assigned_by_user_id == user_id:
                raise PlatformAuthorizationError("platform self-assignment is forbidden")
            if assignment.revoked_at is not None:
                _utc(assignment.revoked_at)
            if assignment.principal_code in seen:
                raise PlatformAuthorizationError("duplicate platform principal assignments")
            seen.add(assignment.principal_code)
            start = _utc(assignment.valid_from)
            end = _utc(assignment.valid_to) if assignment.valid_to is not None else None
            if assignment.valid_to is not None and end <= start:
                raise PlatformAuthorizationError("invalid platform assignment validity interval")
            if assignment.status != "ACTIVE" or assignment.revoked_at is not None:
                continue
            if instant < start or (end is not None and instant >= end):
                continue
            if assignment.principal_code == principal:
                matching.append(assignment)
        if len(matching) != 1:
            return None
        return PlatformPermissionDecision(user_id, permission_code, principal)

def require_separation_of_duties(*, prepared_by_user_id: bytes, published_by_user_id: bytes) -> None:
    """Reject publication by the same registered User who prepared the version."""
    if (not isinstance(prepared_by_user_id, bytes) or len(prepared_by_user_id) != 16
            or not isinstance(published_by_user_id, bytes) or len(published_by_user_id) != 16):
        raise PlatformAuthorizationError("version author and publisher identities are required")
    if prepared_by_user_id == published_by_user_id:
        raise PlatformAuthorizationError("a User cannot publish a version they prepared")
