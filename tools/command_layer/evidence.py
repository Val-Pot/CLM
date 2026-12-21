"""CI-only Evidence attachment reference; no upload or content delivery implementation."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .core import CommandError, _is_pipeline_authorized_context


@dataclass(frozen=True)
class EvidenceAttached:
    contribution_input_evidence_id: bytes
    project_id: bytes
    contribution_input_id: bytes
    evidence_id: bytes
    actor_user_id: bytes


class AttachEvidenceToOwnInput:
    """Attach Actor-owned Evidence to Actor-owned ContributionInput in one Project."""

    def __init__(self, *, id_factory):
        if not callable(id_factory):
            raise ValueError("id_factory is required")
        self._id_factory = id_factory

    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        if context.delegation_id is not None:
            raise CommandError("FORBIDDEN", "delegated Evidence attachment is not permitted")
        if not isinstance(payload, Mapping):
            raise CommandError("INVALID_REQUEST", "payload must be an object")
        if set(payload) - {"contribution_input_id", "evidence_id", "relation_description"}:
            raise CommandError("INVALID_REQUEST", "payload contains unsupported fields")

        input_id = payload.get("contribution_input_id")
        evidence_id = payload.get("evidence_id")
        relation = payload.get("relation_description")
        if not isinstance(input_id, bytes) or len(input_id) != 16:
            raise CommandError("INVALID_REQUEST", "ContributionInput ID is required")
        if not isinstance(evidence_id, bytes) or len(evidence_id) != 16:
            raise CommandError("INVALID_REQUEST", "Evidence ID is required")
        if relation is not None and not isinstance(relation, str):
            raise CommandError("INVALID_REQUEST", "relation_description must be text or null")

        repositories = context.repositories
        if repositories is None:
            raise CommandError("INTERNAL_ERROR", "Evidence repository bundle is required")
        parent = repositories.contribution_inputs.get_own_input_owner(context.project_id, input_id)
        if parent is None:
            raise CommandError("NOT_FOUND", "ContributionInput was not found")
        if parent[0] != context.actor.actor_user_id or parent[1] != "ACTIVE" or parent[2] is not None:
            raise CommandError("FORBIDDEN", "active own ContributionInput is required")

        evidence = repositories.evidence.get_evidence_in_project(context.project_id, evidence_id)
        if evidence is None:
            raise CommandError("NOT_FOUND", "Evidence was not found in this Project")
        if evidence[2] != context.actor.actor_user_id:
            raise CommandError("FORBIDDEN", "own Evidence is required")

        if repositories.evidence.has_input_attachment(input_id, evidence_id):
            raise CommandError("STATE_CONFLICT", "Evidence is already attached to this Input")

        link_id = self._id_factory()
        if not isinstance(link_id, bytes) or len(link_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        repositories.evidence.attach_to_contribution_input({
            "id": link_id, "project_id": context.project_id,
            "input_id": input_id, "evidence_id": evidence_id,
            "relation_description": relation,
        })
        return EvidenceAttached(
            contribution_input_evidence_id=link_id,
            project_id=context.project_id,
            contribution_input_id=input_id,
            evidence_id=evidence_id,
            actor_user_id=context.actor.actor_user_id,
        )


def write_evidence_attach_audit(context, result, *, audit_event_id_factory, clock):
    if not isinstance(result, EvidenceAttached):
        raise CommandError("INTERNAL_ERROR", "Evidence attachment result is invalid")
    repositories = context.repositories
    if repositories is None:
        raise CommandError("INTERNAL_ERROR", "Evidence repository bundle is required")
    workspace_id = repositories.projects.get_workspace_id(result.project_id)
    repositories.audit.append_event({
        "id": audit_event_id_factory(), "workspace_id": workspace_id,
        "project_id": result.project_id, "actor_user_id": context.actor.actor_user_id,
        "action_code": "EVIDENCE_ATTACHED_TO_OWN_INPUT",
        "object_type": "ContributionInputEvidence",
        "object_id": result.contribution_input_evidence_id,
        "occurred_at": clock(), "result": "SUCCESS", "delegation_id": None,
    })
