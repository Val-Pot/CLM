"""Durable SQLite capability registry and retryable Evidence cleanup worker.

This is an infrastructure database, separate from the CLM business schema. It is
SQLite-only and intentionally does not add MySQL DDL or business-domain tables.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import secrets
import sqlite3
import time
from typing import Callable

from tools.command_layer.core import CommandError
from tools.command_layer.evidence_upload import EvidenceUploadCoordinator, UploadReceipt


_SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS upload_objects (
    storage_key TEXT PRIMARY KEY,
    storage_provider TEXT NOT NULL,
    actor_user_id BLOB NOT NULL CHECK(typeof(actor_user_id)='blob' AND length(actor_user_id)=16),
    project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK(size_bytes BETWEEN 1 AND 26214400),
    checksum BLOB NOT NULL CHECK(typeof(checksum)='blob' AND length(checksum)=32),
    status TEXT NOT NULL CHECK(status IN ('STAGED','REGISTERING','REGISTERED','CLEANUP_PENDING','CLEANED')),
    expires_at REAL NOT NULL,
    lease_until REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS upload_capabilities (
    capability_hash BLOB PRIMARY KEY CHECK(typeof(capability_hash)='blob' AND length(capability_hash)=32),
    storage_key TEXT NOT NULL UNIQUE REFERENCES upload_objects(storage_key),
    actor_user_id BLOB NOT NULL CHECK(typeof(actor_user_id)='blob' AND length(actor_user_id)=16),
    project_id BLOB NOT NULL CHECK(typeof(project_id)='blob' AND length(project_id)=16),
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_upload_capabilities_expiry ON upload_capabilities(expires_at);
CREATE INDEX IF NOT EXISTS ix_upload_objects_expiry ON upload_objects(status,expires_at,lease_until);
CREATE TABLE IF NOT EXISTS upload_cleanup_queue (
    storage_key TEXT PRIMARY KEY REFERENCES upload_objects(storage_key),
    reason TEXT NOT NULL CHECK(reason IN ('expired','registration_failed','reconciliation')),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK(attempts>=0),
    next_attempt_at REAL NOT NULL,
    claimed_until REAL,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_upload_cleanup_due ON upload_cleanup_queue(next_attempt_at,claimed_until);
"""


