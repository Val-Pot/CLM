"""One-time, actor- and Project-bound server-side Evidence upload capabilities."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import secrets
import threading
import time
from typing import Callable

from tools.command_layer.core import CommandError
from tools.command_layer.evidence_upload import (
    EvidenceUploadCoordinator,
    UploadReceipt,
    UploadCleanupError,
)


@dataclass(frozen=True)
class _CapabilityRecord:
    actor_user_id: bytes
    project_id: bytes
    receipt: UploadReceipt
    expires_at: float


class _ExpiredUploadCapability(CommandError):
    """Internal signal carrying a receipt that must be cleaned after expiry."""

    def __init__(self, receipt: UploadReceipt):
        super().__init__("FORBIDDEN", "upload capability has expired")
        self.receipt = receipt


class StagedUploadCapabilityStore:
    """In-process capability registry retained for isolated, fast unit tests."""

    def __init__(self, *, ttl_seconds: int = 600, clock: Callable[[], float] = time.monotonic):
        if not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= 3600:
            raise ValueError("ttl_seconds must be between 1 and 3600")
        if not callable(clock):
            raise ValueError("clock is required")
        self._ttl = ttl_seconds
        self._clock = clock
        self._records: dict[bytes, _CapabilityRecord] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _key(capability: str) -> bytes:
        if not isinstance(capability, str) or not 32 <= len(capability) <= 128:
            raise CommandError("INVALID_REQUEST", "upload capability is invalid")
        try:
            raw = capability.encode("ascii")
        except UnicodeEncodeError:
            raise CommandError("INVALID_REQUEST", "upload capability is invalid") from None
        return hashlib.sha256(raw).digest()

    def issue(self, *, actor, project_id: bytes, receipt: UploadReceipt,
              coordinator: EvidenceUploadCoordinator) -> str:
        if not isinstance(getattr(actor, "actor_user_id", None), bytes) or len(actor.actor_user_id) != 16:
            raise CommandError("FORBIDDEN", "trusted actor is required")
        if not isinstance(project_id, bytes) or len(project_id) != 16:
            raise CommandError("INVALID_REQUEST", "Project identifier is invalid")
        if not isinstance(coordinator, EvidenceUploadCoordinator) or not coordinator.receipt_is_trusted(receipt):
            raise CommandError("FORBIDDEN", "server-trusted staged upload receipt is required")
        token = secrets.token_urlsafe(32)
        key = self._key(token)
        record = _CapabilityRecord(actor.actor_user_id, project_id, receipt, self._clock() + self._ttl)
        with self._lock:
            self._records[key] = record
        return token

    def consume(self, *, capability: str, actor, project_id: bytes) -> UploadReceipt:
        key = self._key(capability)
        actor_id = getattr(actor, "actor_user_id", None)
        if not isinstance(actor_id, bytes) or len(actor_id) != 16:
            raise CommandError("FORBIDDEN", "trusted actor is required")
        with self._lock:
            record = self._records.get(key)
            if record is None:
                raise CommandError("FORBIDDEN", "upload capability is invalid or already used")
            if record.expires_at <= self._clock():
                del self._records[key]
                raise _ExpiredUploadCapability(record.receipt)
            if record.actor_user_id != actor_id or record.project_id != project_id:
                raise CommandError("FORBIDDEN", "upload capability is not valid for this actor and Project")
            del self._records[key]
            return record.receipt


class EvidenceUploadCapabilityService:
    """Authorize and stage bytes, then issue a one-time registration capability."""

    def __init__(self, *, coordinator: EvidenceUploadCoordinator, capability_store):
        if not isinstance(coordinator, EvidenceUploadCoordinator):
            raise ValueError("EvidenceUploadCoordinator is required")
        if not callable(getattr(capability_store, "issue", None)) or not callable(getattr(capability_store, "consume", None)):
            raise ValueError("capability store must implement issue and consume")
        self._coordinator = coordinator
        self._store = capability_store

    def stage_and_issue(self, *, actor, project_id: bytes, filename: str,
                        content: bytes, authorize) -> str:
        return self._coordinator.upload(
            actor=actor, project_id=project_id, filename=filename, content=content,
            authorize=authorize,
            register=lambda trusted_actor, trusted_project, receipt: self._store.issue(
                actor=trusted_actor, project_id=trusted_project, receipt=receipt,
                coordinator=self._coordinator,
            ),
        )

    def resolve_for_registration(self, *, capability: str, actor, project_id: bytes) -> UploadReceipt:
        try:
            return self._store.consume(capability=capability, actor=actor, project_id=project_id)
        except _ExpiredUploadCapability as expired:
            try:
                self._coordinator.delete_staged(expired.receipt)
            except Exception as cleanup_error:
                raise UploadCleanupError(expired.receipt.uri_or_storage_key) from cleanup_error
            raise

    def consume_and_register(self, *, capability: str, actor, project_id: bytes, register):
        """Consume once, register in Core, then durably finalize or queue cleanup."""
        if not callable(register):
            raise CommandError("INVALID_REQUEST", "Evidence registration adapter is required")
        receipt = self.resolve_for_registration(capability=capability, actor=actor, project_id=project_id)
        try:
            result = register(actor, project_id, receipt)
        except Exception:
            if callable(getattr(self._store, "enqueue_cleanup", None)):
                self._store.enqueue_cleanup(receipt, reason="registration_failed")
                try:
                    self._coordinator.delete_staged(receipt)
                    self._store.mark_cleaned(receipt)
                except Exception as cleanup_error:
                    raise UploadCleanupError(receipt.uri_or_storage_key) from cleanup_error
            else:
                try:
                    self._coordinator.delete_staged(receipt)
                except Exception as cleanup_error:
                    raise UploadCleanupError(receipt.uri_or_storage_key) from cleanup_error
            raise
        if callable(getattr(self._store, "mark_registered", None)):
            self._store.mark_registered(receipt)
        return result
