from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
import uuid

from tools.command_layer.core import CommandEndpoint, CommandError
from tools.command_layer import pilot_guard as guard

SCHEMA = Path(__file__).resolve().parents[1] / "db" / "sqlite" / "schema.sql"


class PilotGuardTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA.read_text(encoding="utf-8"))
        # Only the rule SQL is under test, so parents and triggers are skipped.
        self.db.execute("PRAGMA foreign_keys=OFF")
        for (name,) in self.db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            self.db.execute(f"DROP TRIGGER {name}")

    def test_queries_match_schema(self):
        guard.check_invariants(self.db, b"p" * 16)

    def test_second_obligation_is_rejected(self):
        project, agreement, version = b"p" * 16, b"a" * 16, b"v" * 16
        self.db.execute("PRAGMA ignore_check_constraints=ON")
        columns = [r[1] for r in self.db.execute("PRAGMA table_info(agreement_versions)")]
        values = {c: "x" for c in columns}
        values.update(agreement_version_id=version, agreement_id=agreement, version_no=1, status="PUBLISHED")
        self.db.execute(
            f"INSERT INTO agreement_versions({','.join(columns)}) VALUES({','.join('?' * len(columns))})",
            [values[c] for c in columns])
        insert = """INSERT INTO compensation_obligations(obligation_id,project_id,agreement_version_id,
                    executor_participant_id,currency,principal,paid) VALUES(?,?,?,?,'USD','100.00','0.00')"""
        self.db.execute(insert, (b"1" * 16, project, version, b"e" * 16))
        guard.check_invariants(self.db, project)
        self.db.execute(insert, (b"2" * 16, project, version, b"e" * 16))
        with self.assertRaisesRegex(CommandError, "ONE_OBLIGATION"):
            guard.check_invariants(self.db, project)

    def test_allocation_over_income_share_is_rejected(self):
        row = [(b"i", "60.00", "100.00", "0.00", "0.5")]
        uow = SimpleNamespace(execute=lambda *a: SimpleNamespace(fetchall=lambda: row))
        self.assertTrue(guard._allocation_exceeds_income_share(uow, b"p"))
        row[0] = (b"i", "50.00", "100.00", "0.00", "0.5")
        self.assertFalse(guard._allocation_exceeds_income_share(uow, b"p"))

    def test_journal_records_refusal_without_free_text(self):
        class Refusing:
            def handle(self, request, actor):
                raise CommandError("FORBIDDEN", "no")

        request = SimpleNamespace(project_id=uuid.uuid4().bytes, command_name="x",
                                  payload={"comment": "secret", "principal": "5.00"})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "journal.db"
            endpoint = guard.GuardedCommandEndpoint(Refusing(), guard.CommandJournal(path))
            with self.assertRaises(CommandError):
                endpoint.handle(request, SimpleNamespace(actor_user_id=b"u" * 16))
            connection = sqlite3.connect(path)
            outcome, payload = connection.execute("SELECT outcome,payload FROM command_journal").fetchone()
            connection.close()
        self.assertEqual(outcome, "FORBIDDEN")
        self.assertNotIn("secret", payload)
        self.assertIn("5.00", payload)

    def test_install_runs_checks_after_audit(self):
        calls = []
        dispatcher = SimpleNamespace(audit_writer=lambda context, result: calls.append("audit"))
        endpoint = object.__new__(CommandEndpoint)
        endpoint._CommandEndpoint__dispatcher = dispatcher
        guard.install_precommit_checks(endpoint)
        dispatcher.audit_writer(SimpleNamespace(unit_of_work=self.db, project_id=b"p" * 16), None)
        self.assertEqual(calls, ["audit"])


if __name__ == "__main__":
    unittest.main()
