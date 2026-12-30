"""SQLite adapters for protected pilot invariants and its independent journal."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import sqlite3

from .core import CommandError

logger = logging.getLogger(__name__)

PILOT_INVARIANTS = (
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


class SQLitePilotGuardRepository:
    """Executes pilot invariant queries in the command's existing transaction."""

    def __init__(self, unit_of_work):
        if not getattr(unit_of_work, "active", False) or not callable(getattr(unit_of_work, "execute", None)):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        self._uow = unit_of_work

    def assert_project_clear(self, project_id):
        for code, sql in PILOT_INVARIANTS:
            if self._uow.execute(sql, (project_id,)).fetchone() is not None:
                raise CommandError("DOMAIN_INVARIANT", f"pilot guard: {code}")


_SAFE_TEXT = frozenset({"currency", "principal", "allocation_rate", "income_amount",
                        "eligible_expenses", "occurred_at", "party_role"})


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


class SQLiteCommandJournal:
    """Independent SQLite journal; business transaction rollback cannot erase it."""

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


# Backward-compatible name for existing callers.
CommandJournal = SQLiteCommandJournal
