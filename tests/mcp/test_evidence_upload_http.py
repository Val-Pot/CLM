"""Authenticated HTTP-to-SQLite Evidence upload lifecycle contracts."""
import unittest
import uuid

import httpx2

from mcp.server import MCPServer
from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.evidence_upload import EvidenceUploadError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.evidence_upload_http import (
    EvidenceUploadHTTPAdapter,
    mount_evidence_upload_http_routes,
)
from tools.mcp_server.runtime import create_authenticated_streamable_http_app
from tools.mcp_server.upload_capability import (
    EvidenceUploadCapabilityService,
    StagedUploadCapabilityStore,
)
from tests.evidence_registration_contract_test import EvidenceRegistrationTests


def uid(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class UploadVerifier:
    def verify(self, token):
        if token not in {"alice", "bob"}:
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://upload-ci.example", token),
            frozenset({"clm:mcp"}),
        )


class UploadIdentityResolver:
    def __init__(self, actors):
        self.actors = actors

    def resolve(self, identity):
        actor = self.actors.get(identity.subject)
        if actor is None:
            raise CommandError("FORBIDDEN", "identity is not mapped")
        return actor


class EvidenceUploadHTTPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = EvidenceRegistrationTests()
        self.fixture.setUp()
        self.actor = self.fixture.actor
        self.other_actor = ActorContext(uid(30))
        self.service = EvidenceUploadCapabilityService(
            coordinator=self.fixture.uploader,
            capability_store=StagedUploadCapabilityStore(ttl_seconds=60),
        )
        self.app = create_authenticated_streamable_http_app(
            token_verifier=UploadVerifier(),
            identity_resolver=UploadIdentityResolver({
                "alice": self.actor,
                "bob": self.other_actor,
            }),
            server=MCPServer("Evidence upload HTTP CI"),
        )
        adapter = EvidenceUploadHTTPAdapter(
            capability_service=self.service,
            authorize=self.fixture.authorizer,
            register=self.fixture.register_receipt,
        )
        mount_evidence_upload_http_routes(self.app, adapter)
        self.client = httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=self.app),
            base_url="http://test",
        )
        self.url = f"/evidence/uploads/{uuid.UUID(bytes=self.fixture.project)}"

    async def asyncTearDown(self):
        await self.client.aclose()
        self.fixture.tearDown()

    def auth(self, token="alice"):
        return {"Authorization": f"Bearer {token}"}

    def upload_headers(self, filename="receipt.pdf"):
        return {
            **self.auth(),
            "Content-Type": "application/octet-stream",
            "X-Evidence-Filename": filename,
        }

    async def stage(self):
        response = await self.client.post(
            self.url,
            headers=self.upload_headers(),
            content=b"%PDF-1.7\nHTTP upload fixture",
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["capability"]

    async def test_authenticated_transport_stages_then_registers_sqlite_evidence_and_audit(self):
        staged = await self.client.post(
            self.url, headers=self.upload_headers(),
            content=b"%PDF-1.7\nHTTP upload fixture",
        )
        self.assertEqual(staged.status_code, 201, staged.text)
        capability = staged.json()["capability"]
        self.assertGreaterEqual(len(capability), 32)
        self.assertNotIn("evidence/", staged.text)
        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)
        self.assertEqual(len(self.fixture.storage.objects), 1)

        registered = await self.client.post(
            self.url + "/register", headers=self.auth(),
            json={"capability": capability},
        )
        self.assertEqual(registered.status_code, 201, registered.text)
        self.assertTrue(registered.json()["ok"])
        self.assertEqual(registered.json()["evidence_id"], str(uuid.UUID(bytes=self.fixture.evidence_id)))
        row = self.fixture.db.execute(
            "SELECT owner_user_id,project_id,storage_provider,filename,mime_type,checksum FROM evidence"
        ).fetchone()
        self.assertEqual(row[:5], (
            self.actor.actor_user_id, self.fixture.project, "CI_PRIVATE",
            "receipt.pdf", "application/pdf",
        ))
        self.assertEqual(len(row[5]), 32)
        audit = self.fixture.db.execute(
            "SELECT actor_user_id,action_code,object_type,object_id,result FROM audit_events"
        ).fetchone()
        self.assertEqual(audit, (
            self.actor.actor_user_id, "EVIDENCE_UPLOADED", "Evidence",
            self.fixture.evidence_id, "SUCCESS",
        ))
        replay = await self.client.post(
            self.url + "/register", headers=self.auth(),
            json={"capability": capability},
        )
        self.assertEqual(replay.status_code, 403)
        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 1)

    async def test_utf8_percent_encoded_evidence_filename_is_preserved(self):
        filename_header = "UTF-8''%D1%82%D0%B5%D1%81%D1%82-%D0%B4%D0%BE%D0%BA%D1%83%D0%BC%D0%B5%D0%BD%D1%82.pdf"
        staged = await self.client.post(
            self.url,
            headers={
                **self.auth(),
                "Content-Type": "application/octet-stream",
                "X-Evidence-Filename": filename_header,
            },
            content=b"%PDF-1.7\nUnicode filename fixture",
        )
        self.assertEqual(staged.status_code, 201, staged.text)
        registered = await self.client.post(
            self.url + "/register", headers=self.auth(),
            json={"capability": staged.json()["capability"]},
        )
        self.assertEqual(registered.status_code, 201, registered.text)
        filename = self.fixture.db.execute(
            "SELECT filename FROM evidence WHERE evidence_id=?",
            (self.fixture.evidence_id,),
        ).fetchone()[0]
        self.assertEqual(filename, "тест-документ.pdf")

    async def test_wrong_actor_and_wrong_project_cannot_consume_capability(self):
        capability = await self.stage()
        wrong_actor = await self.client.post(
            self.url + "/register", headers=self.auth("bob"),
            json={"capability": capability},
        )
        self.assertEqual(wrong_actor.status_code, 403)
        other_project = str(uuid.UUID(bytes=uid(31)))
        wrong_project = await self.client.post(
            f"/evidence/uploads/{other_project}/register", headers=self.auth(),
            json={"capability": capability},
        )
        self.assertEqual(wrong_project.status_code, 403)
        valid = await self.client.post(
            self.url + "/register", headers=self.auth(),
            json={"capability": capability},
        )
        self.assertEqual(valid.status_code, 201)

    async def test_authorization_denial_happens_before_storage_staging(self):
        self.fixture.allowed = False
        response = await self.client.post(
            self.url, headers=self.upload_headers(),
            content=b"%PDF-1.7\nnot authorized",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.fixture.storage.stage_calls, [])
        self.assertEqual(self.fixture.storage.objects, {})
        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)

    async def test_invalid_content_type_filename_and_oversize_are_rejected_before_staging(self):
        cases = [
            ({"Authorization": "Bearer alice", "Content-Type": "text/plain",
              "X-Evidence-Filename": "x.pdf"}, b"%PDF-1.7\ncontent", 400),
            ({"Authorization": "Bearer alice", "Content-Type": "application/octet-stream",
              "X-Evidence-Filename": "../"}, b"%PDF-1.7\ncontent", 400),
            (self.upload_headers(), b"MZ" + b"x" * 32, 400),
            (self.upload_headers(), b"%PDF-" + b"x" * (25 * 1024 * 1024), 400),
        ]
        for headers, content, expected in cases:
            with self.subTest(expected=expected, size=len(content)):
                response = await self.client.post(self.url, headers=headers, content=content)
                self.assertEqual(response.status_code, expected)
        self.assertEqual(self.fixture.storage.stage_calls, [])
        self.assertEqual(self.fixture.storage.objects, {})

    async def test_registration_failure_cleans_staged_object_and_consumes_capability(self):
        capability = await self.stage()
        self.fixture.audit_id = b"bad"
        response = await self.client.post(
            self.url + "/register", headers=self.auth(),
            json={"capability": capability},
        )
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)
        self.assertEqual(self.fixture.storage.objects, {})
        replay = await self.client.post(
            self.url + "/register", headers=self.auth(),
            json={"capability": capability},
        )
        self.assertEqual(replay.status_code, 403)

    async def test_registration_payload_is_closed_and_receipt_metadata_is_never_accepted(self):
        capability = await self.stage()
        for payload in (
            {"capability": capability, "upload_receipt": {"uri_or_storage_key": "attacker"}},
            {"capability": capability, "owner_user_id": str(uuid.UUID(bytes=uid(30)))},
            {"capability": 123},
        ):
            response = await self.client.post(
                self.url + "/register", headers=self.auth(), json=payload,
            )
            self.assertEqual(response.status_code, 400)
        self.assertEqual(self.fixture.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)
        valid = await self.client.post(
            self.url + "/register", headers=self.auth(),
            json={"capability": capability},
        )
        self.assertEqual(valid.status_code, 201)

    async def test_missing_authentication_is_rejected_before_upload(self):
        response = await self.client.post(
            self.url,
            headers={"Content-Type": "application/octet-stream", "X-Evidence-Filename": "x.pdf"},
            content=b"%PDF-1.7\ncontent",
        )
        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.fixture.storage.stage_calls, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
