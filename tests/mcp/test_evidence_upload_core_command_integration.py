"""HTTP Evidence upload -> trusted Core CommandEndpoint -> SQLite integration."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path

import httpx2
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware

from tools.command_layer.core import ActorContext, AuthorizationFacts, LockBackend
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.mcp_server.evidence_upload_runtime import (
    create_core_command_evidence_upload_runtime,
    mount_durable_evidence_upload_runtime,
)

ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-21T12:00:00.000000Z"
PDF = b"%PDF-1.7\nCore command integration fixture"


def uid(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class EvidenceUploadCoreCommandIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.core_path = self.root / "core.sqlite"
        self.db = sqlite3.connect(self.core_path, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)

        self.workspace = uid(1)
        self.project = uid(2)
        self.actor_id = uid(3)
        self.participant_id = uid(4)
        self.evidence_id = uid(5)
        self.audit_id = uid(6)
        self.actor = ActorContext(self.actor_id)
        self.allowed = True
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Evidence Core Runtime", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Evidence Project", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.actor_id, "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            (self.participant_id, self.project, self.actor_id, NOW),
        )
        self.db.commit()

        def authorization_resolver(uow, actor, project_id, permission):
            user = uow.execute(
                "SELECT status FROM users WHERE user_id=?",
                (actor.actor_user_id,),
            ).fetchone()
            participant = uow.execute(
                """SELECT project_participant_id,status,left_at
                   FROM project_participants
                   WHERE project_id=? AND user_id=?
                   ORDER BY joined_at DESC LIMIT 1""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(
                    participant and participant[1] == "ACTIVE" and participant[2] is None
                ),
                participant_id=participant[0] if participant else self.participant_id,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=self.allowed,
                grant_project_id=project_id,
                grant_permission_code=permission,
            )

        self.runtime = create_core_command_evidence_upload_runtime(
            core_database_path=self.core_path,
            registry_database_path=self.root / "private" / "uploads.sqlite",
            storage_root=self.root / "objects",
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=authorization_resolver,
            lock_backend_factory=lambda uow: NoopLocks(),
            id_factory=lambda: self.evidence_id,
            audit_event_id_factory=lambda: self.audit_id,
            clock=lambda: NOW,
            janitor_interval_seconds=1,
            capability_ttl_seconds=60,
            registration_lease_seconds=30,
        )
        self.assertEqual(
            set(self.runtime.core_application.command_registry.definitions),
            {"evidence.upload.register"},
        )
        self.app = Starlette()

        async def attach_actor(request, call_next):
            request.state.clm_actor = self.actor
            return await call_next(request)

        self.app.add_middleware(BaseHTTPMiddleware, dispatch=attach_actor)
        mount_durable_evidence_upload_runtime(self.app, self.runtime)
        self.client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://test",
        )
        self.url = f"/evidence/uploads/{uuid.UUID(bytes=self.project)}"

    async def asyncTearDown(self):
        await self.client.aclose()
        self.db.close()
        self.temp.cleanup()

    def upload_headers(self):
        return {
            "Content-Type": "application/octet-stream",
            "X-Evidence-Filename": "core-proof.pdf",
        }

    async def test_http_upload_registers_through_real_core_command_and_audit(self):
        async with self.app.router.lifespan_context(self.app):
            staged = await self.client.post(
                self.url,
                headers=self.upload_headers(),
                content=PDF,
            )
            self.assertEqual(staged.status_code, 201, staged.text)
            capability = staged.json()["capability"]
            self.assertNotIn("evidence/", staged.text)

            registered = await self.client.post(
                self.url + "/register",
                json={"capability": capability},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            self.assertEqual(
                registered.json(),
                {"ok": True, "evidence_id": str(uuid.UUID(bytes=self.evidence_id))},
            )

            evidence = self.db.execute(
                """SELECT project_id,owner_user_id,evidence_type,storage_provider,
                          uri_or_storage_key,filename,mime_type,size_bytes,checksum
                   FROM evidence WHERE evidence_id=?""",
                (self.evidence_id,),
            ).fetchone()
            self.assertEqual(evidence[:8], (
                self.project, self.actor_id, "DOCUMENT", "LOCAL_FS",
                evidence[4], "core-proof.pdf", "application/pdf", str(len(PDF)),
            ))
            self.assertTrue(evidence[4].startswith("evidence/"))
            self.assertEqual(len(evidence[8]), 32)
            audit = self.db.execute(
                """SELECT actor_user_id,project_id,action_code,object_type,object_id,result
                   FROM audit_events WHERE audit_event_id=?""",
                (self.audit_id,),
            ).fetchone()
            self.assertEqual(
                audit,
                (self.actor_id, self.project, "EVIDENCE_UPLOADED", "Evidence",
                 self.evidence_id, "SUCCESS"),
            )
            self.assertTrue(self.runtime.reference_lookup("LOCAL_FS", evidence[4]))
            object_path = self.root / "objects" / "evidence" / evidence[4].split("/", 1)[1]
            self.assertTrue(object_path.is_file())

            replay = await self.client.post(
                self.url + "/register",
                json={"capability": capability},
            )
            self.assertEqual(replay.status_code, 403)
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 1)

        self.assertFalse(self.runtime.janitor.running)

    async def test_acl_denial_occurs_before_staging(self):
        self.allowed = False
        async with self.app.router.lifespan_context(self.app):
            denied = await self.client.post(
                self.url,
                headers=self.upload_headers(),
                content=PDF,
            )
            self.assertEqual(denied.status_code, 403)
            self.assertEqual(list((self.root / "objects" / "evidence").glob("*")), [])
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)

    async def test_core_audit_failure_rolls_back_metadata_and_cleans_staged_file(self):
        self.audit_id = b"bad"
        async with self.app.router.lifespan_context(self.app):
            staged = await self.client.post(
                self.url,
                headers=self.upload_headers(),
                content=PDF,
            )
            self.assertEqual(staged.status_code, 201, staged.text)
            failed = await self.client.post(
                self.url + "/register",
                json={"capability": staged.json()["capability"]},
            )
            self.assertEqual(failed.status_code, 500)
            self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)
            self.assertEqual(list((self.root / "objects" / "evidence").glob("*")), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
