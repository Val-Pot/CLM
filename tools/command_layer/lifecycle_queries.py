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


def read_project_review_records(repo, actor, project_id, filters):
    """Project-scoped immutable Verification and Acceptance history via Review port."""
    _no_filters(filters)
    records = repo.reviews.list_project_reviews(project_id, filters)
    verification, acceptance = [], []
    for r in records:
        item = {
            "id": _hex(r[1]), "contribution_input_id": _hex(r[2]),
            "status": r[4], "reviewer_participant_id": _hex(r[5]),
            "reviewer_user_id": _hex(r[6]), "occurred_at": r[7],
            "comment": r[8], "supersedes_id": _hex(r[9]),
        }
        if r[0] == "VERIFICATION":
            item["result"] = r[3]
            verification.append(item)
        else:
            item["decision"] = r[3]
            item["parameters_json"] = r[10]
            acceptance.append(item)
    return ReadModel({"verification_records": tuple(verification), "acceptances": tuple(acceptance)})

def read_project_measurements(repo, actor, project_id, filters):
    _no_filters(filters)
    rows = repo.session.fetch_all(
        """SELECT m.measurement_record_id,m.contribution_input_id,m.method_version_id,
                  m.measured_value,m.unit,m.measured_at,m.recorded_at,m.status,
                  m.created_by_user_id,m.supersedes_measurement_record_id
           FROM measurement_records m WHERE m.project_id=?
           ORDER BY m.recorded_at,m.measurement_record_id""", (project_id,),
    )
    return ReadModel({"items": tuple({
        "id": _hex(r[0]), "contribution_input_id": _hex(r[1]),
        "method_version_id": _hex(r[2]), "measured_value": r[3],
        "unit": r[4], "measured_at": r[5], "recorded_at": r[6],
        "status": r[7], "created_by_user_id": _hex(r[8]),
        "supersedes_id": _hex(r[9]),
    } for r in rows)})

def read_project_contributions(repo, actor, project_id, filters):
    _no_filters(filters)
    contributions = repo.contributions.list_project_contributions(project_id, filters)
    ids = tuple(row[0] for row in contributions)
    source_rows = repo.contributions.list_sources(project_id, ids)
    valuation_rows = repo.valuations.list_contribution_valuations(project_id, ids)
    sources_by_contribution, valuations_by_contribution = {}, {}
    for r in source_rows:
        sources_by_contribution.setdefault(r[1], []).append({
            "contribution_input_id": _hex(r[2]),
            "contribution_input_value_id": _hex(r[3]),
            "allocated_value": r[4], "unit": r[5], "source_role": r[6],
            "shared_result_allocation_line_id": _hex(r[7]),
        })
    for r in valuation_rows:
        valuations_by_contribution.setdefault(r[1], []).append({
            "id": _hex(r[0]), "amount": r[2], "currency_or_unit": r[3],
            "valuation_basis": r[4], "valued_at": r[5],
            "agreement_version_id": _hex(r[6]),
            "created_by_user_id": _hex(r[7]), "status": r[8],
            "supersedes_id": _hex(r[9]),
        })
    return ReadModel({"items": tuple({
        "id": _hex(r[0]), "project_participant_id": _hex(r[1]),
        "contribution_type_id": _hex(r[2]), "recognized_at": r[3],
        "status": r[4], "created_at": r[5], "supersedes_id": _hex(r[6]),
        "sources": tuple(sources_by_contribution.get(r[0], ())),
        "valuations": tuple(valuations_by_contribution.get(r[0], ())),
    } for r in contributions)})

def _read_ledger(repo, project_id, *, actor_user_id=None):
    if actor_user_id is None:
        rows = repo.ledger.list_project_entries(project_id, {})
    else:
        participant = repo.memberships.get_active_participant(project_id, actor_user_id)
        rows = () if participant is None else repo.ledger.list_own_entries(project_id, participant[0], {})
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
