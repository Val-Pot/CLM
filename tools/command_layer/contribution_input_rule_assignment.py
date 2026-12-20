"""Append-only AgreementContributionRule assignment for SQLite CI reference."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .core import CommandError, _is_pipeline_authorized_context


@dataclass(frozen=True)
class ContributionInputRuleAssigned:
    assignment_id: bytes
    project_id: bytes
    contribution_input_id: bytes
    agreement_contribution_rule_id: bytes
    supersedes_assignment_id: bytes | None


class AssignContributionInputRule:
    """Bind an immutable Input to a published, currently effective Agreement rule.

    Replacements append a new assignment and point to the previous current
    assignment. They are allowed only before downstream processing starts.
    """

    def __init__(self, *, id_factory, clock):
        if not callable(id_factory) or not callable(clock):
            raise ValueError("id_factory and clock are required")
        self._id_factory, self._clock = id_factory, clock

    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        if context.delegation_id is not None:
            raise CommandError("FORBIDDEN", "delegated rule assignment is not permitted")
        allowed = {"contribution_input_id", "agreement_contribution_rule_id",
                   "reason", "supersedes_assignment_id"}
        if not isinstance(payload, Mapping) or set(payload) - allowed:
            raise CommandError("INVALID_REQUEST", "payload contains unsupported fields")
        input_id = payload.get("contribution_input_id")
        rule_id = payload.get("agreement_contribution_rule_id")
        supersedes_id = payload.get("supersedes_assignment_id")
        reason = payload.get("reason")
        if not isinstance(input_id, bytes) or len(input_id) != 16:
            raise CommandError("INVALID_REQUEST", "contribution_input_id must be a 16-byte identifier")
        if not isinstance(rule_id, bytes) or len(rule_id) != 16:
            raise CommandError("INVALID_REQUEST", "agreement_contribution_rule_id must be a 16-byte identifier")
        if supersedes_id is not None and (not isinstance(supersedes_id, bytes) or len(supersedes_id) != 16):
            raise CommandError("INVALID_REQUEST", "supersedes_assignment_id must be a 16-byte identifier or null")
        if not isinstance(reason, str) or not reason.strip() or len(reason.strip()) > 1000:
            raise CommandError("INVALID_REQUEST", "a non-empty assignment reason (max 1000 chars) is required")

        uow = context.unit_of_work
        current = uow.execute(
            """SELECT a.contribution_input_rule_assignment_id
               FROM contribution_input_rule_assignments a
               WHERE a.project_id=? AND a.contribution_input_id=?
                 AND NOT EXISTS (
                   SELECT 1 FROM contribution_input_rule_assignments successor
                   WHERE successor.supersedes_assignment_id=a.contribution_input_rule_assignment_id
                 )""", (context.project_id, input_id),
        ).fetchall()
        if not current and supersedes_id is not None:
            raise CommandError("STATE_CONFLICT", "there is no current rule assignment to replace")
        if current and (supersedes_id is None or len(current) != 1 or current[0][0] != supersedes_id):
            raise CommandError("STATE_CONFLICT", "current rule assignment must be explicitly superseded")
        if not current and supersedes_id is not None:
            raise CommandError("STATE_CONFLICT", "superseded assignment is not current")

        row = uow.execute(
            """SELECT i.project_id,i.contribution_type_id,i.submitted_at,i.status,
                      r.contribution_type_id,av.status,av.valid_from,av.valid_to,
                      a.project_id,a.status
               FROM contribution_inputs i
               JOIN agreement_contribution_rules r
                 ON r.agreement_contribution_rule_id=?
               JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
               JOIN agreements a ON a.agreement_id=av.agreement_id
               WHERE i.contribution_input_id=?""", (rule_id, input_id),
        ).fetchone()
        if row is None or row[0] != context.project_id:
            raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
        if row[8] != context.project_id:
            raise CommandError("DOMAIN_INVARIANT", "Agreement rule belongs to another Project")
        if row[1] != row[4]:
            raise CommandError("DOMAIN_INVARIANT", "Agreement rule ContributionType does not match the Input")
        if row[5] != "ACTIVE" or row[9] != "ACTIVE":
            raise CommandError("DOMAIN_INVARIANT", "only a published active AgreementVersion and Agreement can be assigned")
        today = self._clock()[:10]
        if row[6] > today or (row[7] is not None and row[7] < today):
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion is not effective at assignment time")
        if row[3] not in ("SUBMITTED", "IN_REVIEW", "VERIFIED", "ACCEPTED"):
            raise CommandError("STATE_CONFLICT", "ContributionInput is not eligible for rule assignment")

        profile = uow.execute(
            """SELECT ppv.profile_code
               FROM contribution_input_profile_assignments pia
               JOIN project_process_profile_versions ppv
                 ON ppv.project_process_profile_version_id=pia.project_process_profile_version_id
               WHERE pia.project_id=? AND pia.contribution_input_id=?
                 AND pia.valid_from<=? AND (pia.valid_to IS NULL OR pia.valid_to>?)
               ORDER BY pia.valid_from DESC LIMIT 1""",
            (context.project_id, input_id, row[2], row[2]),
        ).fetchone()
        flags = uow.execute(
            """SELECT r.measurement_required,r.valuation_required
               FROM agreement_contribution_rules r WHERE r.agreement_contribution_rule_id=?""",
            (rule_id,),
        ).fetchone()
        if profile is None:
            raise CommandError("DOMAIN_INVARIANT", "historical process profile assignment is missing")
        if flags[0] and profile[0] == "BASIC":
            raise CommandError("DOMAIN_INVARIANT", "BASIC profile cannot apply a measurement-required rule")
        if flags[1] and profile[0] != "FULL":
            raise CommandError("DOMAIN_INVARIANT", "valuation-required rule requires FULL profile")

        if supersedes_id is not None:
            downstream = uow.execute(
                """SELECT
                   EXISTS(SELECT 1 FROM measurement_records WHERE contribution_input_id=?)
                   OR EXISTS(SELECT 1 FROM verification_records WHERE contribution_input_id=?)
                   OR EXISTS(SELECT 1 FROM acceptances WHERE contribution_input_id=?)
                   OR EXISTS(SELECT 1 FROM contribution_sources WHERE contribution_input_id=?)""",
                (input_id, input_id, input_id, input_id),
            ).fetchone()[0]
            if downstream:
                raise CommandError("STATE_CONFLICT", "rule assignment cannot be replaced after downstream processing starts")

        assignment_id = self._id_factory()
        if not isinstance(assignment_id, bytes) or len(assignment_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        uow.execute(
            """INSERT INTO contribution_input_rule_assignments
               (contribution_input_rule_assignment_id,project_id,contribution_input_id,
                agreement_contribution_rule_id,supersedes_assignment_id,assigned_by_user_id,
                assigned_at,reason)
               VALUES(?,?,?,?,?,?,?,?)""",
            (assignment_id, context.project_id, input_id, rule_id, supersedes_id,
             context.actor.actor_user_id, self._clock(), reason.strip()),
        )
        return ContributionInputRuleAssigned(
            assignment_id, context.project_id, input_id, rule_id, supersedes_id,
        )


def write_contribution_input_rule_assignment_audit(
    context, result, *, audit_event_id_factory, clock,
):
    if not _is_pipeline_authorized_context(context):
        raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
    if not isinstance(result, ContributionInputRuleAssigned):
        raise CommandError("INVALID_REQUEST", "rule assignment result is required")
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,delegation_id,context_reference)
           SELECT ?,workspace_id,?,?,'CONTRIBUTION_INPUT_RULE_ASSIGNED',
                  'ContributionInput',?,?,'SUCCESS',NULL,?
           FROM projects WHERE project_id=?""",
        (audit_event_id_factory(), context.project_id, context.actor.actor_user_id,
         result.contribution_input_id, clock(),
         result.assignment_id.hex(), context.project_id),
    )
