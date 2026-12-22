"""SQLite persistence and fail-closed resolver tests for external identities."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tools.mcp_server.auth import VerifiedExternalIdentity
from tools.mcp_server.sqlite_identity import (
    SQLiteCLMIdentityResolver,
    SQLiteIdentityMappingRepository,
)


ROOT = Path(__file__).resolve().parents[2]
NOW = "2026-12-21T00:00:00.000000Z"
ALICE = uuid.UUID("018f0000-0000-7000-8000-000000000001").bytes
BOB = uuid.UUID("018f0000-0000-7000-8000-000000000002").bytes
ADMIN = uuid.UUID("018f0000-0000-7000-8000-000000000003").bytes


class SQLiteIdentityMappingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "identity.sqlite"
        db = sqlite3.connect(self.path)
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            [(ALICE, "ACTIVE", NOW), (BOB, "ACTIVE", NOW), (ADMIN, "ACTIVE", NOW)],
        )
        db.execute(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,?,?,?)""",
            (uuid.uuid4().bytes, "https://issuer.example", "alice-sub", ALICE,
             "ACTIVE", NOW, ADMIN),
        )
        db.execute(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,?,?,?)""",
            (uuid.uuid4().bytes, "https://second-issuer.example", "alice-second", ALICE,
             "ACTIVE", NOW, ADMIN),
        )
        db.execute(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id,
                disabled_at,disabled_by_user_id)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (uuid.uuid4().bytes, "https://issuer.example", "disabled-sub", BOB,
             "DISABLED", NOW, ADMIN, NOW, ADMIN),
        )
        db.commit()
        db.close()
        self.factory = SQLiteReadOnlySessionFactory(self.path)
        self.repository = SQLiteIdentityMappingRepository(self.factory)
        self.resolver = SQLiteCLMIdentityResolver(self.repository)

    def tearDown(self):
        self.temp.cleanup()

    def test_exact_identity_resolves_to_internal_actor(self):
        actor = self.resolver.resolve(
            VerifiedExternalIdentity("https://issuer.example", "alice-sub")
        )
        self.assertEqual(actor, ActorContext(ALICE))

    def test_issuer_and_subject_are_case_sensitive_and_not_normalized(self):
        variants = [
            ("HTTPS://issuer.example", "alice-sub"),
            ("https://issuer.example/", "alice-sub"),
            ("https://issuer.example", "Alice-sub"),
            ("https://ISSUER.example", "alice-sub"),
        ]
        for issuer, subject in variants:
            with self.subTest(issuer=issuer, subject=subject):
                with self.assertRaises(CommandError) as denied:
                    self.resolver.resolve(VerifiedExternalIdentity(issuer, subject))
                self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_unknown_identity_is_denied_without_provisioning(self):
        with self.assertRaises(CommandError) as denied:
            self.resolver.resolve(
                VerifiedExternalIdentity("https://issuer.example", "not-provisioned")
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        with self.factory.open() as session:
            count = session.fetch_one(
                "SELECT COUNT(*) FROM external_identity_mappings"
            )[0]
        self.assertEqual(count, 3)

    def test_disabled_mapping_is_denied_and_key_remains_reserved(self):
        with self.assertRaises(CommandError) as denied:
            self.resolver.resolve(
                VerifiedExternalIdentity("https://issuer.example", "disabled-sub")
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        db = sqlite3.connect(self.path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    """INSERT INTO external_identity_mappings
                       (identity_mapping_id,issuer,subject,user_id,status,created_at)
                       VALUES(?,?,?,?,?,?)""",
                    (uuid.uuid4().bytes, "https://issuer.example", "disabled-sub",
                     ALICE, "ACTIVE", NOW),
                )
        finally:
            db.close()

    def test_multiple_external_identities_can_map_to_one_user(self):
        actor = self.resolver.resolve(
            VerifiedExternalIdentity("https://second-issuer.example", "alice-second")
        )
        self.assertEqual(actor, ActorContext(ALICE))

    def test_unique_exact_issuer_subject_pair_is_enforced(self):
        db = sqlite3.connect(self.path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute(
                    """INSERT INTO external_identity_mappings
                       (identity_mapping_id,issuer,subject,user_id,status,created_at)
                       VALUES(?,?,?,?,?,?)""",
                    (uuid.uuid4().bytes, "https://issuer.example", "alice-sub",
                     BOB, "ACTIVE", NOW),
                )
        finally:
            db.close()

    def test_inactive_internal_user_is_denied(self):
        db = sqlite3.connect(self.path)
        try:
            db.execute("UPDATE users SET status='DISABLED' WHERE user_id=?", (ALICE,))
            db.commit()
        finally:
            db.close()
        with self.assertRaises(CommandError) as denied:
            self.resolver.resolve(
                VerifiedExternalIdentity("https://issuer.example", "alice-sub")
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")

    def test_read_adapter_does_not_mutate_mapping_or_user_records(self):
        before = self.repository.find_identity_mapping(
            "https://issuer.example", "alice-sub"
        )
        self.resolver.resolve(VerifiedExternalIdentity("https://issuer.example", "alice-sub"))
        after = self.repository.find_identity_mapping(
            "https://issuer.example", "alice-sub"
        )
        self.assertEqual(before, after)

    def test_read_adapter_uses_a_fresh_session_per_lookup(self):
        class CountingFactory:
            def __init__(self, inner):
                self.inner = inner
                self.opens = 0

            def open(self):
                self.opens += 1
                return self.inner.open()

        factory = CountingFactory(self.factory)
        resolver = SQLiteCLMIdentityResolver(SQLiteIdentityMappingRepository(factory))
        identity = VerifiedExternalIdentity("https://issuer.example", "alice-sub")
        resolver.resolve(identity)
        resolver.resolve(identity)
        self.assertEqual(factory.opens, 2)


if __name__ == "__main__":
    unittest.main()
