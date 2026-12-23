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
    ACKNOWLEDGE, CREATE, LIST, SUPERSEDE, VIEW_PERMISSION, build_project_decision_ci_application,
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
        self.command_grants = {self.actor_id: {CREATE}, self.other_id: {ACKNOWLEDGE}}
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
            audit_event_id_factory=iter(uid(n) for n in range(40, 200)).__next__,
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

    def test_query_rejects_project_decision_participant_from_another_project(self):
        decision_id = uid(56)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            """UPDATE project_decision_participants SET project_participant_id=?
               WHERE project_decision_id=? AND project_participant_id=?""",
            (self.outsider_pp, decision_id, self.other_pp),
        )
        self.db.commit()
        self.query_grants[self.actor_id].add(VIEW_PERMISSION)

        with self.assertRaises(CommandError) as failure:
            self.app.query_endpoint.handle(QueryRequest(LIST, self.project, {}), self.actor)
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_query_rejects_project_decision_supersession_to_another_project(self):
        decision_id, foreign_decision_id = uid(57), uid(58)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        self.db.execute(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',NULL)""",
            (foreign_decision_id, self.other_project, "Foreign decision",
             "Foreign project decision", None, self.outsider_id, NOW),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            "UPDATE project_decisions SET supersedes_decision_id=? WHERE project_decision_id=?",
            (foreign_decision_id, decision_id),
        )
        self.db.commit()
        self.query_grants[self.actor_id].add(VIEW_PERMISSION)

        with self.assertRaises(CommandError) as failure:
            self.app.query_endpoint.handle(QueryRequest(LIST, self.project, {}), self.actor)
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_acknowledgement_is_own_subject_only_and_idempotent_for_same_current_state(self):
        self.command_grants[self.actor_id].add(ACKNOWLEDGE)
        decision_id = uid(61)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        own_row = self.db.execute(
            "SELECT project_decision_participant_id FROM project_decision_participants "
            "WHERE project_decision_id=? AND project_participant_id=?",
            (decision_id, self.actor_pp),
        ).fetchone()[0]
        other_row = self.db.execute(
            "SELECT project_decision_participant_id FROM project_decision_participants "
            "WHERE project_decision_id=? AND project_participant_id=?",
            (decision_id, self.other_pp),
        ).fetchone()[0]
        with self.assertRaises(CommandError) as denied:
            self.app.command_endpoint.handle(
                CommandRequest(ACKNOWLEDGE, self.project, {
                    "participant_row_id": other_row, "outcome": "ACKNOWLEDGED", "comment": None,
                }), self.actor,
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        before = self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        payload = {"participant_row_id": own_row, "outcome": "ACKNOWLEDGED", "comment": None}
        first = self.app.command_endpoint.handle(CommandRequest(ACKNOWLEDGE, self.project, payload), self.actor)
        second = self.app.command_endpoint.handle(CommandRequest(ACKNOWLEDGE, self.project, payload), self.actor)
        self.assertEqual(first, {"status": "ACKNOWLEDGED", "changed": True, "first_response_at": NOW})
        self.assertEqual(second, {"status": "ACKNOWLEDGED", "changed": False, "first_response_at": NOW})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], before + 1)
        status, acknowledged_at = self.db.execute(
            "SELECT acknowledgement_status,acknowledged_at FROM project_decision_participants "
            "WHERE project_decision_participant_id=?", (own_row,),
        ).fetchone()
        self.assertEqual((status, acknowledged_at), ("ACKNOWLEDGED", NOW))

    def test_acknowledgement_rejects_participant_row_with_foreign_decision_reference(self):
        self.command_grants[self.actor_id].add(ACKNOWLEDGE)
        decision_id, foreign_decision_id = uid(68), uid(69)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        own_row = self.db.execute(
            "SELECT project_decision_participant_id FROM project_decision_participants "
            "WHERE project_decision_id=? AND project_participant_id=?",
            (decision_id,self.actor_pp),
        ).fetchone()[0]
        self.db.execute(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',NULL)""",
            (foreign_decision_id,self.other_project,"Foreign","Foreign",None,self.outsider_id,NOW),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            "UPDATE project_decision_participants SET project_decision_id=? "
            "WHERE project_decision_participant_id=?",
            (foreign_decision_id,own_row),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(
                CommandRequest(ACKNOWLEDGE,self.project,{
                    "participant_row_id":own_row,"outcome":"ACKNOWLEDGED","comment":None,
                }),self.actor,
            )
        self.assertEqual(failure.exception.code,"NOT_FOUND")
        self.assertEqual(self.db.execute(
            "SELECT acknowledgement_status FROM project_decision_participants "
            "WHERE project_decision_participant_id=?",(own_row,),
        ).fetchone()[0],"PENDING")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM project_decision_participant_responses WHERE project_decision_participant_id=?",
            (own_row,),
        ).fetchone()[0],0)

    def test_response_history_is_durable_and_idempotency_receipt_replays_exact_result(self):
        self.command_grants[self.actor_id].add(ACKNOWLEDGE)
        decision_id = uid(69)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        row_id = self.db.execute(
            "SELECT project_decision_participant_id FROM project_decision_participants "
            "WHERE project_decision_id=? AND project_participant_id=?",
            (decision_id, self.actor_pp),
        ).fetchone()[0]
        payload = {"participant_row_id": row_id, "outcome": "ACKNOWLEDGED", "comment": None}
        before_audit = self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        first = self.app.command_endpoint.handle(
            CommandRequest(ACKNOWLEDGE, self.project, payload, "decision-ack-69"), self.actor
        )
        after_first = self.db.execute(
            "SELECT response_id,outcome,comment,responded_by_user_id,occurred_at,supersedes_response_id "
            "FROM project_decision_participant_responses WHERE project_decision_participant_id=?",
            (row_id,),
        ).fetchall()
        receipt_count = self.db.execute(
            "SELECT COUNT(*) FROM command_idempotency_receipts WHERE project_id=? AND actor_user_id=? "
            "AND command_name=? AND idempotency_key=?",
            (self.project, self.actor_id, ACKNOWLEDGE, "decision-ack-69"),
        ).fetchone()[0]
        second = self.app.command_endpoint.handle(
            CommandRequest(ACKNOWLEDGE, self.project, payload, "decision-ack-69"), self.actor
        )
        self.assertEqual(first, second)
        self.assertEqual(len(after_first), 1)
        self.assertEqual(receipt_count, 1)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM project_decision_participant_responses WHERE project_decision_participant_id=?",
                (row_id,),
            ).fetchone()[0],
            1,
        )
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], before_audit + 1)
        same_state = self.app.command_endpoint.handle(
            CommandRequest(ACKNOWLEDGE, self.project, payload, "decision-ack-69-retry"), self.actor
        )
        self.assertEqual(same_state["changed"], False)
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM project_decision_participant_responses WHERE project_decision_participant_id=?",
                (row_id,),
            ).fetchone()[0],
            1,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE object_id=? AND action_code IN (?,?)",
                (row_id, "PROJECT_DECISION_ACKNOWLEDGED", "PROJECT_DECISION_DISAGREED"),
            ).fetchone()[0],
            1,
        )
        changed_payload = dict(payload, outcome="DISAGREED", comment="changed request")
        with self.assertRaises(CommandError) as reused:
            self.app.command_endpoint.handle(
                CommandRequest(ACKNOWLEDGE, self.project, changed_payload, "decision-ack-69"), self.actor
            )
        self.assertEqual(reused.exception.code, "IDEMPOTENCY_KEY_REUSED")
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM project_decision_participant_responses WHERE project_decision_participant_id=?",
                (row_id,),
            ).fetchone()[0],
            1,
        )

    def test_acknowledgement_rejects_response_history_from_another_decision(self):
        self.command_grants[self.other_id].add(CREATE)
        self.command_grants[self.actor_id].add(ACKNOWLEDGE)
        first_decision, second_decision = uid(201), uid(202)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(first_decision)), self.actor
        )
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(second_decision)), self.other_actor
        )
        participant_row = self.db.execute(
            "SELECT project_decision_participant_id FROM project_decision_participants "
            "WHERE project_decision_id=? AND project_participant_id=?",
            (first_decision, self.actor_pp),
        ).fetchone()[0]
        # Bypass the write-time scope trigger to exercise the defensive command check
        # against an already-corrupt persisted response. Composite FKs remain enabled.
        self.db.execute("DROP TRIGGER trg_project_decision_response_scope_insert")
        self.db.execute(
            """INSERT INTO project_decision_participant_responses
               (response_id,project_id,project_decision_id,project_decision_participant_id,
                outcome,comment,responded_by_user_id,occurred_at,supersedes_response_id)
               VALUES(?,?,?,?,?,?,?,?,NULL)""",
            (uid(203),self.project,second_decision,participant_row,
             "ACKNOWLEDGED",None,self.actor_id,NOW),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.app.command_endpoint.handle(
                CommandRequest(ACKNOWLEDGE,self.project,{
                    "participant_row_id":participant_row,"outcome":"ACKNOWLEDGED","comment":None,
                }),self.actor,
            )
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")
        self.assertEqual(
            self.db.execute(
                "SELECT acknowledgement_status FROM project_decision_participants "
                "WHERE project_decision_participant_id=?",(participant_row,),
            ).fetchone()[0],
            "PENDING",
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM project_decision_participant_responses "
                "WHERE project_decision_participant_id=?",(participant_row,),
            ).fetchone()[0],
            1,
        )

    def test_disagreement_requires_comment_and_not_required_is_terminal(self):
        self.command_grants[self.actor_id].add(ACKNOWLEDGE)
        decision_id = uid(62)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        row_id = self.db.execute(
            "SELECT project_decision_participant_id FROM project_decision_participants "
            "WHERE project_decision_id=? AND project_participant_id=?",
            (decision_id, self.actor_pp),
        ).fetchone()[0]
        with self.assertRaises(CommandError) as invalid:
            self.app.command_endpoint.handle(
                CommandRequest(ACKNOWLEDGE, self.project, {
                    "participant_row_id": row_id, "outcome": "DISAGREED", "comment": " ",
                }), self.actor,
            )
        self.assertEqual(invalid.exception.code, "INVALID_REQUEST")
        self.db.execute(
            "UPDATE project_decision_participants SET acknowledgement_status='NOT_REQUIRED' "
            "WHERE project_decision_participant_id=?", (row_id,),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as terminal:
            self.app.command_endpoint.handle(
                CommandRequest(ACKNOWLEDGE, self.project, {
                    "participant_row_id": row_id, "outcome": "ACKNOWLEDGED", "comment": None,
                }), self.actor,
            )
        self.assertEqual(terminal.exception.code, "STATE_CONFLICT")

    def test_opposite_acknowledgement_preserves_first_timestamp(self):
        self.command_grants[self.actor_id].add(ACKNOWLEDGE)
        decision_id = uid(63)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        row_id = self.db.execute(
            "SELECT project_decision_participant_id FROM project_decision_participants "
            "WHERE project_decision_id=? AND project_participant_id=?",
            (decision_id, self.actor_pp),
        ).fetchone()[0]
        first = self.app.command_endpoint.handle(
            CommandRequest(ACKNOWLEDGE, self.project, {
                "participant_row_id": row_id, "outcome": "ACKNOWLEDGED", "comment": None,
            }), self.actor,
        )
        changed = self.app.command_endpoint.handle(
            CommandRequest(ACKNOWLEDGE, self.project, {
                "participant_row_id": row_id, "outcome": "DISAGREED", "comment": "Reason",
            }), self.actor,
        )
        self.assertEqual(first["first_response_at"], changed["first_response_at"])
        self.assertEqual(
            self.db.execute("SELECT acknowledgement_status,acknowledged_at FROM project_decision_participants "
                            "WHERE project_decision_participant_id=?", (row_id,)).fetchone(),
            ("DISAGREED", NOW),
        )
        history = self.db.execute(
            "SELECT response_id,outcome,supersedes_response_id FROM project_decision_participant_responses "
            "WHERE project_decision_participant_id=? ORDER BY occurred_at,response_id",
            (row_id,),
        ).fetchall()
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0][1:], ("ACKNOWLEDGED", None))
        self.assertEqual(history[1][1:], ("DISAGREED", history[0][0]))

    def test_supersession_creates_fresh_snapshot_and_rejects_second_successor(self):
        decision_id, successor_id = uid(64), uid(65)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        result = self.app.command_endpoint.handle(
            CommandRequest(SUPERSEDE, self.project, {
                "predecessor_id": decision_id, "successor_id": successor_id,
                "title": "Revised", "decision_text": "New text", "rationale": "New rationale",
            }), self.actor,
        )
        self.assertEqual(result, {"successor_id": successor_id.hex(), "participant_count": 2})
        self.assertEqual(
            self.db.execute("SELECT status FROM project_decisions WHERE project_decision_id=?",
                            (decision_id,)).fetchone()[0], "SUPERSEDED",
        )
        self.assertEqual(
            self.db.execute("SELECT supersedes_decision_id FROM project_decisions WHERE project_decision_id=?",
                            (successor_id,)).fetchone()[0], decision_id,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM project_decision_participants WHERE project_decision_id=?",
                            (successor_id,)).fetchone()[0], 2,
        )
        with self.assertRaises(CommandError) as second:
            self.app.command_endpoint.handle(
                CommandRequest(SUPERSEDE, self.project, {
                    "predecessor_id": decision_id, "successor_id": uid(66),
                    "title": "Third", "decision_text": "Text", "rationale": None,
                }), self.actor,
            )
        self.assertEqual(second.exception.code, "STATE_CONFLICT")

    def test_supersession_rejects_self_and_chain_cycle(self):
        decision_id, successor_id = uid(67), uid(68)
        self.app.command_endpoint.handle(
            CommandRequest(CREATE, self.project, self.request(decision_id)), self.actor
        )
        with self.assertRaises(CommandError) as self_link:
            self.app.command_endpoint.handle(
                CommandRequest(SUPERSEDE, self.project, {
                    "predecessor_id": decision_id, "successor_id": decision_id,
                    "title": "Bad", "decision_text": "Bad", "rationale": None,
                }), self.actor,
            )
        self.assertEqual(self_link.exception.code, "DOMAIN_INVARIANT")
        self.app.command_endpoint.handle(
            CommandRequest(SUPERSEDE, self.project, {
                "predecessor_id": decision_id, "successor_id": successor_id,
                "title": "Second", "decision_text": "Text", "rationale": None,
            }), self.actor,
        )
        with self.assertRaises(CommandError) as cycle:
            self.app.command_endpoint.handle(
                CommandRequest(SUPERSEDE, self.project, {
                    "predecessor_id": successor_id, "successor_id": decision_id,
                    "title": "Cycle", "decision_text": "Text", "rationale": None,
                }), self.actor,
            )
        self.assertEqual(cycle.exception.code, "DOMAIN_INVARIANT")

    def test_unknown_command_and_query_are_not_registered(self):
        with self.assertRaises(CommandError):
            self.app.command_endpoint.handle(
                CommandRequest("project.decision.unknown", self.project, {}), self.actor
            )
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("project.decision.get", self.project, {}), self.actor
            )


if __name__ == "__main__":
    unittest.main()
