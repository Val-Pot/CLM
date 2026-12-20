"""Agreement draft lifecycle CI reference.

Only draft creation and draft party/version composition are exposed. Publishing,
party confirmation, agreement reads and early termination remain separate gates.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from hashlib import sha256

from .application import build_ci_application
from .core import CommandDefinition, CommandError, LockPlan, UnitOfWorkRepository

AGREEMENT_CREATE = "agreement.create"
AGREEMENT_EDIT_DRAFT = "agreement.edit_draft"


@dataclass(frozen=True)
class AgreementMutation:
    action_code: str
    object_type: str
    object_id: bytes
    agreement_id: bytes


class _AgreementRepository(UnitOfWorkRepository):
    def fetch_one(self, statement, parameters=()):
        return self.execute(statement, parameters).fetchone()

    def fetch_all(self, statement, parameters=()):
        return self.execute(statement, parameters).fetchall()

    def agreement(self, agreement_id, project_id):
        return self.fetch_one(
            "SELECT status FROM agreements WHERE agreement_id=? AND project_id=?",
            (agreement_id, project_id),
        )

    def has_non_draft_version(self, agreement_id):
        return self.fetch_one(
            """SELECT 1 FROM agreement_versions
               WHERE agreement_id=? AND status<>'DRAFT' LIMIT 1""",
            (agreement_id,),
        ) is not None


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


class CreateAgreement:
    def __init__(self, *, id_factory, clock):
        self.id_factory, self.clock = id_factory, clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "agreement_type"}:
            raise CommandError("INVALID_REQUEST", "invalid Agreement creation payload")
        agreement_id = _id(payload["agreement_id"], "agreement_id")
        agreement_type = _text(payload["agreement_type"], "agreement_type", 64)
        repo = _AgreementRepository(context.unit_of_work)
        repo.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,?,'DRAFT',?,?)""",
            (agreement_id, context.project_id, agreement_type, self.clock(),
             context.actor.actor_user_id),
        )
        return AgreementMutation(
            AGREEMENT_CREATE, "AGREEMENT", agreement_id, agreement_id,
        )


class AddAgreementParty:
    def __init__(self, *, id_factory):
        self.id_factory = id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {
            "agreement_id", "agreement_party_id", "project_participant_id", "party_role"
        }:
            raise CommandError("INVALID_REQUEST", "invalid AgreementParty payload")
        agreement_id = _id(payload["agreement_id"], "agreement_id")
        party_id = _id(payload["agreement_party_id"], "agreement_party_id")
        participant_id = _id(payload["project_participant_id"], "project_participant_id")
        party_role = _text(payload["party_role"], "party_role", 64)
        repo = _AgreementRepository(context.unit_of_work)
        agreement = repo.agreement(agreement_id, context.project_id)
        if agreement is None or agreement[0] != "DRAFT" or repo.has_non_draft_version(agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "parties can only be changed on a draft Agreement")
        participant = repo.fetch_one(
            """SELECT 1 FROM project_participants
               WHERE project_participant_id=? AND project_id=?
                 AND status='ACTIVE' AND left_at IS NULL""",
            (participant_id, context.project_id),
        )
        if participant is None:
            raise CommandError("DOMAIN_INVARIANT", "AgreementParty must be an active participant in the same Project")
        repo.execute(
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,?)""",
            (party_id, context.project_id, agreement_id, participant_id, party_role),
        )
        return AgreementMutation(
            AGREEMENT_EDIT_DRAFT, "AGREEMENT_PARTY", party_id, agreement_id,
        )


class RemoveAgreementParty:
    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {
            "agreement_id", "agreement_party_id"
        }:
            raise CommandError("INVALID_REQUEST", "invalid AgreementParty removal payload")
        agreement_id = _id(payload["agreement_id"], "agreement_id")
        party_id = _id(payload["agreement_party_id"], "agreement_party_id")
        repo = _AgreementRepository(context.unit_of_work)
        agreement = repo.agreement(agreement_id, context.project_id)
        if agreement is None or agreement[0] != "DRAFT" or repo.has_non_draft_version(agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "parties can only be removed from a draft Agreement")
        party = repo.fetch_one(
            """SELECT 1 FROM agreement_parties
               WHERE agreement_party_id=? AND agreement_id=? AND project_id=?""",
            (party_id, agreement_id, context.project_id),
        )
        if party is None:
            raise CommandError("NOT_FOUND", "AgreementParty does not belong to this Agreement")
        repo.execute(
            "DELETE FROM agreement_parties WHERE agreement_party_id=?",
            (party_id,),
        )
        return AgreementMutation(
            AGREEMENT_EDIT_DRAFT, "AGREEMENT_PARTY", party_id, agreement_id,
        )


class CreateAgreementDraftVersion:
    def __init__(self, *, id_factory, clock):
        self.id_factory, self.clock = id_factory, clock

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
        repo = _AgreementRepository(context.unit_of_work)
        agreement = repo.agreement(agreement_id, context.project_id)
        if agreement is None or agreement[0] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion requires a draft Agreement")
        parties = repo.fetch_one(
            "SELECT COUNT(*) FROM agreement_parties WHERE agreement_id=?",
            (agreement_id,),
        )[0]
        if parties == 0:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion requires at least one AgreementParty")
        version_no = repo.fetch_one(
            "SELECT COALESCE(MAX(version_no),0)+1 FROM agreement_versions WHERE agreement_id=?",
            (agreement_id,),
        )[0]
        repo.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,raw_text_hash,
                parameterized_text_hash,created_at,created_by_user_id,change_reason)
               VALUES(?,?,?,'DRAFT',?,?,?,?,?,?,?,?,?)""",
            (version_id, agreement_id, version_no, valid_from, valid_to,
             raw_text, parameterized_text, sha256(raw_text.encode("utf-8")).digest(),
             sha256(parameterized_text.encode("utf-8")).digest(), self.clock(),
             context.actor.actor_user_id, reason),
        )
        return AgreementMutation(
            AGREEMENT_EDIT_DRAFT, "AGREEMENT_VERSION", version_id, agreement_id,
        )


