"""Composed CI application for the implemented CLM contribution lifecycle.

SQLite CI reference only. The module composes reviewed handlers; all trusted
authorization, visibility, locking and persistence dependencies are injected.
No role grants, production transport, or production MCP tools are inferred.
"""
from __future__ import annotations

from collections.abc import Mapping

from .application import CIApplication, build_ci_application
from .core import CommandDefinition, CommandError, LockPlan
from .contribution_review import (
    CreateVerificationRecord, DecideAcceptance, ReviewRecordCreated,
    write_review_record_audit,
)
from .measurement_lifecycle import (
    RecordMeasurement, MeasurementRecordCreated, measurement_lock_plan,
    write_measurement_audit,
)
from .contribution_process_application import (
    RECORD_MEASUREMENT, build_contribution_process_query_definition,
)
from .contribution_recognition import (
    RecognizeContribution, CreateContributionValuation,
    ContributionRecognized, ContributionWithdrawn,
    ValuationCreated, ValuationWithdrawn,
    recognition_lock_plan, valuation_lock_plan,
    write_recognition_audit, write_valuation_audit,
)
from .evidence import (
    AttachEvidenceToOwnInput, EvidenceAttached, write_evidence_attach_audit,
)
from .evidence_registration import (
    RegisterEvidenceUpload, EvidenceRegistered, write_evidence_upload_audit,
)
from .measurement_evidence import (
    AttachEvidenceToMeasurement, MeasurementEvidenceAttached,
    write_measurement_evidence_attach_audit,
)
from .ledger_posting import (
    LedgerPostingService, LedgerCorrectionResult,
    ledger_correction_lock_plan, write_ledger_correction_audit,
)
from .contribution_input import ContributionInputCreated, write_contribution_input_audit
from .contribution_input_rule_assignment import (
    AssignContributionInputRule, ContributionInputRuleAssigned,
    write_contribution_input_rule_assignment_audit,
)
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from .lifecycle_queries import (
    read_project_review_records, read_project_measurements,
    read_project_contributions, read_own_ledger_entries, read_project_ledger_entries,
    read_own_balances, read_project_balances,
)
from .query import QueryDefinition, ReadModel
from .contribution_input_application import (
    CREATE_OWN, OWN_QUERY, PROJECT_QUERY,
    build_contribution_input_ci_application,
)


VERIFY = "contribution_input.verify"
ACCEPT = "acceptance.decide"
RECOGNIZE = "contribution.recognize"
VALUATION = "valuation.create"
EVIDENCE_ATTACH = "evidence.attach_own"
MEASUREMENT_EVIDENCE_ATTACH = "measurement.evidence.attach"
LEDGER_ADJUST = "ledger.adjust"
EVIDENCE_UPLOAD = "evidence.upload.register"
REVIEW_QUERY = "review.list_project"
MEASUREMENT_QUERY = "measurement.list_project"
CONTRIBUTION_QUERY = "contribution.list_project"
LEDGER_OWN_QUERY = "ledger.list_own"
LEDGER_PROJECT_QUERY = "ledger.list_project"
BALANCE_OWN_QUERY = "ledger.balance_own"
BALANCE_PROJECT_QUERY = "ledger.balance_project"
RULE_ASSIGN = "contribution_input.assign_rule"


def _required_id(payload, field):
    value = payload.get(field) if isinstance(payload, Mapping) else None
    if not isinstance(value, bytes) or len(value) != 16:
        raise CommandError("INVALID_REQUEST", f"{field} must be a 16-byte identifier")
    return value


def _input_lock(payload, actor, project_id):
    return LockPlan.build(
        [project_id],
        {"ContributionInput": [_required_id(payload, "contribution_input_id")]},
    )


def _evidence_lock(payload, actor, project_id):
    return LockPlan.build(
        [project_id],
        {
            "ContributionInput": [_required_id(payload, "contribution_input_id")],
        },
    )


def _measurement_evidence_lock(payload, actor, project_id):
    return LockPlan.build(
        [project_id],
        {
            "MeasurementRecord": [_required_id(payload, "measurement_record_id")],
        },
    )



EVIDENCE_INPUT_QUERY = "evidence.list_for_input"
EVIDENCE_MEASUREMENT_QUERY = "evidence.list_for_measurement"

