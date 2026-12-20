"""SQLite CI contracts for Evidence upload validation, staging and rollback cleanup."""
import hashlib
import unittest
from tools.command_layer.evidence_upload import (
    EvidenceUploadCoordinator, EvidenceUploadError, InMemoryEvidenceStorage,
    MAX_EVIDENCE_BYTES, UploadCleanupError,
)
PDF = b"%PDF-1.7\n% CI fixture\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16

class EvidenceUploadBoundaryTests(unittest.TestCase):
    def setUp(self):
        self.storage = InMemoryEvidenceStorage()
        self.coordinator = EvidenceUploadCoordinator(self.storage, key_factory=lambda: "a" * 32)
        self.actor, self.project = object(), b"p" * 16
        self.registered = []
    def authorize(self, actor, project): pass
    def register(self, actor, project, receipt):
        self.registered.append((actor, project, receipt)); return "registered"
    def upload(self, **changes):
        args = dict(actor=self.actor, project_id=self.project, filename="proof.pdf",
                    content=PDF, authorize=self.authorize, register=self.register)
        args.update(changes)
        return self.coordinator.upload(**args)
    def test_valid_upload_stages_then_passes_server_receipt(self):
        self.assertEqual(self.upload(), "registered")
        key = "evidence/" + "a" * 32
        receipt = self.registered[0][2]
        self.assertTrue(self.coordinator.receipt_is_trusted(receipt))
        self.assertEqual((receipt.storage_provider, receipt.uri_or_storage_key), ("CI_PRIVATE", key))
        self.assertEqual((receipt.mime_type, receipt.size_bytes), ("application/pdf", len(PDF)))
        self.assertEqual(receipt.checksum, hashlib.sha256(PDF).digest())
        self.assertEqual(receipt.filename, "proof.pdf")
    def test_authorization_happens_before_storage_io(self):
        def deny(actor, project): raise PermissionError("denied")
        with self.assertRaises(PermissionError): self.upload(authorize=deny)
        self.assertEqual(self.storage.stage_calls, [])
    def test_filename_path_is_reduced_to_basename(self):
        self.upload(filename="../../private/proof.pdf")
        self.assertEqual(self.registered[0][2].filename, "proof.pdf")
    def test_sniffs_png_instead_of_trusting_extension(self):
        self.upload(filename="misleading.pdf", content=PNG)
        self.assertEqual(self.registered[0][2].mime_type, "image/png")
    def test_rejects_archive_executable_and_unknown_content(self):
        for content in (b"PK\x03\x04archive", b"MZ" + b"\x00" * 20, b"plain text"):
            with self.subTest(content=content[:4]), self.assertRaises(EvidenceUploadError):
                self.upload(content=content)
        self.assertEqual(self.storage.stage_calls, [])
    def test_rejects_empty_and_over_limit_before_staging(self):
        for content in (b"", b"%PDF-" + b"x" * MAX_EVIDENCE_BYTES):
            with self.subTest(size=len(content)), self.assertRaises(EvidenceUploadError):
                self.upload(content=content)
        self.assertEqual(self.storage.stage_calls, [])
    def test_rejects_non_bytes_and_invalid_filename(self):
        with self.assertRaises(EvidenceUploadError): self.upload(content=bytearray(PDF))
        with self.assertRaises(EvidenceUploadError): self.upload(filename="../")
    def test_registration_failure_removes_staged_object(self):
        def fail(actor, project, receipt): raise RuntimeError("DB transaction rolled back")
        with self.assertRaisesRegex(RuntimeError, "rolled back"): self.upload(register=fail)
        key = "evidence/" + "a" * 32
        self.assertEqual(self.storage.delete_calls, [key])
        self.assertNotIn(key, self.storage.objects)
    def test_cleanup_failure_surfaces_orphan_key_for_operator(self):
        self.storage.fail_delete = True
        def fail(actor, project, receipt): raise RuntimeError("DB transaction rolled back")
        with self.assertRaises(UploadCleanupError) as caught: self.upload(register=fail)
        self.assertEqual(caught.exception.staged_key, "evidence/" + "a" * 32)
        self.assertIn(caught.exception.staged_key, self.storage.objects)
    def test_receipt_from_another_coordinator_is_not_trusted(self):
        self.upload()
        other = EvidenceUploadCoordinator(InMemoryEvidenceStorage())
        self.assertFalse(other.receipt_is_trusted(self.registered[0][2]))
    def test_client_cannot_supply_locator_or_checksum(self):
        with self.assertRaises(TypeError):
            self.coordinator.upload(actor=self.actor, project_id=self.project, filename="proof.pdf",
                content=PDF, authorize=self.authorize, register=self.register,
                uri_or_storage_key="https://attacker.invalid/file")
        self.assertEqual(self.storage.stage_calls, [])

if __name__ == "__main__": unittest.main()
