"""Security tests for server-issued, actor-bound Evidence upload capabilities."""
import unittest

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.evidence_upload import EvidenceUploadCoordinator, InMemoryEvidenceStorage
from tools.mcp_server.upload_capability import (
    EvidenceUploadCapabilityService,
    StagedUploadCapabilityStore,
)


def uid(seed):
    return bytes.fromhex(f"018f000000007000800000000000{seed:04x}")


class UploadCapabilityTests(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.storage = InMemoryEvidenceStorage()
        self.coordinator = EvidenceUploadCoordinator(
            self.storage, key_factory=lambda: "a" * 32,
        )
        self.store = StagedUploadCapabilityStore(
            ttl_seconds=60, clock=lambda: self.now[0],
        )
        self.service = EvidenceUploadCapabilityService(
            coordinator=self.coordinator, capability_store=self.store,
        )
        self.actor = ActorContext(uid(1))
        self.other_actor = ActorContext(uid(2))
        self.project = uid(3)
        self.other_project = uid(4)
        self.authorization_calls = []

    def authorize(self, actor, project_id):
        self.authorization_calls.append((actor, project_id))

    def issue(self):
        return self.service.stage_and_issue(
            actor=self.actor,
            project_id=self.project,
            filename="proof.pdf",
            content=b"%PDF-1.7\ntrusted test document",
            authorize=self.authorize,
        )

    def test_capability_is_issued_only_after_authorized_staging(self):
        capability = self.issue()
        self.assertEqual(self.authorization_calls, [(self.actor, self.project)])
        self.assertEqual(len(self.storage.stage_calls), 1)
        self.assertEqual(len(self.storage.objects), 1)
        self.assertNotIn("proof.pdf", capability)
        self.assertNotIn("evidence/", capability)
        receipt = self.service.resolve_for_registration(
            capability=capability, actor=self.actor, project_id=self.project,
        )
        self.assertEqual(receipt.filename, "proof.pdf")
        self.assertEqual(receipt.mime_type, "application/pdf")
        self.assertTrue(self.coordinator.receipt_is_trusted(receipt))

    def test_wrong_actor_or_project_cannot_consume_capability(self):
        capability = self.issue()
        for actor, project in (
            (self.other_actor, self.project),
            (self.actor, self.other_project),
        ):
            with self.assertRaises(CommandError) as failure:
                self.service.resolve_for_registration(
                    capability=capability, actor=actor, project_id=project,
                )
            self.assertEqual(failure.exception.code, "FORBIDDEN")
        receipt = self.service.resolve_for_registration(
            capability=capability, actor=self.actor, project_id=self.project,
        )
        self.assertEqual(receipt.filename, "proof.pdf")

    def test_capability_is_one_time_and_replay_is_denied(self):
        capability = self.issue()
        self.service.resolve_for_registration(
            capability=capability, actor=self.actor, project_id=self.project,
        )
        with self.assertRaises(CommandError) as failure:
            self.service.resolve_for_registration(
                capability=capability, actor=self.actor, project_id=self.project,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_expired_capability_is_denied_and_removed(self):
        capability = self.issue()
        self.now[0] += 61
        with self.assertRaises(CommandError) as failure:
            self.service.resolve_for_registration(
                capability=capability, actor=self.actor, project_id=self.project,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.storage.objects, {})
        self.assertEqual(self.storage.delete_calls, ["evidence/" + "a" * 32])

    def test_failed_authorization_does_not_stage_or_issue(self):
        def deny(actor, project_id):
            raise CommandError("FORBIDDEN", "upload is not allowed")

        with self.assertRaises(CommandError):
            self.service.stage_and_issue(
                actor=self.actor, project_id=self.project, filename="proof.pdf",
                content=b"%PDF-1.7\ncontent", authorize=deny,
            )
        self.assertEqual(self.storage.stage_calls, [])
        self.assertEqual(self.storage.objects, {})



class UploadCapabilityRegistrationFlowTests(unittest.TestCase):
    def test_staged_upload_capability_registers_sqlite_evidence_and_audit_once(self):
        from tests.evidence_registration_contract_test import EvidenceRegistrationTests

        fixture = EvidenceRegistrationTests()
        fixture.setUp()
        try:
            service = EvidenceUploadCapabilityService(
                coordinator=fixture.uploader,
                capability_store=StagedUploadCapabilityStore(ttl_seconds=60),
            )
            capability = service.stage_and_issue(
                actor=fixture.actor,
                project_id=fixture.project,
                filename="mcp-capability.pdf",
                content=b"%PDF-1.7\\nserver-side capability registration",
                authorize=fixture.authorizer,
            )
            self.assertIsInstance(capability, str)
            self.assertEqual(fixture.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)

            receipt = service.resolve_for_registration(
                capability=capability,
                actor=fixture.actor,
                project_id=fixture.project,
            )
            result = fixture.register_receipt(fixture.actor, fixture.project, receipt)
            self.assertEqual(result.evidence_id, fixture.evidence_id)

            row = fixture.db.execute(
                "SELECT owner_user_id,storage_provider,uri_or_storage_key,filename,mime_type,checksum FROM evidence WHERE evidence_id=?",
                (fixture.evidence_id,),
            ).fetchone()
            self.assertEqual(row[0], fixture.actor.actor_user_id)
            self.assertEqual(row[1], "CI_PRIVATE")
            self.assertEqual(row[2], "evidence/" + "b" * 32)
            self.assertEqual(row[3], "mcp-capability.pdf")
            self.assertEqual(row[4], "application/pdf")
            self.assertEqual(len(row[5]), 32)
            audit = fixture.db.execute(
                "SELECT action_code,object_type,object_id,result FROM audit_events"
            ).fetchone()
            self.assertEqual(audit, ("EVIDENCE_UPLOADED", "Evidence", fixture.evidence_id, "SUCCESS"))

            with self.assertRaises(CommandError):
                service.resolve_for_registration(
                    capability=capability,
                    actor=fixture.actor,
                    project_id=fixture.project,
                )
        finally:
            fixture.tearDown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
