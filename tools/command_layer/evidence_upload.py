"""CI-only Evidence upload boundary: validate and stage bytes before DB registration."""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
import re
import uuid
from typing import Callable, Protocol

MAX_EVIDENCE_BYTES = 25 * 1024 * 1024
_ALLOWED_MIME = frozenset({"application/pdf", "image/jpeg", "image/png", "image/webp"})


class EvidenceUploadError(ValueError):
    """Stable validation or storage-boundary failure."""


class UploadCleanupError(RuntimeError):
    """Registration and staged-object cleanup both failed; key is operator-only."""

    def __init__(self, staged_key: str):
        super().__init__("Evidence registration failed and staged-object cleanup failed")
        self.staged_key = staged_key


class EvidenceStorage(Protocol):
    provider_code: str

    def stage(self, storage_key: str, content: bytes) -> None: ...

    def delete_staged(self, storage_key: str) -> None: ...


@dataclass(frozen=True)
class UploadReceipt:
    """Server-created receipt; never deserialize this type from a request."""

    storage_provider: str
    uri_or_storage_key: str
    filename: str
    mime_type: str
    size_bytes: int
    checksum: bytes
    _seal: object


def _sniff_mime(content: bytes) -> str:
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    raise EvidenceUploadError("file content is not an allowed Evidence format")


def _safe_filename(filename: str) -> str:
    if not isinstance(filename, str) or not filename.strip():
        raise EvidenceUploadError("filename is required")
    name = filename.replace("\\", "/").split("/")[-1].strip()
    name = re.sub(r"[\x00-\x1f\x7f]", "_", name)
    if not name or name in {".", ".."}:
        raise EvidenceUploadError("filename is invalid")
    return name[:255]


class EvidenceUploadCoordinator:
    """Validate and stage externally, then hand a trusted receipt to DB callback."""

    def __init__(self, storage: EvidenceStorage, *, key_factory: Callable[[], str] | None = None):
        provider = getattr(storage, "provider_code", None)
        if not isinstance(provider, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", provider):
            raise ValueError("storage adapter provider_code must be a canonical code")
        self._storage, self._provider = storage, provider
        self._key_factory = key_factory or (lambda: uuid.uuid4().hex)
        self._seal = object()

    def upload(self, *, actor, project_id: bytes, filename: str, content: bytes,
               authorize: Callable, register: Callable):
        if not callable(authorize) or not callable(register):
            raise EvidenceUploadError("authorization and registration callbacks are required")
        if not isinstance(content, bytes):
            raise EvidenceUploadError("file content must be bytes")
        if not 1 <= len(content) <= MAX_EVIDENCE_BYTES:
            raise EvidenceUploadError("file size must be between 1 byte and 25 MiB")
        safe_name, mime = _safe_filename(filename), _sniff_mime(content)
        if mime not in _ALLOWED_MIME:
            raise EvidenceUploadError("file format is not allowed")
        authorize(actor, project_id)
        raw_key = self._key_factory()
        if not isinstance(raw_key, str) or not re.fullmatch(r"[0-9a-f]{32}", raw_key):
            raise EvidenceUploadError("server storage-key factory returned an invalid key")
        storage_key = f"evidence/{raw_key}"
        receipt = UploadReceipt(self._provider, storage_key, safe_name, mime,
                                len(content), hashlib.sha256(content).digest(), self._seal)
        self._storage.stage(storage_key, content)
        try:
            return register(actor, project_id, receipt)
        except Exception:
            try:
                self._storage.delete_staged(storage_key)
            except Exception as cleanup_error:
                raise UploadCleanupError(storage_key) from cleanup_error
            raise

    def receipt_is_trusted(self, receipt: UploadReceipt) -> bool:
        return isinstance(receipt, UploadReceipt) and receipt._seal is self._seal

    def delete_staged(self, receipt: UploadReceipt) -> None:
        """Delete only a receipt sealed by this coordinator."""
        if not self.receipt_is_trusted(receipt):
            raise EvidenceUploadError("server-trusted upload receipt is required")
        self._storage.delete_staged(receipt.uri_or_storage_key)


class InMemoryEvidenceStorage:
    """Deterministic fake adapter for SQLite CI contract tests only."""

    provider_code = "CI_PRIVATE"

    def __init__(self):
        self.objects, self.stage_calls, self.delete_calls = {}, [], []
        self.fail_delete = False

    def stage(self, storage_key: str, content: bytes) -> None:
        if storage_key in self.objects:
            raise EvidenceUploadError("storage key collision")
        self.objects[storage_key] = bytes(content)
        self.stage_calls.append(storage_key)

    def delete_staged(self, storage_key: str) -> None:
        self.delete_calls.append(storage_key)
        if self.fail_delete:
            raise OSError("simulated storage cleanup failure")
        self.objects.pop(storage_key, None)
