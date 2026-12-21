"""Tests for repository capabilities and the delivery command boundary."""
import sqlite3
import unittest

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandDefinition, CommandDispatcher,
    CommandEndpoint, CommandError, CommandExecutionContext,
    CommandExecutionPipeline, CommandRegistry, CommandRequest, LockBackend,
    LockPlan,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteUnitOfWorkFactory
from tools.command_layer.repositories import ReadRepository, WriteRepository


class RepositoryAccessContractTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE records (value TEXT NOT NULL)")
        self.actor = ActorContext(bytes.fromhex("01890f3e7c007cc398c4dc0c0c07398f"))
        self.project = bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f")
        self.participant = bytes.fromhex("01890f3e7c027cc398c4dc0c0c07398f")
        self.facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.participant, participant_user_id=self.actor.actor_user_id,
            participant_project_id=self.project, direct_grant_valid=True,
            grant_project_id=self.project, grant_permission_code="sample.write",
        )

    def run_authorized(self, handler):

        return CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db)).execute(
            actor=self.actor, project_id=self.project,
            permission_code="sample.write", project_ids=[self.project],
            resources={}, authorization_resolver=lambda *args: self.facts,
            lock_backend_factory=lambda uow: self._assert_restricted_uow(uow),
            handler=handler, audit_writer=lambda context, result: None,
        )

    def _assert_restricted_uow(self, uow):
        self.assertFalse(hasattr(uow, "_commit"))
        self.assertFalse(hasattr(uow, "_rollback"))
        return self._NoopLocks()

    class _NoopLocks(LockBackend):
        def lock_project_anchor(self, project_id):
            pass
        def lock_resource(self, resource_type, resource_id):
            pass

    def forged_context(self, uow):
        return CommandExecutionContext(
            actor=self.actor, project_id=self.project,
            permission_code="sample.write", delegation_id=None,
            unit_of_work=uow,
        )

    def test_read_repository_reads_inside_active_uow(self):
        with SQLiteUnitOfWork(self.db) as uow:
            self.db.execute("INSERT INTO records(value) VALUES ('seed')")
            repo = ReadRepository(uow)
            self.assertEqual(repo.fetch_one("SELECT value FROM records")[0], "seed")
            self.assertEqual(repo.fetch_all("SELECT value FROM records"), [("seed",)])
            self.assertFalse(hasattr(repo, "execute_write"))
            self.assertFalse(hasattr(repo, "executemany_write"))

    def test_write_repository_rejects_forged_context(self):
        with SQLiteUnitOfWork(self.db) as uow:
            with self.assertRaises(CommandError) as failure:
                WriteRepository(self.forged_context(uow))
            self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_write_repository_is_available_inside_authorized_pipeline(self):
        def handler(context):
            repo = WriteRepository(context)
            repo.execute_write("INSERT INTO records(value) VALUES (?)", ("written",))
            return repo.fetch_one("SELECT value FROM records")[0]

        result = self.run_authorized(handler)
        self.assertEqual(result, "written")
        self.assertEqual(self.db.execute("SELECT value FROM records").fetchall(), [("written",)])

    def test_repository_failure_rolls_back_command_transaction(self):
        def handler(context):
            WriteRepository(context).execute_write(
                "INSERT INTO records(value) VALUES ('must rollback')"
            )
            raise RuntimeError("abort command")

        with self.assertRaises(CommandError) as failure:
            self.run_authorized(handler)
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_command_handler_receives_no_transaction_control(self):
        observed = {}

        def handler(context):
            observed["has_commit"] = hasattr(context.unit_of_work, "_commit")
            observed["has_rollback"] = hasattr(context.unit_of_work, "_rollback")
            context.unit_of_work.execute(
                "INSERT INTO records(value) VALUES (?)", ("handler-write",)
            )
            return "ok"

        self.assertEqual(self.run_authorized(handler), "ok")
        self.assertFalse(observed["has_commit"])
        self.assertFalse(observed["has_rollback"])
        self.assertEqual(
            self.db.execute("SELECT value FROM records").fetchall(),
            [("handler-write",)],
        )

    def test_repositories_have_no_transaction_lifecycle_or_connection_api(self):
        def handler(context):
            read = ReadRepository(context.unit_of_work)
            write = WriteRepository(context)
            for repo in (read, write):
                for name in ("connection", "commit", "rollback", "begin", "retry"):
                    self.assertFalse(hasattr(repo, name), name)
            return "ok"
        self.assertEqual(self.run_authorized(handler), "ok")

    def test_repositories_reject_inactive_unit_of_work(self):
        uow = SQLiteUnitOfWork(self.db)
        with self.assertRaises(CommandError):
            ReadRepository(uow)
        with self.assertRaises(CommandError):
            WriteRepository(self.forged_context(uow))

    def test_unexpected_lock_plan_resolver_error_is_sanitized(self):
        registry = CommandRegistry()
        def broken_resolver(*args):
            raise RuntimeError("sensitive lock planning details")
        registry.register(CommandDefinition(
            name="sample.write", permission_code="sample.write",
            lock_plan_resolver=broken_resolver, handler=lambda *args: None,
        ))
        registry.freeze()
        dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=lambda *args: self.facts,
            lock_backend_factory=lambda uow: self._NoopLocks(),
            audit_writer=lambda context, result: None,
        )
        with self.assertRaises(CommandError) as failure:
            dispatcher.dispatch(CommandRequest("sample.write", self.project, {}), self.actor)
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertNotIn("sensitive lock planning details", str(failure.exception))

    def test_audit_writer_failure_rolls_back_command_transaction(self):
        def fail_audit(context, result):
            raise RuntimeError("audit persistence failed")

        pipeline = CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: self.db))
        with self.assertRaises(CommandError) as failure:
            pipeline.execute(
                actor=self.actor, project_id=self.project,
                permission_code="sample.write", project_ids=[self.project],
                resources={}, authorization_resolver=lambda *args: self.facts,
                lock_backend_factory=lambda uow: self._NoopLocks(),
                handler=lambda context: (
                    context.unit_of_work.execute(
                        "INSERT INTO records(value) VALUES (?)", ("must rollback",)
                    ) or "created"
                ),
                audit_writer=fail_audit,
            )
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_unexpected_unit_of_work_begin_error_is_sanitized(self):
        class BrokenFactory:
            def begin(self):
                raise RuntimeError("sensitive connection acquisition details")

        pipeline = CommandExecutionPipeline(BrokenFactory())
        with self.assertRaises(CommandError) as failure:
            pipeline.execute(
                actor=self.actor, project_id=self.project,
                permission_code="sample.write", project_ids=[self.project],
                resources={}, authorization_resolver=lambda *args: self.facts,
                lock_backend_factory=lambda uow: self._NoopLocks(),
                handler=lambda context: "unused",
                audit_writer=lambda context, result: None,
            )
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertNotIn("sensitive connection acquisition details", str(failure.exception))

    def test_unexpected_unit_of_work_exit_error_is_sanitized(self):
        class BrokenTransaction:
            active = True
            def execute(self, statement, parameters=()):
                return None
            def executemany(self, statement, parameters):
                return None
            def _commit(self):
                raise RuntimeError("commit failed")
            def _rollback(self):
                raise RuntimeError("sensitive rollback diagnostics")

        class BrokenContext:
            def __enter__(self):
                return BrokenTransaction()
            def __exit__(self, exc_type, exc, traceback):
                if exc_type is not None:
                    raise RuntimeError("sensitive rollback diagnostics")
                return False

        class BrokenFactory:
            def begin(self):
                return BrokenContext()

        pipeline = CommandExecutionPipeline(BrokenFactory())
        with self.assertRaises(CommandError) as failure:
            pipeline.execute(
                actor=self.actor, project_id=self.project,
                permission_code="sample.write", project_ids=[self.project],
                resources={}, authorization_resolver=lambda *args: self.facts,
                lock_backend_factory=lambda uow: self._NoopLocks(),
                handler=lambda context: "unused",
                audit_writer=lambda context, result: None,
            )
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertNotIn("sensitive rollback diagnostics", str(failure.exception))

    def test_delivery_endpoint_exposes_only_command_handle(self):
        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="sample.write", permission_code="sample.write",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=lambda context, payload: (
                WriteRepository(context).execute_write(
                    "INSERT INTO records(value) VALUES (?)", (payload["value"],)
                ) and "stored"
            ),
        ))
        registry.freeze()

        class NoopLocks(LockBackend):
            def lock_project_anchor(self, project_id):
                pass
            def lock_resource(self, resource_type, resource_id):
                pass

        dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=lambda *args: self.facts,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_writer=lambda context, result: None,
        )
        endpoint = CommandEndpoint(dispatcher)
        request = CommandRequest("sample.write", self.project, {"value": "endpoint"})
        self.assertEqual(endpoint.handle(request, self.actor), "stored")
        self.assertEqual(
            self.db.execute("SELECT value FROM records").fetchall(), [("endpoint",)]
        )
        for name in ("connection", "dispatcher", "repository", "unit_of_work"):
            self.assertFalse(hasattr(endpoint, name), name)


if __name__ == "__main__":
    unittest.main()
