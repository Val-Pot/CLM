"""ProjectDecision create, acknowledgement, supersession and read CI application.

SQLite CI reference only; no production transport, role grants or MySQL behavior
is inferred here. Durable response history and request-key idempotency are not
part of the current canonical SQLite schema and are deliberately not claimed.
"""
from __future__ import annotations

from collections.abc import Mapping

from .application import build_ci_application
from .core import CommandDefinition, CommandError, LockPlan, canonical_uuid_bytes
from .query import QueryDefinition, ReadModel
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory






CREATE = "project.decision.create"
ACKNOWLEDGE = "project.decision.acknowledge"
SUPERSEDE = "project.decision.supersede"
LIST = "project.decision.list"
VIEW_PERMISSION = "project.decision.view"


class CreateProjectDecision:
    def __init__(self, *, id_factory, clock):
        if not callable(id_factory) or not callable(clock):
            raise ValueError("id_factory and clock are required")
        self._id_factory = id_factory
        self._clock = clock

    def __call__(self, context, payload):
        required = {"decision_id", "title", "decision_text", "rationale", "participants"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid ProjectDecision payload")
        try:
            decision_id = canonical_uuid_bytes(payload["decision_id"])
        except (KeyError, TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "decision_id must be a UUIDv7 identifier") from exc

        title = payload["title"]
        decision_text = payload["decision_text"]
        rationale = payload["rationale"]
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise CommandError("INVALID_REQUEST", "title must contain 1..200 characters")
        if not isinstance(decision_text, str) or not decision_text.strip():
            raise CommandError("INVALID_REQUEST", "decision_text is required")
        if rationale is not None and not isinstance(rationale, str):
            raise CommandError("INVALID_REQUEST", "rationale must be text or null")

        raw_participants = payload["participants"]
        if not isinstance(raw_participants, (tuple, list)) or not raw_participants:
            raise CommandError("INVALID_REQUEST", "participant snapshot is required")
        try:
            participants = tuple(canonical_uuid_bytes(item) for item in raw_participants)
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "participant identifiers must be UUIDv7") from exc
        if len(set(participants)) != len(participants):
            raise CommandError("INVALID_REQUEST", "duplicate participant in snapshot")

        repo = context.repositories.project_decisions
        actor_participant = repo.get_active_participant(context.project_id, context.actor.actor_user_id)
        if actor_participant is None or actor_participant[0] not in participants:
            raise CommandError("DOMAIN_INVARIANT", "active author must be included in participant snapshot")

        for participant_id in participants:
            row = repo.get_active_participant_in_project(participant_id)
            if row is None or row[0] != context.project_id:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "decision participant must be active in the same Project",
                )

        recorded_at = self._clock()
        repo.create_decision({
            "id": decision_id, "project_id": context.project_id, "title": title,
            "decision_text": decision_text, "rationale": rationale,
            "recorded_by_user_id": context.actor.actor_user_id, "recorded_at": recorded_at,
        })
        for participant_id in participants:
            repo.create_decision_participant({
                "id": canonical_uuid_bytes(self._id_factory()),
                "project_id": context.project_id, "decision_id": decision_id,
                "participant_id": participant_id,
                "participation_role": "AUTHOR" if participant_id == actor_participant[0] else "INFORMED",
            })
        return decision_id




def write_project_decision_audit(context, decision_id, *, audit_event_id_factory, clock):
    repositories = context.repositories
    workspace_id = repositories.projects.get_workspace_id(context.project_id)
    repositories.audit.append_event({
        "id": canonical_uuid_bytes(audit_event_id_factory()),
        "workspace_id": workspace_id, "project_id": context.project_id,
        "actor_user_id": context.actor.actor_user_id, "action_code": CREATE,
        "object_type": "PROJECT_DECISION", "object_id": decision_id,
        "occurred_at": clock(), "result": "SUCCESS",
        "denial_reason": None, "delegation_id": context.delegation_id,
        "context_reference": "CI_REFERENCE",
    })


