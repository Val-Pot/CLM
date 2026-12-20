"""CI-only ContributionInput read-model handlers; not production runtime code."""
from __future__ import annotations

from .query import ReadModel, ReadOnlyQueryRepository


def _uuid_hex(value: bytes | None) -> str | None:
    return value.hex() if value is not None else None


def _read_inputs(repo: ReadOnlyQueryRepository, project_id: bytes, *, actor_user_id=None):
    if actor_user_id is None:
        rows = repo.fetch_all(
            """SELECT ci.contribution_input_id,ci.project_participant_id,
                      ci.contribution_type_id,ci.input_kind,ci.description,
                      ci.occurred_at,ci.submitted_at,ci.submitted_by_user_id,ci.status
               FROM contribution_inputs ci
               WHERE ci.project_id=?
               ORDER BY ci.submitted_at,ci.contribution_input_id""",
            (project_id,),
        )
    else:
        rows = repo.fetch_all(
            """SELECT ci.contribution_input_id,ci.project_participant_id,
                      ci.contribution_type_id,ci.input_kind,ci.description,
                      ci.occurred_at,ci.submitted_at,ci.submitted_by_user_id,ci.status
               FROM contribution_inputs ci
               JOIN project_participants pp
                 ON pp.project_id=ci.project_id
                AND pp.project_participant_id=ci.project_participant_id
               WHERE ci.project_id=? AND pp.user_id=?
                 AND pp.status='ACTIVE' AND pp.left_at IS NULL
               ORDER BY ci.submitted_at,ci.contribution_input_id""",
            (project_id, actor_user_id),
        )
    input_ids = [row[0] for row in rows]
    evidence_by_input = {}
    if input_ids:
        placeholders = ",".join("?" for _ in input_ids)
        evidence_rows = repo.fetch_all(
            f"""SELECT cie.contribution_input_id,e.evidence_id,e.evidence_type,
                       e.filename,e.mime_type,e.size_bytes,e.description,e.created_at
                FROM contribution_input_evidence cie
                JOIN evidence e
                  ON e.project_id=cie.project_id AND e.evidence_id=cie.evidence_id
                WHERE cie.contribution_input_id IN ({placeholders})
                ORDER BY cie.contribution_input_id,e.created_at,e.evidence_id""",
            tuple(input_ids),
        )
        for evidence_row in evidence_rows:
            evidence_by_input.setdefault(evidence_row[0], []).append({
                "id": _uuid_hex(evidence_row[1]),
                "evidence_type": evidence_row[2],
                "filename": evidence_row[3],
                "mime_type": evidence_row[4],
                "size_bytes": evidence_row[5],
                "description": evidence_row[6],
                "created_at": evidence_row[7],
            })
    values_by_input = {}
    if input_ids:
        placeholders = ",".join("?" for _ in input_ids)
        value_rows = repo.fetch_all(
            f"""SELECT contribution_input_value_id,contribution_input_id,
                       value,unit,value_role,currency_code
                FROM contribution_input_values
                WHERE contribution_input_id IN ({placeholders})
                ORDER BY contribution_input_id,contribution_input_value_id""",
            tuple(input_ids),
        )
        for value_row in value_rows:
            values_by_input.setdefault(value_row[1], []).append({
                "id": _uuid_hex(value_row[0]),
                "value": value_row[2],
                "unit": value_row[3],
                "value_role": value_row[4],
                "currency_code": value_row[5],
            })
    return ReadModel({"items": tuple({
        "id": _uuid_hex(row[0]),
        "project_participant_id": _uuid_hex(row[1]),
        "contribution_type_id": _uuid_hex(row[2]),
        "input_kind": row[3],
        "description": row[4],
        "occurred_at": row[5],
        "submitted_at": row[6],
        "submitted_by_user_id": _uuid_hex(row[7]),
        "status": row[8],
        "values": tuple(values_by_input.get(row[0], ())),
        "evidence": tuple(evidence_by_input.get(row[0], ())),
    } for row in rows)})


def read_own_contribution_inputs(repo, actor, project_id, filters):
    if filters:
        from .core import CommandError
        raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
    return _read_inputs(repo, project_id, actor_user_id=actor.actor_user_id)


def read_project_contribution_inputs(repo, actor, project_id, filters):
    if filters:
        from .core import CommandError
        raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
    return _read_inputs(repo, project_id)
