"""CI-only ContributionInput command reference; not production runtime code."""
from collections.abc import Mapping
from dataclasses import dataclass
import json
from decimal import Decimal, InvalidOperation

try:
    from .core import CommandError, UnitOfWorkRepository, _is_pipeline_authorized_context
except ImportError:
    from core import CommandError, UnitOfWorkRepository, _is_pipeline_authorized_context
@dataclass(frozen=True)
class ContributionInputCreated:
    contribution_input_id: bytes
    project_id: bytes
    project_participant_id: bytes
    submitted_by_user_id: bytes


class ContributionInputRepository(UnitOfWorkRepository):
    def create(self, *, contribution_input_id, project_id, project_participant_id,
               contribution_type_id, input_kind, description, occurred_at,
               submitted_at, submitted_by_user_id, parameters_json):
        self.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id, project_id, project_participant_id,
                agreement_contribution_rule_id, contribution_type_id, input_kind,
                description, occurred_at, submitted_at, submitted_by_user_id,
                status, parameters_json)
               VALUES (?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, 'SUBMITTED', ?)""",
            (contribution_input_id, project_id, project_participant_id,
             contribution_type_id, input_kind, description, occurred_at,
             submitted_at, submitted_by_user_id, parameters_json),
        )

    def create_values(self, *, contribution_input_id, values):
        for value_id, value, unit, value_role, currency_code in values:
            self.execute(
                """INSERT INTO contribution_input_values
                   (contribution_input_value_id,contribution_input_id,value,
                    unit,value_role,currency_code)
                   VALUES(?,?,?,?,?,?)""",
                (value_id, contribution_input_id, value, unit, value_role, currency_code),
            )


class CreateContributionInputForOther:
    """Register an immutable ContributionInput for another active participant.

    The handler trusts only the pipeline-issued context and a server-owned
    target participant resolver. Payload fields never select actor, permission,
    Project, submitter, or Delegation.
    """

    def __init__(self, *, id_factory, clock):
        if not callable(id_factory) or not callable(clock):
            raise ValueError("id_factory and clock are required")
        self._id_factory = id_factory
        self._clock = clock

    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        if not isinstance(payload, Mapping):
            raise CommandError("INVALID_REQUEST", "payload must be an object")
        allowed = {
            "project_participant_id", "contribution_type_id", "input_kind",
            "description", "occurred_at", "parameters", "values",
        }
        if set(payload) - allowed:
            raise CommandError("INVALID_REQUEST", "payload contains unsupported fields")
        target_id = payload.get("project_participant_id")
        contribution_type_id = payload.get("contribution_type_id")
        if not isinstance(target_id, bytes) or len(target_id) != 16:
            raise CommandError("INVALID_REQUEST", "target ProjectParticipant ID is required")
        if not isinstance(contribution_type_id, bytes) or len(contribution_type_id) != 16:
            raise CommandError("INVALID_REQUEST", "ContributionType ID is required")
        input_kind = payload.get("input_kind")
        if not isinstance(input_kind, str) or not input_kind.strip() or len(input_kind) > 64:
            raise CommandError("INVALID_REQUEST", "input_kind is required and must be at most 64 characters")
        description = payload.get("description")
        if description is not None and not isinstance(description, str):
            raise CommandError("INVALID_REQUEST", "description must be text")
        occurred_at = payload.get("occurred_at")
        if occurred_at is not None and not isinstance(occurred_at, str):
            raise CommandError("INVALID_REQUEST", "occurred_at must be a canonical UTC timestamp")
        parameters = payload.get("parameters", {})
        if not isinstance(parameters, dict):
            raise CommandError("INVALID_REQUEST", "parameters must be an object")
        try:
            parameters_json = json.dumps(
                parameters, ensure_ascii=False, sort_keys=True,
                separators=(",", ":"), allow_nan=False,
            )
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "parameters must be JSON-compatible") from exc

        raw_values = payload.get("values", [])
        if not isinstance(raw_values, list):
            raise CommandError("INVALID_REQUEST", "values must be an array")
        if len(raw_values) > 100:
            raise CommandError("INVALID_REQUEST", "values contains too many entries")
        parsed_values = []
        for item in raw_values:
            if not isinstance(item, dict) or set(item) != {
                "value", "value_role", "unit", "currency_code"
            }:
                raise CommandError("INVALID_REQUEST", "each value must contain exactly value, value_role, unit and currency_code")
            raw_value = item["value"]
            value_role = item["value_role"]
            unit = item["unit"]
            currency_code = item["currency_code"]
            if not isinstance(raw_value, str):
                raise CommandError("INVALID_REQUEST", "InputValue.value must be a decimal string")
            try:
                decimal_value = Decimal(raw_value)
            except (InvalidOperation, ValueError) as exc:
                raise CommandError("INVALID_REQUEST", "InputValue.value must be a valid decimal string") from exc
            if not decimal_value.is_finite():
                raise CommandError("INVALID_REQUEST", "InputValue.value must be finite")
            if not isinstance(value_role, str) or not value_role:
                raise CommandError("INVALID_REQUEST", "InputValue.value_role is required")
            if (unit is None) == (currency_code is None):
                raise CommandError("INVALID_REQUEST", "exactly one of unit and currency_code is required")
            if unit is not None and not isinstance(unit, str):
                raise CommandError("INVALID_REQUEST", "InputValue.unit must be text or null")
            if currency_code is not None and not isinstance(currency_code, str):
                raise CommandError("INVALID_REQUEST", "InputValue.currency_code must be text or null")
            parsed_values.append((raw_value, unit, value_role, currency_code))

        uow = context.unit_of_work
        target = uow.execute(
            """SELECT project_participant_id FROM project_participants
               WHERE project_id=? AND project_participant_id=?
                 AND status='ACTIVE' AND left_at IS NULL""",
            (context.project_id, target_id),
        ).fetchone()
        if target is None:
            raise CommandError("NOT_FOUND", "active target ProjectParticipant was not found")
        contribution_type = uow.execute(
            "SELECT contribution_type_id FROM contribution_types WHERE contribution_type_id=? AND status='ACTIVE'",
            (contribution_type_id,),
        ).fetchone()
        if contribution_type is None:
            raise CommandError("DOMAIN_INVARIANT", "active ContributionType is required")
        workspace = uow.execute(
            "SELECT workspace_id FROM projects WHERE project_id=?",
            (context.project_id,),
        ).fetchone()
        if workspace is None:
            raise CommandError("NOT_FOUND", "Project was not found")
        submitted_at = self._clock()
        profile_version = uow.execute(
            """SELECT project_process_profile_version_id
               FROM project_process_profile_versions
               WHERE project_id=? AND valid_from<=?
               ORDER BY valid_from DESC, version_no DESC
               LIMIT 1""",
            (context.project_id, submitted_at),
        ).fetchone()
        if profile_version is None:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "an effective ProjectProcessProfileVersion is required",
            )
        validated_values = []
        for raw_value, unit, value_role, currency_code in parsed_values:
            role = uow.execute(
                "SELECT dimension_kind FROM value_roles WHERE value_role=?",
                (value_role,),
            ).fetchone()
            dimension_code = unit if unit is not None else currency_code
            unit_row = uow.execute(
                "SELECT dimension_kind,is_currency FROM unit_codes WHERE unit_code=?",
                (dimension_code,),
            ).fetchone()
            if role is None or unit_row is None or role[0] != unit_row[0]:
                raise CommandError("DOMAIN_INVARIANT", "InputValue role and unit/currency are incompatible")
            if (role[0] == "CURRENCY") != (currency_code is not None) or bool(unit_row[1]) != (currency_code is not None):
                raise CommandError("DOMAIN_INVARIANT", "InputValue currency representation is incompatible with its role")
            validated_values.append((raw_value, unit, value_role, currency_code))

        contribution_input_id = self._id_factory()
        assignment_id = self._id_factory()
        value_ids = [self._id_factory() for _ in validated_values]
        identifiers = [contribution_input_id, assignment_id, *value_ids]
        if any(not isinstance(identifier, bytes) or len(identifier) != 16 for identifier in identifiers):
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        ContributionInputRepository(uow).create(
            contribution_input_id=contribution_input_id,
            project_id=context.project_id,
            project_participant_id=target_id,
            contribution_type_id=contribution_type_id,
            input_kind=input_kind.strip(),
            description=description,
            occurred_at=occurred_at,
            submitted_at=submitted_at,
            submitted_by_user_id=context.actor.actor_user_id,
            parameters_json=parameters_json,
        )
        uow.execute(
            """INSERT INTO contribution_input_profile_assignments
               (contribution_input_profile_assignment_id,project_id,
                contribution_input_id,project_process_profile_version_id,
                valid_from,valid_to,assigned_by_user_id,reason)
               VALUES(?,?,?,?,?,NULL,?,?)""",
            (
                assignment_id,
                context.project_id,
                contribution_input_id,
                profile_version[0],
                submitted_at,
                context.actor.actor_user_id,
                "Initial profile assignment at ContributionInput creation",
            ),
        )
        ContributionInputRepository(uow).create_values(
            contribution_input_id=contribution_input_id,
            values=[
                (value_id, value, unit, value_role, currency_code)
                for value_id, (value, unit, value_role, currency_code)
                in zip(value_ids, validated_values)
            ],
        )
        result = ContributionInputCreated(
            contribution_input_id=contribution_input_id,
            project_id=context.project_id,
            project_participant_id=target_id,
            submitted_by_user_id=context.actor.actor_user_id,
        )
        return result


class CreateContributionInputForSelf:
    """Register an immutable ContributionInput for the trusted Actor's own participation."""

    def __init__(self, *, id_factory, clock):
        self._shared_creator = CreateContributionInputForOther(
            id_factory=id_factory, clock=clock,
        )

    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        if not isinstance(payload, Mapping):
            raise CommandError("INVALID_REQUEST", "payload must be an object")
        if "project_participant_id" in payload:
            raise CommandError(
                "INVALID_REQUEST",
                "own ContributionInput cannot select another ProjectParticipant",
            )
        participant = context.unit_of_work.execute(
            """SELECT project_participant_id FROM project_participants
               WHERE project_id=? AND user_id=?
                 AND status='ACTIVE' AND left_at IS NULL""",
            (context.project_id, context.actor.actor_user_id),
        ).fetchone()
        if participant is None:
            raise CommandError("FORBIDDEN", "active own ProjectParticipant is required")
        own_payload = dict(payload)
        own_payload["project_participant_id"] = participant[0]
        return self._shared_creator(context, own_payload)


def write_contribution_input_audit(context, result, *, audit_event_id_factory, clock):
    """Append the success AuditEvent in the same command transaction."""
    if not _is_pipeline_authorized_context(context):
        raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
    if not isinstance(result, ContributionInputCreated):
        raise CommandError("INVALID_REQUEST", "ContributionInput result is required")
    workspace = context.unit_of_work.execute(
        "SELECT workspace_id FROM projects WHERE project_id=?",
        (context.project_id,),
    ).fetchone()
    if workspace is None:
        raise CommandError("NOT_FOUND", "Project was not found")
    action_code = (
        "CONTRIBUTION_INPUT_CREATED_FOR_OTHER"
        if context.delegation_id is not None
        else "CONTRIBUTION_INPUT_CREATED"
    )
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id, workspace_id, project_id, actor_user_id, action_code,
            object_type, object_id, occurred_at, result, delegation_id)
           VALUES (?, ?, ?, ?, ?, 'ContributionInput', ?, ?, 'SUCCESS', ?)""",
        (audit_event_id_factory(), workspace[0], context.project_id,
         context.actor.actor_user_id, action_code, result.contribution_input_id,
         clock(), context.delegation_id),
    )