class AcknowledgeProjectDecision:
    def __init__(self, *, id_factory, clock, audit_event_id_factory):
        if not callable(id_factory) or not callable(clock) or not callable(audit_event_id_factory):
            raise ValueError("id_factory, clock and audit_event_id_factory are required")
        self._id_factory = id_factory
        self._clock = clock
        self._audit_event_id_factory = audit_event_id_factory

    def __call__(self, context, payload):
        required = {"participant_row_id", "outcome", "comment"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid acknowledgement payload")
        try:
            row_id = canonical_uuid_bytes(payload["participant_row_id"])
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "participant_row_id must be a UUIDv7 identifier") from exc
        outcome, comment = payload["outcome"], payload["comment"]
        if outcome not in ("ACKNOWLEDGED", "DISAGREED"):
            raise CommandError("INVALID_REQUEST", "unsupported acknowledgement outcome")
        if comment is not None and not isinstance(comment, str):
            raise CommandError("INVALID_REQUEST", "comment must be text or null")
        if outcome == "DISAGREED" and (not isinstance(comment, str) or not comment.strip()):
            raise CommandError("INVALID_REQUEST", "disagreement comment is required")

        repo = context.repositories.project_decisions
        row = repo.get_decision_participant_for_response(context.project_id, row_id)
        if row is None:
            raise CommandError("NOT_FOUND", "ProjectDecisionParticipant not found")
        if row[3] != context.actor.actor_user_id or row[4] != "ACTIVE" or row[5] is not None:
            raise CommandError("FORBIDDEN", "only the active participant may respond to their own row")
        current, first_at = row[6], row[7]
        if current == "NOT_REQUIRED":
            raise CommandError("STATE_CONFLICT", "NOT_REQUIRED participant cannot respond")
        if current == outcome:
            return {"status": current, "changed": False, "first_response_at": first_at}
        occurred_at = self._clock()
        changed = repo.update_acknowledgement(
            context.project_id, row_id, outcome, comment, occurred_at,
        )
        if changed != 1:
            raise CommandError("STATE_CONFLICT", "acknowledgement state changed before update")
        previous = repo.get_latest_response_event(context.project_id, row_id)
        if previous is not None and (
            previous[1] != row[1]
            or previous[2] != row_id
            or previous[3] != context.project_id
        ):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ProjectDecision response history must remain bound to its decision and participant row",
            )
        repo.append_response_event({
            "id": canonical_uuid_bytes(self._id_factory()),
            "project_id": context.project_id,
            "decision_id": row[1],
            "participant_row_id": row_id,
            "outcome": outcome,
            "comment": comment,
            "responded_by_user_id": context.actor.actor_user_id,
            "occurred_at": occurred_at,
            "supersedes_response_id": previous[0] if previous else None,
        })
        _append_project_decision_audit(
            context, action_code=("PROJECT_DECISION_ACKNOWLEDGED" if outcome == "ACKNOWLEDGED"
                                  else "PROJECT_DECISION_DISAGREED"),
            object_type="PROJECT_DECISION_PARTICIPANT", object_id=row_id,
            context_reference=f"decision:{row[1].hex()}",
            audit_event_id_factory=self._audit_event_id_factory,
            clock=self._clock,
        )
        return {"status": outcome, "changed": True, "first_response_at": first_at or occurred_at}


