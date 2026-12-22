"""Read-only CI reference queries for review, measurement, contribution and ledger."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation, localcontext

from .core import CommandError
from .query import ReadModel


def _no_filters(filters):
    if filters:
        raise CommandError("INVALID_REQUEST", "unsupported query filters")


def _hex(value):
    return value.hex() if value is not None else None


def _validate_review_actor(row, project_id):
    if row[11] != project_id or row[12] != row[5] or row[13] != row[6]:
        raise CommandError(
            "DOMAIN_INVARIANT",
            "Review actor participant and user must belong to the Input Project",
        )


def _validate_review_lineage(row, project_id):
    if row[9] is not None and (row[14] != project_id or row[15] != row[2]):
        raise CommandError(
            "DOMAIN_INVARIANT",
            "Review supersession must remain within the same Input Project and lineage",
        )


def read_project_review_records(repo, actor, project_id, filters):
    """Project-scoped immutable Verification and Acceptance history via Review port."""
    _no_filters(filters)
    records = repo.reviews.list_project_reviews(project_id, filters)
    verification, acceptance = [], []
    for r in records:
        _validate_review_actor(r, project_id)
        _validate_review_lineage(r, project_id)
        item = {
            "id": _hex(r[1]), "contribution_input_id": _hex(r[2]),
            "status": r[4], "reviewer_participant_id": _hex(r[5]),
            "occurred_at": r[7], "supersedes_id": _hex(r[9]),
        }
        if r[0] == "VERIFICATION":
            item["result"] = r[3]
            verification.append(item)
        else:
            item["decision"] = r[3]
            acceptance.append(item)
    return ReadModel({"verification_records": tuple(verification), "acceptances": tuple(acceptance)})

def read_project_measurements(repo, actor, project_id, filters):
    _no_filters(filters)
    rows = repo.measurements.list_project_measurements(project_id, filters)
    for row in rows:
        if row[10] != project_id or row[11] != row[1] or row[12] != row[2]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Measurement Input, method version and supersession references must be valid within the Project",
            )
        if (row[15] is None or row[2] != row[15] or row[16] != project_id
                or row[17] is None or row[17] != row[18]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Measurement method version must match the source Input rule in the same Project",
            )
        if row[9] is not None and (row[13] != project_id or row[14] != row[1]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Measurement supersession must remain within the same Input Project and lineage",
            )
    return ReadModel({"items": tuple({
        "id": _hex(r[0]), "contribution_input_id": _hex(r[1]),
        "method_version_id": _hex(r[2]), "measured_value": r[3],
        "unit": r[4], "measured_at": r[5], "recorded_at": r[6],
        "status": r[7],
        "supersedes_id": _hex(r[9]),
    } for r in rows)})

def read_contribution_input_review_process(repo, actor, project_id, filters):
    if not isinstance(filters, dict) or set(filters) != {"contribution_input_id"}:
        raise CommandError("INVALID_REQUEST", "contribution_input_id is required")
    input_id = filters["contribution_input_id"]
    if not isinstance(input_id, bytes) or len(input_id) != 16:
        raise CommandError("INVALID_REQUEST", "ContributionInput ID is invalid")
    facts = repo.reviews.get_review_process_facts(project_id, input_id)
    if facts is None:
        raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
    if facts[15] != 1:
        raise CommandError(
            "DOMAIN_INVARIANT",
            "ContributionInput rule assignment lineage must remain within the same Project and Input",
        )
    if facts[3] is not None and (facts[12] != facts[13] or facts[14] != project_id):
        raise CommandError(
            "DOMAIN_INVARIANT",
            "ContributionInput Agreement rule must match the Input type and Project",
        )
    measurement_required, acceptance_required = bool(facts[4]), bool(facts[5])
    measurement_id, verification_result, acceptance_decision = facts[7], facts[9], facts[11]
    measurement_ready = (not measurement_required) or measurement_id is not None
    verification_ready = verification_result == "VERIFIED"
    acceptance_ready = (not acceptance_required) or acceptance_decision == "ACCEPTED"
    recognition_ready = measurement_ready and acceptance_ready
    if not measurement_ready:
        state, next_action = "MEASUREMENT_REQUIRED", "measurement.record"
    elif acceptance_required and not verification_ready:
        state, next_action = "VERIFICATION_REQUIRED", "contribution_input.verify"
    elif acceptance_required and not acceptance_ready:
        state, next_action = "ACCEPTANCE_REQUIRED", "acceptance.decide"
    else:
        state, next_action = "READY_FOR_RECOGNITION", None
    measurements = repo.measurements.list_measurement_chain(project_id, input_id)
    reviews = tuple(row for row in repo.reviews.list_project_reviews(project_id, {}) if row[2] == input_id)
    for row in reviews:
        _validate_review_actor(row, project_id)
        _validate_review_lineage(row, project_id)
    for row in measurements:
        if row[8] is not None and (row[13] != project_id or row[14] != input_id):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Measurement supersession must remain within the same Input Project and lineage",
            )
        if (row[15] is None or row[1] != row[15] or row[16] != project_id
                or row[17] is None or row[17] != row[18]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Measurement history method version must match the source Input rule in the same Project",
            )
    return ReadModel({
        "contribution_input_id": _hex(input_id), "input_status": facts[0],
        "agreement_contribution_rule_id": _hex(facts[3]),
        "measurement_required": measurement_required, "acceptance_required": acceptance_required,
        "required_method_version_id": _hex(facts[6]),
        "current_measurement_record_id": _hex(measurement_id),
        "current_verification_record_id": _hex(facts[8]),
        "current_verification_result": verification_result,
        "current_acceptance_id": _hex(facts[10]),
        "current_acceptance_decision": acceptance_decision,
        "measurement_ready": measurement_ready, "verification_ready": verification_ready,
        "acceptance_ready": acceptance_ready, "recognition_ready": recognition_ready,
        "process_state": state, "next_action": next_action,
        "measurement_history": tuple({
            "measurement_record_id": _hex(r[0]), "method_version_id": _hex(r[1]),
            "measured_value": r[2], "unit": r[3], "measured_at": r[4],
            "recorded_at": r[5], "status": r[6],
            "supersedes_measurement_record_id": _hex(r[8]),
        } for r in measurements),
        "review_history": tuple({
            "record_kind": r[0], "record_id": _hex(r[1]), "result": r[3],
            "status": r[4], "recorded_at": r[7], "supersedes_record_id": _hex(r[9]),
        } for r in reviews),
    })

def read_project_contributions(repo, actor, project_id, filters):
    _no_filters(filters)
    contributions = repo.contributions.list_project_contributions(project_id, filters)
    ids = tuple(row[0] for row in contributions)
    source_rows = repo.contributions.list_sources(project_id, ids)
    valuation_rows = repo.valuations.list_contribution_valuations(project_id, ids)
    for row in contributions:
        if row[7] != project_id or row[8] != row[1]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Contribution participant must belong to the Contribution Project",
            )
        if row[6] is not None and (row[9] != project_id or row[10] != row[6]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Contribution supersession must remain within the same Project",
            )
    contribution_context = {row[0]: (row[1], row[2], row[6]) for row in contributions}
    sources_by_contribution, valuations_by_contribution = {}, {}
    for r in source_rows:
        expected_participant_type = contribution_context.get(r[1])
        if (r[8] != project_id or expected_participant_type is None
                or (r[9], r[10]) != expected_participant_type[:2]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionSource Input must match its Contribution Project, participant and type",
            )
        if r[3] is not None and r[11] != r[2]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionSource InputValue must belong to its source Input",
            )
        if r[7] is not None and (
                r[12] != project_id or r[13] != r[2] or r[14] != r[3]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionSource allocation line must match its source Project, Input and InputValue",
            )
        if r[18] != 1:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionSource Input rule assignment lineage must remain within the source Project and Input",
            )
        if r[15] is not None and (
                r[16] != r[10] or r[17] != project_id):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionSource Input rule must match its source type and Project",
            )
        sources_by_contribution.setdefault(r[1], []).append({
            "contribution_input_id": _hex(r[2]),
            "contribution_input_value_id": _hex(r[3]),
            "allocated_value": r[4], "unit": r[5], "source_role": r[6],
            "shared_result_allocation_line_id": _hex(r[7]),
        })
    for r in valuation_rows:
        contribution = contribution_context.get(r[1])
        if contribution is None:
            raise CommandError("DOMAIN_INVARIANT", "Valuation Contribution is outside the requested Project")
        if r[6] is not None and r[10] != project_id:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionValuation AgreementVersion must belong to the Contribution Project",
            )
        if r[9] is not None and (
                r[11] != project_id or r[12] not in (r[1], contribution[2])):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionValuation supersession must remain within the Contribution lineage",
            )
        valuations_by_contribution.setdefault(r[1], []).append({
            "id": _hex(r[0]), "amount": r[2], "currency_or_unit": r[3],
            "valuation_basis": r[4], "valued_at": r[5],
            "agreement_version_id": _hex(r[6]),
            "status": r[8],
            "supersedes_id": _hex(r[9]),
        })
    return ReadModel({"items": tuple({
        "id": _hex(r[0]), "project_participant_id": _hex(r[1]),
        "contribution_type_id": _hex(r[2]), "recognized_at": r[3],
        "status": r[4], "created_at": r[5], "supersedes_id": _hex(r[6]),
        "sources": tuple(sources_by_contribution.get(r[0], ())),
        "valuations": tuple(valuations_by_contribution.get(r[0], ())),
    } for r in contributions)})

def _validate_ledger_rows(rows, project_id):
    for row in rows:
        if row[15] != project_id or row[16] != row[1]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "LedgerEntry participant must belong to the Ledger Project",
            )
        if row[2] is not None and (row[17] != project_id or row[18] != row[2]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "LedgerEntry Contribution must belong to the Ledger Project",
            )


def _read_ledger(repo, project_id, *, actor_user_id=None):
    if actor_user_id is None:
        rows = repo.ledger.list_project_entries(project_id, {})
    else:
        participant = repo.memberships.get_active_participant(project_id, actor_user_id)
        rows = () if participant is None else repo.ledger.list_own_entries(project_id, participant[0], {})
    _validate_ledger_rows(rows, project_id)
    return ReadModel({"entries": tuple({
        "id": _hex(r[0]), "project_participant_id": _hex(r[1]),
        "contribution_id": _hex(r[2]), "entry_type": r[3],
        "balance_type_code": r[13], "balance_type_name": r[14],
        "quantity": r[5], "unit": r[6], "amount": r[7], "currency": r[8],
        "occurred_at": r[9], "recorded_at": r[10],
        "source_reference": r[11], "reason": r[12],
    } for r in rows)})

def read_own_ledger_entries(repo, actor, project_id, filters):
    _no_filters(filters)
    return _read_ledger(repo, project_id, actor_user_id=actor.actor_user_id)


def read_project_ledger_entries(repo, actor, project_id, filters):
    _no_filters(filters)
    return _read_ledger(repo, project_id)



def _read_balances(repo, project_id, entry_type_definitions, *, actor_user_id=None):
    """Derive exact balances from domain LedgerEntry reads and trusted EntryType direction."""
    if actor_user_id is None:
        rows = repo.ledger.list_project_entries(project_id, {})
    else:
        participant = repo.memberships.get_active_participant(project_id, actor_user_id)
        rows = () if participant is None else repo.ledger.list_own_entries(project_id, participant[0], {})
    _validate_ledger_rows(rows, project_id)
    totals = {}
    with localcontext() as decimal_context:
        decimal_context.prec = 256
        for row in rows:
            participant_id, entry_code = row[1], row[3]
            balance_code, balance_name = row[13], row[14]
            definition = entry_type_definitions.get(entry_code)
            if definition is None or getattr(definition, "direction", None) not in (-1, 1):
                raise CommandError("DOMAIN_INVARIANT", "LedgerEntry has no trusted EntryType direction")
            quantity, unit, amount, currency = row[5:9]
            if quantity is not None:
                kind, raw_value, unit_code = "QUANTITY", quantity, unit
            elif amount is not None:
                kind, raw_value, unit_code = "AMOUNT", amount, currency
            else:
                raise CommandError("DOMAIN_INVARIANT", "LedgerEntry has no value")
            if not isinstance(raw_value, str) or len(raw_value) > 128:
                raise CommandError("DOMAIN_INVARIANT", "LedgerEntry decimal representation is invalid")
            try:
                value = Decimal(raw_value)
            except (InvalidOperation, TypeError, ValueError) as exc:
                raise CommandError("DOMAIN_INVARIANT", "LedgerEntry contains an invalid decimal") from exc
            if not value.is_finite():
                raise CommandError("DOMAIN_INVARIANT", "LedgerEntry contains a non-finite decimal")
            key = (participant_id, balance_code, balance_name, kind, unit_code)
            totals[key] = totals.get(key, Decimal(0)) + value * definition.direction
    return ReadModel({"balances": tuple({
        "project_participant_id": _hex(key[0]), "balance_type_code": key[1],
        "balance_type_name": key[2], "value_kind": key[3],
        "unit_or_currency": key[4], "total": format(total, "f"),
    } for key, total in sorted(totals.items(), key=lambda item: item[0]))})

def read_own_balances(repo, actor, project_id, filters, entry_type_definitions):
    _no_filters(filters)
    return _read_balances(
        repo, project_id, entry_type_definitions, actor_user_id=actor.actor_user_id,
    )


def read_project_balances(repo, actor, project_id, filters, entry_type_definitions):
    _no_filters(filters)
    return _read_balances(repo, project_id, entry_type_definitions)
