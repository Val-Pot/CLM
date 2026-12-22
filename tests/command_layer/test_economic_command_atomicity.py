"""SQLite command-pipeline acceptance tests for idempotency and atomic effects."""
import hashlib
import sqlite3
import unittest
from types import SimpleNamespace

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandError, CommandExecutionPipeline, LockBackend,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory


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


class IdempotencyRepository:
    def __init__(self, uow):
        self.uow = uow

    def find_receipt(self, project_id, actor_user_id, command_name, idempotency_key):
        row = self.uow.execute(
            """SELECT request_hash,response_json FROM command_idempotency_receipts
               WHERE project_id=? AND actor_user_id=? AND command_name=? AND idempotency_key=?""",
            (project_id, actor_user_id, command_name, idempotency_key),
        ).fetchone()
        return row

    def append_completed_receipt(self, record):
        self.uow.execute(
            """INSERT INTO command_idempotency_receipts
               (receipt_id,project_id,actor_user_id,command_name,idempotency_key,
                request_hash,response_json,created_at,completed_at)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (record["receipt_id"], record["project_id"], record["actor_user_id"],
             record["command_name"], record["idempotency_key"], record["request_hash"],
             record["response_json"], record["created_at"], record["completed_at"]),
        )


class RepositoryBundleFactory:
    def for_write(self, uow):
        return SimpleNamespace(idempotency=IdempotencyRepository(uow))


class EconomicCommandAtomicityTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE business_effects (
                effect_id INTEGER PRIMARY KEY AUTOINCREMENT,
                value TEXT NOT NULL
            );
            CREATE TABLE audit_effects (
                audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                value TEXT NOT NULL
            );
            CREATE TABLE command_idempotency_receipts (
                receipt_id BLOB PRIMARY KEY,
                project_id BLOB NOT NULL,
                actor_user_id BLOB NOT NULL,
                command_name TEXT NOT NULL,
                idempotency_key TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                completed_at TEXT NOT NULL,
                UNIQUE(project_id,actor_user_id,command_name,idempotency_key)
            );
        """)
        self.actor_id, self.project_id = uid(201), uid(202)
        self.actor = ActorContext(self.actor_id)
        self.facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=uid(203), participant_user_id=self.actor_id,
            participant_project_id=self.project_id, direct_grant_valid=True,
            grant_project_id=self.project_id, grant_permission_code="economic.test.execute",
        )
        self.pipeline = CommandExecutionPipeline(
            SQLiteUnitOfWorkFactory(lambda: self.db),
            repository_bundle_factory=RepositoryBundleFactory(),
        )
        self.calls = 0

    def tearDown(self):
        self.db.close()

    def execute(self, *, request_hash=None, handler_failure=False, audit_failure=False):
        request_hash = request_hash or hashlib.sha256(b"same canonical request").hexdigest()

        def handler(context):
            self.calls += 1
            context.unit_of_work.execute(
                "INSERT INTO business_effects(value) VALUES('posted once')"
            )
            if handler_failure:
                raise RuntimeError("simulated domain failure")
            return {"status": "posted", "amount_minor": 250}

        def audit(context, result):
            context.unit_of_work.execute(
                "INSERT INTO audit_effects(value) VALUES(?)", (result["status"],)
            )
            if audit_failure:
                raise RuntimeError("simulated audit failure")

        return self.pipeline.execute(
            actor=self.actor,
            project_id=self.project_id,
            permission_code="economic.test.execute",
            project_ids=[self.project_id],
            resources={},
            authorization_resolver=lambda *args: self.facts,
            lock_backend_factory=lambda uow: NoopLocks(),
            handler=handler,
            audit_writer=audit,
            command_name="economic.test.post",
            idempotency_key="economic-test-001",
            request_hash=request_hash,
        )

    def counts(self):
        return tuple(
            self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("business_effects", "audit_effects", "command_idempotency_receipts")
        )

    def test_same_key_and_same_hash_replays_without_second_business_or_audit_effect(self):
        first = self.execute()
        replay = self.execute()
        self.assertEqual(first, replay)
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_same_key_with_different_hash_is_rejected_without_side_effects(self):
        self.execute()
        changed_hash = hashlib.sha256(b"different request").hexdigest()
        with self.assertRaises(CommandError) as failure:
            self.execute(request_hash=changed_hash)
        self.assertEqual(failure.exception.code, "IDEMPOTENCY_KEY_REUSED")
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_audit_failure_rolls_back_business_audit_and_receipt_then_retry_succeeds(self):
        with self.assertRaises(CommandError) as failure:
            self.execute(audit_failure=True)
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(self.counts(), (0, 0, 0))
        self.execute()
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_handler_failure_does_not_leave_receipt_and_same_key_can_be_retried(self):
        with self.assertRaises(CommandError) as failure:
            self.execute(handler_failure=True)
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(self.counts(), (0, 0, 0))
        self.execute()
        self.assertEqual(self.counts(), (1, 1, 1))

    def test_receipt_is_scoped_by_actor_project_and_command(self):
        self.execute()
        # A different actor has a separate idempotency namespace.
        other_actor_id = uid(204)
        other_actor = ActorContext(other_actor_id)
        other_facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=uid(205), participant_user_id=other_actor_id,
            participant_project_id=self.project_id, direct_grant_valid=True,
            grant_project_id=self.project_id, grant_permission_code="economic.test.execute",
        )
        result = self.pipeline.execute(
            actor=other_actor, project_id=self.project_id,
            permission_code="economic.test.execute", project_ids=[self.project_id],
            resources={}, authorization_resolver=lambda *args: other_facts,
            lock_backend_factory=lambda uow: NoopLocks(),
            handler=lambda context: {"status": "separate"},
            audit_writer=lambda context, value: None,
            command_name="economic.test.post", idempotency_key="economic-test-001",
            request_hash=hashlib.sha256(b"same canonical request").hexdigest(),
        )
        self.assertEqual(result, {"status": "separate"})
        self.assertEqual(self.counts(), (1, 1, 2))


if __name__ == "__main__":
    unittest.main()
