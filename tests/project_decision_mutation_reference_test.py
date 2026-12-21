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


# The mutation reference now dispatches through the shared Command Layer.
from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandDefinition, CommandDispatcher,
    CommandError, CommandRegistry, CommandRequest, LockBackend, LockPlan,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.command_layer.repositories import WriteRepository


DomainError = CommandError


class NoopLocks(LockBackend):
    """CI lock adapter: records the pipeline boundary, not InnoDB lock behavior."""
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class ProjectDecisionReference:
    """CI-only ProjectDecision handlers routed through CommandExecutionPipeline."""

    def __init__(self, db):
        self.db = db
        self.clock = 0
        self.event_seq = 1000
        self.grants = {}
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
        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="project.decision.acknowledge",
            permission_code="project.decision.acknowledge",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            subject_participant_id_resolver=self._resolve_subject_participant,
            own_subject_only=True,
            handler=self._acknowledge,
        ))
        registry.register(CommandDefinition(
            name="project.decision.supersede",
            permission_code="project.decision.create",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=self._supersede,
        ))
        registry.freeze()
        self.dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: db),
            authorization_resolver=self._resolve_authorization,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_writer=self._write_audit,
        )

    def _resolve_subject_participant(self, uow, payload, actor, project_id):
        row = uow.execute(
            """SELECT project_participant_id FROM project_decision_participants
               WHERE project_decision_participant_id=? AND project_id=?""",
            (payload["participant_row_id"], project_id),
        ).fetchone()
        if row is None:
            raise CommandError("NOT_FOUND", "ProjectDecisionParticipant not found")
        return row[0]

    def timestamp(self):
        self.clock += 1
        return f"2026-12-19T12:00:{self.clock:02d}.000000Z"

    @staticmethod
    def payload_hash(payload):
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()

    def _resolve_authorization(self, uow, actor, project_id, permission_code):
        row = uow.execute(
            """SELECT pp.project_participant_id,pp.project_id,u.status,pp.status
               FROM project_participants pp
               JOIN users u ON u.user_id=pp.user_id
               WHERE pp.user_id=? AND pp.project_id=?""",
            (actor.actor_user_id, project_id),
        ).fetchone()
        active = bool(row and row[2] == "ACTIVE" and row[3] == "ACTIVE")
        granted = permission_code in self.grants.get(actor.actor_user_id, set())
        return AuthorizationFacts(
            user_active=active,
            participant_active=active,
            participant_id=row[0] if row else uid(0xFFFF),
            participant_user_id=actor.actor_user_id,
            participant_project_id=row[1] if row else project_id,
            direct_grant_valid=granted,
            grant_project_id=project_id,
            grant_permission_code=permission_code,
        )

    def _idempotency_lookup(self, repo, actor_id, command, target_id, key, payload):
        if not isinstance(key, str) or not key.strip():
            raise CommandError("INVALID_REQUEST", "request_key is required")
        row = repo.fetch_one(
            """SELECT payload_hash,result_json FROM ci_request_idempotency
               WHERE actor_user_id=? AND command_name=? AND target_id=? AND request_key=?""",
            (actor_id, command, target_id, key),
        )
        if row is None:
            return None
        if row[0] != self.payload_hash(payload):
            raise CommandError("STATE_CONFLICT", "idempotency key reused with a different payload")
        return json.loads(row[1])

    def _idempotency_store(self, repo, actor_id, command, target_id, key, payload, result):
        repo.execute_write(
            """INSERT INTO ci_request_idempotency
               (actor_user_id,command_name,target_id,request_key,payload_hash,result_json)
               VALUES(?,?,?,?,?,?)""",
            (actor_id, command, target_id, key, self.payload_hash(payload),
             json.dumps(result, sort_keys=True)),
        )

    def _acknowledge(self, context, payload):
        required = {"participant_row_id", "outcome", "comment", "request_key"}
        if set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid acknowledgement payload")
        outcome, comment = payload["outcome"], payload["comment"]
        if outcome not in ("ACKNOWLEDGED", "DISAGREED"):
            raise CommandError("INVALID_REQUEST", "unsupported acknowledgement outcome")
        if outcome == "DISAGREED" and (not isinstance(comment, str) or not comment.strip()):
            raise CommandError("INVALID_REQUEST", "disagreement comment is required")
        repo = WriteRepository(context)
        target_id = payload["participant_row_id"]
        command = "project.decision.acknowledge"
        replay = self._idempotency_lookup(
            repo, context.actor.actor_user_id, command, target_id,
            payload["request_key"], {"outcome": outcome, "comment": comment},
        )
        if replay is not None:
            return {**replay, "_audit": None}
        row = repo.fetch_one(
            """SELECT pdp.project_id,pdp.project_decision_id,pdp.acknowledgement_status,
                      pdp.acknowledged_at,pp.user_id,pp.status
               FROM project_decision_participants pdp
               JOIN project_participants pp
                 ON pp.project_id=pdp.project_id
                AND pp.project_participant_id=pdp.project_participant_id
               WHERE pdp.project_decision_participant_id=?""",
            (target_id,),
        )
        if row is None or row[0] != context.project_id:
            raise CommandError("NOT_FOUND", "ProjectDecisionParticipant not found")
        if row[4] != context.actor.actor_user_id or row[5] != "ACTIVE":
            raise CommandError("FORBIDDEN", "only the active participant may respond to their own row")
        _, decision_id, current, first_at, _, _ = row
        if current == "NOT_REQUIRED":
            raise CommandError("STATE_CONFLICT", "NOT_REQUIRED participant cannot respond")
        if current == outcome:
            result = {
                "status": current,
                "changed": False,
                "first_response_at": first_at,
            }
            self._idempotency_store(
                repo,
                context.actor.actor_user_id,
                command,
                target_id,
                payload["request_key"],
                {"outcome": outcome, "comment": comment},
                result,
            )
            return {**result, "_audit": None}
        if current not in ("PENDING", "ACKNOWLEDGED", "DISAGREED"):
            raise CommandError("STATE_CONFLICT", "unsupported acknowledgement transition")
        occurred_at = self.timestamp()
        if current == "PENDING":
            repo.execute_write(
                """UPDATE project_decision_participants
                   SET acknowledgement_status=?,acknowledged_at=?,comment=?
                   WHERE project_decision_participant_id=?""",
                (outcome, occurred_at, comment, target_id),
            )
        else:
            repo.execute_write(
                """UPDATE project_decision_participants
                   SET acknowledgement_status=?
                   WHERE project_decision_participant_id=?""",
                (outcome, target_id),
            )
        self.event_seq += 1
        repo.execute_write(
            "INSERT INTO ci_response_history VALUES(?,?,?,?,?,?)",
            (uid(self.event_seq), target_id, context.actor.actor_user_id,
             outcome, comment, occurred_at),
        )
        result = {"status": outcome, "changed": True, "first_response_at": first_at or occurred_at}
        self._idempotency_store(repo, context.actor.actor_user_id, command, target_id,
                                payload["request_key"], {"outcome": outcome, "comment": comment}, result)
        action = ("PROJECT_DECISION_ACKNOWLEDGED" if outcome == "ACKNOWLEDGED"
                  else "PROJECT_DECISION_DISAGREED")
        return {**result, "_audit": (action, "PROJECT_DECISION_PARTICIPANT",
                                      target_id, f"decision:{decision_id.hex()}")}

    def _supersede(self, context, payload):
        required = {"predecessor_id", "successor_id", "title", "decision_text",
                    "rationale", "request_key"}
        if set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid supersession payload")
        predecessor_id, successor_id = payload["predecessor_id"], payload["successor_id"]
        command = "project.decision.supersede"
        idem_payload = {"successor_id": successor_id.hex(), "title": payload["title"],
                        "decision_text": payload["decision_text"], "rationale": payload["rationale"]}
        repo = WriteRepository(context)
        replay = self._idempotency_lookup(repo, context.actor.actor_user_id, command,
                                          predecessor_id, payload["request_key"], idem_payload)
        if replay is not None:
            return {**replay, "_audit": None}
        pred = repo.fetch_one(
            """SELECT project_id,status FROM project_decisions WHERE project_decision_id=?""",
            (predecessor_id,),
        )
        if pred is None or pred[0] != context.project_id:
            raise CommandError("NOT_FOUND", "predecessor not found in Project")
        if predecessor_id == successor_id:
            raise CommandError("DOMAIN_INVARIANT", "self-supersession is prohibited")
        if pred[1] != "RECORDED":
            raise CommandError("STATE_CONFLICT", "only the effective decision may be superseded")
        existing = repo.fetch_one(
            "SELECT 1 FROM project_decisions WHERE supersedes_decision_id=?", (predecessor_id,)
        )
        if existing:
            raise CommandError("STATE_CONFLICT", "predecessor already has a successor")
        seen, cursor = {successor_id}, predecessor_id
        while cursor is not None:
            if cursor in seen:
                raise CommandError("DOMAIN_INVARIANT", "supersession cycle detected")
            seen.add(cursor)
            link = repo.fetch_one(
                "SELECT project_id,supersedes_decision_id FROM project_decisions WHERE project_decision_id=?",
                (cursor,),
            )
            if link is None or link[0] != context.project_id:
                raise CommandError("DOMAIN_INVARIANT", "supersession chain crosses Project boundary")
            cursor = link[1]
        participants = repo.fetch_all(
            """SELECT project_participant_id FROM project_participants
               WHERE project_id=? AND status='ACTIVE' ORDER BY project_participant_id""",
            (context.project_id,),
        )
        if not participants:
            raise CommandError("DOMAIN_INVARIANT", "successor snapshot cannot be empty")
        actor_pp = repo.fetch_one(
            """SELECT project_participant_id FROM project_participants
               WHERE project_id=? AND user_id=? AND status='ACTIVE'""",
            (context.project_id, context.actor.actor_user_id),
        )
        if actor_pp is None:
            raise CommandError("FORBIDDEN", "active ProjectParticipant is required")
        created_at = self.timestamp()
        repo.execute_write(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',?)""",
            (successor_id, context.project_id, payload["title"], payload["decision_text"],
             payload["rationale"], context.actor.actor_user_id, created_at, predecessor_id),
        )
        repo.execute_write(
            "UPDATE project_decisions SET status='SUPERSEDED' WHERE project_decision_id=?",
            (predecessor_id,),
        )
        for index, (participant_id,) in enumerate(participants):
            repo.execute_write(
                """INSERT INTO project_decision_participants
                   (project_decision_participant_id,project_id,project_decision_id,
                    project_participant_id,participation_role,acknowledgement_status,
                    acknowledged_at,comment)
                   VALUES(?,?,?,?,?,'PENDING',NULL,NULL)""",
                (uid(5000 + self.event_seq + index), context.project_id, successor_id,
                 participant_id, "AUTHOR" if participant_id == actor_pp[0] else "INFORMED"),
            )
        result = {"successor_id": successor_id.hex(), "participant_count": len(participants)}
        self._idempotency_store(repo, context.actor.actor_user_id, command, predecessor_id,
                                payload["request_key"], idem_payload, result)
        return {**result, "_audit": ("PROJECT_DECISION_CREATED", "PROJECT_DECISION",
                                      successor_id, f"supersedes:{predecessor_id.hex()}")}

    def _write_audit(self, context, result):
        audit = result.get("_audit") if isinstance(result, dict) else None
        if audit is None:
            return
        action, object_type, object_id, reference = audit
        repo = WriteRepository(context)
        workspace_id = repo.fetch_one(
            "SELECT workspace_id FROM projects WHERE project_id=?", (context.project_id,)
        )[0]
        self.event_seq += 1
        repo.execute_write(
            """INSERT INTO audit_events
               (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                object_type,object_id,occurred_at,result,denial_reason,delegation_id,context_reference)
               VALUES(?,?,?,?,?,?,?,?, 'SUCCESS',NULL,NULL,?)""",
            (uid(self.event_seq), workspace_id, context.project_id,
             context.actor.actor_user_id, action, object_type, object_id,
             self.timestamp(), reference),
        )

    def _dispatch(self, command, actor_id, project_id, payload):
        actor = ActorContext(actor_id)
        result = self.dispatcher.dispatch(
            CommandRequest(command, project_id, payload), actor
        )
        return {key: value for key, value in result.items() if key != "_audit"}

    def acknowledge(self, actor_id, participant_row_id, outcome, comment, request_key):
        row = self.db.execute(
            "SELECT project_id FROM project_decision_participants WHERE project_decision_participant_id=?",
            (participant_row_id,),
        ).fetchone()
        if row is None:
            raise CommandError("NOT_FOUND", "ProjectDecisionParticipant not found")
        return self._dispatch("project.decision.acknowledge", actor_id, row[0], {
            "participant_row_id": participant_row_id, "outcome": outcome,
            "comment": comment, "request_key": request_key,
        })

    def supersede(self, actor_id, project_id, predecessor_id, successor_id,
                  title, decision_text, rationale, request_key):
        return self._dispatch("project.decision.supersede", actor_id, project_id, {
            "predecessor_id": predecessor_id, "successor_id": successor_id,
            "title": title, "decision_text": decision_text, "rationale": rationale,
            "request_key": request_key,
        })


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
        self.ref.grants[self.actor] = {"project.decision.acknowledge", "project.decision.create"}
        self.ref.grants[self.other] = {"project.decision.acknowledge", "project.decision.create"}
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

    def test_acknowledgement_does_not_create_or_bypass_permission_grant(self):
        self.ref.grants[self.actor].discard("project.decision.acknowledge")
        before = self.db.execute(
            "SELECT acknowledgement_status FROM project_decision_participants WHERE project_decision_participant_id=?",
            (self.own_row,),
        ).fetchone()[0]
        with self.assertRaises(DomainError) as error:
            self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "no-grant-ack")
        self.assertEqual(error.exception.code, "FORBIDDEN")
        self.assertEqual(self.ref.grants[self.actor], {"project.decision.create"})
        self.assertEqual(self.db.execute(
            "SELECT acknowledgement_status FROM project_decision_participants WHERE project_decision_participant_id=?",
            (self.own_row,),
        ).fetchone()[0], before)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 0)

    def test_supersession_does_not_create_or_bypass_permission_grant(self):
        self.ref.grants[self.actor].discard("project.decision.create")
        with self.assertRaises(DomainError) as error:
            self.ref.supersede(self.actor, self.project, self.decision, uid(399),
                               "D2", "T2", "R2", "no-grant-sup")
        self.assertEqual(error.exception.code, "FORBIDDEN")
        self.assertEqual(self.ref.grants[self.actor], {"project.decision.acknowledge"})
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM project_decisions WHERE project_decision_id=?", (uid(399),)
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 0)

    def test_own_row_only(self):
        with self.assertRaises(DomainError) as error:
            self.ref.acknowledge(self.actor, self.other_row, "ACKNOWLEDGED", None, "own-1")
        self.assertEqual(error.exception.code, "FORBIDDEN")

    def test_same_outcome_retry_is_idempotent_and_does_not_duplicate_audit(self):
        first = self.ref.acknowledge(
            self.actor, self.own_row, "ACKNOWLEDGED", None, "ack-2"
        )
        count = self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        result = self.ref.acknowledge(
            self.actor, self.own_row, "ACKNOWLEDGED", None, "ack-3"
        )
        self.assertEqual(result, {
            "status": "ACKNOWLEDGED",
            "changed": False,
            "first_response_at": first["first_response_at"],
        })
        self.assertNotIn("_audit", result)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],
            count,
        )

    def test_acknowledgement_replay_and_change_results_never_expose_audit_metadata(self):
        first = self.ref.acknowledge(
            self.actor, self.own_row, "ACKNOWLEDGED", None, "ack-visible"
        )
        replay = self.ref.acknowledge(
            self.actor, self.own_row, "ACKNOWLEDGED", None, "ack-visible"
        )
        changed = self.ref.acknowledge(
            self.actor, self.own_row, "DISAGREED", "Changed mind", "ack-change"
        )
        self.assertEqual(first, replay)
        self.assertEqual(first["status"], "ACKNOWLEDGED")
        self.assertEqual(first["changed"], True)
        self.assertEqual(changed["status"], "DISAGREED")
        self.assertEqual(changed["changed"], True)
        for result in (first, replay, changed):
            self.assertNotIn("_audit", result)
            self.assertNotIn("actor_user_id", result)
            self.assertNotIn("permission_code", result)

    def test_same_key_different_payload_is_idempotency_conflict(self):
        self.ref.acknowledge(self.actor, self.own_row, "ACKNOWLEDGED", None, "key-1")
        with self.assertRaises(DomainError) as error:
            self.ref.acknowledge(self.actor, self.own_row, "DISAGREED", "Changed mind", "key-1")
        self.assertEqual(error.exception.code, "STATE_CONFLICT")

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
        self.assertEqual(
            result,
            {"successor_id": successor.hex(), "participant_count": 2},
        )
        self.assertNotIn("_audit", result)
        self.assertNotIn("actor_user_id", result)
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
        original_audit = self.ref.dispatcher.audit_writer

        def fail_after_snapshot(*args, **kwargs):
            raise DomainError("INTERNAL_ERROR", "forced audit failure")

        self.ref.dispatcher.audit_writer = fail_after_snapshot
        with self.assertRaises(DomainError):
            self.ref.supersede(self.actor, self.project, self.decision, uid(402),
                               "D2", "T2", "R2", "sup-rollback")
        self.ref.dispatcher.audit_writer = original_audit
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
