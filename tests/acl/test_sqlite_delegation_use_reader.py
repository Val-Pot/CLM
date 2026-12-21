import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/command_layer"))

from tools.command_layer.core import CommandError
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
from tools.command_layer.delegation_policy import SQLiteDelegationUseReader
from tools.command_layer.sqlite_authorization_repository import SQLiteDelegationRepository

DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-19T12:00:00.000000Z"
START = "2026-12-19T11:00:00.000000Z"
END = "2026-12-20T12:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class SQLiteDelegationUseReaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "delegation_use.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.delegator, self.delegate = uid(3), uid(4)
        self.participant, self.delegation = uid(5), uid(6)
        self.object_id = uid(7)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "CI", "ACTIVE", NOW),
        )
        for user in (self.delegator, self.delegate):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user, "ACTIVE", NOW),
            )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.participant, self.project, self.delegator, "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO permissions(permission_id,code,description,scope_type) VALUES(?,?,?,?)",
            (uid(8), "contribution_input.create_for_other",
             "CI fixture only", "PROJECT"),
        )
        self._insert_delegation()
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def _insert_delegation(self, status="ACTIVE", revoked_at=None):
        self.db.execute(
            """INSERT INTO delegations
               (delegation_id,project_id,delegator_participant_id,delegate_user_id,
                permission_code,object_type,object_id,valid_from,valid_to,status,
                created_at,revoked_at,reason,created_by_user_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (self.delegation, self.project, self.participant, self.delegate,
             "contribution_input.create_for_other", "CONTRIBUTION_INPUT",
             self.object_id, START, END, status, NOW, revoked_at,
             "CI fixture", self.delegator),
        )
        self.db.commit()

    def _reader(self, direct=True, observed=None):
        def resolve(**kwargs):
            if observed is not None:
                observed.append((kwargs["uow"].active, kwargs["delegator_user_id"],
                                 kwargs["permission_code"]))
            return direct
        return SQLiteDelegationUseReader(
            delegation_repository_factory=lambda uow: SQLiteDelegationRepository(uow),
            direct_permission_resolver=resolve,
        )

    def _run(self, reader, actor=None, project=None, subject=None, object_id=None):
        with SQLiteUnitOfWork(self.db) as uow:
            return reader.resolve(
                uow, actor_user_id=actor or self.delegate,
                delegation_id=self.delegation,
                permission_code="contribution_input.create_for_other",
                project_id=project or self.project,
                subject_participant_id=subject or self.participant,
                object_type="CONTRIBUTION_INPUT",
                object_id=object_id or self.object_id,
                now=NOW,
            )

    def test_reads_persisted_delegation_and_checks_direct_permission_in_transaction(self):
        observed = []
        decision = self._run(self._reader(observed=observed))
        self.assertEqual(decision.delegation_id, self.delegation)
        self.assertEqual(observed, [(True, self.delegator,
                                     "contribution_input.create_for_other")])

    def test_wrong_actor_is_denied_from_persisted_record(self):
        with self.assertRaises(CommandError):
            self._run(self._reader(), actor=self.delegator)

    def test_wrong_project_or_subject_is_denied(self):
        with self.assertRaises(CommandError):
            self._run(self._reader(), project=uid(99))
        with self.assertRaises(CommandError):
            self._run(self._reader(), subject=uid(98))

    def test_revoked_delegation_is_denied(self):
        self.db.execute(
            "UPDATE delegations SET status='REVOKED',revoked_at=? WHERE delegation_id=?",
            (NOW, self.delegation),
        )
        self.db.commit()
        with self.assertRaises(CommandError):
            self._run(self._reader())

    def test_lost_direct_permission_is_denied_on_each_use(self):
        with self.assertRaises(CommandError):
            self._run(self._reader(direct=False))

    def test_reader_requires_active_unit_of_work(self):
        reader = self._reader()
        with self.assertRaises(CommandError) as caught:
            reader.resolve(
                self._inactive_uow(), actor_user_id=self.delegate,
                delegation_id=self.delegation,
                permission_code="contribution_input.create_for_other",
                project_id=self.project, subject_participant_id=self.participant,
                object_type="CONTRIBUTION_INPUT", object_id=self.object_id, now=NOW,
            )
        self.assertEqual(caught.exception.code, "STATE_CONFLICT")

    def _inactive_uow(self):
        from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
        return SQLiteUnitOfWork(self.db)


if __name__ == "__main__":
    unittest.main()
