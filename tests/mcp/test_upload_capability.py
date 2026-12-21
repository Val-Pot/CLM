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


if __name__ == "__main__":
    unittest.main(verbosity=2)
