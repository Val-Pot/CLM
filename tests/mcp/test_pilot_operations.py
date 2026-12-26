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
    check_pilot_readiness,
    create_pilot_backup,
    verify_pilot_backup,
)

ROOT = Path(__file__).resolve().parents[2]


def uid(number):
    raw = bytearray(number.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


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


    def test_readiness_passes_only_with_project_profile_identity_roles_and_approved_acl(self):
        now = "2026-12-26T08:00:00.000000Z"
        founder = uid(101)
        contributor = uid(102)
        workspace = uid(103)
        project = uid(104)
        founder_participant = uid(105)
        contributor_participant = uid(106)
        founder_role = uid(107)
        contributor_role = uid(108)
        db = sqlite3.connect(self.database)
        db.execute("PRAGMA foreign_keys=ON")
        db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            [(founder, "ACTIVE", now), (contributor, "ACTIVE", now)],
        )
        db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (workspace, "Pilot", "ACTIVE", now),
        )
        db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (project, workspace, "CLM self-pilot", "ACTIVE", now),
        )
        db.executemany(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            [(founder_participant, project, founder, now),
             (contributor_participant, project, contributor, now)],
        )
        db.executemany(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            [(founder_role, "FOUNDER", "Founder"),
             (contributor_role, "CONTRIBUTOR", "Contributor")],
        )
        db.executemany(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            [(uid(109), founder_participant, founder_role, now, founder),
             (uid(110), contributor_participant, contributor_role, now, founder)],
        )
        db.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,profile_config_json,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'BASIC','PILOT','{}',?,?,?,'Readiness fixture')""",
            (uid(111), project, now, founder, now),
        )
        db.executemany(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,'ACTIVE',?,?)""",
            [(uid(112), "https://issuer.example", "founder-sub", founder, now, founder),
             (uid(113), "https://issuer.example", "contributor-sub", contributor, now, founder)],
        )
        db.commit()
        db.close()

        result = check_pilot_readiness(
            database_path=self.database, journal_path=self.journal,
            project_id=str(uuid.UUID(bytes=project)),
            founder_user_id=str(uuid.UUID(bytes=founder)),
            contributor_user_id=str(uuid.UUID(bytes=contributor)),
            now=now,
        )
        self.assertTrue(result["ready"], json.dumps(result, indent=2))
        self.assertTrue(all(item["status"] == "PASS" for item in result["checks"]))



if __name__ == "__main__":
    unittest.main()
