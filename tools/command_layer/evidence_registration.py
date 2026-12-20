"""CI-only Evidence metadata registration from a server-trusted staged upload receipt."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Mapping

from .core import (AuthorizationGuard, CommandError, LockCoordinator, LockPlan,\n                   UnitOfWorkAccess, _is_pipeline_authorized_context)
from .evidence_upload import UploadReceipt


@dataclass(frozen=True)
class EvidenceRegistered:
    evidence_id: bytes
    project_id: bytes
    owner_user_id: bytes
    storage_provider: str
    size_bytes: int
    mime_type: str


class EvidenceUploadAuthorizer:
    """Short pre-staging authorization check using the shared ACL evaluator."""

    def __init__(self, *, unit_of_work_factory, authorization_resolver,
                 lock_backend_factory, guard=None):
        if not callable(authorization_resolver) or not callable(lock_backend_factory):
            raise ValueError("authorization and lock backend adapters are required")
        self._uow_factory = unit_of_work_factory
        self._authorization_resolver = authorization_resolver
        self._lock_backend_factory = lock_backend_factory
        self._guard = guard or AuthorizationGuard()
        self._locks = LockCoordinator()

    def __call__(self, actor, project_id):
        with self._uow_factory.begin() as transaction:
            uow = UnitOfWorkAccess(transaction)
            backend = self._lock_backend_factory(uow)
            plan = LockPlan.build([project_id])
            self._locks.acquire_project_anchors(plan, backend)
            facts = self._authorization_resolver(uow, actor, project_id, "evidence.upload")
            self._guard.require(actor, project_id, "evidence.upload", facts,
                                delegation_allowed=False)
            transaction._commit()


class RegisterEvidenceUpload:
    """Register immutable metadata from a receipt created by this upload coordinator.

    The handler runs inside the shared Command Layer transaction. It performs
    metadata INSERT only; object storage I/O has already completed outside it.
    """

    def __init__(self, *, receipt_validator: Callable, id_factory: Callable,
                 clock: Callable | None = None):
        if not all(callable(x) for x in (receipt_validator, id_factory)):
            raise ValueError("receipt validator and ID factory are required")
        self._receipt_validator = receipt_validator
        self._id_factory = id_factory
        self._clock = clock or (lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ"))

    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        if context.delegation_id is not None:
            raise CommandError("FORBIDDEN", "delegated Evidence upload is not permitted")
        if not isinstance(payload, Mapping) or set(payload) != {"upload_receipt"}:
            raise CommandError("INVALID_REQUEST", "only a trusted upload receipt is accepted")
        receipt = payload["upload_receipt"]
        if not isinstance(receipt, UploadReceipt) or not self._receipt_validator(receipt):
            raise CommandError("FORBIDDEN", "server-trusted upload receipt is required")
        if (not isinstance(receipt.checksum, bytes) or len(receipt.checksum) != 32
                or not isinstance(receipt.size_bytes, int) or not 1 <= receipt.size_bytes <= 25 * 1024 * 1024
                or receipt.mime_type not in {"application/pdf", "image/jpeg", "image/png", "image/webp"}
                or not isinstance(receipt.filename, str) or not receipt.filename
                or not isinstance(receipt.uri_or_storage_key, str)
                or not receipt.uri_or_storage_key.startswith("evidence/")
                or "/" in receipt.uri_or_storage_key[len("evidence/"):]
                or len(receipt.uri_or_storage_key) != len("evidence/") + 32
                or any(ch not in "0123456789abcdef" for ch in receipt.uri_or_storage_key[len("evidence/"):])):
            raise CommandError("INVALID_REQUEST", "upload receipt metadata is invalid")

        uow = context.unit_of_work
        # Prevent registering one staged locator more than once in the Project.
        existing = uow.execute(
            """SELECT evidence_id FROM evidence
               WHERE project_id=? AND storage_provider=? AND uri_or_storage_key=?""",
            (context.project_id, receipt.storage_provider, receipt.uri_or_storage_key),
        ).fetchone()
        if existing is not None:
            raise CommandError("STATE_CONFLICT", "staged Evidence object is already registered")

        evidence_id = self._id_factory()
        if not isinstance(evidence_id, bytes) or len(evidence_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        evidence_type = "DOCUMENT" if receipt.mime_type == "application/pdf" else "IMAGE"
        uow.execute(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,filename,mime_type,size_bytes,created_at,checksum)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (evidence_id, context.project_id, context.actor.actor_user_id,
             evidence_type, receipt.storage_provider, receipt.uri_or_storage_key,
             receipt.filename, receipt.mime_type, str(receipt.size_bytes),
             self._clock(), receipt.checksum),
        )
        return EvidenceRegistered(
            evidence_id=evidence_id, project_id=context.project_id,
            owner_user_id=context.actor.actor_user_id,
            storage_provider=receipt.storage_provider, size_bytes=receipt.size_bytes,
            mime_type=receipt.mime_type,
        )


def write_evidence_upload_audit(context, result, *, audit_event_id_factory, clock):
    if not isinstance(result, EvidenceRegistered):
        raise CommandError("INTERNAL_ERROR", "Evidence registration result is invalid")
    workspace = context.unit_of_work.execute(
        "SELECT workspace_id FROM projects WHERE project_id=?", (result.project_id,)
    ).fetchone()
    if workspace is None:
        raise CommandError("NOT_FOUND", "Project was not found")
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,delegation_id)
           VALUES(?,?,?,?, 'EVIDENCE_UPLOADED','Evidence',?,?,'SUCCESS',NULL)""",
        (audit_event_id_factory(), workspace[0], result.project_id,
         context.actor.actor_user_id, result.evidence_id, clock()),
    )
