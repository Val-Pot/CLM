"""Regression coverage for versioned SQLite pilot compatibility upgrades."""
from __future__ import annotations

import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.mcp_server.migrate_sqlite_pilot import MIGRATION_VERSION, migrate


class SQLitePilotMigrationTests(unittest.TestCase):
    def test_replaces_legacy_triggers_with_current_integer_minor_unit_definitions(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "pilot.sqlite"
            db = sqlite3.connect(database)
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
            # Simulate a database already on the money-trigger migration,
            # but missing the new composite FK index and re-consent table.
            db.execute("DROP INDEX IF EXISTS uq_project_participants_project_participant_user")
            db.execute("DROP TABLE IF EXISTS agreement_version_reconfirmations")
            db.execute("PRAGMA user_version=2026122801")
            # Reproduce the historical candidate_profiles FK mismatch: the
            # participant table exists, but its newly required three-column
            # parent key has not yet been installed.
            with self.assertRaisesRegex(sqlite3.OperationalError, "foreign key mismatch"):
                db.execute("PRAGMA foreign_key_check").fetchall()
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
            db.execute("PRAGMA foreign_keys=ON")
            try:
                self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], MIGRATION_VERSION)
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='index' AND name='uq_project_participants_project_participant_user'"
                ).fetchone())
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='agreement_version_reconfirmations'"
                ).fetchone())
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

                # Full schema replay must now be safe on the upgraded legacy
                # database; CREATE TABLE IF NOT EXISTS alone cannot add the
                # missing parent key to project_participants.
                db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
                self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            finally:
                db.close()

            self.assertIsNone(migrate(database), "Reapplying a completed migration must be a no-op.")


if __name__ == "__main__":
    unittest.main(verbosity=2)
