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
    row = context.unit_of_work.execute(
        """SELECT ci.project_id, ci.project_participant_id, pp.user_id,
                  pp.status, pp.left_at,
                  COALESCE(ci.agreement_contribution_rule_id,(
                    SELECT ra.agreement_contribution_rule_id
                    FROM contribution_input_rule_assignments ra
                    WHERE ra.project_id=ci.project_id
                      AND ra.contribution_input_id=ci.contribution_input_id
                      AND NOT EXISTS (
                        SELECT 1 FROM contribution_input_rule_assignments nx
                        WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                      )
                    LIMIT 1
                  ))
           FROM contribution_inputs ci
           JOIN project_participants pp
             ON pp.project_id=ci.project_id
            AND pp.project_participant_id=ci.project_participant_id
           WHERE ci.project_id=? AND ci.contribution_input_id=?""",
        (context.project_id, input_id),
    ).fetchone()
    if row is None:
        raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
    if row[3] != "ACTIVE" or row[4] is not None:
        raise CommandError("STATE_CONFLICT", "ContributionInput owner is no longer an active ProjectParticipant")
    if row[2] == context.actor.actor_user_id:
        raise CommandError("FORBIDDEN", "self-review is forbidden")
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

    uow = context.unit_of_work
    current = uow.execute(
        f"SELECT {id_column} FROM {table} WHERE contribution_input_id=? AND record_status='CURRENT'",
        (input_id,),
    ).fetchall()
    if supersedes_id is None:
        if current:
            raise CommandError("STATE_CONFLICT", "a current review record already exists; supersede it explicitly")
    else:
        if len(current) != 1 or current[0][0] != supersedes_id:
            raise CommandError("STATE_CONFLICT", "superseded record must be the current record for this Input")
        changed = uow.execute(
            f"UPDATE {table} SET record_status='SUPERSEDED' WHERE {id_column}=? AND contribution_input_id=? AND record_status='CURRENT'",
            (supersedes_id, input_id),
        ).rowcount
        if changed != 1:
            raise CommandError("STATE_CONFLICT", "current review record changed")

    record_id = id_factory()
    if not isinstance(record_id, bytes) or len(record_id) != 16:
        raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
    actor_participant = uow.execute(
        """SELECT project_participant_id FROM project_participants
           WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL
           ORDER BY joined_at DESC LIMIT 1""",
        (context.project_id, context.actor.actor_user_id),
    ).fetchone()
    if actor_participant is None:
        raise CommandError("FORBIDDEN", "active reviewer ProjectParticipant is required")

    if record_kind == "VERIFICATION":
        uow.execute(
            """INSERT INTO verification_records
               (verification_record_id,contribution_input_id,result,record_status,
                verified_by_participant_id,verified_by_user_id,verified_at,comment,
                supersedes_verification_id)
               VALUES(?,?,?,'CURRENT',?,?,?,?,?)""",
            (record_id, input_id, result_code, actor_participant[0],
             context.actor.actor_user_id, clock(), comment, supersedes_id),
        )
    else:
        uow.execute(
            """INSERT INTO acceptances
               (acceptance_id,contribution_input_id,decision,record_status,
                decided_by_participant_id,decided_by_user_id,decided_at,comment,
                supersedes_acceptance_id,parameters_json)
               VALUES(?,?,?,'CURRENT',?,?,?,?,?,?)""",
            (record_id, input_id, result_code, actor_participant[0],
             context.actor.actor_user_id, clock(), comment, supersedes_id,
             parameters_json or "{}"),
        )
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
            rule = context.unit_of_work.execute(
                "SELECT acceptance_required FROM agreement_contribution_rules WHERE agreement_contribution_rule_id=?",
                (rule_id,),
            ).fetchone()
            if rule is None:
                raise CommandError("DOMAIN_INVARIANT", "ContributionInput Agreement rule is missing")
            if not bool(rule[0]):
                raise CommandError("DOMAIN_INVARIANT", "Acceptance is not required by the applicable Agreement rule")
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
    workspace = context.unit_of_work.execute(
        "SELECT workspace_id FROM projects WHERE project_id=?", (result.project_id,)
    ).fetchone()
    if workspace is None:
        raise CommandError("NOT_FOUND", "Project was not found")
    action = ("CONTRIBUTION_INPUT_VERIFIED" if result.record_kind == "VERIFICATION"
              else "CONTRIBUTION_INPUT_ACCEPTANCE_DECIDED")
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,delegation_id)
           VALUES(?,?,?,?,?,?,?,?,'SUCCESS',NULL)""",
        (audit_event_id_factory(), workspace[0], result.project_id,
         context.actor.actor_user_id, action, result.record_kind,
         result.record_id, clock()),
    )
