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
    """Project-scoped immutable Verification and Acceptance history."""
    _no_filters(filters)
    verification = repo.fetch_all(
        """SELECT v.verification_record_id,v.contribution_input_id,v.result,
                  v.record_status,v.verified_by_participant_id,v.verified_by_user_id,
                  v.verified_at,v.comment,v.supersedes_verification_id
           FROM verification_records v
           JOIN contribution_inputs i ON i.contribution_input_id=v.contribution_input_id
           WHERE i.project_id=?
           ORDER BY v.verified_at,v.verification_record_id""",
        (project_id,),
    )
    acceptance = repo.fetch_all(
        """SELECT a.acceptance_id,a.contribution_input_id,a.decision,
                  a.record_status,a.decided_by_participant_id,a.decided_by_user_id,
                  a.decided_at,a.comment,a.supersedes_acceptance_id,a.parameters_json
           FROM acceptances a
           JOIN contribution_inputs i ON i.contribution_input_id=a.contribution_input_id
           WHERE i.project_id=?
           ORDER BY a.decided_at,a.acceptance_id""",
        (project_id,),
    )
    return ReadModel({
        "verification_records": tuple({
            "id": _hex(r[0]), "contribution_input_id": _hex(r[1]),
            "result": r[2], "status": r[3],
            "reviewer_participant_id": _hex(r[4]), "reviewer_user_id": _hex(r[5]),
            "occurred_at": r[6], "comment": r[7],
            "supersedes_id": _hex(r[8]),
        } for r in verification),
        "acceptances": tuple({
            "id": _hex(r[0]), "contribution_input_id": _hex(r[1]),
            "decision": r[2], "status": r[3],
            "reviewer_participant_id": _hex(r[4]), "reviewer_user_id": _hex(r[5]),
            "occurred_at": r[6], "comment": r[7],
            "supersedes_id": _hex(r[8]), "parameters_json": r[9],
        } for r in acceptance),
    })


