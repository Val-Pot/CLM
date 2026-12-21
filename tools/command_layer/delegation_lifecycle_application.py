"""Delegation lifecycle commands and read queries on the shared Command Layer.

SQLite CI reference only. Read visibility follows the previously recorded D-01
decision; role grants remain candidate until separately approved in the ACL manifest.
"""
from __future__ import annotations

from collections.abc import Mapping
import json
from pathlib import Path
import uuid

from .application import build_ci_application
from .core import CommandDefinition, CommandError, LockPlan, canonical_uuid_bytes
from .delegation_policy import DelegationPolicy, DelegationRequest
from .economic_acl import load_economic_acl_manifest
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from .delegation_query import build_delegation_query_definitions

CREATE = "delegation.create"
REVOKE = "delegation.revoke"
MANAGE = "delegation.manage"


def _timestamp(value):
    if not isinstance(value, str) or len(value) != 27 or not value.endswith("Z"):
        raise CommandError("INVALID_REQUEST", "timestamps must use canonical UTC microsecond format")
    return value


class CreateDelegation:
    def __init__(self, *, id_factory, clock, policy):
        if not callable(id_factory) or not callable(clock) or not isinstance(policy, DelegationPolicy):
            raise ValueError("Delegation create dependencies are required")
        self._id_factory, self._clock, self._policy = id_factory, clock, policy

    def __call__(self, context, payload):
        required = {"delegator_participant_id", "delegate_user_id", "permission_code",
                    "object_type", "object_id", "valid_from", "valid_to", "reason"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid Delegation create payload")
        try:
            participant_id = canonical_uuid_bytes(payload["delegator_participant_id"])
            delegate_id = canonical_uuid_bytes(payload["delegate_user_id"])
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "Delegation identities must be UUIDv7") from exc
        permission = payload["permission_code"]
        reason = payload["reason"]
        if not isinstance(permission, str) or not permission.strip():
            raise CommandError("INVALID_REQUEST", "permission_code is required")
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
            raise CommandError("INVALID_REQUEST", "reason must contain 1..2000 characters")
        object_type, object_id = payload["object_type"], payload["object_id"]
        if (object_type is None) != (object_id is None):
            raise CommandError("INVALID_REQUEST", "object scope must be complete")
        if object_type is not None and (not isinstance(object_type, str) or not object_type.strip()):
            raise CommandError("INVALID_REQUEST", "object_type must be non-empty text or null")
        if object_id is not None:
            try:
                object_id = canonical_uuid_bytes(object_id)
            except (TypeError, ValueError) as exc:
                raise CommandError("INVALID_REQUEST", "object_id must be UUIDv7") from exc
        valid_from, valid_to, now = (
            _timestamp(payload["valid_from"]), _timestamp(payload["valid_to"]), _timestamp(self._clock())
        )
        repo = context.repositories.delegations
        facts = repo.get_delegation_creation_facts(context.project_id, participant_id, delegate_id)
        if facts is None:
            raise CommandError("NOT_FOUND", "delegator participant or delegate User was not found")
        participant_project, delegator_user, participant_status, left_at, delegate_status = facts
        if participant_project != context.project_id or participant_status != "ACTIVE" or left_at is not None:
            raise CommandError("FORBIDDEN", "delegator must be an active participant in this Project")
        if delegator_user != context.actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the delegator may create their own Delegation")
        if delegate_status != "ACTIVE":
            raise CommandError("FORBIDDEN", "delegate User must be active")
        direct = context.repositories.authorization.resolve_command_facts(
            delegator_user, context.project_id, permission, now=now,
        )
        if permission == "contract.work.consult":
            if object_type != "WORK_ITEM" or object_id is None:
                raise CommandError("FORBIDDEN", "Consultant delegation must target exactly one WorkItem")
            if context.repositories.work.get_work_item_in_project(context.project_id, object_id) is None:
                raise CommandError("NOT_FOUND", "Consultant delegation target WorkItem was not found in this Project")
            delegate_participant = context.repositories.memberships.get_active_participant(
                context.project_id, delegate_id,
            )
            if delegate_participant is None or delegate_participant[3] != "ACTIVE" or delegate_participant[5] is not None:
                raise CommandError("FORBIDDEN", "Consultant delegate must be an active Project participant")
            delegate_roles = {
                row[0] for row in context.repositories.memberships.list_active_project_roles(
                    delegate_participant[0], now,
                )
            }
            if "CONSULTANT" not in delegate_roles:
                raise CommandError("FORBIDDEN", "delegated user must hold the active Consultant role")
        request = DelegationRequest(
            delegator_user_id=delegator_user, delegate_user_id=delegate_id,
            permission_code=permission, project_id=context.project_id,
            valid_from=valid_from, valid_to=valid_to,
            delegator_project_id=participant_project,
            # The transferable source permission is Project-scoped; an object
            # target is a narrowing of that trusted Project grant.
            delegator_object_type=None, delegator_object_id=None,
            requested_object_type=object_type, requested_object_id=object_id,
            delegator_has_direct_permission=(direct is not None),
            authority_is_delegated=(context.delegation_id is not None),
        )
        decision = self._policy.validate(request, now=now)
        delegation_id = canonical_uuid_bytes(self._id_factory())
        repo.create_delegation({
            "id": delegation_id, "project_id": context.project_id,
            "delegator_participant_id": participant_id, "delegate_user_id": delegate_id,
            "permission_code": decision.permission_code, "object_type": decision.object_type,
            "object_id": decision.object_id, "valid_from": decision.valid_from,
            "valid_to": decision.valid_to, "created_at": now,
            "reason": reason.strip(), "created_by_user_id": context.actor.actor_user_id,
        })
        return {"action": CREATE, "delegation_id": str(uuid.UUID(bytes=delegation_id)), "reason": reason.strip()}


class RevokeDelegation:
    def __init__(self, *, clock):
        if not callable(clock):
            raise ValueError("clock is required")
        self._clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"delegation_id", "reason"}:
            raise CommandError("INVALID_REQUEST", "invalid Delegation revoke payload")
        try:
            delegation_id = canonical_uuid_bytes(payload["delegation_id"])
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "delegation_id must be UUIDv7") from exc
        reason = payload["reason"]
        if not isinstance(reason, str) or not reason.strip() or len(reason) > 2000:
            raise CommandError("INVALID_REQUEST", "reason must contain 1..2000 characters")
        now = _timestamp(self._clock())
        repo = context.repositories.delegations
        facts = repo.get_delegation_management_facts(context.project_id, delegation_id)
        if facts is None:
            raise CommandError("NOT_FOUND", "Delegation was not found in this Project")
        stored_id, delegator_participant_id, delegator_user_id, status, revoked_at = facts
        if delegator_user_id != context.actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the original delegator may revoke this Delegation")
        if status != "ACTIVE" or revoked_at is not None:
            raise CommandError("STATE_CONFLICT", "Delegation is not active")
        if repo.revoke_delegation(
            context.project_id, stored_id, delegator_participant_id, now,
        ) != 1:
            raise CommandError("STATE_CONFLICT", "Delegation changed before revocation")
        return {"action": REVOKE, "delegation_id": str(uuid.UUID(bytes=stored_id)), "reason": reason.strip()}


def build_delegation_ci_application(
    *, unit_of_work_factory, read_only_session_factory, authorization_resolver,
    lock_backend_factory, audit_event_id_factory, id_factory, clock,
):
    """Compose create/revoke with fixed ACL, Project lock and atomic AuditEvent."""
    for name, callback in (("audit_event_id_factory", audit_event_id_factory),
                           ("id_factory", id_factory), ("clock", clock)):
        if not callable(callback):
            raise ValueError(f"{name} is required")
    acl_dir = Path(__file__).resolve().parents[2] / "config" / "acl"
    manifest = load_economic_acl_manifest(
        acl_dir / "acl-manifest.v1.json",
        acl_dir / "economic-application-acl-extension.v1.json",
    )
    policy = DelegationPolicy(manifest)
    create_handler = CreateDelegation(id_factory=id_factory, clock=clock, policy=policy)
    revoke_handler = RevokeDelegation(clock=clock)
    bundles = SQLiteDomainRepositoryBundleFactory()

    def lock_plan(payload, actor, project_id):
        if not isinstance(payload, Mapping):
            raise CommandError("INVALID_REQUEST", "payload must be an object")
        return LockPlan.build([project_id])

    def audit_writer(context, result):
        if result.get("action") not in {CREATE, REVOKE}:
            raise CommandError("INTERNAL_ERROR", "unknown Delegation audit action")
        context.repositories.audit.append_event({
            "id": canonical_uuid_bytes(audit_event_id_factory()),
            "workspace_id": context.repositories.projects.get_workspace_id(context.project_id),
            "project_id": context.project_id,
            "actor_user_id": context.actor.actor_user_id,
            "action_code": "DELEGATION_CREATED" if result["action"] == CREATE else "DELEGATION_REVOKED",
            "object_type": "DELEGATION", "object_id": canonical_uuid_bytes(result["delegation_id"]),
            "occurred_at": clock(), "result": "SUCCESS",
            "delegation_id": context.delegation_id,
            "context_reference": f"{result['action']}: {result.get('reason', '')}",
        })

    definitions = (
        CommandDefinition(name=CREATE, permission_code=MANAGE, lock_plan_resolver=lock_plan, handler=create_handler),
        CommandDefinition(name=REVOKE, permission_code=MANAGE, lock_plan_resolver=lock_plan, handler=revoke_handler),
    )
    return build_ci_application(
        command_definitions=definitions,
        query_definitions=build_delegation_query_definitions(
            read_only_session_factory=read_only_session_factory, clock=clock,
        ),
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=bundles,
    )
