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

        uow = context.unit_of_work
        parent = uow.execute(
            """SELECT pp.user_id,pp.status,pp.left_at
               FROM contribution_inputs ci
               JOIN project_participants pp
                 ON pp.project_id=ci.project_id
                AND pp.project_participant_id=ci.project_participant_id
               WHERE ci.project_id=? AND ci.contribution_input_id=?""",
            (context.project_id, input_id),
        ).fetchone()
        if parent is None:
            raise CommandError("NOT_FOUND", "ContributionInput was not found")
        if parent[0] != context.actor.actor_user_id or parent[1] != "ACTIVE" or parent[2] is not None:
            raise CommandError("FORBIDDEN", "active own ContributionInput is required")

        evidence = uow.execute(
            """SELECT owner_user_id FROM evidence
               WHERE project_id=? AND evidence_id=?""",
            (context.project_id, evidence_id),
        ).fetchone()
        if evidence is None:
            raise CommandError("NOT_FOUND", "Evidence was not found in this Project")
        if evidence[0] != context.actor.actor_user_id:
            raise CommandError("FORBIDDEN", "own Evidence is required")

        existing = uow.execute(
            """SELECT 1 FROM contribution_input_evidence
               WHERE contribution_input_id=? AND evidence_id=?""",
            (input_id, evidence_id),
        ).fetchone()
        if existing is not None:
            raise CommandError("STATE_CONFLICT", "Evidence is already attached to this Input")

        link_id = self._id_factory()
        if not isinstance(link_id, bytes) or len(link_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        uow.execute(
            """INSERT INTO contribution_input_evidence
               (contribution_input_evidence_id,project_id,contribution_input_id,
                evidence_id,relation_description)
               VALUES(?,?,?,?,?)""",
            (link_id, context.project_id, input_id, evidence_id, relation),
        )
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
    workspace = context.unit_of_work.execute(
        "SELECT workspace_id FROM projects WHERE project_id=?",
        (result.project_id,),
    ).fetchone()
    if workspace is None:
        raise CommandError("NOT_FOUND", "Project was not found")
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,delegation_id)
           VALUES(?,?,?,?, 'EVIDENCE_ATTACHED_TO_OWN_INPUT',
                  'ContributionInputEvidence',?,?,'SUCCESS',NULL)""",
        (
            audit_event_id_factory(), workspace[0], result.project_id,
            context.actor.actor_user_id, result.contribution_input_evidence_id, clock(),
        ),
    )
