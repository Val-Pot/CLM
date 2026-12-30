from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from tools.command_layer.core import ActorContext
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from tools.mcp_server.core_auth import CoreAuthUser, MockCoreAuthAdapter, MockCoreAuthTransport
from tools.mcp_server.sqlite_identity import SQLiteCLMIdentityResolver, SQLiteIdentityMappingRepository


ROOT = Path(__file__).resolve().parents[2]
NOW = "2026-12-30T00:00:00.000000Z"
CLM_USER = uuid.UUID("018f0000-0000-7000-8000-000000000042").bytes
ADMIN_USER = uuid.UUID("018f0000-0000-7000-8000-000000000043").bytes


class CoreAuthIdentityResolutionTests(unittest.TestCase):
    def test_core_protocol_identity_resolves_only_through_existing_clm_mapping(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "core-auth.sqlite"
            connection = sqlite3.connect(database)
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
            connection.executemany(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                [(CLM_USER, "ACTIVE", NOW), (ADMIN_USER, "ACTIVE", NOW)],
            )
            connection.execute(
                """INSERT INTO external_identity_mappings
                   (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
                   VALUES(?,?,?,?,?,?,?)""",
                (uuid.uuid4().bytes, "https://core.example.test", "core-user-42",
                 CLM_USER, "ACTIVE", NOW, ADMIN_USER),
            )
            connection.commit()
            connection.close()

            transport = MockCoreAuthTransport((
                CoreAuthUser("core-user-42", "alice@example.test", "secret"),
            ))
            adapter = MockCoreAuthAdapter(transport, provider="https://core.example.test")
            identity = adapter.authenticate(
                login="alice@example.test", password="secret", login_type="e-mail"
            )
            resolver = SQLiteCLMIdentityResolver(
                SQLiteIdentityMappingRepository(SQLiteReadOnlySessionFactory(database))
            )

            self.assertEqual(resolver.resolve(identity), ActorContext(CLM_USER))
            self.assertEqual(transport.calls, ["/auth", "/token", "/user/authorized", "/logout"])

    def test_authenticated_core_identity_without_clm_mapping_is_not_provisioned(self):
        transport = MockCoreAuthTransport((
            CoreAuthUser("core-unmapped", "new@example.test", "secret"),
        ))
        adapter = MockCoreAuthAdapter(transport, provider="https://core.example.test")
        identity = adapter.authenticate(login="new@example.test", password="secret")

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "core-auth.sqlite"
            connection = sqlite3.connect(database)
            connection.execute("PRAGMA foreign_keys=ON")
            connection.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
            connection.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (ADMIN_USER, "ACTIVE", NOW),
            )
            connection.commit()
            connection.close()
            resolver = SQLiteCLMIdentityResolver(
                SQLiteIdentityMappingRepository(SQLiteReadOnlySessionFactory(database))
            )
            from tools.command_layer.core import CommandError
            with self.assertRaises(CommandError) as denied:
                resolver.resolve(identity)
            self.assertEqual(denied.exception.code, "FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
