"""Contract tests for the composed ProjectDecision CI application."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandError, CommandRequest, LockBackend,
)
from tools.command_layer.query import QueryAccessFacts, QueryRequest
from tools.command_layer.sqlite_adapters import (
    SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory,
)
from tools.command_layer.project_decision_application import (
    CREATE, LIST, VIEW_PERMISSION, build_project_decision_ci_application,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T12:00:00.000000Z"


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


class ProjectDecisionApplicationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "project-decision.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(3)
        self.actor_id, self.other_id, self.outsider_id = uid(4), uid(5), uid(6)
        self.actor_pp, self.other_pp, self.outsider_pp = uid(7), uid(8), uid(9)
        for user_id in (self.actor_id, self.other_id, self.outsider_id):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user_id, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        for project_id, name in ((self.project, "A"), (self.other_project, "B")):
            self.db.execute(
                "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                (project_id, self.workspace, name, "ACTIVE", NOW),
            )
        for pp_id, project_id, user_id in (
            (self.actor_pp, self.project, self.actor_id),
            (self.other_pp, self.project, self.other_id),
            (self.outsider_pp, self.other_project, self.outsider_id),
        ):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,?,?,NULL)""",
                (pp_id, project_id, user_id, "ACTIVE", NOW),
            )
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.other_actor = ActorContext(self.other_id)
        self.command_grants = {self.actor_id: {CREATE}}
        self.query_grants = {self.actor_id: set(), self.other_id: {VIEW_PERMISSION}}

        def command_access(uow, actor, project_id, permission):
            row = uow.execute(
                """SELECT pp.project_participant_id,pp.project_id,u.status
                   FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                   WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'
                     AND pp.left_at IS NULL""",
                (actor.actor_user_id, project_id),
            ).fetchone()
            if row is None:
                return AuthorizationFacts(
                    False, False, uid(90), actor.actor_user_id, project_id,
                    False, project_id, permission,
                )
            return AuthorizationFacts(
                row[2] == "ACTIVE", True, row[0], actor.actor_user_id, row[1],
                permission in self.command_grants.get(actor.actor_user_id, set()),
                project_id, permission,
            )

        def query_access(actor, project_id, permission):
            participant = self.db.execute(
                """SELECT 1 FROM project_participants
                   WHERE user_id=? AND project_id=? AND status='ACTIVE' AND left_at IS NULL""",
                (actor.actor_user_id, project_id),
            ).fetchone()
            user = self.db.execute(
                "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
            ).fetchone()
            return QueryAccessFacts(
                bool(user and user[0] == "ACTIVE"), participant is not None,
                actor.actor_user_id, project_id,
                permission in self.query_grants.get(actor.actor_user_id, set()),
            )

        self.app = build_project_decision_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(self.path),
            authorization_resolver=command_access,
            query_access_resolver=query_access,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_event_id_factory=lambda: uid(40),
            id_factory=iter(uid(n) for n in range(100, 200)).__next__,
            clock=lambda: NOW,
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def request(self, decision_id=None, participants=None):
        return {
            "decision_id": decision_id or uid(50),
            "title": "Decision title",
            "decision_text": "Approved approach",
            "rationale": "Recorded rationale",
            "participants": participants or [self.actor_pp, self.other_pp],
        }

    def test_composed_create_writes_decision_snapshot_and_audit(self):
        decision_id = uid(51)
        result = self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        self.assertEqual(result, decision_id)
        self.assertEqual(
            self.db.execute(
                "SELECT title,decision_text,recorded_by_user_id,status FROM project_decisions WHERE project_decision_id=?",
                (decision_id,),
            ).fetchone(),
            ("Decision title", "Approved approach", self.actor_id, "RECORDED"),
        )
        participants = self.db.execute(
            """SELECT project_participant_id,participation_role,acknowledgement_status
               FROM project_decision_participants WHERE project_decision_id=?
               ORDER BY participation_role""",
            (decision_id,),
        ).fetchall()
        self.assertEqual(
            set(participants),
            {(self.actor_pp, "AUTHOR", "PENDING"), (self.other_pp, "INFORMED", "PENDING")},
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE object_id=? AND action_code=? AND result='SUCCESS'",
                (decision_id, CREATE),
            ).fetchone()[0],
            1,
        )

    def test_cross_project_participant_rolls_back_decision_and_audit(self):
        decision_id = uid(52)
        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(
                CommandRequest(
                    CREATE, self.project,
                    self.request(decision_id, [self.actor_pp, self.outsider_pp]),
                ),
                self.actor,
            )
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_decisions WHERE project_decision_id=?", (decision_id,)).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM audit_events WHERE object_id=?", (decision_id,)).fetchone()[0],
            0,
        )

    def test_create_permission_is_exact_and_query_permission_is_independent(self):
        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(
                CommandRequest(CREATE, self.project, self.request()), self.other_actor
            )
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        decision_id = uid(53)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        with self.assertRaises(CommandError) as denied:
            self.app.query_endpoint.handle(QueryRequest(LIST, self.project, {}), self.actor)
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.query_grants[self.actor_id].add(VIEW_PERMISSION)
        result = self.app.query_endpoint.handle(
            QueryRequest(LIST, self.project, {}), self.actor
        )
        self.assertEqual(result.data["items"][0]["id"], decision_id)
        self.assertEqual(len(result.data["items"][0]["participants"]), 2)

    def test_actor_must_be_in_authoritative_participant_snapshot(self):
        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(
                CommandRequest(CREATE, self.project, self.request(participants=[self.other_pp])),
                self.actor,
            )
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")


    def test_query_excludes_foreign_project_decisions_and_participant_rows(self):
        foreign_decision = uid(54)
        self.db.execute(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',NULL)""",
            (foreign_decision, self.other_project, "Foreign", "Private", None,
             self.outsider_id, NOW),
        )
        self.db.execute(
            """INSERT INTO project_decision_participants
               (project_decision_participant_id,project_id,project_decision_id,
                project_participant_id,participation_role,acknowledgement_status,
                acknowledged_at,comment)
               VALUES(?,?,?,?,?,'PENDING',NULL,NULL)""",
            (uid(55), self.other_project, foreign_decision,
             self.outsider_pp, "AUTHOR"),
        )
        self.db.commit()
        self.query_grants[self.actor_id].add(VIEW_PERMISSION)

        result = self.app.query_endpoint.handle(
            QueryRequest(LIST, self.project, {}), self.actor
        )
        self.assertEqual(result.data["items"], ())

    def test_unknown_command_and_query_are_not_registered(self):
        with self.assertRaises(CommandError):
            self.app.command_endpoint.handle(
                CommandRequest("project.decision.acknowledge", self.project, {}), self.actor
            )
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("project.decision.get", self.project, {}), self.actor
            )


if __name__ == "__main__":
    unittest.main()