class SupersedeProjectDecision:
    def __init__(self, *, id_factory, clock, audit_event_id_factory):
        if not callable(id_factory) or not callable(clock) or not callable(audit_event_id_factory):
            raise ValueError("id_factory, clock and audit_event_id_factory are required")
        self._id_factory = id_factory
        self._clock = clock
        self._audit_event_id_factory = audit_event_id_factory

    def __call__(self, context, payload):
        required = {"predecessor_id", "successor_id", "title", "decision_text", "rationale"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid supersession payload")
        try:
            predecessor_id = canonical_uuid_bytes(payload["predecessor_id"])
            successor_id = canonical_uuid_bytes(payload["successor_id"])
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "decision identifiers must be UUIDv7") from exc
        title, decision_text, rationale = payload["title"], payload["decision_text"], payload["rationale"]
        if not isinstance(title, str) or not title.strip() or len(title) > 200:
            raise CommandError("INVALID_REQUEST", "title must contain 1..200 characters")
        if not isinstance(decision_text, str) or not decision_text.strip():
            raise CommandError("INVALID_REQUEST", "decision_text is required")
        if rationale is not None and not isinstance(rationale, str):
            raise CommandError("INVALID_REQUEST", "rationale must be text or null")
        if predecessor_id == successor_id:
            raise CommandError("DOMAIN_INVARIANT", "self-supersession is prohibited")

        repo = context.repositories.project_decisions
        predecessor = repo.get_decision_in_project(context.project_id, predecessor_id)
        if predecessor is None:
            raise CommandError("NOT_FOUND", "predecessor not found in Project")
        if predecessor[1] != "RECORDED":
            raise CommandError("STATE_CONFLICT", "only the effective decision may be superseded")
        if repo.has_successor(context.project_id, predecessor_id):
            raise CommandError("STATE_CONFLICT", "predecessor already has a successor")

        seen, cursor = set(), predecessor_id
        while cursor is not None:
            if cursor == successor_id or cursor in seen:
                raise CommandError("DOMAIN_INVARIANT", "supersession cycle detected")
            seen.add(cursor)
            link = repo.get_decision_in_project(context.project_id, cursor)
            if link is None:
                raise CommandError("DOMAIN_INVARIANT", "supersession chain crosses Project boundary")
            cursor = link[2]
        if repo.decision_id_exists(successor_id):
            raise CommandError("STATE_CONFLICT", "successor decision identifier already exists")

        participants = repo.list_active_participant_ids(context.project_id)
        if not participants:
            raise CommandError("DOMAIN_INVARIANT", "successor snapshot cannot be empty")
        actor_participant = repo.get_active_participant(context.project_id, context.actor.actor_user_id)
        if actor_participant is None:
            raise CommandError("FORBIDDEN", "active ProjectParticipant is required")

        recorded_at = self._clock()
        repo.create_successor_decision({
            "id": successor_id, "project_id": context.project_id,
            "title": title, "decision_text": decision_text, "rationale": rationale,
            "recorded_by_user_id": context.actor.actor_user_id,
            "recorded_at": recorded_at, "supersedes_decision_id": predecessor_id,
        })
        if repo.mark_decision_superseded(context.project_id, predecessor_id) != 1:
            raise CommandError("STATE_CONFLICT", "predecessor is no longer effective")
        for participant_id, in participants:
            repo.create_decision_participant({
                "id": canonical_uuid_bytes(self._id_factory()),
                "project_id": context.project_id, "decision_id": successor_id,
                "participant_id": participant_id,
                "participation_role": "AUTHOR" if participant_id == actor_participant[0] else "INFORMED",
            })
        _append_project_decision_audit(
            context, action_code="PROJECT_DECISION_CREATED",
            object_type="PROJECT_DECISION", object_id=successor_id,
            context_reference=f"supersedes:{predecessor_id.hex()}",
            audit_event_id_factory=self._audit_event_id_factory, clock=self._clock,
        )
        return {"successor_id": successor_id.hex(), "participant_count": len(participants)}


def _append_project_decision_audit(context, *, action_code, object_type, object_id,
                                   context_reference, audit_event_id_factory, clock):
    repositories = context.repositories
    repositories.audit.append_event({
        "id": canonical_uuid_bytes(audit_event_id_factory()),
        "workspace_id": repositories.projects.get_workspace_id(context.project_id),
        "project_id": context.project_id, "actor_user_id": context.actor.actor_user_id,
        "action_code": action_code, "object_type": object_type, "object_id": object_id,
        "occurred_at": clock(), "result": "SUCCESS", "denial_reason": None,
        "delegation_id": context.delegation_id, "context_reference": context_reference,
    })


