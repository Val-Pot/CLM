"""Regression coverage for the versioned legacy SQLite money-trigger migration."""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.mcp_server.migrate_sqlite_pilot import MIGRATION_VERSION, migrate


class MoneyTriggerMigrationTests(unittest.TestCase):
    def test_replaces_legacy_triggers_with_current_integer_minor_unit_definitions(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "pilot.sqlite"
            db = sqlite3.connect(database)
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
            for name, table in (
                ("trg_compensation_obligation_agreement_principal_cap", "compensation_obligations"),
                ("trg_repayment_allocation_principal_cap", "repayment_allocations"),
            ):
                db.execute(f"DROP TRIGGER IF EXISTS {name}")
                db.execute(
                    f"CREATE TRIGGER {name} BEFORE INSERT ON {table} "
                    "BEGIN SELECT RAISE(ABORT,'legacy NUMERIC trigger'); END"
                )
            db.commit()
            db.close()

            backup = migrate(database)
            self.assertIsNotNone(backup)
            self.assertTrue(Path(backup).is_file())
            db = sqlite3.connect(database)
            try:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], MIGRATION_VERSION)
                definitions = {
                    row[0]: row[1]
                    for row in db.execute(
                        "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND name IN (?,?)",
                        ("trg_compensation_obligation_agreement_principal_cap", "trg_repayment_allocation_principal_cap"),
                    )
                }
                self.assertEqual(set(definitions), {
                    "trg_compensation_obligation_agreement_principal_cap",
                    "trg_repayment_allocation_principal_cap",
                })
                self.assertIn("substr", definitions["trg_compensation_obligation_agreement_principal_cap"])
                self.assertIn("substr", definitions["trg_repayment_allocation_principal_cap"])
                self.assertNotIn("legacy NUMERIC trigger", definitions["trg_repayment_allocation_principal_cap"])
            finally:
                db.close()

            self.assertIsNone(migrate(database), "Reapplying a completed migration must be a no-op.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
