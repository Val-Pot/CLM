"""CI-only policy checks for Delegation eligibility.

This does not issue Delegation records or grant permissions. Inputs such as the
delegator's direct permission must come from a trusted authorization resolver.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

from core import CommandError


def _utc(value: str) -> datetime:
    if not isinstance(value, str):
        raise CommandError("INVALID_REQUEST", "Delegation timestamp must be UTC")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise CommandError("INVALID_REQUEST", "Delegation timestamp is invalid") from exc
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise CommandError("INVALID_REQUEST", "Delegation timestamp must be UTC")
    return parsed


@dataclass(frozen=True)
class DelegationRequest:
    delegator_user_id: bytes
    delegate_user_id: bytes
    permission_code: str
    project_id: bytes
    valid_from: str
    valid_to: str
    delegator_project_id: bytes
    delegator_object_type: str | None = None
    delegator_object_id: bytes | None = None
    requested_object_type: str | None = None
    requested_object_id: bytes | None = None
    delegator_has_direct_permission: bool = False
    authority_is_delegated: bool = False


@dataclass(frozen=True)
class DelegationPolicyDecision:
    permission_code: str
    project_id: bytes
    object_type: str | None
    object_id: bytes | None
    valid_from: str
    valid_to: str


class DelegationPolicy:
    """Validate only the constraints declared in acl-manifest.v1.json."""

    def __init__(self, manifest: Mapping[str, object]):
        policy = manifest.get("delegation")
        permissions = manifest.get("permissions")
        if not isinstance(policy, dict) or not isinstance(permissions, list):
            raise ValueError("malformed ACL delegation policy")
        transferable = policy.get("transferable_permission_codes")
        if not isinstance(transferable, list) or not all(
            isinstance(code, str) for code in transferable
        ):
            raise ValueError("malformed transferable permission list")
        self._transferable = frozenset(transferable)
        self._known_permissions = {
            row.get("code") for row in permissions if isinstance(row, dict)
        }
        self._no_subdelegation = policy.get("subdelegation_allowed") is False
        self._no_self = policy.get("self_delegation_allowed") is False
        self._direct_only = policy.get("delegator_must_hold_permission_directly") is True
        self._no_widening = policy.get("scope_may_be_widened") is False
        self._check_each_use = policy.get("validity_must_be_checked_on_each_use") is True

    def validate(self, request: DelegationRequest, *, now: str) -> DelegationPolicyDecision:
        if not isinstance(request, DelegationRequest):
            raise CommandError("INVALID_REQUEST", "trusted Delegation request is required")
        if not all(isinstance(value, bytes) and len(value) == 16 for value in (
            request.delegator_user_id, request.delegate_user_id,
            request.project_id, request.delegator_project_id,
        )):
            raise CommandError("INVALID_REQUEST", "Delegation identities and scope must be canonical 16-byte IDs")
        if (request.delegator_object_type is None) != (request.delegator_object_id is None):
            raise CommandError("INVALID_REQUEST", "delegator object scope is incomplete")
        if (request.requested_object_type is None) != (request.requested_object_id is None):
            raise CommandError("INVALID_REQUEST", "requested object scope is incomplete")
        if request.delegator_object_id is not None and (
            not isinstance(request.delegator_object_id, bytes) or len(request.delegator_object_id) != 16
        ):
            raise CommandError("INVALID_REQUEST", "delegator object ID is invalid")
        if request.requested_object_id is not None and (
            not isinstance(request.requested_object_id, bytes) or len(request.requested_object_id) != 16
        ):
            raise CommandError("INVALID_REQUEST", "requested object ID is invalid")
        if request.permission_code not in self._known_permissions:
            raise CommandError("FORBIDDEN", "unknown permission cannot be delegated")
        if request.permission_code not in self._transferable:
            raise CommandError("FORBIDDEN", "permission is not transferable")
        if self._no_self and request.delegator_user_id == request.delegate_user_id:
            raise CommandError("FORBIDDEN", "self-delegation is forbidden")
        if self._no_subdelegation and request.authority_is_delegated:
            raise CommandError("FORBIDDEN", "subdelegation is forbidden")
        if self._direct_only and not request.delegator_has_direct_permission:
            raise CommandError("FORBIDDEN", "delegator must hold the permission directly")
        if request.project_id != request.delegator_project_id:
            raise CommandError("FORBIDDEN", "Delegation cannot cross Project scope")
        if self._no_widening and request.delegator_object_id is not None:
            if (
                request.requested_object_type != request.delegator_object_type
                or request.requested_object_id != request.delegator_object_id
            ):
                raise CommandError("FORBIDDEN", "Delegation cannot widen object scope")

        start, end, instant = _utc(request.valid_from), _utc(request.valid_to), _utc(now)
        if end <= start:
            raise CommandError("INVALID_REQUEST", "Delegation validity interval must be positive")
        if instant >= end:
            raise CommandError("FORBIDDEN", "Delegation is expired")
        return DelegationPolicyDecision(
            permission_code=request.permission_code,
            project_id=request.project_id,
            object_type=request.requested_object_type,
            object_id=request.requested_object_id,
            valid_from=request.valid_from,
            valid_to=request.valid_to,
        )

    def is_active_on_use(self, decision: DelegationPolicyDecision, *, now: str) -> bool:
        """Re-check interval on every use; a prior validation is not a lasting grant."""
        if not self._check_each_use:
            raise CommandError("FORBIDDEN", "manifest does not require per-use validity checks")
        instant = _utc(now)
        return _utc(decision.valid_from) <= instant < _utc(decision.valid_to)
