"""Regression guards for fourth-review CLM lifecycle blockers."""
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from tools.command_layer.core import CommandError
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tools.command_layer.contract_lifecycle_application import (
    ConfigureRepaymentPolicy,
    CreateContractWorkItem,
    SubmitOnboardingVersion,
)


class SQLiteReadSnapshotTests(unittest.TestCase):
    def test_read_session_keeps_one_snapshot_across_concurrent_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "snapshot.sqlite"
            writer = sqlite3.connect(path)
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("CREATE TABLE values_table (value INTEGER NOT NULL)")
            writer.execute("INSERT INTO values_table VALUES (0)")
            writer.commit()

            session = SQLiteReadOnlySessionFactory(path).open()
            try:
                self.assertEqual(session.fetch_one("SELECT value FROM values_table")[0], 0)
                writer.execute("UPDATE values_table SET value=1")
                writer.commit()
                self.assertEqual(session.fetch_one("SELECT value FROM values_table")[0], 0)
            finally:
                session.close()
                writer.close()


class ContractLifecycleReview4Tests(unittest.TestCase):
    def setUp(self):
        self.project_id = b"p" * 16
        self.agreement_id = b"a" * 16
        self.version_id = b"v" * 16
        self.actor = SimpleNamespace(actor_user_id=b"u" * 16)
        self.repositories = Mock()
        self.context = SimpleNamespace(
            project_id=self.project_id,
            actor=self.actor,
            repositories=self.repositories,
        )

    def assert_domain_invariant(self, operation):
        with self.assertRaises(CommandError) as caught:
            operation()
        self.assertEqual(caught.exception.code, "DOMAIN_INVARIANT")

    def test_paid_work_without_required_acceptance_can_start(self):
        self.repositories.agreements.get_version_for_lifecycle.return_value = (
            "ACTIVE", "PUBLISHED", b"r" * 32, b"t" * 32
        )
        self.repositories.agreements.list_contribution_rules.return_value = [
            (b"c" * 16, b"t" * 16, None, 0, 0, 0, 0, None, None, 0, "{}")
        ]
        self.repositories.agreements.get_repayment_policy.return_value = ("TST", "1000.00")
        self.repositories.memberships.get_query_membership_facts.return_value = None
        self.repositories.agreements.get_actor_party.return_value = (b"party", "FOUNDER")

        operation = CreateContractWorkItem(lambda: "2026-12-29T00:00:00Z")
        operation(self.context, {
            "agreement_id": self.agreement_id,
            "agreement_version_id": self.version_id,
            "work_item_id": b"w" * 16,
            "title": "Paid task",
            "description": "Acceptance is optional under the agreed rule",
        })
        self.repositories.work.create_work_item.assert_called_once()

    def test_onboarding_submission_requires_repayment_policy(self):
        self.repositories.onboarding.get_case.return_value = (
            b"case", b"candidate", self.agreement_id, self.version_id, "NEGOTIATING"
        )
        self.repositories.agreements.get_version_for_lifecycle.return_value = (
            "DRAFT", "DRAFT", b"r" * 32, b"t" * 32
        )
        self.repositories.agreements.get_actor_party.return_value = (
            b"party", "FOUNDER"
        )
        self.repositories.agreements.get_repayment_policy.return_value = None
        self.repositories.agreements.list_contribution_rules.return_value = []

        operation = SubmitOnboardingVersion(
            clock=lambda: "2026-12-29T00:00:00Z",
            id_factory=lambda: b"e" * 16,
        )
        self.assert_domain_invariant(lambda: operation(self.context, {
            "onboarding_case_id": b"c" * 16,
            "agreement_version_id": self.version_id,
        }))
        self.repositories.onboarding.submit_case_version.assert_not_called()

    def test_amendment_currency_change_is_rejected_before_consent(self):
        self.repositories.agreements.get_version_for_lifecycle.return_value = (
            "ACTIVE", "DRAFT", b"r" * 32, b"t" * 32
        )
        self.repositories.agreements.get_actor_party.return_value = (
            b"party", "FOUNDER"
        )
        self.repositories.agreements.get_latest_published_version_id.return_value = b"old-version"
        self.repositories.agreements.get_repayment_policy.return_value = ("TST", "1000.00")

        operation = ConfigureRepaymentPolicy(lambda: "2026-12-29T00:00:00Z")
        self.assert_domain_invariant(lambda: operation(self.context, {
            "agreement_id": self.agreement_id,
            "agreement_version_id": self.version_id,
            "currency": "USD",
            "principal": "1200.00",
        }))
        self.repositories.agreements.create_repayment_policy.assert_not_called()


if __name__ == "__main__":
    unittest.main()