def read_project_measurements(repo, actor, project_id, filters):
    _no_filters(filters)
    rows = repo.fetch_all(
        """SELECT m.measurement_record_id,m.contribution_input_id,m.method_version_id,
                  m.measured_value,m.unit,m.measured_at,m.recorded_at,m.status,
                  m.created_by_user_id,m.supersedes_measurement_record_id
           FROM measurement_records m
           WHERE m.project_id=?
           ORDER BY m.recorded_at,m.measurement_record_id""",
        (project_id,),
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
    contributions = repo.fetch_all(
        """SELECT c.contribution_id,c.project_participant_id,c.contribution_type_id,
                  c.recognized_at,c.status,c.created_at,c.supersedes_contribution_id
           FROM contributions c WHERE c.project_id=?
           ORDER BY c.recognized_at,c.contribution_id""",
        (project_id,),
    )
    ids = [r[0] for r in contributions]
    sources_by_contribution = {}
    valuations_by_contribution = {}
    if ids:
        marks = ",".join("?" for _ in ids)
        sources = repo.fetch_all(
            f"""SELECT cs.contribution_id,cs.contribution_input_id,
                       cs.contribution_input_value_id,cs.allocated_value,cs.unit,
                       cs.source_role,cs.shared_result_allocation_line_id
                FROM contribution_sources cs
                WHERE cs.contribution_id IN ({marks})
                ORDER BY cs.contribution_id,cs.contribution_source_id""",
            tuple(ids),
        )
        for r in sources:
            sources_by_contribution.setdefault(r[0], []).append({
                "contribution_input_id": _hex(r[1]),
                "contribution_input_value_id": _hex(r[2]),
                "allocated_value": r[3], "unit": r[4], "source_role": r[5],
                "shared_result_allocation_line_id": _hex(r[6]),
            })
        valuations = repo.fetch_all(
            f"""SELECT v.contribution_id,v.contribution_valuation_id,v.amount,
                       v.currency_or_unit,v.valuation_basis,v.valued_at,
                       v.agreement_version_id,v.created_by_user_id,v.status,
                       v.supersedes_valuation_id
                FROM contribution_valuations v
                WHERE v.contribution_id IN ({marks})
                ORDER BY v.valued_at,v.contribution_valuation_id""",
            tuple(ids),
        )
        for r in valuations:
            valuations_by_contribution.setdefault(r[0], []).append({
                "id": _hex(r[1]), "amount": r[2], "currency_or_unit": r[3],
                "valuation_basis": r[4], "valued_at": r[5],
                "agreement_version_id": _hex(r[6]),
                "created_by_user_id": _hex(r[7]), "status": r[8],
                "supersedes_id": _hex(r[9]),
            })
    return ReadModel({"items": tuple({
        "id": _hex(r[0]), "project_participant_id": _hex(r[1]),
        "contribution_type_id": _hex(r[2]), "recognized_at": r[3],
        "status": r[4], "created_at": r[5],
        "supersedes_id": _hex(r[6]),
        "sources": tuple(sources_by_contribution.get(r[0], ())),
        "valuations": tuple(valuations_by_contribution.get(r[0], ())),
    } for r in contributions)})


def _read_ledger(repo, project_id, *, actor_user_id=None):
    where = "le.project_id=?"
    params = [project_id]
    if actor_user_id is not None:
        where += """ AND EXISTS (
            SELECT 1 FROM project_participants pp
            WHERE pp.project_id=le.project_id
              AND pp.project_participant_id=le.project_participant_id
              AND pp.user_id=? AND pp.status='ACTIVE' AND pp.left_at IS NULL
        )"""
        params.append(actor_user_id)
    rows = repo.fetch_all(
        f"""SELECT le.ledger_entry_id,le.project_participant_id,le.contribution_id,
                   le.entry_type,bt.code,bt.name,le.quantity,le.unit,le.amount,
                   le.currency,le.occurred_at,le.recorded_at,le.source_reference,
                   le.reason,le.created_by_user_id
            FROM contribution_ledger_entries le
            JOIN balance_types bt ON bt.balance_type_id=le.balance_type_id
            WHERE {where}
            ORDER BY le.recorded_at,le.ledger_entry_id""",
        tuple(params),
    )
    return ReadModel({"entries": tuple({
        "id": _hex(r[0]), "project_participant_id": _hex(r[1]),
        "contribution_id": _hex(r[2]), "entry_type": r[3],
        "balance_type_code": r[4], "balance_type_name": r[5],
        "quantity": r[6], "unit": r[7], "amount": r[8], "currency": r[9],
        "occurred_at": r[10], "recorded_at": r[11],
        "source_reference": r[12], "reason": r[13],
        "created_by_user_id": _hex(r[14]),
    } for r in rows)})


def read_own_ledger_entries(repo, actor, project_id, filters):
    _no_filters(filters)
    return _read_ledger(repo, project_id, actor_user_id=actor.actor_user_id)


def read_project_ledger_entries(repo, actor, project_id, filters):
    _no_filters(filters)
    return _read_ledger(repo, project_id)



def _read_balances(repo, project_id, entry_type_definitions, *, actor_user_id=None):
    """Derive exact balances from immutable entries and trusted EntryType direction."""
    where = "le.project_id=?"
    params = [project_id]
    if actor_user_id is not None:
        where += """ AND EXISTS (
            SELECT 1 FROM project_participants pp
            WHERE pp.project_id=le.project_id
              AND pp.project_participant_id=le.project_participant_id
              AND pp.user_id=? AND pp.status='ACTIVE' AND pp.left_at IS NULL
        )"""
        params.append(actor_user_id)
    rows = repo.fetch_all(
        f"""SELECT le.project_participant_id,bt.code,bt.name,le.entry_type,
                   le.quantity,le.unit,le.amount,le.currency
            FROM contribution_ledger_entries le
            JOIN balance_types bt ON bt.balance_type_id=le.balance_type_id
            WHERE {where}
            ORDER BY le.project_participant_id,bt.code,le.ledger_entry_id""",
        tuple(params),
    )
    totals = {}
    # Posting rules cap fractional scale at 18; this precision leaves ample
    # headroom for exact aggregation of persisted CI decimal strings.
    with localcontext() as decimal_context:
        decimal_context.prec = 256
        for row in rows:
            participant_id, balance_code, balance_name, entry_code = row[:4]
            definition = entry_type_definitions.get(entry_code)
            if definition is None or getattr(definition, "direction", None) not in (-1, 1):
                raise CommandError("DOMAIN_INVARIANT", "LedgerEntry has no trusted EntryType direction")
            quantity, unit, amount, currency = row[4:]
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
        "project_participant_id": _hex(key[0]),
        "balance_type_code": key[1], "balance_type_name": key[2],
        "value_kind": key[3], "unit_or_currency": key[4],
        "total": format(total, "f"),
    } for key, total in sorted(totals.items(), key=lambda item: item[0]))})


def read_own_balances(repo, actor, project_id, filters, entry_type_definitions):
    _no_filters(filters)
    return _read_balances(
        repo, project_id, entry_type_definitions, actor_user_id=actor.actor_user_id,
    )


def read_project_balances(repo, actor, project_id, filters, entry_type_definitions):
    _no_filters(filters)
    return _read_balances(repo, project_id, entry_type_definitions)
