"""Evidence upload validation, durable staging adapters and trusted receipts."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import tempfile
import uuid
from typing import Callable, Protocol

MAX_EVIDENCE_BYTES = 25 * 1024 * 1024
_ALLOWED_MIME = frozenset({"application/pdf", "image/jpeg", "image/png", "image/webp"})
_STORAGE_KEY_RE = re.compile(r"evidence/[0-9a-f]{32}\Z")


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


class FilesystemEvidenceStorage:
    """Durable local filesystem adapter; keys are fixed-format and never client paths.

    POSIX staging files are created with mode 0600. Windows does not expose POSIX
    permission bits through chmod; files inherit the storage root's Windows ACL.
    Operators must therefore place the configured root under a directory whose
    ACL grants access only to the service identity and required administrators.
    """

    provider_code = "LOCAL_FS"

    def __init__(self, root: str | os.PathLike[str]):
        path = Path(root).expanduser()
        path.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._root = path.resolve(strict=True)
        if not self._root.is_dir():
            raise ValueError("Evidence storage root must be a directory")
        try:
            os.chmod(self._root, 0o700)
        except OSError:
            pass

    def _directory(self) -> Path:
        directory = self._root / "evidence"
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or directory.resolve(strict=True) != directory:
            raise EvidenceUploadError("Evidence storage directory is unsafe")
        try:
            os.chmod(directory, 0o700)
        except OSError:
            pass
        return directory

    @staticmethod
    def _validate_key(storage_key: str) -> str:
        if not isinstance(storage_key, str) or not _STORAGE_KEY_RE.fullmatch(storage_key):
            raise EvidenceUploadError("storage key is invalid")
        return storage_key.split("/", 1)[1]

    @staticmethod
    def _sync_directory(directory: Path) -> None:
        """Persist directory metadata where directory handles are supported."""
        if os.name == "nt":
            # Windows does not support opening directories with the POSIX fsync pattern.
            return
        flags = os.O_RDONLY | getattr(os, "O_DIRECTORY", 0)
        directory_fd = os.open(directory, flags)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    def stage(self, storage_key: str, content: bytes) -> None:
        token = self._validate_key(storage_key)
        if not isinstance(content, bytes) or not 1 <= len(content) <= MAX_EVIDENCE_BYTES:
            raise EvidenceUploadError("staged content size is invalid")
        directory = self._directory()
        target = directory / token
        fd, temporary_name = tempfile.mkstemp(prefix=".stage-", dir=directory)
        temporary = Path(temporary_name)
        try:
            # mkstemp creates the staging file with restrictive permissions on POSIX.
            # Avoid os.fchmod: it is not available on every supported platform.
            with os.fdopen(fd, "wb", closefd=True) as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            # Hard-link publication is atomic and fails rather than overwriting an existing object.
            os.link(temporary, target, follow_symlinks=False)
            temporary.unlink()
            self._sync_directory(directory)
        except FileExistsError as error:
            raise EvidenceUploadError("storage key collision") from error
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

    def read(self, storage_key: str) -> bytes:
        token = self._validate_key(storage_key)
        target = self._directory() / token
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(target, flags)
        except FileNotFoundError:
            raise EvidenceUploadError("staged object was not found") from None
        with os.fdopen(fd, "rb") as stream:
            content = stream.read(MAX_EVIDENCE_BYTES + 1)
        if len(content) > MAX_EVIDENCE_BYTES:
            raise EvidenceUploadError("stored object exceeds the allowed size")
        return content

    def delete_staged(self, storage_key: str) -> None:
        token = self._validate_key(storage_key)
        directory = self._directory()
        target = directory / token
        try:
            metadata = target.lstat()
        except FileNotFoundError:
            return
        if not target.is_file() or target.is_symlink():
            raise EvidenceUploadError("storage object is not a regular file")
        if metadata.st_nlink < 1:
            raise EvidenceUploadError("storage object metadata is invalid")
        target.unlink()
        self._sync_directory(directory)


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

    def restore_persisted_receipt(self, *, storage_provider: str, storage_key: str,
                                  filename: str, mime_type: str, size_bytes: int,
                                  checksum: bytes) -> UploadReceipt:
        """Re-seal metadata read only from the private upload registry after restart."""
        if storage_provider != self._provider or not isinstance(storage_key, str) or not _STORAGE_KEY_RE.fullmatch(storage_key):
            raise EvidenceUploadError("persisted upload locator is invalid")
        safe_name = _safe_filename(filename)
        if safe_name != filename or mime_type not in _ALLOWED_MIME:
            raise EvidenceUploadError("persisted upload metadata is invalid")
        if not isinstance(size_bytes, int) or not 1 <= size_bytes <= MAX_EVIDENCE_BYTES:
            raise EvidenceUploadError("persisted upload size is invalid")
        if not isinstance(checksum, bytes) or len(checksum) != 32:
            raise EvidenceUploadError("persisted upload checksum is invalid")
        return UploadReceipt(storage_provider, storage_key, filename, mime_type,
                             size_bytes, checksum, self._seal)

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
