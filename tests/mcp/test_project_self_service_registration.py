"""E2E coverage for verified self-service Founder and Project creation."""
from __future__ import annotations

import sqlite3
import tempfile
import uuid
from pathlib import Path
import unittest

import httpx2

from tools.command_layer.core import CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.project_registration import SQLiteSelfServiceProjectRegistration, create_project_registration_app
from tools.mcp_server.runtime import create_authenticated_streamable_http_app
from mcp.server import MCPServer


ROOT = Path(__file__).resolve().parents[2]


def uuid7_bytes(number: int) -> bytes:
    raw = bytearray(number.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


def uuid7_text(number: int) -> str:
    return str(uuid.UUID(bytes=uuid7_bytes(number)))


class SequenceIds:
    def __init__(self):
        self.value = 100

    def __call__(self):
        self.value += 1
        return uuid7_bytes(self.value)


class RegistrationVerifier:
    def verify(self, token):
        if token == "valid":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "founder-subject"),
                frozenset({"clm:register"}),
            )
        if token == "wrong-scope":
            return VerifiedPrincipal(
                VerifiedExternalIdentity("https://issuer.example", "founder-subject"),
                frozenset({"clm:mcp"}),
            )
        return None


class FounderSelfServiceRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "clm.sqlite"
        connection = sqlite3.connect(self.database)
        connection.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        connection.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'FOUNDER','Founder')",
            (uuid7_bytes(1),),
        )
        connection.commit()
        connection.close()
        self.service = SQLiteSelfServiceProjectRegistration(
            connection_factory=lambda: sqlite3.connect(self.database),
            id_factory=SequenceIds(),
            clock=lambda: "2026-12-26T08:00:00.000000Z",
        )
        self.principal = VerifiedPrincipal(
            VerifiedExternalIdentity("https://issuer.example", "founder-subject"),
            frozenset({"clm:register"}),
        )

    def tearDown(self):
        self.temp.cleanup()

    def db(self):
        connection = sqlite3.connect(self.database)
        connection.row_factory = sqlite3.Row
        return connection

    def test_first_registration_atomically_creates_user_workspace_project_and_project_founder(self):
        result = self.service.create_project(
            principal=self.principal,
            idempotency_key=uuid7_text(10),
            workspace_name="Research workspace",
            project_name="CLM pilot",
            project_description="Initial project",
        )
        self.assertTrue(result["created_user"])
        self.assertFalse(result["replayed"])
        self.assertEqual(result["role_code"], "FOUNDER")
        self.assertEqual(result["project_status"], "DRAFT")
        db = self.db()
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM external_identity_mappings").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM workspaces").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM project_participants").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM project_role_assignments").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM project_process_profile_versions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM project_status_transitions").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_events WHERE action_code='PROJECT_SELF_SERVICE_CREATED'").fetchone()[0], 1)
            role = db.execute(
                """SELECT pr.code FROM project_role_assignments pra
                   JOIN project_roles pr ON pr.project_role_id=pra.project_role_id"""
            ).fetchone()[0]
            self.assertEqual(role, "FOUNDER")
            profile = db.execute("SELECT profile_code,version_no FROM project_process_profile_versions").fetchone()
            self.assertEqual(tuple(profile), ("BASIC", 1))
        finally:
            db.close()

    def test_same_idempotency_key_replays_same_project_without_duplicate_rows(self):
        key = uuid7_text(11)
        first = self.service.create_project(
            principal=self.principal, idempotency_key=key, project_name="One project",
        )
        replay = self.service.create_project(
            principal=self.principal, idempotency_key=key, project_name="One project",
        )
        self.assertEqual(first["project_id"], replay["project_id"])
        self.assertTrue(replay["replayed"])
        db = self.db()
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 1)
        finally:
            db.close()

    def test_reusing_idempotency_key_with_different_payload_is_rejected(self):
        key = uuid7_text(12)
        self.service.create_project(principal=self.principal, idempotency_key=key, project_name="Original")
        with self.assertRaisesRegex(CommandError, "different request"):
            self.service.create_project(principal=self.principal, idempotency_key=key, project_name="Changed")

    def test_existing_verified_user_can_create_another_project_without_duplicate_identity(self):
        first = self.service.create_project(
            principal=self.principal, idempotency_key=uuid7_text(13), project_name="First",
        )
        second = self.service.create_project(
            principal=self.principal, idempotency_key=uuid7_text(14), project_name="Second",
        )
        self.assertFalse(second["created_user"])
        self.assertNotEqual(first["project_id"], second["project_id"])
        db = self.db()
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM external_identity_mappings").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 2)
        finally:
            db.close()

    def test_missing_canonical_founder_role_rolls_back_new_identity_and_project(self):
        db = sqlite3.connect(self.database)
        db.execute("DELETE FROM project_roles WHERE code='FOUNDER'")
        db.commit()
        db.close()
        with self.assertRaisesRegex(CommandError, "FOUNDER project role"):
            self.service.create_project(
                principal=self.principal, idempotency_key=uuid7_text(15), project_name="Blocked",
            )
        db = self.db()
        try:
            for table in ("users", "external_identity_mappings", "workspaces", "projects",
                          "project_participants", "self_service_project_registrations"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table)
        finally:
            db.close()