def _read_evidence_item(row):
    return {"id": row[1].hex(), "evidence_type": row[2], "filename": row[3],
            "mime_type": row[4], "size_bytes": row[5], "description": row[6], "created_at": row[7]}

def _evidence_input_query(query_access_resolver):
    def access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, "evidence.view")
    def read(repo, actor, project_id, filters):
        if not isinstance(filters, Mapping) or set(filters) != {"contribution_input_id"}:
            raise CommandError("INVALID_REQUEST", "contribution_input_id is required")
        parent_id = _required_id(filters, "contribution_input_id")
        if repo.contribution_inputs.get_input_in_project(project_id, parent_id) is None:
            raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
        rows = repo.evidence.list_evidence_for_input(project_id, (parent_id,))
        return ReadModel({"items": tuple(_read_evidence_item(row) for row in rows)})
    return QueryDefinition(EVIDENCE_INPUT_QUERY, access, read)

def _evidence_measurement_query(query_access_resolver):
    def access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, "evidence.view")
    def read(repo, actor, project_id, filters):
        if not isinstance(filters, Mapping) or set(filters) != {"measurement_record_id"}:
            raise CommandError("INVALID_REQUEST", "measurement_record_id is required")
        parent_id = _required_id(filters, "measurement_record_id")
        if repo.measurements.get_measurement_in_project(project_id, parent_id) is None:
            raise CommandError("NOT_FOUND", "MeasurementRecord was not found in this Project")
        rows = repo.evidence.list_evidence_for_measurement(project_id, parent_id)
        return ReadModel({"items": tuple(_read_evidence_item(row) for row in rows)})
    return QueryDefinition(EVIDENCE_MEASUREMENT_QUERY, access, read)


