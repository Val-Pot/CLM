"""Agreement draft lifecycle CI reference.

Only draft creation and draft party/version composition are exposed. Publishing,
party confirmation, agreement reads and early termination remain separate gates.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

from .application import build_application
from .core import CommandDefinition, CommandError, LockPlan
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

AGREEMENT_CREATE = "agreement.create"
AGREEMENT_EDIT_DRAFT = "agreement.edit_draft"


@dataclass(frozen=True)
class AgreementMutation:
    action_code: str
    object_type: str
    object_id: bytes
    agreement_id: bytes
    context_reference: str | None = None


def _id(value, field):
    if not isinstance(value, bytes) or len(value) != 16:
        raise CommandError("INVALID_REQUEST", f"{field} must be a 16-byte identifier")
    return value


def _text(value, field, maximum=None, allow_empty=False):
    if not isinstance(value, str):
        raise CommandError("INVALID_REQUEST", f"{field} must be text")
    if not allow_empty and not value.strip():
        raise CommandError("INVALID_REQUEST", f"{field} is required")
    if maximum is not None and len(value) > maximum:
        raise CommandError("INVALID_REQUEST", f"{field} is too long")
    return value


def _active_project_roles(repositories, actor, project_id, now):
    participant = repositories.memberships.get_query_membership_facts(
        project_id, actor.actor_user_id,
    )
    if participant is None or participant[0] != "ACTIVE" or participant[1] != "ACTIVE":
        return set()
    return {row[0] for row in repositories.memberships.list_active_project_roles(participant[4], now)}


def _is_active_project_manager(repositories, actor, project_id, now):
    return "PROJECT_MANAGER" in _active_project_roles(repositories, actor, project_id, now)


def _require_project_draft_manager(repositories, actor, project_id, now):
    roles = _active_project_roles(repositories, actor, project_id, now)
    if not roles.intersection({"FOUNDER", "PROJECT_MANAGER"}):
        raise CommandError("FORBIDDEN", "active Project Founder or Project Manager role is required")
    return roles


class CreateAgreement:
    def __init__(self, *, id_factory, clock, repository_bundle_factory):
        self.id_factory, self.clock = id_factory, clock
        self.repository_bundle_factory = repository_bundle_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "agreement_type"}:
            raise CommandError("INVALID_REQUEST", "invalid Agreement creation payload")
        agreement_id = _id(payload["agreement_id"], "agreement_id")
        agreement_type = _text(payload["agreement_type"], "agreement_type", 64)
        repositories = self.repository_bundle_factory.for_write(context.unit_of_work)
        _require_project_draft_manager(repositories, context.actor, context.project_id, self.clock())
        repo = repositories.agreements
        repo.create_agreement({
            "id": agreement_id, "project_id": context.project_id,
            "agreement_type": agreement_type, "created_at": self.clock(),
            "created_by_user_id": context.actor.actor_user_id,
        })
        return AgreementMutation(
            AGREEMENT_CREATE, "AGREEMENT", agreement_id, agreement_id,
        )


class AddAgreementParty:
    def __init__(self, *, id_factory, repository_bundle_factory, clock):
        self.id_factory = id_factory
        self.repository_bundle_factory = repository_bundle_factory
        self.clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {
            "agreement_id", "agreement_party_id", "project_participant_id", "party_role"
        }:
            raise CommandError("INVALID_REQUEST", "invalid AgreementParty payload")
        agreement_id = _id(payload["agreement_id"], "agreement_id")
        party_id = _id(payload["agreement_party_id"], "agreement_party_id")
        participant_id = _id(payload["project_participant_id"], "project_participant_id")
        party_role = _text(payload["party_role"], "party_role", 64)
        repositories = self.repository_bundle_factory.for_write(context.unit_of_work)
        roles = _require_project_draft_manager(repositories, context.actor, context.project_id, self.clock())
        if party_role == "FOUNDER" and "PROJECT_MANAGER" in roles:
            raise CommandError("FORBIDDEN", "Project Manager cannot assign or impersonate the Founder AgreementParty")
        if party_role not in {"FOUNDER", "EXECUTOR", "CONTRIBUTOR"}:
            raise CommandError("INVALID_REQUEST", "AgreementParty role must be FOUNDER or EXECUTOR")
        if "PROJECT_MANAGER" in roles and party_role == "EXECUTOR":
            actor_facts = repositories.memberships.get_query_membership_facts(
                context.project_id, context.actor.actor_user_id,
            )
            if actor_facts is not None and participant_id == actor_facts[4]:
                raise CommandError("FORBIDDEN", "Project Manager cannot assign themselves economic Executor authority")
        repo = repositories.agreements
        agreement = repo.get_agreement_in_project(context.project_id, agreement_id)
        if agreement is None or agreement[2] != "DRAFT" or repo.has_non_draft_version(agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "parties can only be changed on a draft Agreement")
        if not repositories.memberships.is_active_member(context.project_id, participant_id):
            raise CommandError("DOMAIN_INVARIANT", "AgreementParty must be an active participant in the same Project")
        repo.add_party({
            "id": party_id, "project_id": context.project_id, "agreement_id": agreement_id,
            "project_participant_id": participant_id, "party_role": party_role,
        })
        return AgreementMutation(
            AGREEMENT_EDIT_DRAFT, "AGREEMENT_PARTY", party_id, agreement_id,
        )


class RemoveAgreementParty:
    def __init__(self, *, repository_bundle_factory, clock):
        self.repository_bundle_factory = repository_bundle_factory
        self.clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {
            "agreement_id", "agreement_party_id"
        }:
            raise CommandError("INVALID_REQUEST", "invalid AgreementParty removal payload")
        agreement_id = _id(payload["agreement_id"], "agreement_id")
        party_id = _id(payload["agreement_party_id"], "agreement_party_id")
        repositories = self.repository_bundle_factory.for_write(context.unit_of_work)
        roles = _require_project_draft_manager(repositories, context.actor, context.project_id, self.clock())
        repo = repositories.agreements
        if "PROJECT_MANAGER" in roles and any(
            existing_party_id == party_id and party_role == "FOUNDER"
            for existing_party_id, party_role in repo.list_agreement_parties(context.project_id, agreement_id)
        ):
            raise CommandError("FORBIDDEN", "Project Manager cannot remove the Founder AgreementParty")
        agreement = repo.get_agreement_in_project(context.project_id, agreement_id)
        if agreement is None or agreement[2] != "DRAFT" or repo.has_non_draft_version(agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "parties can only be removed from a draft Agreement")
        if not repo.party_exists(context.project_id, agreement_id, party_id):
            raise CommandError("NOT_FOUND", "AgreementParty does not belong to this Agreement")
        repo.remove_party(context.project_id, agreement_id, party_id)
        return AgreementMutation(
            AGREEMENT_EDIT_DRAFT, "AGREEMENT_PARTY", party_id, agreement_id,
        )


class CreateAgreementDraftVersion:
    def __init__(self, *, id_factory, clock, repository_bundle_factory):
        self.id_factory, self.clock = id_factory, clock
        self.repository_bundle_factory = repository_bundle_factory

    def __call__(self, context, payload):
        required = {
            "agreement_id", "agreement_version_id", "valid_from", "valid_to",
            "raw_agreed_text", "parameterized_agreed_text", "change_reason",
        }
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid AgreementVersion payload")
        agreement_id = _id(payload["agreement_id"], "agreement_id")
        version_id = _id(payload["agreement_version_id"], "agreement_version_id")
        valid_from = payload["valid_from"]
        valid_to = payload["valid_to"]
        for field, value in (("valid_from", valid_from), ("valid_to", valid_to)):
            if value is not None:
                if not isinstance(value, str):
                    raise CommandError("INVALID_REQUEST", f"{field} must be an ISO date or null")
                try:
                    if date.fromisoformat(value).isoformat() != value:
                        raise ValueError
                except ValueError as exc:
                    raise CommandError("INVALID_REQUEST", f"{field} must be a valid ISO date") from exc
        if valid_from is None:
            raise CommandError("INVALID_REQUEST", "valid_from is required")
        if valid_to is not None and valid_to < valid_from:
            raise CommandError("INVALID_REQUEST", "valid_to cannot precede valid_from")
        raw_text = _text(payload["raw_agreed_text"], "raw_agreed_text")
        parameterized_text = _text(
            payload["parameterized_agreed_text"], "parameterized_agreed_text"
        )
        reason = payload["change_reason"]
        if reason is not None:
            reason = _text(reason, "change_reason", 2000)
        repositories = self.repository_bundle_factory.for_write(context.unit_of_work)
        _require_project_draft_manager(repositories, context.actor, context.project_id, self.clock())
        repo = repositories.agreements
        agreement = repo.get_agreement_in_project(context.project_id, agreement_id)
        if agreement is None or agreement[2] not in {"DRAFT", "ACTIVE"}:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion requires a draft Agreement or an active Agreement amendment")
        if agreement[2] == "ACTIVE" and repo.has_draft_version(agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "an active Agreement can have only one current pending amendment draft")
        if agreement[2] == "DRAFT" and repo.has_draft_version(agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "initial Agreement already has a draft version; resolve or archive the existing draft before creating another")
        if agreement[2] == "DRAFT" and repo.has_non_draft_version(agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "initial Agreement draft already has a non-draft version")
        if repo.count_parties(agreement_id) == 0:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion requires at least one AgreementParty")
        version_no = repo.next_version_number(agreement_id)
        repo.create_draft_version({
            "id": version_id, "agreement_id": agreement_id, "version_no": version_no,
            "valid_from": valid_from, "valid_to": valid_to, "raw_agreed_text": raw_text,
            "parameterized_agreed_text": parameterized_text,
            "raw_text_hash": sha256(raw_text.encode("utf-8")).digest(),
            "parameterized_text_hash": sha256(parameterized_text.encode("utf-8")).digest(),
            "created_at": self.clock(), "created_by_user_id": context.actor.actor_user_id,
            "change_reason": reason,
        })
        return AgreementMutation(
            AGREEMENT_EDIT_DRAFT, "AGREEMENT_VERSION", version_id, agreement_id,
        )


def _write_audit(context, result, *, repository_bundle_factory, audit_event_id_factory, clock):
    repositories = repository_bundle_factory.for_write(context.unit_of_work)
    workspace_id = repositories.projects.get_workspace_id(context.project_id)
    repositories.audit.append_event({
        "id": _id(audit_event_id_factory(), "audit_event_id"),
        "workspace_id": workspace_id, "project_id": context.project_id,
        "actor_user_id": context.actor.actor_user_id, "action_code": result.action_code,
        "object_type": result.object_type, "object_id": result.object_id,
        "occurred_at": clock(), "result": "SUCCESS",
        "delegation_id": context.delegation_id,
        "context_reference": result.context_reference,
    })

def _agreement_lock(payload, actor, project_id):
    agreement_id = _id(payload.get("agreement_id"), "agreement_id")
    return LockPlan.build([project_id])


def build_agreement_draft_application(
    *,
    unit_of_work_factory,
    read_only_session_factory,
    authorization_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
    repository_bundle_factory=None,
):
    """Compose Agreement draft creation, party management and draft version creation."""
    for name, callback in (
        ("audit_event_id_factory", audit_event_id_factory),
        ("id_factory", id_factory),
        ("clock", clock),
    ):
        if not callable(callback):
            raise ValueError(f"{name} is required")

    repository_bundle_factory = repository_bundle_factory or SQLiteDomainRepositoryBundleFactory()

    def audit_writer(context, result):
        if not isinstance(result, AgreementMutation):
            raise CommandError("INTERNAL_ERROR", "unknown Agreement mutation result")
        _write_audit(
            context, result, repository_bundle_factory=repository_bundle_factory,
            audit_event_id_factory=audit_event_id_factory, clock=clock,
        )

    commands = (
        CommandDefinition(
            name=AGREEMENT_CREATE,
            permission_code=AGREEMENT_CREATE,
            lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
            handler=CreateAgreement(id_factory=id_factory, clock=clock, repository_bundle_factory=repository_bundle_factory),
        ),
        CommandDefinition(
            name="agreement.party.add",
            permission_code=AGREEMENT_EDIT_DRAFT,
            lock_plan_resolver=_agreement_lock,
            handler=AddAgreementParty(id_factory=id_factory, repository_bundle_factory=repository_bundle_factory, clock=clock),
        ),
        CommandDefinition(
            name="agreement.party.remove",
            permission_code=AGREEMENT_EDIT_DRAFT,
            lock_plan_resolver=_agreement_lock,
            handler=RemoveAgreementParty(repository_bundle_factory=repository_bundle_factory, clock=clock),
        ),
        CommandDefinition(
            name="agreement.version.create_draft",
            permission_code=AGREEMENT_EDIT_DRAFT,
            lock_plan_resolver=_agreement_lock,
            handler=CreateAgreementDraftVersion(id_factory=id_factory, clock=clock, repository_bundle_factory=repository_bundle_factory),
        ),
    )
    return build_application(
        command_definitions=commands,
        query_definitions=(),
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )


# Backward-compatible name retained for existing CI/reference fixtures.
build_agreement_draft_ci_application = build_agreement_draft_application
