"""Contract tests for the concrete SQLite domain repository adapters."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteReadOnlySession
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.domain_ports import (
    ContributionInputReadRepository, ContributionInputRepository,
    EvidenceReadRepository, EvidenceRepository,
)
from tools.command_layer.core import CommandError

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class SQLiteDomainRepositoryAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "domain.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.user, self.participant = uid(3), uid(4)
        self.type_id, self.input_id, self.value_id = uid(5), uid(6), uid(7)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Adapter test", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Adapter test", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.participant, self.project, self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
            (self.type_id, "ADAPTER_TEST", "Adapter test", "ACTIVE"),
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_write_bundle_uses_shared_uow_and_persists_input_and_values(self):
        factory = SQLiteDomainRepositoryBundleFactory()
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            bundle = factory.for_write(uow)
            self.assertIsInstance(bundle.contribution_inputs, ContributionInputRepository)
            self.assertIsInstance(bundle.evidence, EvidenceRepository)
            self.assertEqual(bundle.projects.get_workspace_id(self.project), self.workspace)
            participant = bundle.memberships.get_active_participant(self.project, self.user)
            self.assertEqual(participant[0], self.participant)
            bundle.contribution_inputs.create_input({
                "id": self.input_id, "project_id": self.project,
                "participant_id": self.participant, "type_id": self.type_id,
                "input_kind": "WORK_RESULT", "description": "adapter write",
                "occurred_at": None, "submitted_at": NOW,
                "submitted_by_user_id": self.user, "parameters_json": "{}",
            })
            bundle.contribution_inputs.add_input_values(self.input_id, ({
                "id": self.value_id, "value": "2.5000", "unit": "HOUR",
                "value_role": "EFFORT", "currency_code": None,
            },))
            self.assertEqual(
                bundle.contribution_inputs.list_input_values((self.input_id,)),
                ((self.value_id, self.input_id, "2.5000", "HOUR", "EFFORT", None),),
            )
            uow._commit()
        row = self.db.execute(
            "SELECT description,status FROM contribution_inputs WHERE contribution_input_id=?",
            (self.input_id,),
        ).fetchone()
        self.assertEqual(row, ("adapter write", "SUBMITTED"))
        value = self.db.execute(
            "SELECT value,unit,value_role FROM contribution_input_values WHERE contribution_input_id=?",
            (self.input_id,),
        ).fetchone()
        self.assertEqual(value, ("2.5000", "HOUR", "EFFORT"))

    def test_bundle_rejects_inactive_transaction(self):
        factory = SQLiteDomainRepositoryBundleFactory()
        uow = SQLiteUnitOfWork(self.db)
        with self.assertRaises(CommandError):
            factory.for_write(uow)

    def test_read_bundle_is_read_only_and_lists_project_inputs(self):
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,
                agreement_contribution_rule_id,contribution_type_id,input_kind,
                description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,NULL,?,?,?,?,?,?,'SUBMITTED','{}')""",
            (self.input_id, self.project, self.participant, self.type_id,
             "WORK_RESULT", "read adapter", None, NOW, self.user),
        )
        self.db.commit()
        with SQLiteReadOnlySession.open(self.path) as session:
            bundle = SQLiteDomainRepositoryBundleFactory().for_read(session)
            self.assertIsInstance(bundle.contribution_inputs, ContributionInputReadRepository)
            self.assertIsInstance(bundle.evidence, EvidenceReadRepository)
            self.assertFalse(hasattr(bundle.contribution_inputs, "create_input"))
            self.assertFalse(hasattr(bundle.evidence, "register_evidence"))
            rows = bundle.contribution_inputs.list_project_inputs(self.project, {})
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0], self.input_id)
            values = bundle.contribution_inputs.list_input_values((self.input_id,))
            self.assertEqual(values, ())
            self.assertEqual(bundle.contribution_inputs.list_input_values(()), ())
            with self.assertRaises(CommandError):
                session._execute("DELETE FROM contribution_inputs")

    def test_read_bundle_rejects_closed_session(self):
        session = SQLiteReadOnlySession.open(self.path)
        session.close()
        with self.assertRaises(CommandError):
            SQLiteDomainRepositoryBundleFactory().for_read(session)


if __name__ == "__main__":
    unittest.main()
