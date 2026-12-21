"""CI-only MeasurementRecord/Evidence attachment and binary-access policy boundaries."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Callable, Protocol

from .core import CommandError, _is_pipeline_authorized_context


@dataclass(frozen=True)
class MeasurementEvidenceAttached:
    measurement_evidence_id: bytes
    project_id: bytes
    measurement_record_id: bytes
    evidence_id: bytes
    actor_user_id: bytes


class AttachEvidenceToMeasurement:
    """Attach same-Project Evidence after separate parent visibility and mutability checks."""

    def __init__(self, *, id_factory: Callable[[], bytes],
                 parent_visible: Callable, measurement_attachable: Callable):
        if not all(callable(x) for x in (id_factory, parent_visible, measurement_attachable)):
            raise ValueError("ID, parent visibility and measurement state adapters are required")
        self._id_factory = id_factory
        self._parent_visible = parent_visible
        self._measurement_attachable = measurement_attachable

    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        if context.delegation_id is not None:
            raise CommandError("FORBIDDEN", "delegated Measurement Evidence attachment is not permitted")
        if not isinstance(payload, Mapping):
            raise CommandError("INVALID_REQUEST", "payload must be an object")
        if set(payload) - {"measurement_record_id", "evidence_id", "relation_description"}:
            raise CommandError("INVALID_REQUEST", "payload contains unsupported fields")
        measurement_id, evidence_id = payload.get("measurement_record_id"), payload.get("evidence_id")
        relation = payload.get("relation_description")
        if not isinstance(measurement_id, bytes) or len(measurement_id) != 16:
            raise CommandError("INVALID_REQUEST", "MeasurementRecord ID is required")
        if not isinstance(evidence_id, bytes) or len(evidence_id) != 16:
            raise CommandError("INVALID_REQUEST", "Evidence ID is required")
        if relation is not None and not isinstance(relation, str):
            raise CommandError("INVALID_REQUEST", "relation_description must be text or null")

        repositories = context.repositories
        if repositories is None:
            raise CommandError("INTERNAL_ERROR", "Measurement and Evidence repositories are required")
        parent = repositories.measurements.get_measurement_in_project(context.project_id, measurement_id)
        if parent is None:
            raise CommandError("NOT_FOUND", "MeasurementRecord was not found in this Project")
        if not self._parent_visible(context, measurement_id):
            raise CommandError("FORBIDDEN", "parent MeasurementRecord is not visible")
        if not self._measurement_attachable(context, measurement_id):
            raise CommandError("STATE_CONFLICT", "MeasurementRecord Evidence set is immutable")

        evidence = repositories.evidence.get_evidence_in_project(context.project_id, evidence_id)
        if evidence is None:
            raise CommandError("NOT_FOUND", "Evidence was not found in this Project")
        if repositories.evidence.has_measurement_attachment(measurement_id, evidence_id):
            raise CommandError("STATE_CONFLICT", "Evidence is already attached to this MeasurementRecord")

        link_id = self._id_factory()
        if not isinstance(link_id, bytes) or len(link_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        repositories.evidence.attach_to_measurement({
            "id": link_id, "project_id": context.project_id,
            "measurement_id": measurement_id, "evidence_id": evidence_id,
            "relation_description": relation,
        })
        return MeasurementEvidenceAttached(
            measurement_evidence_id=link_id, project_id=context.project_id,
            measurement_record_id=measurement_id, evidence_id=evidence_id,
            actor_user_id=context.actor.actor_user_id,
        )


def write_measurement_evidence_attach_audit(context, result, *, audit_event_id_factory, clock):
    if not isinstance(result, MeasurementEvidenceAttached):
        raise CommandError("INTERNAL_ERROR", "Measurement Evidence attachment result is invalid")
    repositories = context.repositories
    if repositories is None:
        raise CommandError("INTERNAL_ERROR", "Evidence repository bundle is required")
    workspace_id = repositories.projects.get_workspace_id(result.project_id)
    repositories.audit.append_event({
        "id": audit_event_id_factory(), "workspace_id": workspace_id,
        "project_id": result.project_id, "actor_user_id": context.actor.actor_user_id,
        "action_code": "EVIDENCE_ATTACHED_TO_MEASUREMENT",
        "object_type": "MeasurementEvidence", "object_id": result.measurement_evidence_id,
        "occurred_at": clock(), "result": "SUCCESS", "delegation_id": None,
    })


class ShortLivedEvidenceAccessProvider(Protocol):
    """Provider adapter; must issue a short-lived, read-only capability for one object."""
    def issue_short_lived_access(self, storage_provider: str, storage_key: str,
                                 ttl_seconds: int) -> str: ...


@dataclass(frozen=True)
class EvidenceAccessGrant:
    """Opaque provider-issued access descriptor; never persist or expose storage key."""
    access_uri: str
    expires_in_seconds: int


class EvidenceContentAccess:
    """Re-authorize evidence.view and parent visibility on every binary access request."""

    def __init__(self, *, provider: ShortLivedEvidenceAccessProvider,
                 authorize_evidence_view: Callable, parent_visible: Callable,
                 ttl_seconds: int = 120):
        if not all(callable(x) for x in (authorize_evidence_view, parent_visible)):
            raise ValueError("Evidence ACL and parent visibility adapters are required")
        if not isinstance(ttl_seconds, int) or not 1 <= ttl_seconds <= 300:
            raise ValueError("short-lived access TTL must be between 1 and 300 seconds")
        self._provider, self._authorize = provider, authorize_evidence_view
        self._parent_visible, self._ttl = parent_visible, ttl_seconds

    def issue(self, *, context, parent_kind: str, parent_id: bytes, evidence_id: bytes):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        if parent_kind not in {"CONTRIBUTION_INPUT", "MEASUREMENT_RECORD"}:
            raise CommandError("INVALID_REQUEST", "supported Evidence parent is required")
        if any(not isinstance(x, bytes) or len(x) != 16 for x in (parent_id, evidence_id)):
            raise CommandError("INVALID_REQUEST", "parent and Evidence IDs are required")
        if context.delegation_id is not None:
            raise CommandError("FORBIDDEN", "delegated binary Evidence access is not permitted")

        repositories = context.repositories
        if repositories is None:
            raise CommandError("INTERNAL_ERROR", "Evidence repository bundle is required")
        row = repositories.evidence.get_attached_storage_locator(
            context.project_id, parent_kind, parent_id, evidence_id,
        )
        if row is None:
            raise CommandError("NOT_FOUND", "Evidence is not attached to the requested parent")
        if not self._parent_visible(context, parent_kind, parent_id):
            raise CommandError("FORBIDDEN", "Evidence parent is not visible")
        self._authorize(context, evidence_id)  # exact evidence.view grant, every request
        access_uri = self._provider.issue_short_lived_access(row[0], row[1], self._ttl)
        if not isinstance(access_uri, str) or not access_uri:
            raise CommandError("INTERNAL_ERROR", "provider returned an invalid access descriptor")
        return EvidenceAccessGrant(access_uri=access_uri, expires_in_seconds=self._ttl)