def build_clm_contribution_lifecycle_ci_application(
    *,
    unit_of_work_factory,
    read_only_session_factory,
    authorization_resolver,
    query_access_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
    parent_visible,
    measurement_attachable,
    ledger_posting_service: LedgerPostingService,
    upload_receipt_validator,
):
    """Build one frozen application surface for the implemented lifecycle slice.

    Required access callbacks are trusted server-side adapters. Their grants
    must be derived from current ACL/membership facts, never from request data.
    LedgerPostingService must carry the reviewed immutable CI posting config.
    """
    for name, callback in (
        ("parent_visible", parent_visible),
        ("measurement_attachable", measurement_attachable),
        ("audit_event_id_factory", audit_event_id_factory),
        ("upload_receipt_validator", upload_receipt_validator),
    ):
        if not callable(callback):
            raise ValueError(f"{name} is required")
    if not isinstance(ledger_posting_service, LedgerPostingService):
        raise ValueError("reviewed LedgerPostingService is required")

    review_verify = CreateVerificationRecord(
        id_factory=id_factory, clock=clock, parent_visible=parent_visible,
    )
    review_accept = DecideAcceptance(
        id_factory=id_factory, clock=clock, parent_visible=parent_visible,
    )
    record_measurement = RecordMeasurement(id_factory=id_factory, clock=clock)
    recognize = RecognizeContribution(
        id_factory=id_factory, clock=clock, posting_service=ledger_posting_service,
    )
    valuation = CreateContributionValuation(id_factory=id_factory, clock=clock)
    evidence_attach = AttachEvidenceToOwnInput(id_factory=id_factory)
    evidence_register = RegisterEvidenceUpload(
        receipt_validator=upload_receipt_validator,
        id_factory=id_factory,
        clock=clock,
    )
    measurement_attach = AttachEvidenceToMeasurement(
        id_factory=id_factory,
        parent_visible=parent_visible,
        measurement_attachable=measurement_attachable,
    )

    repository_bundle_factory = SQLiteDomainRepositoryBundleFactory()

    def audit_writer(context, result):
        if isinstance(result, ContributionInputCreated):
            return write_contribution_input_audit(
                context, result,
                repository_bundle_factory=repository_bundle_factory,
                audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, ContributionInputRuleAssigned):
            return write_contribution_input_rule_assignment_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, ReviewRecordCreated):
            return write_review_record_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, MeasurementRecordCreated):
            return write_measurement_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, (ContributionRecognized, ContributionWithdrawn)):
            return write_recognition_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, (ValuationCreated, ValuationWithdrawn)):
            return write_valuation_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, EvidenceRegistered):
            return write_evidence_upload_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, EvidenceAttached):
            return write_evidence_attach_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, MeasurementEvidenceAttached):
            return write_measurement_evidence_attach_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, LedgerCorrectionResult):
            return write_ledger_correction_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        raise CommandError("INTERNAL_ERROR", "no audit writer for command result type")

    commands = (
        CommandDefinition(
            name=RECORD_MEASUREMENT, permission_code="measurement.create",
            lock_plan_resolver=measurement_lock_plan, handler=record_measurement,
        ),
        CommandDefinition(
            name=VERIFY, permission_code=VERIFY,
            lock_plan_resolver=_input_lock, handler=review_verify,
        ),
        CommandDefinition(
            name=ACCEPT, permission_code=ACCEPT,
            lock_plan_resolver=_input_lock, handler=review_accept,
        ),
        CommandDefinition(
            name=RECOGNIZE, permission_code=RECOGNIZE,
            lock_plan_resolver=recognition_lock_plan, handler=recognize,
        ),
        CommandDefinition(
            name=VALUATION, permission_code=VALUATION,
            lock_plan_resolver=valuation_lock_plan, handler=valuation,
        ),
        CommandDefinition(
            name=EVIDENCE_ATTACH, permission_code=EVIDENCE_ATTACH,
            lock_plan_resolver=_evidence_lock, handler=evidence_attach,
            own_subject_only=True,
            subject_participant_id_resolver=lambda uow, payload, actor, project_id: (
                (row[0] if (row := SQLiteDomainRepositoryBundleFactory().for_write(uow)
                    .memberships.get_active_participant(project_id, actor.actor_user_id)) is not None else None)
            ),
        ),
        CommandDefinition(
            name=EVIDENCE_UPLOAD, permission_code="evidence.upload",
            lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
            handler=evidence_register,
        ),
        CommandDefinition(
            name=MEASUREMENT_EVIDENCE_ATTACH,
            permission_code=MEASUREMENT_EVIDENCE_ATTACH,
            lock_plan_resolver=_measurement_evidence_lock,
            handler=measurement_attach,
        ),
        CommandDefinition(
            name=LEDGER_ADJUST, permission_code=LEDGER_ADJUST,
            lock_plan_resolver=ledger_correction_lock_plan,
            handler=ledger_posting_service.correct,
        ),
    )

    # Reuse the exact already-reviewed ContributionInput operations and query
    # definitions, then add the remaining lifecycle command definitions.
    base = build_contribution_input_ci_application(
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        query_access_resolver=query_access_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_event_id_factory=audit_event_id_factory,
        id_factory=id_factory,
        clock=clock,
    )
    all_commands = tuple(base.command_registry.definitions.values()) + commands

    def query_access(permission_code):
        def resolve(actor, project_id, filters):
            return query_access_resolver(actor, project_id, permission_code)
        return resolve

    entry_type_definitions = ledger_posting_service.config.entry_types

    def own_balances(repo, actor, project_id, filters):
        return read_own_balances(repo, actor, project_id, filters, entry_type_definitions)

    def project_balances(repo, actor, project_id, filters):
        return read_project_balances(repo, actor, project_id, filters, entry_type_definitions)

    queries = (
        base.query_registry.get(OWN_QUERY),
        base.query_registry.get(PROJECT_QUERY),
        QueryDefinition(REVIEW_QUERY, query_access("contribution.review.view"), read_project_review_records),
        QueryDefinition(MEASUREMENT_QUERY, query_access("measurement.view"), read_project_measurements),
        build_contribution_process_query_definition(query_access_resolver),
        _evidence_input_query(query_access_resolver),
        _evidence_measurement_query(query_access_resolver),
        QueryDefinition(CONTRIBUTION_QUERY, query_access("contribution.review.view"), read_project_contributions),
        QueryDefinition(LEDGER_OWN_QUERY, query_access("ledger.view_own"), read_own_ledger_entries),
        QueryDefinition(LEDGER_PROJECT_QUERY, query_access("ledger.view_project"), read_project_ledger_entries),
        QueryDefinition(BALANCE_OWN_QUERY, query_access("ledger.view_own"), own_balances),
        QueryDefinition(BALANCE_PROJECT_QUERY, query_access("ledger.view_project"), project_balances),
    )
    return build_ci_application(
        command_definitions=all_commands,
        query_definitions=queries,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )
