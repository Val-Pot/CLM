"""CI-only ContributionInput read-model handlers; not production runtime code."""
from __future__ import annotations
from .query import ReadModel
from .core import CommandError

def _uuid_hex(value):
    return value.hex() if value is not None else None

def _read_inputs(repositories, project_id, *, actor_user_id=None):
    if actor_user_id is None:
        rows = repositories.contribution_inputs.list_project_inputs(project_id, {})
    else:
        participant = repositories.memberships.get_active_participant(project_id, actor_user_id)
        if participant is None:
            raise CommandError("FORBIDDEN", "active own ProjectParticipant is required")
        rows = repositories.contribution_inputs.list_own_inputs(project_id, participant[0], {})
    for row in rows:
        if row[9] != project_id or row[10] != row[1]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ContributionInput participant must belong to the same Project",
            )
    input_ids = tuple(row[0] for row in rows)
    evidence_by_input, values_by_input = {}, {}
    for row in repositories.evidence.list_evidence_for_input(project_id, input_ids):
        evidence_by_input.setdefault(row[0], []).append({
            "id": _uuid_hex(row[1]), "evidence_type": row[2], "filename": row[3],
            "mime_type": row[4], "size_bytes": row[5], "description": row[6], "created_at": row[7],
        })
    for row in repositories.contribution_inputs.list_input_values(input_ids):
        values_by_input.setdefault(row[1], []).append({
            "id": _uuid_hex(row[0]), "value": row[2], "unit": row[3],
            "value_role": row[4], "currency_code": row[5],
        })
    return ReadModel({"items": tuple({
        "id": _uuid_hex(row[0]), "project_participant_id": _uuid_hex(row[1]),
        "contribution_type_id": _uuid_hex(row[2]), "input_kind": row[3],
        "description": row[4], "occurred_at": row[5], "submitted_at": row[6],
        "status": row[8],
        "values": tuple(values_by_input.get(row[0], ())),
        "evidence": tuple(evidence_by_input.get(row[0], ())),
    } for row in rows)})

def read_own_contribution_inputs(repositories, actor, project_id, filters):
    if filters: raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
    return _read_inputs(repositories, project_id, actor_user_id=actor.actor_user_id)

def read_project_contribution_inputs(repositories, actor, project_id, filters):
    if filters: raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
    return _read_inputs(repositories, project_id)
