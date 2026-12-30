from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

from tools.command_layer.core import CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.project_registration import SQLiteSelfServiceProjectRegistration


class ProjectRegistrationReplayEligibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "clm.sqlite"
        with sqlite3.connect(self.database) as db:
            db.executescript((Path(__file__).resolve().parents[2] / "db/sqlite/schema.sql").read_text())
        self.counter = 0

        def next_uuid7():
            self.counter += 1
            # Fixed valid UUIDv7 timestamp with a monotonically increasing rand_a.
            value = (0x018F00000000 << 80) | (0x7 << 76) | ((self.counter & 0xFFF) << 64) | (0b10 << 62) | self.counter
            return uuid.UUID(int=value).bytes

        self.service = SQLiteSelfServiceProjectRegistration(
            connection_factory=lambda: sqlite3.connect(self.database),
            id_factory=next_uuid7,
            clock=lambda: "2026-12-30T12:00:00.000000Z",
            initial_project_status="ACTIVE",
        )
        self.principal = VerifiedPrincipal(
            identity=VerifiedExternalIdentity("https://core.example.test", "core-42"),
            scopes=frozenset({"clm:register"}),
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_replay_is_denied_after_identity_mapping_is_disabled(self):
        key = "018f0000-0000-7000-8000-000000000001"
        first = self.service.create_project(
            principal=self.principal,
            idempotency_key=key,
            project_name="First project",
        )
        self.assertFalse(first["replayed"])

        with sqlite3.connect(self.database) as db:
            db.execute(
                """UPDATE external_identity_mappings
                      SET status='DISABLED',
                          disabled_at='2026-12-30T12:01:00.000000Z',
                          disabled_by_user_id=user_id
                    WHERE issuer=? AND subject=?""",
                ("https://core.example.test", "core-42"),
            )
            db.commit()

        with self.assertRaises(CommandError) as raised:
            self.service.create_project(
                principal=self.principal,
                idempotency_key=key,
                project_name="First project",
            )
        self.assertEqual(raised.exception.code, "FORBIDDEN")

        with sqlite3.connect(self.database) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM self_service_project_registrations").fetchone()[0],
                1,
            )


if __name__ == "__main__":
    unittest.main()
