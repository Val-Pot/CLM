"""PPAM repository ports are composed into the shared SQLite CI bundles."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.domain_ports import (
    CandidateProfileRepository,
    CandidateProfileVersionRepository,
    MatchingAggregateRepository,
    MatchingSessionRepository,
    MatchingSessionReadRepository,
    WriteRepositoryBundle,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteReadOnlySession
from tools.command_layer.sqlite_domain_repositories import (
    SQLiteDomainRepositoryBundleFactory, SQLiteMatchingAggregateRepository,
)
from tools.command_layer.matching_session_application import MatchingSessionApplicationService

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
            self.assertIs(type(bundle.matching_aggregates), SQLiteMatchingAggregateRepository)
            self.assertIsInstance(bundle.matching_sessions, MatchingSessionRepository)
            self.assertIs(bundle.unit_of_work, uow)
            self.assertIs(bundle.candidate_profiles._uow, uow)
            self.assertIs(bundle.candidate_profile_versions._uow, uow)
            self.assertIs(bundle.matching_aggregates._uow, uow)
            self.assertEqual(type(bundle.matching_aggregates).__module__,
                             "tools.command_layer.sqlite_domain_repositories")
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

    def test_matching_session_application_accepts_the_neutral_repository_bundle(self):
        factory = SQLiteDomainRepositoryBundleFactory(matching_authorize=lambda **_facts: True)
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = factory.for_write(uow)
            service = MatchingSessionApplicationService(
                authorize=lambda **_facts: True,
                repository_bundle=bundle,
            )
            self.assertIs(service._repositories, bundle)

    def test_matching_session_application_contains_no_database_driver_or_sql_calls(self):
        source = (ROOT / "tools/command_layer/matching_session_application.py").read_text(
            encoding="utf-8",
        )
        self.assertNotRegex(source, r"\bsqlite3\b|\.execute\s*\(|\.executemany\s*\(")

    def test_read_bundle_keeps_matching_session_projection_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "read.sqlite"
            db = sqlite3.connect(path)
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
            db.close()
            with SQLiteReadOnlySession.open(path) as session:
                bundle = SQLiteDomainRepositoryBundleFactory().for_read(session)
                self.assertIsInstance(bundle.matching_sessions, MatchingSessionReadRepository)
                self.assertTrue(hasattr(bundle.matching_sessions, "get_session"))
                self.assertFalse(hasattr(bundle.matching_sessions, "create_session"))
                self.assertFalse(hasattr(bundle.matching_sessions, "insert_provisional_session"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
