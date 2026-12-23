"""Protected pilot mode: a self-contained guard around the economic application.

Treat this module as a black box: use build_pilot_application() in place of
build_sqlite_economic_application(). It (1) publishes only pilot-path commands,
(2) checks the pilot rules inside the command transaction, before commit, and
(3) journals command outcomes to a separate SQLite file.

A new pilot rule is one new entry in INVARIANTS (or a check function) plus a test.
Checks are Project-wide and fail closed: an existing violation blocks writes.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
import sqlite3

from .core import CommandEndpoint, CommandError

logger = logging.getLogger(__name__)

PILOT_COMMANDS = frozenset({
    "agreement.create", "agreement.party.add", "agreement.version.create_draft",
    "contract.repayment_policy.configure", "agreement.contribution_rule.add",
    "agreement.version.confirm", "agreement.version.publish",
    "work_item.create", "work_log.record", "contract.work.verify",
    "contract.work.accept", "contract.work.recognize", "work_item.complete",
    "compensation_obligation.create", "project_income.record",
    "repayment.allocate_and_settle", "settlement.confirm", "agreement.close",
})

# Each query takes project_id and returns rows only when the rule is broken.
INVARIANTS = (
    ("ONE_OBLIGATION_PER_AGREEMENT", """
        SELECT v.agreement_id FROM compensation_obligations o
        JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
        WHERE o.project_id=? GROUP BY v.agreement_id HAVING COUNT(*)>1"""),
    ("NO_AMENDMENTS", """
        SELECT v.agreement_id FROM agreement_versions v
        JOIN agreements a ON a.agreement_id=v.agreement_id
        WHERE a.project_id=? GROUP BY v.agreement_id
        HAVING COUNT(*)>1 AND SUM(v.status IN ('PUBLISHED','SUPERSEDED'))>0"""),
    ("ONE_PARTY_PER_ROLE", """
        SELECT agreement_id FROM agreement_parties WHERE project_id=?
        GROUP BY agreement_id, party_role HAVING COUNT(*)>1"""),
)

# Only these text fields and identifiers are journaled; other text is redacted.
_SAFE_TEXT = frozenset({"currency", "principal", "allocation_rate", "income_amount",
                        "eligible_expenses", "occurred_at", "party_role"})


def _allocation_exceeds_income_share(unit_of_work, project_id):
    rows = unit_of_work.execute("""
        SELECT a.income_event_id, a.amount, e.income_amount, e.eligible_expenses, p.allocation_rate
        FROM repayment_allocations a
        JOIN project_income_events e ON e.income_event_id=a.income_event_id
        JOIN compensation_obligations o ON o.obligation_id=a.obligation_id
        JOIN repayment_policies p ON p.agreement_version_id=o.agreement_version_id
        WHERE a.project_id=?""", (project_id,)).fetchall()
    total, limit = {}, {}
    for event, amount, income, expenses, rate in rows:
        total[event] = total.get(event, 0) + Decimal(amount)
        share = max(Decimal(0), Decimal(income) - Decimal(expenses)) * Decimal(rate)
        limit[event] = max(limit.get(event, 0), share)
    # Half a cent of slack covers rounding to the currency unit.
    return any(total[event] > limit[event] + Decimal("0.005") for event in total)


def check_invariants(unit_of_work, project_id):
    if _allocation_exceeds_income_share(unit_of_work, project_id):
        raise CommandError("DOMAIN_INVARIANT", "pilot guard: ALLOCATION_WITHIN_INCOME_SHARE")
    for code, sql in INVARIANTS:
        if unit_of_work.execute(sql, (project_id,)).fetchone() is not None:
            raise CommandError("DOMAIN_INVARIANT", f"pilot guard: {code}")


def _safe(key, value):
    if isinstance(value, bytes):
        return value.hex()
    if hasattr(value, "items"):
        return {k: _safe(k, v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_safe(key, v) for v in value]
    if isinstance(value, str) and key not in _SAFE_TEXT and not key.endswith(("_id", "_ids")):
        return "<redacted>"
    return value


class CommandJournal:
    """Kept outside the business database so rollbacks do not erase it."""

    def __init__(self, path):
        self._path = str(path)
        self._run("""CREATE TABLE IF NOT EXISTS command_journal (
            id INTEGER PRIMARY KEY, at TEXT, actor TEXT, project TEXT,
            command TEXT, payload TEXT, outcome TEXT, detail TEXT)""")

    def _run(self, sql, params=()):
        connection = sqlite3.connect(self._path, timeout=5)
        try:
            with connection:
                connection.execute(sql, params)
        finally:
            connection.close()

    def write(self, request, actor, outcome, detail=None):
        try:
            self._run(
                "INSERT INTO command_journal(at,actor,project,command,payload,outcome,detail) VALUES(?,?,?,?,?,?,?)",
                (datetime.now(timezone.utc).isoformat(), actor.actor_user_id.hex(),
                 request.project_id.hex(), request.command_name,
                 json.dumps(_safe("", request.payload), default=str), outcome, detail),
            )
        except Exception:
            # A journal failure must not turn a committed command into an error.
            logger.exception("pilot journal write failed")


class GuardedCommandEndpoint(CommandEndpoint):
    def __init__(self, endpoint, journal):
        self._endpoint = endpoint
        self._journal = journal

    def handle(self, request, actor):
        try:
            result = self._endpoint.handle(request, actor)
        except CommandError as error:
            self._journal.write(request, actor, error.code, error.message)
            raise
        except Exception as error:
            self._journal.write(request, actor, "INTERNAL_ERROR", type(error).__name__)
            raise
        self._journal.write(request, actor, "OK")
        return result


def install_precommit_checks(command_endpoint):
    """Run pilot rules after the audit writer, inside the same transaction."""
    # The only dependency on Core internals; covered by the install test.
    dispatcher = command_endpoint._CommandEndpoint__dispatcher
    write_audit = dispatcher.audit_writer

    def guarded_audit(context, result):
        write_audit(context, result)
        check_invariants(context.unit_of_work, context.project_id)

    dispatcher.audit_writer = guarded_audit


def build_pilot_application(*, journal_path, **economic_kwargs):
    """Same adapters as build_sqlite_economic_application, without command_allowlist."""
    from .economic_application import build_sqlite_economic_application

    application = build_sqlite_economic_application(
        command_allowlist=PILOT_COMMANDS, **economic_kwargs,
    )
    install_precommit_checks(application.core_application.command_endpoint)
    return replace(application, command_endpoint=GuardedCommandEndpoint(
        application.command_endpoint, CommandJournal(journal_path),
    ))
