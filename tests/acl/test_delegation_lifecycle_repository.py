"""SQLite CI contracts for Delegation lifecycle repository operations."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import CommandError
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
from tools.command_layer.sqlite_authorization_repository import SQLiteDelegationRepository

ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-21T10:00:00.000000Z"
LATER = "2027-01-01T00:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 15) | 112
    raw[8] = (raw[8] & 63) | 128
    return bytes(raw)


class DelegationLifecycleRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "delegation.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.owner, self.participant, self.delegate = [uid(i) for i in range(1, 6)]
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)", (self.owner, "ACTIVE", NOW))
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)", (self.delegate, "ACTIVE", NOW))
        self.db.execute("INSERT INTO permissions(permission_id,code,description,scope_type) VALUES(?,?,?,?)", (uid(7), "contribution_input.create_for_other", "delegated create", "PROJECT"))
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)", (self.workspace, "W", "ACTIVE", NOW))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)", (self.project, self.workspace, "P", "ACTIVE", NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at)
            VALUES(?,?,?,?,?)""", (self.participant, self.project, self.owner, "ACTIVE", NOW))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_create_facts_require_same_project_participant_and_existing_delegate(self):
        with SQLiteUnitOfWork(self.db) as uow:
            repo = SQLiteDelegationRepository(uow)
            facts = repo.get_delegation_creation_facts(self.project, self.participant, self.delegate)
            self.assertEqual(facts, (self.project, self.owner, "ACTIVE", None, "ACTIVE"))
            self.assertIsNone(repo.get_delegation_creation_facts(uid(99), self.participant, self.delegate))

    def test_create_and_revoke_are_persisted_as_status_transition_not_delete(self):
        delegation_id = uid(6)
        with SQLiteUnitOfWork(self.db) as uow:
            repo = SQLiteDelegationRepository(uow)
            repo.create_delegation({
                "id": delegation_id, "project_id": self.project,
                "delegator_participant_id": self.participant, "delegate_user_id": self.delegate,
                "permission_code": "contribution_input.create_for_other",
                "object_type": None, "object_id": None, "valid_from": NOW,
                "valid_to": LATER, "created_at": NOW, "reason": "test",
                "created_by_user_id": self.owner,
            })
            self.assertEqual(repo.get_delegation_management_facts(self.project, delegation_id),
                             (delegation_id, self.participant, self.owner, "ACTIVE", None))
            self.assertEqual(repo.revoke_delegation(self.project, delegation_id, self.participant, LATER), 1)
            self.assertEqual(repo.revoke_delegation(self.project, delegation_id, self.participant, LATER), 0)
            self.assertEqual(repo.get_delegation_management_facts(self.project, delegation_id),
                             (delegation_id, self.participant, self.owner, "REVOKED", LATER))


if __name__ == "__main__":
    unittest.main()
