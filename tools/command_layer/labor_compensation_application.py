"""Integrated labor-compensation lifecycle over the shared Command Layer.

SQLite is the reference adapter only. The application owns the complete command
surface; persistence invariants are enforced by the dedicated repository port.
"""
from __future__ import annotations

from collections.abc import Mapping
from .application import build_application
from .core import CommandDefinition, CommandError, LockPlan
from .query import QueryDefinition, ReadModel
from .domain_ports import RepositoryBundleFactory

TERMS_CONFIGURE = "labor_compensation.terms.configure"
CASH_RECORD = "labor_compensation.cash.record"
CASH_ALLOCATE = "labor_compensation.cash.allocate"
CASH_REFUND = "labor_compensation.cash.refund"
LABOR_ACCRUE = "labor_compensation.labor.accrue"
PAYOUT_REQUEST = "labor_compensation.payout.request"
PAYOUT_EXECUTE = "labor_compensation.payout.execute"
PAYOUT_CANCEL = "labor_compensation.payout.cancel"
REINVESTMENT_RECORD = "labor_compensation.reinvestment.record"
SUMMARY_QUERY = "labor_compensation.summary"
WORK_GROUP_CREATE = "labor_compensation.work_group.create"
WORK_GROUP_MEMBER_JOIN = "labor_compensation.work_group.member.join"
WORK_GROUP_MEMBER_LEAVE = "labor_compensation.work_group.member.leave"
PARTICIPATION_TYPE_CREATE = "labor_compensation.participation_type.create"
PARTICIPATION_TYPE_MEMBER_JOIN = "labor_compensation.participation_type.member.join"
PARTICIPATION_TYPE_MEMBER_LEAVE = "labor_compensation.participation_type.member.leave"

COMMANDS = (
    TERMS_CONFIGURE, CASH_RECORD, CASH_ALLOCATE, CASH_REFUND, LABOR_ACCRUE,
    PAYOUT_REQUEST, PAYOUT_EXECUTE, PAYOUT_CANCEL, REINVESTMENT_RECORD,
    WORK_GROUP_CREATE, WORK_GROUP_MEMBER_JOIN, WORK_GROUP_MEMBER_LEAVE,
    PARTICIPATION_TYPE_CREATE, PARTICIPATION_TYPE_MEMBER_JOIN, PARTICIPATION_TYPE_MEMBER_LEAVE,
)


def _payload(payload):
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "payload must be an object")
    return payload


def _id(payload, key):
    value = payload.get(key)
    if not isinstance(value, bytes) or len(value) != 16:
        raise CommandError("INVALID_REQUEST", f"{key} must be a 16-byte identifier")
    return value


def _lock(payload, actor, project_id):
    p = _payload(payload)
    for key in (
        "compensation_scope_id", "cash_contribution_id", "cash_base_allocation_id",
        "cash_base_refund_id", "labor_accrual_id", "payout_request_id", "contribution_id",
        "work_group_id", "participation_type_id", "project_participant_id",
    ):
        value = p.get(key)
        if value is not None and (not isinstance(value, bytes) or len(value) != 16):
            raise CommandError("INVALID_REQUEST", f"{key} must be a 16-byte identifier")
    # Project-anchor serialization is the reference adapter's aggregate lock:
    # every labor-compensation mutation in this Project shares one transaction order.
    return LockPlan.build([project_id])


class _LaborCommand:
    def __init__(self, operation, id_factory, clock):
        self.operation, self.id_factory, self.clock = operation, id_factory, clock

    def __call__(self, context, payload):
        _payload(payload)
        repository = getattr(context.repositories, "labor_compensation", None)
        if repository is None:
            raise CommandError("INTERNAL_ERROR", "labor-compensation repository is not configured")
        if self.operation in (CASH_RECORD, PAYOUT_REQUEST, REINVESTMENT_RECORD):
            participant = context.repositories.memberships.get_active_participant(
                context.project_id, context.actor.actor_user_id
            )
            if participant is None:
                raise CommandError("FORBIDDEN", "an active ProjectParticipant is required")
            target = payload.get("project_participant_id") if self.operation == CASH_RECORD else None
            if self.operation == CASH_RECORD and target != participant[0]:
                raise CommandError("FORBIDDEN", "cash contribution can only be recorded for the acting participant")
            if self.operation in (PAYOUT_REQUEST, REINVESTMENT_RECORD):
                accrual_id = payload.get("labor_accrual_id")
                if not isinstance(accrual_id, bytes) or len(accrual_id) != 16:
                    raise CommandError("INVALID_REQUEST", "labor_accrual_id must be a 16-byte identifier")
                owner = repository.get_accrual_participant(context.project_id, accrual_id)
                if owner is None or owner != participant[0]:
                    raise CommandError("FORBIDDEN", "labor accrual belongs to another ProjectParticipant")
        try:
            return repository.apply(
                self.operation, context.project_id, context.actor.actor_user_id,
                payload, self.id_factory, self.clock(),
            )
        except CommandError:
            raise
        except (ValueError, TypeError, ArithmeticError) as exc:
            raise CommandError("DOMAIN_INVARIANT", "labor-compensation operation violates domain rules") from exc


