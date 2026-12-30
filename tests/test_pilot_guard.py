from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from types import SimpleNamespace
import uuid

from tools.command_layer.core import CommandEndpoint, CommandError
from tools.command_layer import pilot_guard as guard
from tools.command_layer.sqlite_pilot_guard import SQLitePilotGuardRepository

# CI lists this module by name, so the ACL suite is collected through it.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from pilot_guard_acl_test import PilotAclE2ETest  # noqa: E402,F401

SCHEMA = Path(__file__).resolve().parents[1] / "db" / "sqlite" / "schema.sql"


class PilotGuardTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript(SCHEMA.read_text(encoding="utf-8"))
        self.uow = SimpleNamespace(active=True, execute=self.db.execute)
        # Only the rule SQL is under test, so parents and triggers are skipped.
        self.db.execute("PRAGMA foreign_keys=OFF")
        for (name,) in self.db.execute("SELECT name FROM sqlite_master WHERE type='trigger'").fetchall():
            self.db.execute(f"DROP TRIGGER {name}")

    def _insert(self, table, **values):
        self.db.execute("PRAGMA ignore_check_constraints=ON")
        info = self.db.execute(f"PRAGMA table_info({table})").fetchall()
        row = {r[1]: "x" for r in info if r[3]}
        row.update(values)
        self.db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})",
                        list(row.values()))

    def test_queries_match_schema(self):
        guard.check_invariants(SQLitePilotGuardRepository(self.uow), b"p" * 16)

    def test_amendment_is_rejected(self):
        project, agreement = b"p" * 16, b"a" * 16
        self._insert("agreements", agreement_id=agreement, project_id=project, status="ACTIVE")
        self._insert("agreement_versions", agreement_version_id=b"1" * 16, agreement_id=agreement,
                     version_no=1, status="PUBLISHED")
        guard.check_invariants(SQLitePilotGuardRepository(self.uow), project)
        self._insert("agreement_versions", agreement_version_id=b"2" * 16, agreement_id=agreement,
                     version_no=2, status="DRAFT")
        with self.assertRaisesRegex(CommandError, "NO_AMENDMENTS"):
            guard.check_invariants(SQLitePilotGuardRepository(self.uow), project)

    def test_legacy_drafts_do_not_block_first_publication_but_new_draft_does(self):
        project, agreement = b"p" * 16, b"a" * 16
        first, second = b"1" * 16, b"2" * 16
        self._insert("agreements", agreement_id=agreement, project_id=project, status="ACTIVE")
        self._insert("agreement_versions", agreement_version_id=first, agreement_id=agreement,
                     version_no=1, status="DRAFT")
        self._insert("agreement_versions", agreement_version_id=second, agreement_id=agreement,
                     version_no=2, status="DRAFT")

        # Multiple drafts may exist in legacy data before any version is published.
        guard.check_invariants(SQLitePilotGuardRepository(self.uow), project)

        # Once version 1 is published, the newer draft is an amendment and must block writes.
        self.db.execute(
            "UPDATE agreement_versions SET status='PUBLISHED' WHERE agreement_version_id=?",
            (first,))
        with self.assertRaisesRegex(CommandError, "NO_AMENDMENTS"):
            guard.check_invariants(SQLitePilotGuardRepository(self.uow), project)

    def test_pilot_path_includes_project_policy(self):
        self.assertIn("project.repayment_policy.configure", guard.PILOT_COMMANDS)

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
        class Invariants:
            def assert_project_clear(self, project_id):
                calls.append(("invariants", project_id))

        dispatcher = SimpleNamespace(audit_writer=lambda context, result: calls.append("audit"))
        endpoint = object.__new__(CommandEndpoint)
        endpoint._CommandEndpoint__dispatcher = dispatcher
        guard.install_precommit_checks(endpoint, lambda uow: Invariants())
        dispatcher.audit_writer(SimpleNamespace(unit_of_work=self.db, project_id=b"p" * 16), None)
        self.assertEqual(calls, ["audit", ("invariants", b"p" * 16)])

    def test_pilot_guard_domain_module_has_no_sqlite_or_sql(self):
        root = Path(__file__).resolve().parents[1]
        domain = (root / "tools/command_layer/pilot_guard.py").read_text(encoding="utf-8")
        adapter = (root / "tools/command_layer/sqlite_pilot_guard.py").read_text(encoding="utf-8")
        self.assertNotIn("import sqlite3", domain)
        self.assertNotIn("SELECT ", domain)
        self.assertNotIn(".execute(", domain)
        self.assertIn("class SQLitePilotGuardRepository", adapter)
        self.assertIn("class SQLiteCommandJournal", adapter)


if __name__ == "__main__":
    unittest.main()
