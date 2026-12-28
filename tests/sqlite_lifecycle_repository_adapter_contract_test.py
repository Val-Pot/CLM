"""SQLite reference adapter contracts for Review, Contribution, Valuation and Ledger."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteReadOnlySession
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.core import CommandError
from tools.command_layer.domain_ports import (
    ReviewRepository, ReviewReadRepository, ContributionRepository, ContributionReadRepository,
    ValuationRepository, ValuationReadRepository, LedgerRepository, LedgerReadRepository,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class LifecycleRepositoryAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "lifecycle.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.user, self.participant = uid(3), uid(4)
        self.kind, self.input_id = uid(5), uid(6)
        self.contribution_id, self.valuation_id = uid(7), uid(8)
        self.balance_type, self.entry_id = uid(9), uid(10)
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
                        (self.workspace, "Lifecycle", "ACTIVE", NOW))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                        (self.project, self.workspace, "Lifecycle", "ACTIVE", NOW))
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                        (self.user, "ACTIVE", NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)""",
            (self.participant, self.project, self.user, "ACTIVE", NOW))
        self.db.execute("INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
                        (self.kind, "LIFECYCLE", "Lifecycle", "ACTIVE"))
        self.db.execute("""INSERT INTO contribution_inputs
            (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
             contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
            VALUES(?,?,?,NULL,?,?,?,?,?,?,'SUBMITTED','{}')""",
            (self.input_id, self.project, self.participant, self.kind, "WORK_RESULT",
             "adapter contract", None, NOW, self.user))
        self.db.execute("""INSERT INTO balance_types(balance_type_id,code,name,status)
            VALUES(?,?,?,?)""", (self.balance_type, "EFFORT", "Effort", "ACTIVE"))
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_read_review_verification_is_project_scoped_and_current_only(self):
        with SQLiteUnitOfWork(self.db) as uow:
            write = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            write.reviews.create_verification({
                "id": uid(30), "input_id": self.input_id, "result": "VERIFIED",
                "reviewer_participant_id": self.participant, "reviewer_user_id": self.user,
                "recorded_at": NOW, "comment": "checked", "supersedes_id": None,
            })
            uow._commit()

        with SQLiteReadOnlySession.open(self.path) as session:
            read = SQLiteDomainRepositoryBundleFactory().for_read(session)
            self.assertIsInstance(read.reviews, ReviewReadRepository)
            result = read.reviews.get_current_verification_result(self.project, self.input_id)
            self.assertEqual(result[0], "VERIFIED")
            self.assertEqual(result[1], self.participant)
            self.assertIsNone(read.reviews.get_current_verification_result(uid(99), self.input_id))
            self.assertFalse(hasattr(read.reviews, "create_verification"))

        with SQLiteUnitOfWork(self.db) as uow:
            write = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            # The repository contract requires the current record to be explicitly
            # superseded before its replacement is inserted.
            self.assertEqual(
                write.reviews.supersede_current_review("VERIFICATION", self.input_id, uid(30)), 1
            )
            write.reviews.create_verification({
                "id": uid(31), "input_id": self.input_id, "result": "NOT_VERIFIED",
                "reviewer_participant_id": self.participant, "reviewer_user_id": self.user,
                "recorded_at": NOW, "comment": "rechecked", "supersedes_id": uid(30),
            })
            uow._commit()

        with SQLiteReadOnlySession.open(self.path) as session:
            read = SQLiteDomainRepositoryBundleFactory().for_read(session)
            result = read.reviews.get_current_verification_result(self.project, self.input_id)
            self.assertEqual(result[0], "NOT_VERIFIED")
            self.assertEqual(result[1], self.participant)


    def test_sqlite_rejects_multiple_current_verification_records(self):
        with SQLiteUnitOfWork(self.db) as uow:
            write = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            write.reviews.create_verification({
                "id": uid(40), "input_id": self.input_id, "result": "VERIFIED",
                "reviewer_participant_id": self.participant, "reviewer_user_id": self.user,
                "recorded_at": NOW, "comment": "first current record", "supersedes_id": None,
            })
            with self.assertRaises(sqlite3.IntegrityError):
                write.reviews.create_verification({
                    "id": uid(41), "input_id": self.input_id, "result": "NOT_VERIFIED",
                    "reviewer_participant_id": self.participant, "reviewer_user_id": self.user,
                    "recorded_at": NOW, "comment": "duplicate current record", "supersedes_id": None,
                })
            uow._commit()

        with SQLiteReadOnlySession.open(self.path) as session:
            read = SQLiteDomainRepositoryBundleFactory().for_read(session)
            result = read.reviews.get_current_verification_result(self.project, self.input_id)
            self.assertEqual(result[0], "VERIFIED")
            self.assertEqual(result[1], self.participant)

    def test_write_ports_share_uow_and_cover_four_lifecycle_aggregates(self):
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            self.assertIsInstance(bundle.reviews, ReviewRepository)
            self.assertIsInstance(bundle.contributions, ContributionRepository)
            self.assertIsInstance(bundle.valuations, ValuationRepository)
            self.assertIsInstance(bundle.ledger, LedgerRepository)

            bundle.reviews.create_verification({
                "id": uid(20), "input_id": self.input_id, "result": "VERIFIED",
                "reviewer_participant_id": self.participant, "reviewer_user_id": self.user,
                "recorded_at": NOW, "comment": "checked", "supersedes_id": None,
            })
            bundle.reviews.create_acceptance({
                "id": uid(21), "input_id": self.input_id, "decision": "ACCEPTED",
                "reviewer_participant_id": self.participant, "reviewer_user_id": self.user,
                "recorded_at": NOW, "comment": None, "supersedes_id": None,
                "parameters_json": "{}",
            })
            self.assertEqual(len(bundle.reviews.list_project_reviews(self.project, {})), 2)

            bundle.contributions.recognize_contribution({
                "id": self.contribution_id, "project_id": self.project,
                "participant_id": self.participant, "contribution_type_id": self.kind,
                "recognized_at": NOW, "created_at": NOW, "supersedes_id": None,
            })
            self.assertEqual(bundle.contributions.get_contribution_in_project(
                self.project, self.contribution_id)[5], "ACTIVE")
            self.assertEqual(len(bundle.contributions.list_project_contributions(self.project, {})), 1)

            bundle.valuations.create_valuation({
                "id": self.valuation_id, "contribution_id": self.contribution_id,
                "amount": "125.00", "currency_or_unit": "MAD",
                "valuation_basis": "AGREED", "valued_at": NOW,
                "agreement_version_id": None, "created_by_user_id": self.user,
                "supersedes_id": None,
            })
            self.assertEqual(bundle.valuations.get_valuation_in_project(
                self.project, self.valuation_id)[8], "ACTIVE")
            self.assertEqual(len(bundle.valuations.list_contribution_valuations(
                self.project, (self.contribution_id,))), 1)

            bundle.ledger.post_entry({
                "id": self.entry_id, "project_id": self.project,
                "participant_id": self.participant, "contribution_id": self.contribution_id,
                "entry_type": "EFFORT_CREDIT", "balance_type_id": self.balance_type,
                "quantity": "2.5000", "unit": "HOUR", "amount": None, "currency": None,
                "occurred_at": NOW, "recorded_at": NOW, "source_reference": "TEST:1",
                "reason": "adapter test", "created_by_user_id": self.user,
            })
            self.assertEqual(bundle.ledger.get_entry_in_project(self.project, self.entry_id)[0], self.entry_id)
            balances = bundle.ledger.calculate_balances(self.project, self.participant, {})
            self.assertEqual(balances[0][2], 2.5)
            self.assertEqual(len(bundle.ledger.list_own_entries(self.project, self.participant, {})), 1)
            uow._commit()

        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM verification_records WHERE contribution_input_id=?", (self.input_id,)
        ).fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_ledger_entries WHERE project_id=?", (self.project,)
        ).fetchone()[0], 1)

    def test_handler_boundary_contains_no_direct_sql(self):
        root = Path(__file__).resolve().parents[1] / "tools" / "command_layer"
        for filename in ("contribution_review.py", "contribution_recognition.py", "ledger_posting.py"):
            source = (root / filename).read_text(encoding="utf-8")
            self.assertNotIn(".execute(", source, filename)
            self.assertNotIn("SELECT ", source, filename)
            self.assertNotIn("INSERT INTO ", source, filename)
            self.assertNotIn("UPDATE ", source, filename)

    def test_write_bundle_rollback_keeps_business_and_audit_writes_atomic(self):
        review_id = uid(30)
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            bundle.reviews.create_verification({
                "id": review_id, "input_id": self.input_id, "result": "VERIFIED",
                "reviewer_participant_id": self.participant, "reviewer_user_id": self.user,
                "recorded_at": NOW, "comment": None, "supersedes_id": None,
            })
            bundle.audit.append_event({
                "id": uid(31), "workspace_id": self.workspace, "project_id": self.project,
                "actor_user_id": self.user, "action_code": "TEST_REVIEW",
                "object_type": "VerificationRecord", "object_id": review_id,
                "occurred_at": NOW, "result": "SUCCESS", "delegation_id": None,
            })
            # No commit: UnitOfWork must roll both writes back together.
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM verification_records WHERE verification_record_id=?", (review_id,)
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE object_id=?", (review_id,)
        ).fetchone()[0], 0)

    def test_read_ports_expose_no_mutations_and_are_project_scoped(self):
        # Build through the write adapter, then open a separate read-only session.
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            bundle.contributions.recognize_contribution({
                "id": self.contribution_id, "project_id": self.project,
                "participant_id": self.participant, "contribution_type_id": self.kind,
                "recognized_at": NOW, "created_at": NOW, "supersedes_id": None,
            })
            bundle.valuations.create_valuation({
                "id": self.valuation_id, "contribution_id": self.contribution_id,
                "amount": "10", "currency_or_unit": "MAD", "valuation_basis": "AGREED",
                "valued_at": NOW, "agreement_version_id": None,
                "created_by_user_id": self.user, "supersedes_id": None,
            })
            uow._commit()
        with SQLiteReadOnlySession.open(self.path) as session:
            read = SQLiteDomainRepositoryBundleFactory().for_read(session)
            self.assertIsInstance(read.reviews, ReviewReadRepository)
            self.assertIsInstance(read.contributions, ContributionReadRepository)
            self.assertIsInstance(read.valuations, ValuationReadRepository)
            self.assertIsInstance(read.ledger, LedgerReadRepository)
            self.assertFalse(hasattr(read.contributions, "recognize_contribution"))
            self.assertFalse(hasattr(read.valuations, "create_valuation"))
            self.assertFalse(hasattr(read.ledger, "post_entry"))
            self.assertEqual(len(read.contributions.list_project_contributions(self.project, {})), 1)
            self.assertEqual(len(read.valuations.list_contribution_valuations(
                self.project, (self.contribution_id,))), 1)
            self.assertEqual(read.ledger.list_project_entries(self.project, {}), ())


if __name__ == "__main__":
    unittest.main()
