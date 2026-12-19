"""CI-only executable reference for approved ProjectDecision mutations.

Uses the canonical SQLite schema plus two TEMP tables for response history and
request idempotency. TEMP tables are test harness fixtures, not proposed
canonical schema or production persistence design. SQLite does not prove
MySQL/InnoDB concurrency behavior.
"""
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-19T12:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class DomainError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class ProjectDecisionReference:
    """Small transaction-owning CI reference; not a production handler."""

    def __init__(self, db):
        self.db = db
        self.clock = 0
        self.event_seq = 1000
        db.executescript("""
            CREATE TEMP TABLE ci_response_history (
                history_id BLOB PRIMARY KEY,
                participant_row_id BLOB NOT NULL,
                actor_user_id BLOB NOT NULL,
                outcome TEXT NOT NULL,
                comment TEXT,
                occurred_at TEXT NOT NULL
            );
            CREATE TEMP TABLE ci_request_idempotency (
                actor_user_id BLOB NOT NULL,
                command_name TEXT NOT NULL,
                target_id BLOB NOT NULL,
                request_key TEXT NOT NULL,
                payload_hash TEXT NOT NULL,
                result_json TEXT NOT NULL,
                PRIMARY KEY(actor_user_id, command_name, target_id, request_key)
            );
        """)

    def timestamp(self):
        self.clock += 1
        return f"2026-12-19T12:00:{self.clock:02d}.000000Z"

    def audit(self, project_id, actor_id, action, object_type, object_id, context=None):
        self.event_seq += 1
        workspace_id = self.db.execute(
            "SELECT workspace_id FROM projects WHERE project_id=?", (project_id,)
        ).fetchone()[0]
        self.db.execute(
            """INSERT INTO audit_events
               (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                object_type,object_id,occurred_at,result,denial_reason,delegation_id,context_reference)
               VALUES(?,?,?,?,?,?,?,?, 'SUCCESS',NULL,NULL,?)""",
            (uid(self.event_seq), workspace_id, project_id, actor_id, action,
             object_type, object_id, self.timestamp(), context),
        )

    @staticmethod
    def payload_hash(payload):
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    def _idempotency_lookup(self, actor_id, command, target_id, key, payload):
        row = self.db.execute(
            """SELECT payload_hash,result_json FROM ci_request_idempotency
               WHERE actor_user_id=? AND command_name=? AND target_id=? AND request_key=?""",
            (actor_id, command, target_id, key),
        ).fetchone()
        if row is None:
            return None
        if row[0] != self.payload_hash(payload):
            raise DomainError("IDEMPOTENCY_CONFLICT")
        return json.loads(row[1])

    def _idempotency_store(self, actor_id, command, target_id, key, payload, result):
        self.db.execute(
            """INSERT INTO ci_request_idempotency
               (actor_user_id,command_name,target_id,request_key,payload_hash,result_json)
               VALUES(?,?,?,?,?,?)""",
            (actor_id, command, target_id, key, self.payload_hash(payload),
             json.dumps(result, sort_keys=True)),
        )

    def acknowledge(self, actor_id, participant_row_id, outcome, comment, request_key):
        if outcome not in ("ACKNOWLEDGED", "DISAGREED"):
            raise DomainError("INVALID_REQUEST")
        if outcome == "DISAGREED" and (not isinstance(comment, str) or not comment.strip()):
            raise DomainError("INVALID_REQUEST")
        payload = {"outcome": outcome, "comment": comment}
        command = "project.decision.acknowledge"
        with self.db:
            replay = self._idempotency_lookup(
                actor_id, command, participant_row_id, request_key, payload
            )
            if replay is not None:
                return replay
            row = self.db.execute(
                """SELECT pdp.project_id,pdp.project_decision_id,pdp.project_participant_id,
                          pdp.acknowledgement_status,pdp.acknowledged_at,pp.user_id,pp.status
                   FROM project_decision_participants pdp
                   JOIN project_participants pp
                     ON pp.project_id=pdp.project_id
                    AND pp.project_participant_id=pdp.project_participant_id
                   WHERE pdp.project_decision_participant_id=?""",
                (participant_row_id,),
            ).fetchone()
            if row is None or row[5] != actor_id or row[6] != "ACTIVE":
                raise DomainError("FORBIDDEN")
            project_id, decision_id, _, current, first_at, _, _ = row
            if current == "NOT_REQUIRED":
                raise DomainError("STATE_CONFLICT")
            if current == outcome:
                result = {"status": current, "changed": False}
                self._idempotency_store(actor_id, command, participant_row_id,
                                        request_key, payload, result)
                return result
            if current not in ("PENDING", "ACKNOWLEDGED", "DISAGREED"):
                raise DomainError("STATE_CONFLICT")
            occurred_at = self.timestamp()
            if current == "PENDING":
                self.db.execute(
                    """UPDATE project_decision_participants
                       SET acknowledgement_status=?,acknowledged_at=?,comment=?
                       WHERE project_decision_participant_id=?""",
                    (outcome, occurred_at, comment, participant_row_id),
                )
            else:
                # The current physical row stores the latest outcome/comment;
                # the TEMP history preserves each accepted action in CI.
                self.db.execute(
                    """UPDATE project_decision_participants
                       SET acknowledgement_status=?,comment=?
                       WHERE project_decision_participant_id=?""",
                    (outcome, comment, participant_row_id),
                )
            self.db.execute(
                """INSERT INTO ci_response_history
                   VALUES(?,?,?,?,?,?)""",
                (uid(self.event_seq + self.clock + 100), participant_row_id,
                 actor_id, outcome, comment, occurred_at),
            )
            action = ("PROJECT_DECISION_ACKNOWLEDGED" if outcome == "ACKNOWLEDGED"
                      else "PROJECT_DECISION_DISAGREED")
            self.audit(project_id, actor_id, action, "PROJECT_DECISION_PARTICIPANT",
                       participant_row_id, f"decision:{decision_id.hex()}")
            result = {"status": outcome, "changed": True, "first_response_at":
                      first_at or occurred_at}
            self._idempotency_store(actor_id, command, participant_row_id,
                                    request_key, payload, result)
            return result

    def supersede(self, actor_id, project_id, predecessor_id, successor_id,
                  title, decision_text, rationale, request_key):
        payload = {"successor_id": successor_id.hex(), "title": title,
                   "decision_text": decision_text, "rationale": rationale}
        command = "project.decision.supersede"
        with self.db:
            replay = self._idempotency_lookup(
                actor_id, command, predecessor_id, request_key, payload
            )
            if replay is not None:
                return replay
            pred = self.db.execute(
                """SELECT project_id,title,decision_text,rationale,recorded_by_user_id,status
                   FROM project_decisions WHERE project_decision_id=?""",
                (predecessor_id,),
            ).fetchone()
            if pred is None or pred[0] != project_id:
                raise DomainError("NOT_FOUND")
            if predecessor_id == successor_id:
                raise DomainError("DOMAIN_INVARIANT")
            if pred[5] != "RECORDED":
                raise DomainError("STATE_CONFLICT")
            existing = self.db.execute(
                "SELECT 1 FROM project_decisions WHERE supersedes_decision_id=?",
                (predecessor_id,),
            ).fetchone()
            if existing:
                raise DomainError("STATE_CONFLICT")
            # Walk predecessor ancestry: reject a cycle, and ensure each link
            # belongs to the same Project. The new node is not yet persisted.
            seen = {successor_id}
            cursor = predecessor_id
            while cursor is not None:
                if cursor in seen:
                    raise DomainError("DOMAIN_INVARIANT")
                seen.add(cursor)
                link = self.db.execute(
                    """SELECT project_id,supersedes_decision_id FROM project_decisions
                       WHERE project_decision_id=?""", (cursor,)
                ).fetchone()
                if link is None or link[0] != project_id:
                    raise DomainError("DOMAIN_INVARIANT")
                cursor = link[1]
            participants = self.db.execute(
                """SELECT project_participant_id FROM project_participants
                   WHERE project_id=? AND status='ACTIVE'
                   ORDER BY project_participant_id""", (project_id,)
            ).fetchall()
            if not participants:
                raise DomainError("DOMAIN_INVARIANT")
            created_at = self.timestamp()
            self.db.execute(
                """INSERT INTO project_decisions
                   (project_decision_id,project_id,title,decision_text,rationale,
                    recorded_by_user_id,recorded_at,status,supersedes_decision_id)
                   VALUES(?,?,?,?,?,?,?,'RECORDED',?)""",
                (successor_id, project_id, title, decision_text, rationale,
                 actor_id, created_at, predecessor_id),
            )
            self.db.execute(
                "UPDATE project_decisions SET status='SUPERSEDED' WHERE project_decision_id=?",
                (predecessor_id,),
            )
            for index, (participant_id,) in enumerate(participants):
                self.db.execute(
                    """INSERT INTO project_decision_participants
                       (project_decision_participant_id,project_id,project_decision_id,
                        project_participant_id,participation_role,acknowledgement_status,
                        acknowledged_at,comment)
                       VALUES(?,?,?,?,?,'PENDING',NULL,NULL)""",
                    (uid(5000 + self.event_seq + index), project_id, successor_id,
                     participant_id, "AUTHOR" if participant_id == self._participant_for(actor_id, project_id)
                     else "INFORMED"),
                )
            self.audit(project_id, actor_id, "PROJECT_DECISION_CREATED",
                       "PROJECT_DECISION", successor_id,
                       f"supersedes:{predecessor_id.hex()}")
            result = {"successor_id": successor_id.hex(), "participant_count": len(participants)}
            self._idempotency_store(actor_id, command, predecessor_id,
                                    request_key, payload, result)
            return result

    def _participant_for(self, actor_id, project_id):
        row = self.db.execute(
            """SELECT project_participant_id FROM project_participants
               WHERE user_id=? AND project_id=? AND status='ACTIVE'""",
            (actor_id, project_id),
        ).fetchone()
        if row is None:
            raise DomainError("FORBIDDEN")
        return row[0]


class ProjectDecisionMutationReferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "clm.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(3)
        self.actor, self.other = uid(4), uid(5)
        self.actor_pp, self.other_pp, self.other_project_pp = uid(6), uid(7), uid(8)
        for user in (self.actor, self.other):
            self.db.execute("INSERT INTO users VALUES(?,?,?)", (user, "ACTIVE", NOW))
        self.db.execute("INSERT INTO workspaces VALUES(?,?,?,?)",
                        (self.workspace, "W", "ACTIVE", NOW))
        for project in (self.project, self.other_project):
            self.db.execute(
                """INSERT INTO projects(project_id,workspace_id,name,status,created_at)
                   VALUES(?,?,?,'ACTIVE',?)""",
                (project, self.workspace, "P", NOW),
            )
        for pp, project, user in (
            (self.actor_pp, self.project, self.actor),
            (self.other_pp, self.project, self.other),
            (self.other_project_pp, self.other_project, self.other),
        ):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,'ACTIVE',?,NULL)""", (pp, project, user, NOW)
            )
        self.db.commit()
        self.ref = ProjectDecisionReference(self.db)
        self.decision = self.add_decision(100, self.project, None)
        self.own_row = self.add_participant_row(200, self.decision, self.actor_pp)
        self.other_row = self.add_participant_row(201, self.decision, self.other_pp)

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def add_decision(self, n, project, predecessor):
        self.db.execute(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',?)""",
            (uid(n), project, "Decision", "Text", "Reason", self.actor, NOW, predecessor),
        )
        self.db.commit()
        return uid(n)

    def add_participant_row(self, n, decision, pp, status="PENDING"):
        self.db.execute(
            """INSERT INTO project_decision_participants
               (project_decision_participant_id,project_id,project_decision_id,
                project_participant_id,participation_role,acknowledgement_status,
                acknowledged_at,comment)
               VALUES(?,?,?,?,?,?,NULL,NULL)""",
            (uid(n), self.project, decision, pp, "INFORMED", status),
        )
        self.db.commit()
        return uid(n)

    def test_acknowledgement_initial_and_disagreement_comment(self):
        result = self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "ack-1")
        self.assertTrue(result["changed"])
        status, at = self.db.execute(
            "SELECT acknowledgement_status,acknowledged_at FROM project_decision_participants WHERE project_decision_participant_id=?",
            (self.own_row,),
        ).fetchone()
        self.assertEqual(status, "ACKNOWLEDGED")
        self.assertIsNotNone(at)
        with self.assertRaises(DomainError) as error:
            self.ref.acknowledge(self.other, self.other_row, "DISAGREED", " ", "dis-1")
        self.assertEqual(error.exception.code, "INVALID_REQUEST")
        result = self.ref.acknowledge(self.other, self.other_row, "DISAGREED", "Reason", "dis-2")
        self.assertEqual(result["status"], "DISAGREED")

    def test_not_required_is_terminal(self):
        self.db.execute(
            """UPDATE project_decision_participants
               SET acknowledgement_status='NOT_REQUIRED'
               WHERE project_decision_participant_id=?""", (self.own_row,)
        )
        self.db.commit()
        with self.assertRaises(DomainError) as error:
            self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "nr-1")
        self.assertEqual(error.exception.code, "STATE_CONFLICT")

    def test_own_row_only(self):
        with self.assertRaises(DomainError) as error:
            self.ref.acknowledge(self.actor, self.other_row, "ACKNOWLEDGED", None, "own-1")
        self.assertEqual(error.exception.code, "FORBIDDEN")

    def test_same_outcome_retry_is_idempotent_and_does_not_duplicate_audit(self):
        self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "ack-2")
        count = self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        result = self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "ack-3")
        self.assertFalse(result["changed"])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], count)

    def test_same_key_different_payload_is_idempotency_conflict(self):
        self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "key-1")
        with self.assertRaises(DomainError) as error:
            self.ref.acknowledge(self.actor, self.own_row, "DISAGREED", "Changed mind", "key-1")
        self.assertEqual(error.exception.code, "IDEMPOTENCY_CONFLICT")

    def test_opposite_outcome_change_preserves_history_and_first_timestamp(self):
        self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "change-1")
        first_at = self.db.execute(
            "SELECT acknowledged_at FROM project_decision_participants WHERE project_decision_participant_id=?",
            (self.own_row,),
        ).fetchone()[0]
        self.ref.acknowledge(self.actor, self.own_row, "DISAGREED", "Changed mind", "change-2")
        current, current_at = self.db.execute(
            "SELECT acknowledgement_status,acknowledged_at FROM project_decision_participants WHERE project_decision_participant_id=?",
            (self.own_row,),
        ).fetchone()
        self.assertEqual(current, "DISAGREED")
        self.assertEqual(current_at, first_at)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM ci_response_history WHERE participant_row_id=?", (self.own_row,)
        ).fetchone()[0], 2)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE object_id=?", (self.own_row,)
        ).fetchone()[0], 2)

    def test_supersession_creates_fresh_snapshot_and_preserves_predecessor_content(self):
        before = self.db.execute(
            "SELECT title,decision_text,rationale FROM project_decisions WHERE project_decision_id=?",
            (self.decision,),
        ).fetchone()
        successor = uid(300)
        result = self.ref.supersede(self.actor, self.project, self.decision, successor,
                                    "Revised", "New text", "New rationale", "sup-1")
        self.assertEqual(result["participant_count"], 2)
        after = self.db.execute(
            "SELECT title,decision_text,rationale,status FROM project_decisions WHERE project_decision_id=?",
            (self.decision,),
        ).fetchone()
        self.assertEqual(after[:3], before)
        self.assertEqual(after[3], "SUPERSEDED")
        rows = self.db.execute(
            "SELECT project_participant_id FROM project_decision_participants WHERE project_decision_id=? ORDER BY project_participant_id",
            (successor,),
        ).fetchall()
        self.assertEqual([r[0] for r in rows], [self.actor_pp, self.other_pp])
        audit = self.db.execute(
            "SELECT action_code,context_reference FROM audit_events WHERE object_id=?",
            (successor,),
        ).fetchone()
        self.assertEqual(audit[0], "PROJECT_DECISION_CREATED")
        self.assertIn(self.decision.hex(), audit[1])

    def test_second_successor_and_non_current_predecessor_are_rejected(self):
        first_successor = uid(301)
        self.ref.supersede(self.actor, self.project, self.decision, first_successor,
                           "D2", "T2", "R2", "sup-2")
        with self.assertRaises(DomainError) as error:
            self.ref.supersede(self.actor, self.project, self.decision, uid(302),
                               "D3", "T3", "R3", "sup-3")
        self.assertEqual(error.exception.code, "STATE_CONFLICT")
        with self.assertRaises(DomainError) as error:
            self.ref.supersede(self.actor, self.project, self.decision, uid(303),
                               "D3", "T3", "R3", "sup-4")
        self.assertEqual(error.exception.code, "STATE_CONFLICT")

    def test_self_and_cross_project_supersession_are_rejected(self):
        with self.assertRaises(DomainError) as error:
            self.ref.supersede(self.actor, self.project, self.decision, self.decision,
                               "D", "T", "R", "sup-self")
        self.assertEqual(error.exception.code, "DOMAIN_INVARIANT")
        other_decision = self.add_decision(400, self.other_project, None)
        with self.assertRaises(DomainError) as error:
            self.ref.supersede(self.actor, self.project, other_decision, uid(401),
                               "D", "T", "R", "sup-cross")
        self.assertEqual(error.exception.code, "NOT_FOUND")

    def test_supersession_cycle_is_rejected(self):
        successor = uid(410)
        self.ref.supersede(self.actor, self.project, self.decision, successor,
                           "D2", "T2", "R2", "sup-cycle-1")
        with self.assertRaises(DomainError) as error:
            self.ref.supersede(self.actor, self.project, successor, self.decision,
                               "D3", "T3", "R3", "sup-cycle-2")
        self.assertEqual(error.exception.code, "DOMAIN_INVARIANT")

    def test_failed_supersession_rolls_back_successor_snapshot_and_audit(self):
        before_audit = self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        original_audit = self.ref.audit

        def fail_after_snapshot(*args, **kwargs):
            raise DomainError("INTERNAL_ERROR")

        self.ref.audit = fail_after_snapshot
        with self.assertRaises(DomainError):
            self.ref.supersede(self.actor, self.project, self.decision, uid(402),
                               "D2", "T2", "R2", "sup-rollback")
        self.ref.audit = original_audit
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM project_decisions WHERE project_decision_id=?", (uid(402),)
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM project_decision_participants WHERE project_decision_id=?",
            (uid(402),)
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], before_audit)
        status = self.db.execute(
            "SELECT status FROM project_decisions WHERE project_decision_id=?", (self.decision,)
        ).fetchone()[0]
        self.assertEqual(status, "RECORDED")


if __name__ == "__main__":
    unittest.main()