class ProjectRegistrationASGITests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = Path(self.temp.name) / "clm.sqlite"
        db = sqlite3.connect(self.database)
        db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'FOUNDER','Founder')", (uuid7_bytes(2),))
        db.commit()
        db.close()
        service = SQLiteSelfServiceProjectRegistration(
            connection_factory=lambda: sqlite3.connect(self.database),
            id_factory=SequenceIds(),
            clock=lambda: "2026-12-26T08:00:00.000000Z",
        )
        self.service = service
        self.app = create_project_registration_app(
            token_verifier=RegistrationVerifier(), registration_service=service,
        )
        self.client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app), base_url="http://testserver",
        )

    async def asyncTearDown(self):
        await self.client.aclose()
        self.temp.cleanup()

    async def test_verified_new_identity_can_register_and_create_project(self):
        response = await self.client.post(
            "/registration/project",
            headers={"Authorization": "Bearer valid", "Idempotency-Key": uuid7_text(20)},
            json={"workspace_name": "Workspace", "project_name": "New project"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        self.assertEqual(payload["role_code"], "FOUNDER")
        self.assertEqual(payload["project_status"], "DRAFT")
        self.assertTrue(payload["created_user"])
        self.assertEqual(response.headers["cache-control"], "no-store")

    async def test_unverified_or_wrong_scope_token_is_rejected(self):
        for token, expected in (("bad", 401), ("wrong-scope", 403)):
            response = await self.client.post(
                "/registration/project",
                headers={"Authorization": f"Bearer {token}", "Idempotency-Key": uuid7_text(21)},
                json={"project_name": "Blocked"},
            )
            self.assertEqual(response.status_code, expected)
        db = sqlite3.connect(self.database)
        try:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM users").fetchone()[0], 0)
        finally:
            db.close()

    async def test_client_cannot_supply_identity_or_founder_role(self):
        response = await self.client.post(
            "/registration/project",
            headers={"Authorization": "Bearer valid", "Idempotency-Key": uuid7_text(22)},
            json={"project_name": "Blocked", "issuer": "attacker", "subject": "attacker", "role": "ADMIN"},
        )
        self.assertEqual(response.status_code, 400)

    async def test_runtime_routes_registration_before_normal_identity_resolution(self):
        class RejectingResolver:
            def resolve(self, identity):
                raise CommandError("FORBIDDEN", "identity is not mapped yet")

        service = SQLiteSelfServiceProjectRegistration(
            connection_factory=lambda: sqlite3.connect(self.database),
            id_factory=SequenceIds(),
            clock=lambda: "2026-12-26T08:00:00.000000Z",
        )
        app = create_authenticated_streamable_http_app(
            token_verifier=RegistrationVerifier(),
            identity_resolver=RejectingResolver(),
            server=MCPServer("registration boundary test"),
            project_registration_service=service,
        )
        async with httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=app), base_url="http://testserver",
        ) as client:
            response = await client.post(
                "/registration/project",
                headers={"Authorization": "Bearer valid", "Idempotency-Key": uuid7_text(23)},
                json={"project_name": "First project"},
            )
        self.assertEqual(response.status_code, 201, response.text)


if __name__ == "__main__":
    unittest.main()
