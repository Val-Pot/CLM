"""ProjectDecision create/read CI application slice.

SQLite CI reference only. No acknowledgement mutation, supersession command,
production transport, role grants, or MySQL behavior is inferred here.
"""
from __future__ import annotations

from collections.abc import Mapping

from .application import build_ci_application
from .core import CommandDefinition, CommandError, LockPlan, canonical_uuid_bytes
from .query import QueryDefinition, ReadModel
from .repositories import ReadRepository, WriteRepository


class _ProjectDecisionReadRepositoryBundleFactory:
    """Legacy ProjectDecision SQL read adapter, scoped to one read-only session."""

    class Bundle:
        def __init__(self, session):
            self._session = session

        def fetch_all(self, sql, parameters=()):
            return self._session.fetch_all(sql, parameters)

    def for_read(self, session):
        return self.Bundle(session)



CREATE = "project.decision.create"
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

        repo = WriteRepository(context)
        actor_participant = repo.fetch_one(
            """SELECT project_participant_id FROM project_participants
               WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (context.project_id, context.actor.actor_user_id),
        )
        if actor_participant is None or actor_participant[0] not in participants:
            raise CommandError("DOMAIN_INVARIANT", "active author must be included in participant snapshot")

        for participant_id in participants:
            row = repo.fetch_one(
                """SELECT project_id FROM project_participants
                   WHERE project_participant_id=? AND status='ACTIVE' AND left_at IS NULL""",
                (participant_id,),
            )
            if row is None or row[0] != context.project_id:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "decision participant must be active in the same Project",
                )

        recorded_at = self._clock()
        repo.execute_write(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',NULL)""",
            (decision_id, context.project_id, title, decision_text, rationale,
             context.actor.actor_user_id, recorded_at),
        )
        for participant_id in participants:
            repo.execute_write(
                """INSERT INTO project_decision_participants
                   (project_decision_participant_id,project_id,project_decision_id,
                    project_participant_id,participation_role,acknowledgement_status,
                    acknowledged_at,comment)
                   VALUES(?,?,?,?,?,'PENDING',NULL,NULL)""",
                (canonical_uuid_bytes(self._id_factory()), context.project_id,
                 decision_id, participant_id,
                 "AUTHOR" if participant_id == actor_participant[0] else "INFORMED"),
            )
        return decision_id


def write_project_decision_audit(context, decision_id, *, audit_event_id_factory, clock):
    repo = WriteRepository(context)
    project = repo.fetch_one(
        "SELECT workspace_id FROM projects WHERE project_id=?",
        (context.project_id,),
    )
    if project is None:
        raise CommandError("DOMAIN_INVARIANT", "Project scope does not exist")
    repo.execute_write(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,denial_reason,delegation_id,context_reference)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (canonical_uuid_bytes(audit_event_id_factory()), project[0], context.project_id,
         context.actor.actor_user_id, CREATE, "PROJECT_DECISION", decision_id,
         clock(), "SUCCESS", None, context.delegation_id, "CI_REFERENCE"),
    )


def read_project_decisions(repo, actor, project_id, filters):
    if filters:
        raise CommandError("INVALID_REQUEST", "ProjectDecision list does not accept filters")
    rows = repo.fetch_all(
        """SELECT project_decision_id,title,decision_text,rationale,
                  recorded_by_user_id,recorded_at,status,supersedes_decision_id
           FROM project_decisions WHERE project_id=?
           ORDER BY recorded_at,project_decision_id""",
        (project_id,),
    )
    participant_rows = repo.fetch_all(
        """SELECT pdp.project_decision_id,pdp.project_decision_participant_id,
                  pdp.project_participant_id,pdp.participation_role,
                  pdp.acknowledgement_status,pdp.acknowledged_at
           FROM project_decision_participants pdp
           JOIN project_decisions pd ON pd.project_decision_id=pdp.project_decision_id
           WHERE pd.project_id=?
           ORDER BY pdp.project_decision_id,pdp.project_decision_participant_id""",
        (project_id,),
    )
    by_decision = {}
    for row in participant_rows:
        by_decision.setdefault(row[0], []).append({
            "participant_row_id": row[1],
            "project_participant_id": row[2],
            "participation_role": row[3],
            "acknowledgement_status": row[4],
            "acknowledged_at": row[5],
        })
    return ReadModel({"items": tuple({
        "id": row[0], "title": row[1], "decision_text": row[2],
        "rationale": row[3], "recorded_by_user_id": row[4],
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

    def audit_writer(context, result):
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
    query = QueryDefinition(
        name=LIST,
        access_resolver=query_access,
        handler=read_project_decisions,
    )
    return build_ci_application(
        command_definitions=(command,),
        query_definitions=(query,),
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=_ProjectDecisionReadRepositoryBundleFactory(),
    )
