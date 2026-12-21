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

        repositories = context.repositories
        if repositories is None:
            raise CommandError("INTERNAL_ERROR", "ContributionInput repository bundle is required")
        repo = repositories.contribution_inputs
        current = repo.list_current_rule_assignments(context.project_id, input_id)
        if not current and supersedes_id is not None:
            raise CommandError("STATE_CONFLICT", "there is no current rule assignment to replace")
        if current and (supersedes_id is None or len(current) != 1 or current[0][0] != supersedes_id):
            raise CommandError("STATE_CONFLICT", "current rule assignment must be explicitly superseded")
        if not current and supersedes_id is not None:
            raise CommandError("STATE_CONFLICT", "superseded assignment is not current")

        row = repo.get_rule_assignment_context(context.project_id, input_id, rule_id)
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

        profile = repo.get_profile_code_at_submission(context.project_id, input_id, row[2])
        flags = repo.get_rule_assignment_flags(rule_id)
        if profile is None:
            raise CommandError("DOMAIN_INVARIANT", "historical process profile assignment is missing")
        if flags[0] and profile[0] == "BASIC":
            raise CommandError("DOMAIN_INVARIANT", "BASIC profile cannot apply a measurement-required rule")
        if flags[1] and profile[0] != "FULL":
            raise CommandError("DOMAIN_INVARIANT", "valuation-required rule requires FULL profile")

        if supersedes_id is not None:
            if repo.has_rule_assignment_downstream(input_id):
                raise CommandError("STATE_CONFLICT", "rule assignment cannot be replaced after downstream processing starts")

        assignment_id = self._id_factory()
        if not isinstance(assignment_id, bytes) or len(assignment_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        repo.create_rule_assignment({
            "id": assignment_id, "project_id": context.project_id,
            "input_id": input_id, "rule_id": rule_id,
            "supersedes_id": supersedes_id,
            "assigned_by_user_id": context.actor.actor_user_id,
            "assigned_at": self._clock(), "reason": reason.strip(),
        })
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
    repositories = context.repositories
    if repositories is None:
        raise CommandError("INTERNAL_ERROR", "ContributionInput repository bundle is required")
    workspace_id = repositories.projects.get_workspace_id(result.project_id)
    repositories.audit.append_event({
        "id": audit_event_id_factory(), "workspace_id": workspace_id,
        "project_id": result.project_id, "actor_user_id": context.actor.actor_user_id,
        "action_code": "CONTRIBUTION_INPUT_RULE_ASSIGNED",
        "object_type": "ContributionInput", "object_id": result.contribution_input_id,
        "occurred_at": clock(), "result": "SUCCESS", "delegation_id": None,
        "context_reference": result.assignment_id.hex(),
    })
