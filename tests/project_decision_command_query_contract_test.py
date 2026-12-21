"""CI reference contracts for ordinary ProjectDecision create/read boundaries.

This fixture exercises the shared Command/Query pipelines against the current
SQLite schema. It is not a production handler, an ACL seed, or a MySQL proof.
Acknowledgement mutation is intentionally excluded until its exact transition
and retry semantics are specified.
"""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, AuthorizationGuard, CommandDefinition,
    CommandDispatcher, CommandError, CommandRegistry, CommandRequest, LockBackend,
    LockPlan,
)
from tools.command_layer.query import (
    QueryAccessFacts, QueryDefinition, QueryDispatcher, QueryRegistry,
    QueryRequest, ReadModel,
)
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.command_layer.repositories import ReadRepository, WriteRepository


ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-19T12:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class ProjectDecisionReadRepositoryBundleFactory:
    """Keeps this legacy ProjectDecision fixture on its own read-only query adapter."""

    class Bundle:
        def __init__(self, session):
            self._session = session

        def fetch_all(self, sql, parameters=()):
            return self._session.fetch_all(sql, parameters)

    def for_read(self, session):
        return self.Bundle(session)


class ProjectDecisionCommandQueryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "clm-project-decision.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)

        self.workspace = uid(1)
        self.project = uid(2)
        self.other_project = uid(3)
        self.actor_id = uid(4)
        self.other_id = uid(5)
        self.outsider_id = uid(6)
        self.actor_participant = uid(7)
        self.other_participant = uid(8)
        self.outsider_participant = uid(9)

        for user_id in (self.actor_id, self.other_id, self.outsider_id):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user_id, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI Workspace", "ACTIVE", NOW),
        )
        for project_id, name in ((self.project, "Project A"), (self.other_project, "Project B")):
            self.db.execute(
                """INSERT INTO projects(project_id,workspace_id,name,status,created_at)
                   VALUES(?,?,?,?,?)""",
                (project_id, self.workspace, name, "ACTIVE", NOW),
            )
        for participant_id, project_id, user_id in (
            (self.actor_participant, self.project, self.actor_id),
            (self.other_participant, self.project, self.other_id),
            (self.outsider_participant, self.other_project, self.outsider_id),
        ):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,?,?,NULL)""",
                (participant_id, project_id, user_id, "ACTIVE", NOW),
            )
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.other_actor = ActorContext(self.other_id)

        # Explicit fixture grants only. These are not role seed assumptions.
        self.command_grants = {self.actor_id: {"project.decision.create"}}
        self.query_grants = {self.actor_id: set(), self.other_id: {"project.decision.view"}}

        self.command_registry = CommandRegistry()
        self.command_registry.register(CommandDefinition(
            name="project.decision.create",
            permission_code="project.decision.create",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=self.create_decision,
        ))
        self.command_registry.freeze()
        self.command_dispatcher = CommandDispatcher(
            self.command_registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=self.resolve_command_access,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_writer=self.write_audit,
        )

        self.query_registry = QueryRegistry()
        self.query_registry.register(QueryDefinition(
            name="project.decision.list",
            access_resolver=self.resolve_query_access,
            handler=self.read_decisions,
        ))
        self.query_registry.freeze()
        self.query_dispatcher = QueryDispatcher(
            self.query_registry,
            SQLiteReadOnlySessionFactory(self.path),
            ProjectDecisionReadRepositoryBundleFactory(),
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def resolve_command_access(self, uow, actor, project_id, permission_code):
        row = uow.execute(
            """SELECT pp.project_participant_id, pp.project_id, u.status
               FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
               WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'""",
            (actor.actor_user_id, project_id),
        ).fetchone()
        if row is None:
            return AuthorizationFacts(
                user_active=False, participant_active=False,
                participant_id=self.actor_participant,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=False, grant_project_id=project_id,
                grant_permission_code=permission_code,
            )
        granted = permission_code in self.command_grants.get(actor.actor_user_id, set())
        return AuthorizationFacts(
            user_active=(row[2] == "ACTIVE"), participant_active=True,
            participant_id=row[0], participant_user_id=actor.actor_user_id,
            participant_project_id=row[1], direct_grant_valid=granted,
            grant_project_id=project_id, grant_permission_code=permission_code,
        )

    def create_decision(self, context, payload):
        required = {"decision_id", "title", "decision_text", "rationale", "participants"}
        if set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid ProjectDecision payload")
        if not payload["title"] or len(payload["title"]) > 200:
            raise CommandError("INVALID_REQUEST", "invalid title")
        participants = payload["participants"]
        if not isinstance(participants, (list, tuple)) or not participants:
            raise CommandError("INVALID_REQUEST", "participant snapshot is required")
        if len(set(participants)) != len(participants):
            raise CommandError("INVALID_REQUEST", "duplicate participant in snapshot")

        repo = WriteRepository(context)
        for participant_id in participants:
            row = repo.fetch_one(
                """SELECT project_id FROM project_participants
                   WHERE project_participant_id=? AND status='ACTIVE'""",
                (participant_id,),
            )
            if row is None or row[0] != context.project_id:
                raise CommandError("DOMAIN_INVARIANT", "decision participant must be active in the same Project")

        repo.execute_write(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',NULL)""",
            (payload["decision_id"], context.project_id, payload["title"],
             payload["decision_text"], payload["rationale"],
             context.actor.actor_user_id, NOW),
        )
        for participant_id in participants:
            role = "AUTHOR" if participant_id == self.actor_participant else "INFORMED"
            repo.execute_write(
                """INSERT INTO project_decision_participants
                   (project_decision_participant_id,project_id,project_decision_id,
                    project_participant_id,participation_role,acknowledgement_status,
                    acknowledged_at,comment)
                   VALUES(?,?,?,?,?,'PENDING',NULL,NULL)""",
                (uid(20 + participants.index(participant_id)), context.project_id,
                 payload["decision_id"], participant_id, role),
            )
        return payload["decision_id"]

    def write_audit(self, context, result):
        repo = WriteRepository(context)
        workspace_id = repo.fetch_one(
            "SELECT workspace_id FROM projects WHERE project_id=?",
            (context.project_id,),
        )[0]
        repo.execute_write(
            """INSERT INTO audit_events
               (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                object_type,object_id,occurred_at,result,denial_reason,delegation_id,context_reference)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (uid(40), workspace_id, context.project_id, context.actor.actor_user_id,
             "project.decision.create", "PROJECT_DECISION", result, NOW,
             "SUCCESS", None, None, "CI_REFERENCE"),
        )

    def resolve_query_access(self, actor, project_id, filters):
        participant = self.db.execute(
            """SELECT 1 FROM project_participants
               WHERE user_id=? AND project_id=? AND status='ACTIVE'""",
            (actor.actor_user_id, project_id),
        ).fetchone()
        user = self.db.execute(
            "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
        ).fetchone()
        return QueryAccessFacts(
            user_active=bool(user and user[0] == "ACTIVE"),
            participant_active=participant is not None,
            participant_user_id=actor.actor_user_id,
            participant_project_id=project_id,
            query_allowed="project.decision.view" in self.query_grants.get(actor.actor_user_id, set()),
        )

    @staticmethod
    def read_decisions(repo, actor, project_id, filters):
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
        participants_by_decision = {}
        for participant in participant_rows:
            participants_by_decision.setdefault(participant[0], []).append({
                "participant_row_id": participant[1],
                "project_participant_id": participant[2],
                "participation_role": participant[3],
                "acknowledgement_status": participant[4],
                "acknowledged_at": participant[5],
            })
        return ReadModel({"items": tuple({
            "id": row[0],
            "title": row[1],
            "decision_text": row[2],
            "rationale": row[3],
            "recorded_by_user_id": row[4],
            "recorded_at": row[5],
            "status": row[6],
            "supersedes_decision_id": row[7],
            "participants": tuple(participants_by_decision.get(row[0], ())),
        } for row in rows)})

    def request(self, decision_id=None, participants=None):
        return {
            "decision_id": decision_id or uid(50),
            "title": "Decision title",
            "decision_text": "Approved approach",
            "rationale": "Recorded rationale",
            "participants": participants or [self.actor_participant, self.other_participant],
        }

    def test_create_commits_decision_snapshot_and_audit_atomically(self):
        decision_id = uid(51)
        self.command_dispatcher.dispatch(
            CommandRequest("project.decision.create", self.project, self.request(decision_id)),
            self.actor,
        )
        decision = self.db.execute(
            """SELECT title,decision_text,recorded_by_user_id,status
               FROM project_decisions WHERE project_decision_id=?""",
            (decision_id,),
        ).fetchone()
        self.assertEqual(decision, ("Decision title", "Approved approach", self.actor_id, "RECORDED"))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM project_decision_participants WHERE project_decision_id=?",
            (decision_id,),
        ).fetchone()[0], 2)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE object_id=? AND result='SUCCESS'",
            (decision_id,),
        ).fetchone()[0], 1)

    def test_create_rejects_participant_from_another_project_and_rolls_back(self):
        decision_id = uid(52)
        request = self.request(decision_id, [self.actor_participant, self.outsider_participant])
        with self.assertRaises(CommandError) as failure:
            self.command_dispatcher.dispatch(
                CommandRequest("project.decision.create", self.project, request), self.actor
            )
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM project_decisions WHERE project_decision_id=?", (decision_id,)
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE object_id=?", (decision_id,)
        ).fetchone()[0], 0)

    def test_create_denies_actor_without_exact_permission(self):
        from tools.command_layer.core import CommandRequest
        with self.assertRaises(CommandError) as failure:
            self.command_dispatcher.dispatch(
                CommandRequest("project.decision.create", self.project, self.request()),
                self.other_actor,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_query_permission_is_independent_from_create_permission(self):
        from tools.command_layer.core import CommandRequest
        decision_id = uid(53)
        self.command_dispatcher.dispatch(
            CommandRequest("project.decision.create", self.project, self.request(decision_id)),
            self.actor,
        )
        with self.assertRaises(CommandError) as failure:
            self.query_dispatcher.dispatch(
                QueryRequest("project.decision.list", self.project, {}), self.actor
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.query_grants[self.actor_id].add("project.decision.view")
        result = self.query_dispatcher.dispatch(
            QueryRequest("project.decision.list", self.project, {}), self.actor
        )
        self.assertEqual(len(result.data["items"]), 1)
        item = result.data["items"][0]
        self.assertEqual(item["id"], decision_id)
        self.assertEqual(
            {
                key: item[key]
                for key in (
                    "title", "decision_text", "rationale", "recorded_by_user_id",
                    "recorded_at", "status", "supersedes_decision_id",
                )
            },
            {
                "title": "Decision title",
                "decision_text": "Approved approach",
                "rationale": "Recorded rationale",
                "recorded_by_user_id": self.actor_id,
                "recorded_at": NOW,
                "status": "RECORDED",
                "supersedes_decision_id": None,
            },
        )
        self.assertEqual(
            item["participants"],
            (
                {
                    "participant_row_id": uid(20),
                    "project_participant_id": self.actor_participant,
                    "participation_role": "AUTHOR",
                    "acknowledgement_status": "PENDING",
                    "acknowledged_at": None,
                },
                {
                    "participant_row_id": uid(21),
                    "project_participant_id": self.other_participant,
                    "participation_role": "INFORMED",
                    "acknowledgement_status": "PENDING",
                    "acknowledged_at": None,
                },
            ),
        )
        self.assertNotIn("comment", item["participants"][0])
        self.assertNotIn("actor_user_id", item)
        self.assertNotIn("permission", item)


    def test_query_preserves_superseded_decision_history_and_participant_snapshot(self):
        predecessor_id = uid(60)
        successor_id = uid(61)
        self.command_dispatcher.dispatch(
            CommandRequest(
                "project.decision.create",
                self.project,
                self.request(predecessor_id),
            ),
            self.actor,
        )
        self.db.execute(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',?)""",
            (
                successor_id, self.project, "Revised decision", "New text",
                "New rationale", self.actor_id, NOW, predecessor_id,
            ),
        )
        self.db.execute(
            "UPDATE project_decisions SET status='SUPERSEDED' WHERE project_decision_id=?",
            (predecessor_id,),
        )
        self.db.execute(
            """INSERT INTO project_decision_participants
               (project_decision_participant_id,project_id,project_decision_id,
                project_participant_id,participation_role,acknowledgement_status,
                acknowledged_at,comment)
               VALUES(?,?,?,?,?,'PENDING',NULL,NULL)""",
            (uid(62), self.project, successor_id, self.actor_participant, "AUTHOR"),
        )
        self.db.commit()

        self.query_grants[self.actor_id].add("project.decision.view")
        result = self.query_dispatcher.dispatch(
            QueryRequest("project.decision.list", self.project, {}),
            self.actor,
        )
        by_id = {item["id"]: item for item in result.data["items"]}
        self.assertEqual(set(by_id), {predecessor_id, successor_id})
        self.assertEqual(by_id[predecessor_id]["status"], "SUPERSEDED")
        self.assertEqual(by_id[predecessor_id]["supersedes_decision_id"], None)
        self.assertEqual(len(by_id[predecessor_id]["participants"]), 2)
        self.assertEqual(by_id[successor_id]["status"], "RECORDED")
        self.assertEqual(by_id[successor_id]["supersedes_decision_id"], predecessor_id)
        self.assertEqual(
            [row["project_participant_id"] for row in by_id[successor_id]["participants"]],
            [self.actor_participant],
        )

    def test_acknowledgement_authorization_is_limited_to_own_snapshot_row(self):
        facts = AuthorizationFacts(
            user_active=True,
            participant_active=True,
            participant_id=self.actor_participant,
            participant_user_id=self.actor_id,
            participant_project_id=self.project,
            direct_grant_valid=True,
            grant_project_id=self.project,
            grant_permission_code="project.decision.acknowledge",
        )
        guard = AuthorizationGuard()
        self.assertIsNone(guard.require(
            self.actor, self.project, "project.decision.acknowledge", facts,
            subject_participant_id=self.actor_participant, own_subject_only=True,
        ))
        with self.assertRaises(CommandError) as failure:
            guard.require(
                self.actor, self.project, "project.decision.acknowledge", facts,
                subject_participant_id=self.other_participant, own_subject_only=True,
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_query_denies_project_scope_mismatch(self):
        with self.assertRaises(CommandError) as failure:
            self.query_dispatcher.dispatch(
                QueryRequest("project.decision.list", self.other_project, {}), self.actor
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")


if __name__ == "__main__":
    unittest.main()
