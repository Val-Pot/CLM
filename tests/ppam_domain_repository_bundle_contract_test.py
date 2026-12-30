"""PPAM repository ports are composed into the shared SQLite CI bundles."""
import sqlite3
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.domain_ports import (
    CandidateProfileRepository,
    CandidateProfileVersionRepository,
    MatchingAggregateRepository,
    WriteRepositoryBundle,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

ROOT = Path(__file__).resolve().parents[1]


class PPAMDomainRepositoryBundleContractTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        self.db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))

    def tearDown(self):
        self.db.close()

    def test_ppam_write_ports_share_the_command_unit_of_work(self):
        authorize_calls = []

        def authorize(**facts):
            authorize_calls.append(facts)
            return True

        factory = SQLiteDomainRepositoryBundleFactory(matching_authorize=authorize)
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = factory.for_write(uow)
            self.assertIsInstance(bundle, WriteRepositoryBundle)
            self.assertIsInstance(bundle.candidate_profiles, CandidateProfileRepository)
            self.assertIsInstance(bundle.candidate_profile_versions, CandidateProfileVersionRepository)
            self.assertIsInstance(bundle.matching_aggregates, MatchingAggregateRepository)
            self.assertIs(bundle.unit_of_work, uow)
            self.assertIs(bundle.candidate_profiles._uow, uow)
            self.assertIs(bundle.candidate_profile_versions._uow, uow)
            self.assertIs(bundle.matching_aggregates._uow, uow)
            self.assertIs(bundle.matching_sessions._uow, uow)

    def test_ppam_authorization_fails_closed_when_factory_has_no_acl_resolver(self):
        factory = SQLiteDomainRepositoryBundleFactory()
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = factory.for_write(uow)
            self.assertIsInstance(bundle.candidate_profile_versions, CandidateProfileVersionRepository)
            self.assertIsInstance(bundle.matching_aggregates, MatchingAggregateRepository)
            with self.assertRaises(CommandError):
                bundle.matching_aggregates.create_role_template(
                    actor=ActorContext(b"\x01" * 16),
                    role_template_id=b"\x02" * 16,
                    role_template_version_id=b"\x03" * 16,
                    role_template_code="FAIL_CLOSED_TEST",
                    display_name="Fail closed",
                    created_at="2026-12-30T00:00:00.000000Z",
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