def resolve_acknowledgement_subject(uow, payload, actor, project_id):
    try:
        row_id = canonical_uuid_bytes(payload["participant_row_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise CommandError("INVALID_REQUEST", "participant_row_id must be a UUIDv7 identifier") from exc
    row = SQLiteDomainRepositoryBundleFactory().for_write(uow).project_decisions.get_decision_participant_for_response(
        project_id, row_id,
    )
    if row is None:
        raise CommandError("NOT_FOUND", "ProjectDecisionParticipant not found")
    return row[2]


def read_project_decisions(repo, actor, project_id, filters):
    if filters:
        raise CommandError("INVALID_REQUEST", "ProjectDecision list does not accept filters")
    rows = repo.project_decisions.list_project_decisions(project_id)
    decision_ids = {row[0] for row in rows}
    for row in rows:
        if row[7] is not None and (row[8] != project_id or row[9] != row[7]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ProjectDecision supersession must reference a decision in the same Project",
            )
    participant_rows = repo.project_decisions.list_decision_participants(project_id)
    by_decision = {}
    for row in participant_rows:
        if row[0] not in decision_ids or row[6] != project_id or row[7] != row[2]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "ProjectDecision participant must belong to the same Project as its decision",
            )
        by_decision.setdefault(row[0], []).append({
            "participant_row_id": row[1],
            "project_participant_id": row[2],
            "participation_role": row[3],
            "acknowledgement_status": row[4],
            "acknowledged_at": row[5],
        })
    return ReadModel({"items": tuple({
        "id": row[0], "title": row[1], "decision_text": row[2],
        "rationale": row[3],
        "recorded_at": row[5], "status": row[6],
        "supersedes_decision_id": row[7],
        "participants": tuple(by_decision.get(row[0], ())),
    } for row in rows)})


def build_project_decision_ci_application(
    *,
    unit_of_work_factory,
    read_only_session_factory,
    authorization_resolver,
    query_access_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
):
    """Compose create and independently authorized project-list operations."""
    for name, callback in (
        ("query_access_resolver", query_access_resolver),
        ("audit_event_id_factory", audit_event_id_factory),
        ("id_factory", id_factory),
        ("clock", clock),
    ):
        if not callable(callback):
            raise ValueError(f"{name} is required")

    handler = CreateProjectDecision(id_factory=id_factory, clock=clock)
    acknowledgement_handler = AcknowledgeProjectDecision(
        id_factory=id_factory, clock=clock, audit_event_id_factory=audit_event_id_factory,
    )
    supersession_handler = SupersedeProjectDecision(
        id_factory=id_factory, clock=clock, audit_event_id_factory=audit_event_id_factory,
    )

    def audit_writer(context, result):
        if context.permission_code == CREATE and isinstance(result, bytes):
            write_project_decision_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )

    def query_access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, VIEW_PERMISSION)

    command = CommandDefinition(
        name=CREATE,
        permission_code=CREATE,
        lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
        handler=handler,
    )
    acknowledge_command = CommandDefinition(
        name=ACKNOWLEDGE,
        permission_code=ACKNOWLEDGE,
        lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
        handler=acknowledgement_handler,
        own_subject_only=True,
        subject_participant_id_resolver=resolve_acknowledgement_subject,
    )
    supersede_command = CommandDefinition(
        name=SUPERSEDE,
        permission_code=CREATE,
        lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
        handler=supersession_handler,
    )
    query = QueryDefinition(
        name=LIST,
        access_resolver=query_access,
        handler=read_project_decisions,
    )
    return build_ci_application(
        command_definitions=(command, acknowledge_command, supersede_command),
        query_definitions=(query,),
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
    )
