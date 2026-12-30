"""Protected pilot mode: a self-contained guard around the economic application.

Treat this module as a black box: use build_pilot_application() in place of
build_sqlite_economic_application(), and build_pilot_input_application() for
ContributionInput. It (1) publishes only pilot-path commands and queries,
(2) checks INVARIANTS inside the command transaction, before commit, and
(3) journals every command outcome to a separate SQLite file.

Money limits are enforced by Core and are not duplicated here.
A new pilot rule is one new entry in INVARIANTS plus a test.
Checks are Project-wide and fail closed: an existing violation blocks writes.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
import json
import logging
import sqlite3

from .core import CommandEndpoint, CommandError

logger = logging.getLogger(__name__)

PILOT_COMMANDS = frozenset({
    "agreement.create", "agreement.party.add", "agreement.version.create_draft",
    "contract.repayment_policy.configure", "agreement.contribution_rule.add",
    "project.repayment_policy.configure",
    "agreement.version.confirm", "agreement.version.publish",
    "work_item.create", "work_log.record", "contract.work.verify",
    "shared_result_allocation.create", "shared_result_allocation.line.add",
    "shared_result_allocation.confirm", "shared_result_allocation.withdraw",
    "contract.work.accept", "contract.work.recognize", "work_item.complete",
    "compensation_obligation.create", "project_income.record",
    "repayment.allocate_and_settle", "settlement.confirm", "settlement.cancel",
    "agreement.close",
})

PILOT_QUERIES = frozenset({
    "contract.agreement.summary", "contract.work.list",
    "contract.compensation.summary", "contract.settlements.list",
})

# Each query takes project_id and returns rows only when the rule is broken.
INVARIANTS = (
    ("NO_AMENDMENTS", """
        SELECT v.agreement_id FROM agreement_versions v
        JOIN agreements a ON a.agreement_id=v.agreement_id
        WHERE a.project_id=? GROUP BY v.agreement_id
        HAVING SUM(v.status IN ('PUBLISHED','SUPERSEDED'))>0
           AND SUM(CASE WHEN v.status='DRAFT' AND v.version_no > (
               SELECT COALESCE(MAX(published.version_no),0)
               FROM agreement_versions published
               WHERE published.agreement_id=v.agreement_id
                 AND published.status IN ('PUBLISHED','SUPERSEDED')
           ) THEN 1 ELSE 0 END)>0"""),
    ("ONE_PARTY_PER_ROLE", """
        SELECT agreement_id FROM agreement_parties WHERE project_id=?
        GROUP BY agreement_id, party_role HAVING COUNT(*)>1"""),
)

# Only these text fields and identifiers are journaled; other text is redacted.
_SAFE_TEXT = frozenset({"currency", "principal", "allocation_rate", "income_amount",
                        "eligible_expenses", "occurred_at", "party_role"})


def check_invariants(unit_of_work, project_id):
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
    """Run invariants after the audit writer, inside the same transaction."""
    # The only dependency on Core internals; covered by the install test.
    dispatcher = command_endpoint._CommandEndpoint__dispatcher
    write_audit = dispatcher.audit_writer

    def guarded_audit(context, result):
        write_audit(context, result)
        check_invariants(context.unit_of_work, context.project_id)

    dispatcher.audit_writer = guarded_audit


def build_pilot_application(*, journal_path, **economic_kwargs):
    """Same adapters as build_sqlite_economic_application, without the allow-lists."""
    from .economic_application import build_sqlite_economic_application

    application = build_sqlite_economic_application(
        command_allowlist=PILOT_COMMANDS, query_allowlist=PILOT_QUERIES, **economic_kwargs,
    )
    install_precommit_checks(application.core_application.command_endpoint)
    return replace(application, command_endpoint=GuardedCommandEndpoint(
        application.command_endpoint, CommandJournal(journal_path),
    ))


def build_pilot_input_application(*, journal_path, **input_kwargs):
    """Guarded ContributionInput creation, journaled like the economic commands.

    Takes the adapters of build_contribution_input_application except
    repository_bundle_factory. Only contribution_input.create_own is published.
    """
    from .contribution_input_application import CREATE_OWN, build_contribution_input_application
    from .economic_application import AllowlistedCommandEndpoint
    from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

    application = build_contribution_input_application(
        repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(), **input_kwargs,
    )
    install_precommit_checks(application.command_endpoint)
    return replace(application, command_endpoint=GuardedCommandEndpoint(
        AllowlistedCommandEndpoint(application.command_endpoint, frozenset({CREATE_OWN})),
        CommandJournal(journal_path),
    ))