def build_labor_compensation_application(
    *, unit_of_work_factory, read_only_session_factory, repository_bundle_factory: RepositoryBundleFactory,
    authorization_resolver, query_access_resolver, lock_backend_factory,
    id_factory, audit_event_id_factory, clock,
):
    callbacks = (authorization_resolver, query_access_resolver, lock_backend_factory,
                 id_factory, audit_event_id_factory, clock)
    if not isinstance(repository_bundle_factory, RepositoryBundleFactory):
        raise ValueError("RepositoryBundleFactory implementation is required")
    if not all(callable(x) for x in callbacks):
        raise ValueError("all Labor Compensation application callbacks are required")

    def subject_participant_id_resolver(uow, payload, actor, project_id):
        row = repository_bundle_factory.for_write(uow).memberships.get_active_participant(
            project_id, actor.actor_user_id
        )
        return None if row is None else row[0]

    definitions = tuple(
        CommandDefinition(
            name=name, permission_code=name, lock_plan_resolver=_lock,
            handler=_LaborCommand(name, id_factory, clock),
            own_subject_only=name in (CASH_RECORD, PAYOUT_REQUEST, REINVESTMENT_RECORD),
            subject_participant_id_resolver=(
                subject_participant_id_resolver
                if name in (CASH_RECORD, PAYOUT_REQUEST, REINVESTMENT_RECORD) else None
            ),
        )
        for name in COMMANDS
    )

    def access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, SUMMARY_QUERY)

    def summary(repositories, actor, project_id, filters):
        if filters and set(filters) - {"participant_id", "currency"}:
            raise CommandError("INVALID_REQUEST", "unsupported labor-compensation summary filter")
        participant = filters.get("participant_id") if isinstance(filters, Mapping) else None
        currency = filters.get("currency") if isinstance(filters, Mapping) else None
        if participant is not None and (not isinstance(participant, bytes) or len(participant) != 16):
            raise CommandError("INVALID_REQUEST", "participant_id must be a 16-byte identifier")
        if currency is not None and (not isinstance(currency, str) or len(currency) != 3 or not currency.isupper()):
            raise CommandError("INVALID_REQUEST", "currency must be a three-letter uppercase code")
        actor_participant = repositories.memberships.get_active_participant(project_id, actor.actor_user_id)
        if actor_participant is None:
            raise CommandError("FORBIDDEN", "an active ProjectParticipant is required")
        roles = repositories.memberships.list_active_project_roles(actor_participant[0], clock())
        is_founder = any(role[0] == "FOUNDER" for role in roles)
        if not is_founder:
            if participant is not None and participant != actor_participant[0]:
                raise CommandError("FORBIDDEN", "contributors may only view their own labor-compensation summary")
            participant = actor_participant[0]
        rows = repositories.labor_compensation.summary(project_id, participant, currency)
        return ReadModel({"items": tuple({
            "participant_id": r[0].hex(), "currency": r[1], "accrued": r[2],
            "paid": r[3], "reserved": r[4], "reinvested": r[5],
            "cash_limit": r[6], "available": r[7],
        } for r in rows)})

    def audit_writer(context, result):
        repository = repository_bundle_factory.for_write(context.unit_of_work)
        repository.audit.append_event({
            "id": audit_event_id_factory(), "workspace_id": repository.projects.get_workspace_id(context.project_id), "project_id": context.project_id,
            "actor_user_id": context.actor.actor_user_id,
            "action_code": result["action_code"], "object_type": result["object_type"],
            "object_id": result["object_id"], "occurred_at": clock(),
            "result": "SUCCESS",
        })

    return build_application(
        command_definitions=definitions,
        query_definitions=(QueryDefinition(SUMMARY_QUERY, access, summary),),
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )
