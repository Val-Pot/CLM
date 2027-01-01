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
            # Rebuild project_participants with its historical definition:
            # the old table has only the two-column candidate key, not the
            # three-column key referenced by the newer candidate_profiles FK.
            db.commit()
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DROP TABLE project_participants")
            db.execute("""CREATE TABLE project_participants (
                project_participant_id BLOB NOT NULL,
                project_id BLOB NOT NULL,
                user_id BLOB NOT NULL,
                status TEXT COLLATE BINARY NOT NULL,
                joined_at TEXT NOT NULL,
                left_at TEXT,
                PRIMARY KEY(project_participant_id),
                UNIQUE(project_id,project_participant_id),
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(user_id) REFERENCES users(user_id)
            )""")
            db.execute("PRAGMA foreign_keys=ON")
            # Recreate the historical shared-result allocation uniqueness:
            # old databases allowed only one rule per WorkItem/version.
            schema_text = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
            import re
            allocation_table = re.search(
                r"CREATE TABLE IF NOT EXISTS shared_result_allocations\\s*\\(.*?^\\);",
                schema_text, re.DOTALL | re.MULTILINE,
            )
            self.assertIsNotNone(allocation_table)
            legacy_table = allocation_table.group(0).replace(
                "UNIQUE (project_id, work_item_id, agreement_contribution_rule_id, allocation_version_no)",
                "UNIQUE (project_id, work_item_id, allocation_version_no)",
            )
            db.commit()
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DROP TABLE shared_result_allocations")
            db.execute(legacy_table)
            db.execute(
                "CREATE UNIQUE INDEX uq_shared_result_allocation_one_confirmed "
                "ON shared_result_allocations(project_id,work_item_id) WHERE status='CONFIRMED'"
            )
            db.execute("PRAGMA foreign_keys=ON")
            # Keep representative pre-existing business data in the legacy
            # database and its pre-migration backup. The migration must not
            # rebuild/drop unrelated rows while repairing schema objects.
            preserved_user_id = bytes.fromhex("00112233445566778899aabbccddeeff")
            db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (preserved_user_id, "ACTIVE", "2026-12-29T12:00:00.000000Z"),
            )
            db.commit()
            # Simulate a database already on the money-trigger migration,
            # but missing the new composite FK index and re-consent table.
            db.execute("DROP TABLE IF EXISTS agreement_version_reconfirmations")
            db.execute("PRAGMA user_version=2026122801")
            # The old participant table must now reproduce the exact FK error.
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
                self.assertEqual(
                    db.execute(
                        "SELECT status,created_at FROM users WHERE user_id=?",
                        (preserved_user_id,),
                    ).fetchone(),
                    ("ACTIVE", "2026-12-29T12:00:00.000000Z"),
                )
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='index' AND name='uq_project_participants_project_participant_user'"
                ).fetchone())
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='agreement_version_reconfirmations'"
                ).fetchone())
                allocation_unique = []
                for index in db.execute("PRAGMA index_list(shared_result_allocations)"):
                    if index[2]:
                        allocation_unique.append(tuple(
                            row[2] for row in db.execute(f"PRAGMA index_info({index[1]})")
                        ))
                self.assertIn(
                    ("project_id", "work_item_id", "agreement_contribution_rule_id", "allocation_version_no"),
                    allocation_unique,
                )
                self.assertIsNotNone(db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='trg_shared_result_allocation_rule_insert'"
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

            # The safety backup must retain the exact legacy data as well.
            backup_db = sqlite3.connect(backup)
            try:
                self.assertEqual(
                    backup_db.execute(
                        "SELECT status,created_at FROM users WHERE user_id=?",
                        (preserved_user_id,),
                    ).fetchone(),
                    ("ACTIVE", "2026-12-29T12:00:00.000000Z"),
                )
            finally:
                backup_db.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
