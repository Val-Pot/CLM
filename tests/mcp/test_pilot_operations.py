"""Tests for read-only pilot readiness and SQLite backup/restore rehearsal."""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from tools.pilot.operations import (
    _REQUIRED_JOURNAL_TABLES,
    _REQUIRED_SCHEMA_TABLES,
    _database_health,
    create_pilot_backup,
    verify_pilot_backup,
)

ROOT = Path(__file__).resolve().parents[2]


class PilotOperationsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.database = self.root / "business.sqlite"
        self.journal = self.root / "journal.sqlite"
        db = sqlite3.connect(self.database)
        db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        db.commit()
        db.close()
        log = sqlite3.connect(self.journal)
        log.execute(
            "CREATE TABLE command_journal (id INTEGER PRIMARY KEY, at TEXT, actor TEXT, project TEXT, command TEXT, payload TEXT, outcome TEXT, detail TEXT)"
        )
        log.execute(
            "INSERT INTO command_journal(at,actor,project,command,payload,outcome,detail) VALUES('now','actor','project','test','{}','OK',NULL)"
        )
        log.commit()
        log.close()

    def tearDown(self):
        self.temp.cleanup()

    def test_backup_requires_quiesced_confirmation(self):
        with self.assertRaisesRegex(ValueError, "quiesced"):
            create_pilot_backup(
                database_path=self.database, journal_path=self.journal,
                destination_parent=self.root / "backups", quiesced=False,
            )

    def test_backup_copies_both_databases_and_restore_rehearsal_verifies_them(self):
        manifest = create_pilot_backup(
            database_path=self.database, journal_path=self.journal,
            destination_parent=self.root / "backups", quiesced=True,
        )
        result = verify_pilot_backup(manifest)
        self.assertTrue(result["verified"])
        self.assertEqual(result["restore_rehearsal"].split()[0], "PASS")
        backup_dir = manifest.parent
        self.assertTrue((backup_dir / "business.sqlite").is_file())
        self.assertTrue((backup_dir / "command-journal.sqlite").is_file())

    def test_backup_verification_detects_tampering(self):
        manifest = create_pilot_backup(
            database_path=self.database, journal_path=self.journal,
            destination_parent=self.root / "backups", quiesced=True,
        )
        metadata = json.loads(manifest.read_text(encoding="utf-8"))
        target = manifest.parent / metadata["files"]["business_database"]["backup_name"]
        with target.open("ab") as stream:
            stream.write(b"tamper")
        with self.assertRaisesRegex(ValueError, "checksum"):
            verify_pilot_backup(manifest)

    def test_backup_verification_rejects_path_traversal(self):
        manifest = create_pilot_backup(
            database_path=self.database, journal_path=self.journal,
            destination_parent=self.root / "backups", quiesced=True,
        )
        metadata = json.loads(manifest.read_text(encoding="utf-8"))
        metadata["files"]["business_database"]["backup_name"] = "../outside.sqlite"
        manifest.write_text(json.dumps(metadata), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unsafe"):
            verify_pilot_backup(manifest)

    def test_readiness_database_health_requires_canonical_tables(self):
        problems = _database_health(self.database, _REQUIRED_SCHEMA_TABLES)
        self.assertEqual(problems, [])

    def test_journal_health_requires_command_journal_table(self):
        problems = _database_health(self.journal, _REQUIRED_JOURNAL_TABLES)
        self.assertEqual(problems, [])

    def test_readiness_health_detects_missing_required_table(self):
        problems = _database_health(self.journal, _REQUIRED_SCHEMA_TABLES)
        self.assertTrue(any("missing required tables" in problem for problem in problems))


if __name__ == "__main__":
    unittest.main()
