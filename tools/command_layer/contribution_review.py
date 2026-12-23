"""CI-only VerificationRecord and Acceptance command references.

Both commands run exclusively through the shared CommandDispatcher pipeline.
Each new result is immutable; replacing a current result supersedes it in the
same transaction as the new row and AuditEvent.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Callable

from .core import CommandError, _is_pipeline_authorized_context


@dataclass(frozen=True)
class ReviewRecordCreated:
    record_id: bytes
    project_id: bytes
    contribution_input_id: bytes
    record_kind: str
    result_code: str
    actor_user_id: bytes
    superseded_record_id: bytes | None


def _validate_common(context, payload, allowed_fields):
    if not _is_pipeline_authorized_context(context):
        raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
    if context.delegation_id is not None:
        raise CommandError("FORBIDDEN", "delegated review decisions are not permitted")
    if not isinstance(payload, Mapping) or set(payload) - allowed_fields:
        raise CommandError("INVALID_REQUEST", "payload contains unsupported fields")
    input_id = payload.get("contribution_input_id")
    if not isinstance(input_id, bytes) or len(input_id) != 16:
        raise CommandError("INVALID_REQUEST", "ContributionInput ID is required")
    if context.repositories is None:
        raise CommandError("INTERNAL_ERROR", "Review repository bundle is required")
    row = context.repositories.reviews.get_review_subject(context.project_id, input_id)
    if row is None:
        raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
    if row[3] != "ACTIVE" or row[4] is not None:
        raise CommandError("STATE_CONFLICT", "ContributionInput owner is no longer an active ProjectParticipant")
    if row[2] == context.actor.actor_user_id:
        raise CommandError("FORBIDDEN", "self-review is forbidden")
    if row[5] is not None and (row[6] != row[7] or row[8] != context.project_id):
        raise CommandError(
            "DOMAIN_INVARIANT",
            "ContributionInput Agreement rule must match the Input type and Project",
        )
    return input_id, row[5]

def _create_version(
    context, *, payload, input_id, record_kind, result_code, allowed_codes,
    id_factory, clock, table, id_column, result_column, actor_participant_column,
    actor_user_column, time_column, supersedes_column, audit_action,
    parameters_json=None,
):
    if result_code not in allowed_codes:
        raise CommandError("INVALID_REQUEST", "unsupported review result")
    comment = payload.get("comment")
    if comment is not None and not isinstance(comment, str):
        raise CommandError("INVALID_REQUEST", "comment must be text or null")
    supersedes_id = payload.get("supersedes_record_id")
    if supersedes_id is not None and (not isinstance(supersedes_id, bytes) or len(supersedes_id) != 16):
        raise CommandError("INVALID_REQUEST", "supersedes_record_id must be a 16-byte identifier or null")
    if context.repositories is None:
        raise CommandError("INTERNAL_ERROR", "Review repository bundle is required")
    repo = context.repositories.reviews
    current = repo.list_current_review_ids(record_kind, input_id)
    if supersedes_id is None:
        if current:
            raise CommandError("STATE_CONFLICT", "a current review record already exists; supersede it explicitly")
    else:
        if len(current) != 1 or current[0][0] != supersedes_id:
            raise CommandError("STATE_CONFLICT", "superseded record must be the current record for this Input")
        if repo.supersede_current_review(record_kind, input_id, supersedes_id) != 1:
            raise CommandError("STATE_CONFLICT", "current review record changed")

    record_id = id_factory()
    if not isinstance(record_id, bytes) or len(record_id) != 16:
        raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
    actor_participant = repo.get_active_reviewer_participant(
        context.project_id, context.actor.actor_user_id,
    )
    if actor_participant is None:
        raise CommandError("FORBIDDEN", "active reviewer ProjectParticipant is required")
    record = {
        "id": record_id, "input_id": input_id, "reviewer_participant_id": actor_participant[0],
        "reviewer_user_id": context.actor.actor_user_id, "recorded_at": clock(),
        "comment": comment, "supersedes_id": supersedes_id,
    }
    if record_kind == "VERIFICATION":
        record["result"] = result_code
        repo.create_verification(record)
    else:
        record["decision"] = result_code
        record["parameters_json"] = parameters_json or "{}"
        repo.create_acceptance(record)
    return ReviewRecordCreated(
        record_id=record_id, project_id=context.project_id,
        contribution_input_id=input_id, record_kind=record_kind,
        result_code=result_code, actor_user_id=context.actor.actor_user_id,
        superseded_record_id=supersedes_id,
    )

class CreateVerificationRecord:
    def __init__(self, *, id_factory: Callable[[], bytes], clock: Callable[[], str], parent_visible: Callable):
        if not all(callable(x) for x in (id_factory, clock, parent_visible)):
            raise ValueError("ID factory, clock and parent visibility adapter are required")
        self._id_factory, self._clock, self._parent_visible = id_factory, clock, parent_visible

    def __call__(self, context, payload):
        input_id, _ = _validate_common(
            context, payload, {"contribution_input_id", "result", "comment", "supersedes_record_id"}
        )
        if not self._parent_visible(context, input_id):
            raise CommandError("FORBIDDEN", "ContributionInput is not visible to this reviewer")
        repo = context.repositories.reviews
        facts = repo.get_review_process_facts(context.project_id, input_id)
        if facts is None:
            raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
        if bool(facts[4]) and context.repositories.measurements.get_current_measurement(context.project_id, input_id) is None:
            raise CommandError("DOMAIN_INVARIANT", "required current MeasurementRecord must exist before Verification")
        if payload.get("supersedes_record_id") is not None and repo.list_current_review_ids("ACCEPTANCE", input_id):
            raise CommandError("STATE_CONFLICT", "Verification cannot be revised after an Acceptance decision; use the downstream correction lifecycle")
        return _create_version(
            context, payload=payload, input_id=input_id, record_kind="VERIFICATION",
            result_code=payload.get("result"),
            allowed_codes={"VERIFIED", "NOT_VERIFIED", "NEEDS_CLARIFICATION"},
            id_factory=self._id_factory, clock=self._clock,
            table="verification_records", id_column="verification_record_id",
            result_column="result", actor_participant_column="verified_by_participant_id",
            actor_user_column="verified_by_user_id", time_column="verified_at",
            supersedes_column="supersedes_verification_id",
            audit_action="CONTRIBUTION_INPUT_VERIFIED",
        )


class DecideAcceptance:
    def __init__(self, *, id_factory: Callable[[], bytes], clock: Callable[[], str], parent_visible: Callable):
        if not all(callable(x) for x in (id_factory, clock, parent_visible)):
            raise ValueError("ID factory, clock and parent visibility adapter are required")
        self._id_factory, self._clock, self._parent_visible = id_factory, clock, parent_visible

    def __call__(self, context, payload):
        input_id, rule_id = _validate_common(
            context, payload,
            {"contribution_input_id", "decision", "comment", "supersedes_record_id", "parameters"},
        )
        if not self._parent_visible(context, input_id):
            raise CommandError("FORBIDDEN", "ContributionInput is not visible to this acceptor")
        if rule_id is not None:
            if context.repositories is None:
                raise CommandError("INTERNAL_ERROR", "Review repository bundle is required")
            rule = context.repositories.reviews.get_acceptance_required(rule_id)
            if rule is None:
                raise CommandError("DOMAIN_INVARIANT", "ContributionInput Agreement rule is missing")
            if not bool(rule[0]):
                raise CommandError("DOMAIN_INVARIANT", "Acceptance is not required by the applicable Agreement rule")
        verification = context.repositories.reviews.get_current_verification_result(input_id)
        if verification is None or verification[0] != "VERIFIED":
            raise CommandError("DOMAIN_INVARIANT", "a current VERIFIED VerificationRecord is required before Acceptance")
        if (verification[3] != context.project_id or verification[4] != context.project_id
                or verification[5] != verification[1] or verification[6] != verification[2]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "current Verification actor must belong to the source Input Project and match its recorded user",
            )
        parameters = payload.get("parameters", {})
        if not isinstance(parameters, dict):
            raise CommandError("INVALID_REQUEST", "parameters must be an object")
        try:
            parameters_json = json.dumps(parameters, ensure_ascii=False, sort_keys=True,
                                         separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "parameters must be JSON-compatible") from exc
        return _create_version(
            context, payload=payload, input_id=input_id, record_kind="ACCEPTANCE",
            result_code=payload.get("decision"), allowed_codes={"ACCEPTED", "REJECTED"},
            id_factory=self._id_factory, clock=self._clock,
            table="acceptances", id_column="acceptance_id", result_column="decision",
            actor_participant_column="decided_by_participant_id",
            actor_user_column="decided_by_user_id", time_column="decided_at",
            supersedes_column="supersedes_acceptance_id",
            audit_action="CONTRIBUTION_INPUT_ACCEPTANCE_DECIDED",
            parameters_json=parameters_json,
        )


def write_review_record_audit(context, result, *, audit_event_id_factory, clock):
    if not isinstance(result, ReviewRecordCreated):
        raise CommandError("INTERNAL_ERROR", "review result is invalid")
    if context.repositories is None:
        raise CommandError("INTERNAL_ERROR", "Audit repository bundle is required")
    workspace_id = context.repositories.projects.get_workspace_id(result.project_id)
    action = ("CONTRIBUTION_INPUT_VERIFIED" if result.record_kind == "VERIFICATION"
              else "CONTRIBUTION_INPUT_ACCEPTANCE_DECIDED")
    context.repositories.audit.append_event({
        "id": audit_event_id_factory(), "workspace_id": workspace_id,
        "project_id": result.project_id, "actor_user_id": context.actor.actor_user_id,
        "action_code": action, "object_type": result.record_kind,
        "object_id": result.record_id, "occurred_at": clock(),
        "result": "SUCCESS", "delegation_id": None,
    })