def _write_audit(context, result, *, audit_event_id_factory, clock):
    repo = _AgreementRepository(context.unit_of_work)
    workspace = repo.fetch_one(
        "SELECT workspace_id FROM projects WHERE project_id=?",
        (context.project_id,),
    )
    if workspace is None:
        raise CommandError("DOMAIN_INVARIANT", "Project does not exist")
    repo.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,denial_reason,delegation_id,context_reference)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        ( _id(audit_event_id_factory(), "audit_event_id"), workspace[0],
          context.project_id, context.actor.actor_user_id, result.action_code,
          result.object_type, result.object_id, clock(), "SUCCESS", None,
          context.delegation_id, "CI_REFERENCE"),
    )


def _agreement_lock(payload, actor, project_id):
    agreement_id = _id(payload.get("agreement_id"), "agreement_id")
    return LockPlan.build([project_id])


def build_agreement_draft_ci_application(
    *,
    unit_of_work_factory,
    read_only_session_factory,
    authorization_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
):
    """Compose Agreement draft creation, party management and draft version creation."""
    for name, callback in (
        ("audit_event_id_factory", audit_event_id_factory),
        ("id_factory", id_factory),
        ("clock", clock),
    ):
        if not callable(callback):
            raise ValueError(f"{name} is required")

    def audit_writer(context, result):
        if not isinstance(result, AgreementMutation):
            raise CommandError("INTERNAL_ERROR", "unknown Agreement mutation result")
        _write_audit(
            context, result,
            audit_event_id_factory=audit_event_id_factory,
            clock=clock,
        )

    commands = (
        CommandDefinition(
            name=AGREEMENT_CREATE,
            permission_code=AGREEMENT_CREATE,
            lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
            handler=CreateAgreement(id_factory=id_factory, clock=clock),
        ),
        CommandDefinition(
            name="agreement.party.add",
            permission_code=AGREEMENT_EDIT_DRAFT,
            lock_plan_resolver=_agreement_lock,
            handler=AddAgreementParty(id_factory=id_factory),
        ),
        CommandDefinition(
            name="agreement.party.remove",
            permission_code=AGREEMENT_EDIT_DRAFT,
            lock_plan_resolver=_agreement_lock,
            handler=RemoveAgreementParty(),
        ),
        CommandDefinition(
            name="agreement.version.create_draft",
            permission_code=AGREEMENT_EDIT_DRAFT,
            lock_plan_resolver=_agreement_lock,
            handler=CreateAgreementDraftVersion(id_factory=id_factory, clock=clock),
        ),
    )
    return build_ci_application(
        command_definitions=commands,
        query_definitions=(),
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
    )