class SQLiteUploadCapabilityStore:
    """Persistent single-use capability store backed by a private SQLite file."""

    def __init__(self, *, database_path: str | os.PathLike[str],
                 coordinator: EvidenceUploadCoordinator, ttl_seconds: int = 600,
                 registration_lease_seconds: int = 300,
                 clock: Callable[[], float] = time.time):
        if not isinstance(coordinator, EvidenceUploadCoordinator):
            raise ValueError("EvidenceUploadCoordinator is required")
        if not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= 3600:
            raise ValueError("ttl_seconds must be between 1 and 3600")
        if not isinstance(registration_lease_seconds, int) or not 30 <= registration_lease_seconds <= 3600:
            raise ValueError("registration_lease_seconds must be between 30 and 3600")
        if not callable(clock):
            raise ValueError("clock is required")
        path = Path(database_path).expanduser()
        if str(path) == ":memory:":
            raise ValueError("durable upload registry requires a file-backed SQLite database")
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._path = path.resolve()
        self._coordinator = coordinator
        self._ttl = ttl_seconds
        self._lease = registration_lease_seconds
        self._clock = clock
        self._initialize()

    @staticmethod
    def _hash(capability: str) -> bytes:
        if not isinstance(capability, str) or not 32 <= len(capability) <= 128:
            raise CommandError("INVALID_REQUEST", "upload capability is invalid")
        try:
            raw = capability.encode("ascii")
        except UnicodeEncodeError:
            raise CommandError("INVALID_REQUEST", "upload capability is invalid") from None
        return hashlib.sha256(raw).digest()

    def _connect(self):
        connection = sqlite3.connect(self._path, timeout=10, isolation_level=None)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=10000")
        return connection

    def _initialize(self):
        connection = self._connect()
        try:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(_SCHEMA)
        finally:
            connection.close()
        try:
            os.chmod(self._path, 0o600)
        except OSError:
            pass

    def issue(self, *, actor, project_id: bytes, receipt: UploadReceipt,
              coordinator: EvidenceUploadCoordinator) -> str:
        actor_id = getattr(actor, "actor_user_id", None)
        if not isinstance(actor_id, bytes) or len(actor_id) != 16:
            raise CommandError("FORBIDDEN", "trusted actor is required")
        if not isinstance(project_id, bytes) or len(project_id) != 16:
            raise CommandError("INVALID_REQUEST", "Project identifier is invalid")
        if coordinator is not self._coordinator or not coordinator.receipt_is_trusted(receipt):
            raise CommandError("FORBIDDEN", "server-trusted staged upload receipt is required")
        token = secrets.token_urlsafe(32)
        key = self._hash(token)
        now = self._clock()
        expires = now + self._ttl
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                """INSERT INTO upload_objects
                   (storage_key,storage_provider,actor_user_id,project_id,filename,mime_type,
                    size_bytes,checksum,status,expires_at,lease_until,created_at,updated_at)
                   VALUES(?,?,?,?,?,?,?,?, 'STAGED', ?,NULL,?,?)""",
                (receipt.uri_or_storage_key, receipt.storage_provider, actor_id, project_id,
                 receipt.filename, receipt.mime_type, receipt.size_bytes, receipt.checksum,
                 expires, now, now),
            )
            connection.execute(
                """INSERT INTO upload_capabilities
                   (capability_hash,storage_key,actor_user_id,project_id,expires_at)
                   VALUES(?,?,?,?,?)""",
                (key, receipt.uri_or_storage_key, actor_id, project_id, expires),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
        return token

    def consume(self, *, capability: str, actor, project_id: bytes) -> UploadReceipt:
        key = self._hash(capability)
        actor_id = getattr(actor, "actor_user_id", None)
        if not isinstance(actor_id, bytes) or len(actor_id) != 16:
            raise CommandError("FORBIDDEN", "trusted actor is required")
        if not isinstance(project_id, bytes) or len(project_id) != 16:
            raise CommandError("FORBIDDEN", "upload capability is invalid")
        connection = self._connect()
        row = None
        expired = False
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """SELECT c.storage_key,c.actor_user_id,c.project_id,c.expires_at,
                          o.storage_provider,o.filename,o.mime_type,o.size_bytes,o.checksum,o.status
                   FROM upload_capabilities c JOIN upload_objects o USING(storage_key)
                   WHERE c.capability_hash=?""", (key,),
            ).fetchone()
            if row is None:
                connection.rollback()
                raise CommandError("FORBIDDEN", "upload capability is invalid or already used")
            storage_key, bound_actor, bound_project, expires, provider, filename, mime, size, checksum, status = row
            if bound_actor != actor_id or bound_project != project_id:
                connection.rollback()
                raise CommandError("FORBIDDEN", "upload capability is not valid for this actor and Project")
            if expires <= self._clock() or status != "STAGED":
                now = self._clock()
                connection.execute(
                    "UPDATE upload_objects SET status='CLEANUP_PENDING',updated_at=? WHERE storage_key=? AND status<>'REGISTERED'",
                    (now, storage_key),
                )
                connection.execute(
                    """INSERT INTO upload_cleanup_queue(storage_key,reason,attempts,next_attempt_at,claimed_until,created_at)
                       VALUES(?, 'expired',0,?,NULL,?)
                       ON CONFLICT(storage_key) DO NOTHING""", (storage_key, now, now),
                )
                connection.execute("DELETE FROM upload_capabilities WHERE capability_hash=?", (key,))
                connection.commit()
                expired = True
            else:
                now = self._clock()
                connection.execute(
                    "UPDATE upload_objects SET status='REGISTERING',lease_until=?,updated_at=? WHERE storage_key=? AND status='STAGED'",
                    (now + self._lease, now, storage_key),
                )
                connection.execute("DELETE FROM upload_capabilities WHERE capability_hash=?", (key,))
                connection.commit()
        except Exception:
            if connection.in_transaction:
                connection.rollback()
            raise
        finally:
            connection.close()
        if expired:
            raise CommandError("FORBIDDEN", "upload capability has expired")
        return self._coordinator.restore_persisted_receipt(
            storage_provider=provider, storage_key=storage_key, filename=filename,
            mime_type=mime, size_bytes=size, checksum=checksum,
        )

    def mark_registered(self, receipt: UploadReceipt) -> None:
        if not self._coordinator.receipt_is_trusted(receipt):
            raise CommandError("FORBIDDEN", "server-trusted upload receipt is required")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            cursor = connection.execute(
                """UPDATE upload_objects SET status='REGISTERED',lease_until=NULL,updated_at=?
                   WHERE storage_key=? AND status IN ('REGISTERING','CLEANUP_PENDING')""",
                (self._clock(), receipt.uri_or_storage_key),
            )
            if cursor.rowcount != 1:
                raise CommandError("STATE_CONFLICT", "upload object is not awaiting registration")
            connection.execute("DELETE FROM upload_cleanup_queue WHERE storage_key=?", (receipt.uri_or_storage_key,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def enqueue_cleanup(self, receipt: UploadReceipt, *, reason: str = "registration_failed") -> None:
        if not self._coordinator.receipt_is_trusted(receipt):
            raise CommandError("FORBIDDEN", "server-trusted upload receipt is required")
        if reason not in {"expired", "registration_failed", "reconciliation"}:
            raise ValueError("cleanup reason is invalid")
        now = self._clock()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "UPDATE upload_objects SET status='CLEANUP_PENDING',lease_until=NULL,updated_at=? WHERE storage_key=? AND status<>'REGISTERED'",
                (now, receipt.uri_or_storage_key),
            )
            connection.execute(
                """INSERT INTO upload_cleanup_queue(storage_key,reason,attempts,next_attempt_at,claimed_until,created_at)
                   VALUES(?,?,0,?,NULL,?) ON CONFLICT(storage_key) DO NOTHING""",
                (receipt.uri_or_storage_key, reason, now, now),
            )
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def mark_cleaned(self, receipt: UploadReceipt) -> None:
        if not self._coordinator.receipt_is_trusted(receipt):
            raise CommandError("FORBIDDEN", "server-trusted upload receipt is required")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "UPDATE upload_objects SET status='CLEANED',lease_until=NULL,updated_at=? WHERE storage_key=? AND status<>'REGISTERED'",
                (self._clock(), receipt.uri_or_storage_key),
            )
            connection.execute("DELETE FROM upload_cleanup_queue WHERE storage_key=?", (receipt.uri_or_storage_key,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def queue_expired(self) -> int:
        now = self._clock()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """SELECT storage_key FROM upload_objects
                   WHERE (status='STAGED' AND expires_at<=?)
                      OR (status='REGISTERING' AND lease_until<=?)""", (now, now),
            ).fetchall()
            for (storage_key,) in rows:
                connection.execute(
                    "UPDATE upload_objects SET status='CLEANUP_PENDING',lease_until=NULL,updated_at=? WHERE storage_key=?",
                    (now, storage_key),
                )
                connection.execute("DELETE FROM upload_capabilities WHERE storage_key=?", (storage_key,))
                connection.execute(
                    """INSERT INTO upload_cleanup_queue(storage_key,reason,attempts,next_attempt_at,claimed_until,created_at)
                       VALUES(?, 'expired',0,?,NULL,?) ON CONFLICT(storage_key) DO NOTHING""",
                    (storage_key, now, now),
                )
            connection.commit()
            return len(rows)
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def claim_cleanup(self, *, limit: int = 100, claim_seconds: int = 120):
        if not isinstance(limit, int) or not 1 <= limit <= 1000:
            raise ValueError("cleanup limit must be between 1 and 1000")
        now = self._clock()
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                """SELECT q.storage_key,o.storage_provider,o.filename,o.mime_type,o.size_bytes,o.checksum,q.attempts
                   FROM upload_cleanup_queue q JOIN upload_objects o USING(storage_key)
                   WHERE q.next_attempt_at<=? AND (q.claimed_until IS NULL OR q.claimed_until<=?)
                   ORDER BY q.created_at,q.storage_key LIMIT ?""", (now, now, limit),
            ).fetchall()
            for row in rows:
                connection.execute(
                    "UPDATE upload_cleanup_queue SET claimed_until=?,attempts=attempts+1 WHERE storage_key=?",
                    (now + claim_seconds, row[0]),
                )
            connection.commit()
            return rows
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def retry_cleanup(self, storage_key: str, *, attempts: int) -> None:
        now = self._clock()
        delay = min(3600, 2 ** min(max(attempts, 1), 12))
        connection = self._connect()
        try:
            connection.execute(
                "UPDATE upload_cleanup_queue SET next_attempt_at=?,claimed_until=NULL WHERE storage_key=?",
                (now + delay, storage_key),
            )
        finally:
            connection.close()

    def cleanup_row_to_receipt(self, row) -> UploadReceipt:
        storage_key, provider, filename, mime, size, checksum = row[:6]
        return self._coordinator.restore_persisted_receipt(
            storage_provider=provider, storage_key=storage_key, filename=filename,
            mime_type=mime, size_bytes=size, checksum=checksum,
        )

    def cleanup_succeeded(self, storage_key: str) -> None:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "UPDATE upload_objects SET status='CLEANED',updated_at=? WHERE storage_key=? AND status<>'REGISTERED'",
                (self._clock(), storage_key),
            )
            connection.execute("DELETE FROM upload_cleanup_queue WHERE storage_key=?", (storage_key,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def cleanup_is_registered(self, storage_key: str) -> None:
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(
                "UPDATE upload_objects SET status='REGISTERED',lease_until=NULL,updated_at=? WHERE storage_key=?",
                (self._clock(), storage_key),
            )
            connection.execute("DELETE FROM upload_cleanup_queue WHERE storage_key=?", (storage_key,))
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()


class EvidenceUploadCleanupWorker:
    """Sweeps abandoned uploads and retries cleanup without deleting registered Evidence."""

    def __init__(self, *, store: SQLiteUploadCapabilityStore,
                 coordinator: EvidenceUploadCoordinator,
                 is_referenced: Callable[[str, str], bool]):
        self._store = store
        self._coordinator = coordinator
        self._is_referenced = is_referenced

    def run_once(self, *, limit: int = 100) -> dict[str, int]:
        self._store.queue_expired()
        rows = self._store.claim_cleanup(limit=limit)
        stats = {"claimed": len(rows), "deleted": 0, "retained": 0, "retry": 0}
        for row in rows:
            storage_key = row[0]
            attempts = row[6] + 1
            try:
                if self._is_referenced(row[1], storage_key):
                    self._store.cleanup_is_registered(storage_key)
                    stats["retained"] += 1
                    continue
                receipt = self._store.cleanup_row_to_receipt(row)
                self._coordinator.delete_staged(receipt)
                self._store.cleanup_succeeded(storage_key)
                stats["deleted"] += 1
            except Exception:
                self._store.retry_cleanup(storage_key, attempts=attempts)
                stats["retry"] += 1
        return stats
