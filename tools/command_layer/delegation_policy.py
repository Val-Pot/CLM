"""CI-only policy checks for Delegation eligibility.

This does not issue Delegation records or grant permissions. Inputs such as the
delegator's direct permission must come from a trusted authorization resolver.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Mapping

try:
    from .core import CommandError
except ImportError:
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
        scoped = manifest.get("object_scoped_delegation_permissions", {})
        if not isinstance(scoped, Mapping) or any(
            not isinstance(code, str) or object_type != "WORK_ITEM"
            for code, object_type in scoped.items()
        ):
            raise ValueError("malformed object-scoped Delegation permission map")
        self._object_scoped_permissions = dict(scoped)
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
        scoped_object_type = self._object_scoped_permissions.get(request.permission_code)
        if request.permission_code not in self._transferable and scoped_object_type is None:
            raise CommandError("FORBIDDEN", "permission is not transferable")
        if scoped_object_type is not None and (
            request.requested_object_type != scoped_object_type
            or request.requested_object_id is None
        ):
            raise CommandError("FORBIDDEN", "specialized Delegation must target exactly one permitted object")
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


@dataclass(frozen=True)
class DelegationUseRequest:
    """Trusted persisted Delegation facts plus the current command target."""

    delegation_id: bytes
    project_id: bytes
    delegator_participant_id: bytes
    delegator_project_id: bytes
    delegator_user_id: bytes
    delegate_user_id: bytes
    actor_user_id: bytes
    permission_code: str
    object_type: str | None
    object_id: bytes | None
    requested_project_id: bytes
    requested_subject_participant_id: bytes
    requested_object_type: str | None
    requested_object_id: bytes | None
    status: str
    revoked_at: str | None
    valid_from: str
    valid_to: str
    delegator_participant_active: bool
    delegate_user_active: bool
    delegator_has_current_direct_permission: bool


@dataclass(frozen=True)
class DelegationUseDecision:
    delegation_id: bytes
    actor_user_id: bytes
    delegator_participant_id: bytes
    delegator_user_id: bytes
    permission_code: str
    project_id: bytes
    object_type: str | None
    object_id: bytes | None


def authorize_delegated_use(
    request: DelegationUseRequest, *, now: str
) -> DelegationUseDecision:
    """Authorize one delegated command use from fresh trusted persisted facts.

    The caller must load the Delegation and current delegator permission inside
    the command transaction. This function does not grant the underlying
    permission to the delegate outside this exact command invocation.
    """
    if not isinstance(request, DelegationUseRequest):
        raise CommandError("INVALID_REQUEST", "trusted Delegation use facts are required")
    ids = (
        request.delegation_id, request.project_id, request.delegator_participant_id,
        request.delegator_project_id, request.delegator_user_id,
        request.delegate_user_id, request.actor_user_id, request.requested_project_id,
        request.requested_subject_participant_id,
    )
    if any(not isinstance(value, bytes) or len(value) != 16 for value in ids):
        raise CommandError("INVALID_REQUEST", "Delegation use identifiers must be canonical 16-byte IDs")
    if (request.object_type is None) != (request.object_id is None):
        raise CommandError("INVALID_REQUEST", "persisted Delegation object scope is incomplete")
    if (request.requested_object_type is None) != (request.requested_object_id is None):
        raise CommandError("INVALID_REQUEST", "requested object scope is incomplete")
    for object_id in (request.object_id, request.requested_object_id):
        if object_id is not None and (not isinstance(object_id, bytes) or len(object_id) != 16):
            raise CommandError("INVALID_REQUEST", "Delegation object identifier is invalid")
    if request.permission_code != "contribution_input.create_for_other":
        raise CommandError("FORBIDDEN", "Delegation does not authorize this permission")
    if request.status != "ACTIVE" or request.revoked_at is not None:
        raise CommandError("FORBIDDEN", "Delegation is not active")
    if request.actor_user_id != request.delegate_user_id:
        raise CommandError("FORBIDDEN", "actor is not the designated delegate")
    if request.delegate_user_id == request.delegator_user_id:
        raise CommandError("FORBIDDEN", "self-delegation is forbidden")
    if request.project_id != request.delegator_project_id:
        raise CommandError("FORBIDDEN", "Delegation owner Project mismatch")
    if request.requested_project_id != request.project_id:
        raise CommandError("FORBIDDEN", "Delegation cannot be used across Projects")
    if request.requested_subject_participant_id != request.delegator_participant_id:
        raise CommandError("FORBIDDEN", "Delegation cannot be used for another participant")
    if not request.delegator_participant_active or not request.delegate_user_active:
        raise CommandError("FORBIDDEN", "Delegation participant or delegate is inactive")
    if not request.delegator_has_current_direct_permission:
        raise CommandError("FORBIDDEN", "delegator no longer holds the permission directly")
    if request.object_id is not None and (
        request.requested_object_type != request.object_type
        or request.requested_object_id != request.object_id
    ):
        raise CommandError("FORBIDDEN", "Delegation object scope does not match the command target")
    start, end, instant = _utc(request.valid_from), _utc(request.valid_to), _utc(now)
    if end <= start or instant < start or instant >= end:
        raise CommandError("FORBIDDEN", "Delegation is outside its active validity interval")
    return DelegationUseDecision(
        delegation_id=request.delegation_id,
        actor_user_id=request.actor_user_id,
        delegator_participant_id=request.delegator_participant_id,
        delegator_user_id=request.delegator_user_id,
        permission_code=request.permission_code,
        project_id=request.project_id,
        object_type=request.object_type,
        object_id=request.object_id,
    )


class SQLiteDelegationUseReader:
    """Delegation use policy over an injected domain repository port.

    Despite the historical class name, this component performs no SQL. The
    repository factory is bound by the SQLite authorization adapter and returns
    a transaction-scoped DelegationRepository implementation.
    """

    def __init__(self, *, delegation_repository_factory, direct_permission_resolver):
        if not callable(delegation_repository_factory) or not callable(direct_permission_resolver):
            raise ValueError("Delegation repository and direct permission resolvers are required")
        self._repository_factory = delegation_repository_factory
        self._direct_permission_resolver = direct_permission_resolver

    def resolve(
        self, uow, *, actor_user_id: bytes, delegation_id: bytes,
        permission_code: str, project_id: bytes, subject_participant_id: bytes,
        object_type: str | None, object_id: bytes | None, now: str,
    ) -> DelegationUseDecision:
        if not getattr(uow, "active", False):
            raise CommandError("STATE_CONFLICT", "Delegation reader requires an active Unit of Work")
        repository = self._repository_factory(uow)
        row = repository.get_delegation_use_facts(delegation_id)
        if row is None:
            raise CommandError("FORBIDDEN", "Delegation not found or ambiguous")
        (
            stored_id, stored_project, delegator_participant, delegate_user,
            stored_permission, stored_object_type, stored_object_id,
            valid_from, valid_to, status, revoked_at, participant_project,
            delegator_user, participant_status, left_at, delegate_status,
        ) = row
        if valid_to is None:
            raise CommandError("FORBIDDEN", "Delegation must have a finite expiry")
        direct = self._direct_permission_resolver(
            uow=uow, delegator_user_id=delegator_user,
            project_id=stored_project, permission_code=stored_permission,
        )
        request = DelegationUseRequest(
            delegation_id=stored_id,
            project_id=stored_project,
            delegator_participant_id=delegator_participant,
            delegator_project_id=participant_project,
            delegator_user_id=delegator_user,
            delegate_user_id=delegate_user,
            actor_user_id=actor_user_id,
            permission_code=stored_permission,
            object_type=stored_object_type,
            object_id=stored_object_id,
            requested_project_id=project_id,
            requested_subject_participant_id=subject_participant_id,
            requested_object_type=object_type,
            requested_object_id=object_id,
            status=status,
            revoked_at=revoked_at,
            valid_from=valid_from,
            valid_to=valid_to,
            delegator_participant_active=(participant_status == "ACTIVE" and left_at is None),
            delegate_user_active=(delegate_status == "ACTIVE"),
            delegator_has_current_direct_permission=(direct is True),
        )
        if stored_permission != permission_code:
            raise CommandError("FORBIDDEN", "Delegation permission does not match command")
        return authorize_delegated_use(request, now=now)
