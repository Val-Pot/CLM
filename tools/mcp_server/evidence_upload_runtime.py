"""Explicit composition and managed lifecycle for durable SQLite Evidence uploads.

This is a CI/reference runtime boundary. Callers must inject the trusted Core
authorization and registration adapters; this module never enables routes by
default and never changes the canonical CLM business schema.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import sqlite3
import threading
from typing import Callable
from urllib.parse import quote

from tools.command_layer.evidence_upload import (
    EvidenceUploadCoordinator,
    FilesystemEvidenceStorage,
)
from .durable_upload_store import (
    EvidenceUploadCleanupWorker,
    SQLiteUploadCapabilityStore,
)
from .evidence_upload_http import (
    EvidenceUploadHTTPAdapter,
    mount_evidence_upload_http_routes,
)
from .upload_capability import EvidenceUploadCapabilityService

logger = logging.getLogger(__name__)


class SQLiteEvidenceReferenceLookup:
    """Fail-closed, read-only lookup against the canonical Core Evidence table.

    Storage keys are globally unique server-generated locators in the upload
    registry. The lookup intentionally checks the Evidence row itself, not
    attachment links: an Evidence object remains owned by Core once registered.
    """

    def __init__(self, database_path: str | os.PathLike[str]):
        path = Path(database_path).expanduser()
        if not path.is_file():
            raise FileNotFoundError("canonical Core SQLite database must already exist")
        self._path = path.resolve(strict=True)

    def __call__(self, storage_provider: str, storage_key: str) -> bool:
        if not isinstance(storage_provider, str) or not storage_provider:
            raise ValueError("storage provider is required")
        if not isinstance(storage_key, str) or not storage_key:
            raise ValueError("storage key is required")
        uri = f"file:{quote(str(self._path))}?mode=ro"
        connection = sqlite3.connect(uri, uri=True, timeout=5)
        try:
            row = connection.execute(
                """SELECT 1 FROM evidence
                   WHERE storage_provider=? AND uri_or_storage_key=?
                   LIMIT 1""",
                (storage_provider, storage_key),
            ).fetchone()
            return row is not None
        finally:
            connection.close()


class ManagedEvidenceUploadJanitor:
    """Runs the durable cleanup worker in a supervised, stoppable thread."""

    def __init__(self, worker: EvidenceUploadCleanupWorker, *, interval_seconds: float = 30.0):
        if not callable(getattr(worker, "run_once", None)):
            raise TypeError("EvidenceUploadCleanupWorker is required")
        if isinstance(interval_seconds, bool) or not isinstance(interval_seconds, (int, float)):
            raise ValueError("janitor interval must be numeric")
        if not 1 <= interval_seconds <= 3600:
            raise ValueError("janitor interval must be between 1 and 3600 seconds")
        self._worker = worker
        self._interval = float(interval_seconds)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self.running:
                return
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._run,
                name="clm-evidence-upload-janitor",
                daemon=True,
            )
            self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self._worker.run_once()
            except Exception:
                logger.exception("Evidence upload janitor cycle failed; durable queue will retry")
            self._stop.wait(self._interval)

    def stop(self, *, timeout_seconds: float = 10.0) -> None:
        with self._lock:
            thread = self._thread
            if thread is None:
                return
            self._stop.set()
        thread.join(timeout_seconds)
        if thread.is_alive():
            raise RuntimeError("Evidence upload janitor did not stop within the shutdown timeout")
        with self._lock:
            if self._thread is thread:
                self._thread = None


@dataclass(frozen=True)
class EvidenceUploadRuntime:
    coordinator: EvidenceUploadCoordinator
    capability_store: SQLiteUploadCapabilityStore
    capability_service: EvidenceUploadCapabilityService
    cleanup_worker: EvidenceUploadCleanupWorker
    janitor: ManagedEvidenceUploadJanitor
    http_adapter: EvidenceUploadHTTPAdapter
    reference_lookup: SQLiteEvidenceReferenceLookup


def create_durable_evidence_upload_runtime(
    *,
    core_database_path: str | os.PathLike[str],
    registry_database_path: str | os.PathLike[str],
    storage_root: str | os.PathLike[str],
    authorize: Callable,
    register: Callable,
    janitor_interval_seconds: float = 30.0,
    capability_ttl_seconds: int = 600,
    registration_lease_seconds: int = 300,
) -> EvidenceUploadRuntime:
    """Compose the durable upload stack around explicit Core callbacks.

    The registry is a separate infrastructure SQLite file. Core Evidence
    registration remains owned by the injected command adapter and canonical
    business database. The Core-reference lookup is always built here from the
    actual Core database path rather than a caller-supplied predicate.
    """
    core_path = Path(core_database_path).expanduser().resolve(strict=True)
    registry_path = Path(registry_database_path).expanduser().resolve()
    storage_path = Path(storage_root).expanduser().resolve()
    if registry_path == core_path:
        raise ValueError("upload registry must not share the canonical Core database file")
    if not callable(authorize) or not callable(register):
        raise TypeError("trusted Core authorization and Evidence registration callbacks are required")

    storage = FilesystemEvidenceStorage(storage_path)
    coordinator = EvidenceUploadCoordinator(storage)
    capability_store = SQLiteUploadCapabilityStore(
        database_path=registry_path,
        coordinator=coordinator,
        ttl_seconds=capability_ttl_seconds,
        registration_lease_seconds=registration_lease_seconds,
    )
    capability_service = EvidenceUploadCapabilityService(
        coordinator=coordinator,
        capability_store=capability_store,
    )
    reference_lookup = SQLiteEvidenceReferenceLookup(core_path)
    cleanup_worker = EvidenceUploadCleanupWorker(
        store=capability_store,
        coordinator=coordinator,
        is_referenced=reference_lookup,
    )
    janitor = ManagedEvidenceUploadJanitor(
        cleanup_worker,
        interval_seconds=janitor_interval_seconds,
    )
    http_adapter = EvidenceUploadHTTPAdapter(
        capability_service=capability_service,
        authorize=authorize,
        register=register,
    )
    return EvidenceUploadRuntime(
        coordinator=coordinator,
        capability_store=capability_store,
        capability_service=capability_service,
        cleanup_worker=cleanup_worker,
        janitor=janitor,
        http_adapter=http_adapter,
        reference_lookup=reference_lookup,
    )


def mount_durable_evidence_upload_runtime(app, runtime: EvidenceUploadRuntime):
    """Opt-in mount; start/stop janitor inside the host ASGI lifespan."""
    if not isinstance(runtime, EvidenceUploadRuntime):
        raise TypeError("EvidenceUploadRuntime is required")
    mount_evidence_upload_http_routes(app, runtime.http_adapter)
    previous_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(application):
        async with previous_lifespan(application):
            runtime.janitor.start()
            try:
                yield
            finally:
                runtime.janitor.stop()

    app.router.lifespan_context = lifespan
    return app
