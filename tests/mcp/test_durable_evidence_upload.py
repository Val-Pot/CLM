"""Durable SQLite capability, local object storage and cleanup-worker contracts."""
import os
from contextlib import closing
from pathlib import Path
import sqlite3
import stat
import tempfile
import threading
import unittest
from unittest import mock

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.evidence_upload import (
    EvidenceUploadCoordinator, FilesystemEvidenceStorage, UploadCleanupError,
)
from tools.mcp_server.durable_upload_store import (
    EvidenceUploadCleanupWorker, SQLiteUploadCapabilityStore,
)
from tools.mcp_server.upload_capability import EvidenceUploadCapabilityService


def uid(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


PDF = b"%PDF-1.7\npersistent upload fixture"


class DurableEvidenceUploadTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.now = [1_000.0]
        self.storage = FilesystemEvidenceStorage(self.root / "objects")
        self.coordinator = EvidenceUploadCoordinator(
            self.storage, key_factory=lambda: "a" * 32,
        )
        self.store = SQLiteUploadCapabilityStore(
            database_path=self.root / "private" / "uploads.sqlite",
            coordinator=self.coordinator, ttl_seconds=60,
            registration_lease_seconds=30, clock=lambda: self.now[0],
        )
        self.service = EvidenceUploadCapabilityService(
            coordinator=self.coordinator, capability_store=self.store,
        )
        self.actor = ActorContext(uid(1))
        self.other_actor = ActorContext(uid(2))
        self.project = uid(3)
        self.other_project = uid(4)

    def tearDown(self):
        self.temp.cleanup()

    def issue(self):
        return self.service.stage_and_issue(
            actor=self.actor, project_id=self.project, filename="proof.pdf",
            content=PDF, authorize=lambda actor, project: None,
        )

    def worker(self, referenced=lambda provider, key: False):
        return EvidenceUploadCleanupWorker(
            store=self.store, coordinator=self.coordinator, is_referenced=referenced,
        )

    def object_path(self):
        return self.root / "objects" / "evidence" / ("a" * 32)

    def object_status(self):
        with closing(sqlite3.connect(self.root / "private" / "uploads.sqlite")) as db:
            return db.execute(
                "SELECT status FROM upload_objects WHERE storage_key=?",
                ("evidence/" + "a" * 32,),
            ).fetchone()[0]

    def test_capability_and_receipt_survive_process_restart(self):
        capability = self.issue()
        self.assertTrue(self.object_path().is_file())
        self.assertEqual(self.storage.read("evidence/" + "a" * 32), PDF)

        restarted_storage = FilesystemEvidenceStorage(self.root / "objects")
        restarted_coordinator = EvidenceUploadCoordinator(restarted_storage)
        restarted_store = SQLiteUploadCapabilityStore(
            database_path=self.root / "private" / "uploads.sqlite",
            coordinator=restarted_coordinator, ttl_seconds=60,
            registration_lease_seconds=30, clock=lambda: self.now[0],
        )
        restarted_service = EvidenceUploadCapabilityService(
            coordinator=restarted_coordinator, capability_store=restarted_store,
        )
        result = restarted_service.consume_and_register(
            capability=capability, actor=self.actor, project_id=self.project,
            register=lambda actor, project, receipt: (
                receipt.filename, receipt.mime_type, receipt.size_bytes, receipt.checksum
            ),
        )
        self.assertEqual(result[:3], ("proof.pdf", "application/pdf", len(PDF)))
        self.assertEqual(len(result[3]), 32)
        self.assertEqual(restarted_coordinator.receipt_is_trusted(
            restarted_coordinator.restore_persisted_receipt(
                storage_provider="LOCAL_FS", storage_key="evidence/" + "a" * 32,
                filename="proof.pdf", mime_type="application/pdf",
                size_bytes=len(PDF), checksum=result[3],
            )
        ), True)
        self.assertEqual(self.object_status(), "REGISTERED")
        with closing(sqlite3.connect(self.root / "private" / "uploads.sqlite")) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM upload_capabilities").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM upload_objects").fetchone()[0], 1)
        self.assertTrue(self.object_path().is_file())

    def test_wrong_actor_and_project_do_not_consume_durable_capability(self):
        capability = self.issue()
        for actor, project in (
            (self.other_actor, self.project),
            (self.actor, self.other_project),
        ):
            with self.assertRaises(CommandError):
                self.service.resolve_for_registration(
                    capability=capability, actor=actor, project_id=project,
                )
        receipt = self.service.resolve_for_registration(
            capability=capability, actor=self.actor, project_id=self.project,
        )
        self.assertEqual(receipt.filename, "proof.pdf")

    def test_two_concurrent_consumers_have_exactly_one_winner(self):
        capability = self.issue()
        barrier = threading.Barrier(2)
        outcomes = []
        lock = threading.Lock()

        def consume():
            barrier.wait()
            try:
                value = self.store.consume(
                    capability=capability, actor=self.actor, project_id=self.project,
                )
                outcome = ("ok", value)
            except CommandError:
                outcome = ("denied", None)
            with lock:
                outcomes.append(outcome)

        threads = [threading.Thread(target=consume) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        self.assertEqual([item[0] for item in outcomes].count("ok"), 1)
        self.assertEqual([item[0] for item in outcomes].count("denied"), 1)

    def test_expired_capability_is_cleaned_by_durable_janitor(self):
        self.issue()
        self.now[0] += 61
        restarted_storage = FilesystemEvidenceStorage(self.root / "objects")
        restarted_coordinator = EvidenceUploadCoordinator(restarted_storage)
        restarted_store = SQLiteUploadCapabilityStore(
            database_path=self.root / "private" / "uploads.sqlite",
            coordinator=restarted_coordinator, ttl_seconds=60,
            registration_lease_seconds=30, clock=lambda: self.now[0],
        )
        restarted_worker = EvidenceUploadCleanupWorker(
            store=restarted_store, coordinator=restarted_coordinator,
            is_referenced=lambda provider, key: False,
        )
        stats = restarted_worker.run_once()
        self.assertEqual(stats, {"claimed": 1, "deleted": 1, "retained": 0, "retry": 0})
        self.assertFalse(self.object_path().exists())
        self.assertEqual(self.object_status(), "CLEANED")

    def test_expired_upload_referenced_by_core_is_retained(self):
        self.issue()
        self.now[0] += 61
        stats = self.worker(lambda provider, key: provider == "LOCAL_FS").run_once()
        self.assertEqual(stats, {"claimed": 1, "deleted": 0, "retained": 1, "retry": 0})
        self.assertTrue(self.object_path().is_file())
        self.assertEqual(self.object_status(), "REGISTERED")

    def test_registration_failure_is_queued_then_cleaned(self):
        capability = self.issue()

        def fail(actor, project, receipt):
            raise RuntimeError("simulated Core transaction failure")

        with self.assertRaisesRegex(RuntimeError, "Core transaction"):
            self.service.consume_and_register(
                capability=capability, actor=self.actor, project_id=self.project, register=fail,
            )
        self.assertFalse(self.object_path().exists())
        self.assertEqual(self.object_status(), "CLEANED")

    def test_cleanup_failure_is_durable_and_retried_with_backoff(self):
        capability = self.issue()
        original_delete = self.storage.delete_staged
        attempts = [0]

        def flaky_delete(key):
            attempts[0] += 1
            if attempts[0] == 1:
                raise OSError("temporary filesystem failure")
            return original_delete(key)

        self.storage.delete_staged = flaky_delete
        self.now[0] += 61
        first = self.worker().run_once()
        self.assertEqual(first["retry"], 1)
        self.assertTrue(self.object_path().is_file())
        self.now[0] += 3
        second = self.worker().run_once()
        self.assertEqual(second["deleted"], 1)
        self.assertFalse(self.object_path().exists())
        self.assertEqual(self.object_status(), "CLEANED")

    def test_filesystem_storage_rejects_path_traversal_and_symlink_directory(self):
        with self.assertRaises(Exception):
            self.storage.stage("../outside", PDF)
        outside = self.root / "outside"
        outside.mkdir()
        evidence_dir = self.root / "objects" / "evidence"
        evidence_dir.mkdir()
        evidence_dir.rmdir()
        evidence_dir.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(Exception):
            self.storage.stage("evidence/" + "b" * 32, PDF)
        self.assertEqual(list(outside.iterdir()), [])

    def test_filesystem_storage_publishes_private_regular_file(self):
        self.issue()
        metadata = self.object_path().stat()
        self.assertTrue(stat.S_ISREG(metadata.st_mode))
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(metadata.st_mode), 0o600)
        else:
            # Windows exposes the effective file mode differently; access control
            # is inherited from the storage directory's Windows ACL.
            self.assertTrue(metadata.st_mode & stat.S_IWRITE)
        self.assertEqual(self.storage.read("evidence/" + "a" * 32), PDF)

    def test_directory_sync_uses_no_posix_directory_handle_on_windows(self):
        with mock.patch("tools.command_layer.evidence_upload.os.name", "nt"):
            with mock.patch("tools.command_layer.evidence_upload.os.open") as open_path:
                FilesystemEvidenceStorage._sync_directory(self.root)
        open_path.assert_not_called()

    def test_registry_is_private_and_does_not_store_raw_capability(self):
        capability = self.issue()
        db_path = self.root / "private" / "uploads.sqlite"
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(db_path.stat().st_mode), 0o600)
        else:
            # Windows file access is governed by the inherited storage-directory ACL.
            self.assertTrue(db_path.stat().st_mode & stat.S_IWRITE)
        with closing(sqlite3.connect(db_path)) as db:
            stored = db.execute("SELECT capability_hash FROM upload_capabilities").fetchone()[0]
        self.assertNotEqual(stored, capability.encode("ascii"))
        self.assertEqual(len(stored), 32)

    def test_expired_capability_is_rejected_and_queued(self):
        capability = self.issue()
        self.now[0] += 61
        with self.assertRaises(CommandError):
            self.store.consume(capability=capability, actor=self.actor, project_id=self.project)
        with closing(sqlite3.connect(self.root / "private" / "uploads.sqlite")) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM upload_capabilities").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM upload_cleanup_queue").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
