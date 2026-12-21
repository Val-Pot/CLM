"""Contract tests for the CI Command Layer core primitives."""
import sqlite3
import unittest

from tools.command_layer.core import (
    ActorContext,
    AuthorizationFacts,
    AuthorizationGuard,
    CommandExecutionPipeline,
    DelegationFacts,
    CommandError,
    ERROR_CODES,
    LOCK_ORDER,
    LockPlan,
    LockBackend,
    LockCoordinator,
    canonical_uuid_bytes,
)

from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteUnitOfWorkFactory, run_in_unit_of_work


class CommandLayerCoreTests(unittest.TestCase):
    def setUp(self):
        self.project_a = bytes.fromhex("01890f3e7c007cc398c4dc0c0c07398f")
        self.project_b = bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f")
        self.input_a = bytes.fromhex("01890f3e7c027cc398c4dc0c0c07398f")
        self.input_b = bytes.fromhex("01890f3e7c037cc398c4dc0c0c07398f")

    def test_lock_plan_deduplicates_and_sorts_projects_and_resources(self):
        plan = LockPlan.build(
            [self.project_b, self.project_a, self.project_a],
            {"ContributionInput": [self.input_b, self.input_a, self.input_b]},
        )
        self.assertEqual(plan.project_ids, (self.project_a, self.project_b))
        self.assertEqual(plan.resources["ContributionInput"], (self.input_a, self.input_b))
        sequence = plan.acquisition_sequence()
        self.assertEqual([kind for kind, _ in sequence[:2]], ["Project", "Project"])
        self.assertEqual(sequence[2:], (
            ("ContributionInput", self.input_a),
            ("ContributionInput", self.input_b),
        ))

    def test_lock_plan_resources_are_immutable(self):
        plan = LockPlan.build([self.project_a], {"ContributionInput": [self.input_a]})
        with self.assertRaises(TypeError):
            plan.resources["ContributionInput"] = ()

    def test_actor_context_normalizes_uuid_string_to_canonical_bytes(self):
        actor = ActorContext(str(__import__("uuid").UUID(bytes=self.project_a)))
        self.assertEqual(actor.actor_user_id, self.project_a)
        self.assertIsInstance(actor.actor_user_id, bytes)

    def test_command_request_deeply_detaches_and_freezes_nested_payload(self):
        from tools.command_layer.core import CommandRequest
        source = {"value": "before", "nested": {"items": [{"name": "original"}]}}
        request = CommandRequest("sample.write", str(__import__("uuid").UUID(bytes=self.project_a)), source)
        source["value"] = "after"
        source["nested"]["items"][0]["name"] = "changed"
        source["nested"]["items"].append({"name": "later"})
        self.assertEqual(request.project_id, self.project_a)
        self.assertEqual(request.payload["value"], "before")
        self.assertEqual(request.payload["nested"]["items"][0]["name"], "original")
        self.assertEqual(len(request.payload["nested"]["items"]), 1)
        with self.assertRaises(TypeError):
            request.payload["value"] = "mutated"
        with self.assertRaises(TypeError):
            request.payload["nested"]["items"][0]["name"] = "mutated"
        with self.assertRaises(TypeError):
            request.payload["nested"]["items"].append({"name": "mutated"})

    def test_lock_plan_uses_global_resource_order(self):
        plan = LockPlan.build(
            [self.project_a],
            {"LedgerEntry": [self.input_b], "ContributionInput": [self.input_a]},
        )
        kinds = [kind for kind, _ in plan.acquisition_sequence()]
        self.assertEqual(kinds, ["Project", "ContributionInput", "LedgerEntry"])


    def test_lock_coordinator_acquires_projects_then_typed_resources(self):
        class Recorder(LockBackend):
            def __init__(self):
                self.calls = []
            def lock_project_anchor(self, project_id):
                self.calls.append(("Project", project_id))
            def lock_resource(self, resource_type, resource_id):
                self.calls.append((resource_type, resource_id))

        plan = LockPlan.build(
            [self.project_b, self.project_a],
            {
                "LedgerEntry": [self.input_b],
                "ContributionInput": [self.input_b, self.input_a],
                "Acceptance": [self.input_a],
            },
        )
        backend = Recorder()
        LockCoordinator().acquire(plan, backend)
        self.assertEqual(backend.calls, [
            ("Project", self.project_a),
            ("Project", self.project_b),
            ("ContributionInput", self.input_a),
            ("ContributionInput", self.input_b),
            ("Acceptance", self.input_a),
            ("LedgerEntry", self.input_b),
        ])

    def test_lock_coordinator_stops_if_project_anchor_fails(self):
        class FailingBackend(LockBackend):
            def __init__(self):
                self.calls = []
            def lock_project_anchor(self, project_id):
                self.calls.append(("Project", project_id))
                raise CommandError("NOT_FOUND", "project missing")
            def lock_resource(self, resource_type, resource_id):
                self.calls.append((resource_type, resource_id))

        plan = LockPlan.build([self.project_a], {"ContributionInput": [self.input_a]})
        backend = FailingBackend()
        with self.assertRaises(CommandError):
            LockCoordinator().acquire(plan, backend)
        self.assertEqual(backend.calls, [("Project", self.project_a)])

    def test_missing_project_and_unknown_resource_are_invalid(self):
        with self.assertRaises(CommandError) as missing:
            LockPlan.build([])
        self.assertEqual(missing.exception.code, "INVALID_REQUEST")
        with self.assertRaises(CommandError):
            LockPlan.build([self.project_a], {"Allocation": [self.input_a]})

    def test_uuid_codec_accepts_only_canonical_uuidv7(self):
        self.assertEqual(canonical_uuid_bytes(self.project_a), self.project_a)
        with self.assertRaises(CommandError):
            canonical_uuid_bytes(bytes(16))
        with self.assertRaises(CommandError):
            canonical_uuid_bytes("not-a-uuid")

    def test_unit_of_work_commits_and_rolls_back(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE sample (value INTEGER NOT NULL)")
        run_in_unit_of_work(db, lambda uow: uow.execute(
            "INSERT INTO sample(value) VALUES (1)"
        ))
        self.assertEqual(db.execute("SELECT value FROM sample").fetchall(), [(1,)])

        with self.assertRaises(RuntimeError):
            with SQLiteUnitOfWork(db) as uow:
                uow.execute("INSERT INTO sample(value) VALUES (2)")
                raise RuntimeError("abort")
        self.assertEqual(db.execute("SELECT value FROM sample").fetchall(), [(1,)])

    def test_uncommitted_unit_of_work_rolls_back_on_exit(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE sample (value INTEGER NOT NULL)")
        with SQLiteUnitOfWork(db) as uow:
            uow.execute("INSERT INTO sample(value) VALUES (1)")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM sample").fetchone()[0], 0)

    def test_stable_error_taxonomy_is_closed(self):
        self.assertEqual(ERROR_CODES, {
            "INVALID_REQUEST", "NOT_FOUND", "FORBIDDEN", "STATE_CONFLICT",
            "DOMAIN_INVARIANT", "REVIEW_LOCKED", "CONCURRENCY_RETRY_EXHAUSTED",
            "IDEMPOTENCY_KEY_REUSED", "INTERNAL_ERROR",
        })
        with self.assertRaises(ValueError):
            CommandError("SOME_NEW_ERROR", "not allowed")


    def test_authorization_guard_accepts_exact_direct_project_grant(self):
        actor = ActorContext(self.project_a)
        participant = self.project_b
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=participant, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_own",
        )
        self.assertIsNone(AuthorizationGuard().require(
            actor, self.project_a, "contribution_input.create_own", facts,
            subject_participant_id=participant, own_subject_only=True,
        ))

    def test_authorization_guard_denies_inactive_and_wrong_permission(self):
        actor = ActorContext(self.project_a)
        facts = AuthorizationFacts(
            user_active=True, participant_active=False,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_own",
        )
        with self.assertRaises(CommandError):
            AuthorizationGuard().require(actor, self.project_a, "contribution_input.create_own", facts)

        active = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a,
            grant_permission_code="unlisted.permission",
        )
        with self.assertRaises(CommandError):
            AuthorizationGuard().require(actor, self.project_a, "contribution_input.create_own", active)

    def test_authorization_guard_rejects_other_subject_for_own_permission(self):
        actor = ActorContext(self.project_a)
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_own",
        )
        with self.assertRaises(CommandError):
            AuthorizationGuard().require(
                actor, self.project_a, "contribution_input.create_own", facts,
                subject_participant_id=self.input_a, own_subject_only=True,
            )

    def test_authorization_guard_accepts_exact_delegation(self):
        actor = ActorContext(self.project_a)
        delegation = DelegationFacts(
            delegation_id=self.input_b, delegator_user_id=self.project_b,
            delegate_user_id=self.project_a, project_id=self.project_a,
            permission_code="contribution_input.create_for_other",
            object_id=None, active=True, source_grant_valid=True,
        )
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.input_a, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=False,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_for_other",
            delegation=delegation,
        )
        result = AuthorizationGuard().require(
            actor, self.project_a, "contribution_input.create_for_other", facts,
            delegation_allowed=True,
        )
        self.assertEqual(result, self.input_b)

    def test_authorization_guard_denies_inactive_or_mismatched_delegation(self):
        actor = ActorContext(self.project_a)
        delegation = DelegationFacts(
            delegation_id=self.input_b, delegator_user_id=self.project_b,
            delegate_user_id=self.project_a, project_id=self.project_a,
            permission_code="contribution_input.create_own",
            object_id=None, active=False, source_grant_valid=True,
        )
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.input_a, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=False,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_for_other",
            delegation=delegation,
        )
        with self.assertRaises(CommandError):
            AuthorizationGuard().require(
                actor, self.project_a, "contribution_input.create_for_other", facts,
                delegation_allowed=True,
            )



    def test_execution_pipeline_orders_project_auth_typed_lock_handler_audit_commit(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE business_rows (value TEXT NOT NULL)")
        db.execute("CREATE TABLE audit_rows (value TEXT NOT NULL)")
        events = []
        actor = ActorContext(self.project_a)
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_own",
        )

        class Recorder(LockBackend):
            def lock_project_anchor(self, project_id):
                events.append(("project_lock", project_id))
            def lock_resource(self, resource_type, resource_id):
                events.append(("resource_lock", resource_type, resource_id))

        def resolve(uow, resolved_actor, project_id, permission):
            events.append(("authorization", permission))
            return facts

        def handler(context):
            events.append(("handler", context.delegation_id))
            context.unit_of_work.execute(
                "INSERT INTO business_rows(value) VALUES ('created')"
            )
            return "ok"

        def audit(context, result):
            events.append(("audit", result))
            context.unit_of_work.execute(
                "INSERT INTO audit_rows(value) VALUES (?)", (result,)
            )

        result = CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: db)).execute(
            actor=actor, project_id=self.project_a,
            permission_code="contribution_input.create_own",
            project_ids=[self.project_a],
            resources={"ContributionInput": [self.input_a]},
            authorization_resolver=resolve,
            lock_backend_factory=lambda uow: Recorder(),
            handler=handler, audit_writer=audit,
        )
        self.assertEqual(result, "ok")
        self.assertEqual([event[0] for event in events],
                         ["project_lock", "authorization", "resource_lock", "handler", "audit"])
        self.assertEqual(db.execute("SELECT value FROM business_rows").fetchall(), [("created",)])
        self.assertEqual(db.execute("SELECT value FROM audit_rows").fetchall(), [("ok",)])

    def test_execution_pipeline_denial_rolls_back_and_skips_typed_lock_and_audit(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE business_rows (value TEXT NOT NULL)")
        events = []
        actor = ActorContext(self.project_a)
        denied = AuthorizationFacts(
            user_active=True, participant_active=False,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_own",
        )

        class Recorder(LockBackend):
            def lock_project_anchor(self, project_id):
                events.append("project_lock")
            def lock_resource(self, resource_type, resource_id):
                events.append("resource_lock")

        def resolve(uow, resolved_actor, project_id, permission):
            events.append("authorization")
            return denied

        def handler(context):
            events.append("handler")
            context.unit_of_work.execute(
                "INSERT INTO business_rows(value) VALUES ('should rollback')"
            )

        def audit(context, result):
            events.append("audit")

        with self.assertRaises(CommandError):
            CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: db)).execute(
            actor=actor, project_id=self.project_a,
                permission_code="contribution_input.create_own",
                project_ids=[self.project_a],
                resources={"ContributionInput": [self.input_a]},
                authorization_resolver=resolve,
                lock_backend_factory=lambda uow: Recorder(),
                handler=handler, audit_writer=audit,
            )
        self.assertEqual(events, ["project_lock", "authorization"])
        self.assertEqual(db.execute("SELECT COUNT(*) FROM business_rows").fetchone()[0], 0)

    def test_execution_pipeline_rolls_back_business_write_if_audit_fails(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE business_rows (value TEXT NOT NULL)")
        db.execute("CREATE TABLE audit_rows (value TEXT NOT NULL)")
        actor = ActorContext(self.project_a)
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a,
            grant_permission_code="contribution_input.create_own",
        )

        class Recorder(LockBackend):
            def lock_project_anchor(self, project_id):
                pass
            def lock_resource(self, resource_type, resource_id):
                pass

        def handler(context):
            context.unit_of_work.execute(
                "INSERT INTO business_rows(value) VALUES ('must rollback')"
            )
            return "result"

        def failing_audit(context, result):
            context.unit_of_work.execute(
                "INSERT INTO audit_rows(value) VALUES ('partial audit')"
            )
            raise RuntimeError("audit unavailable")

        with self.assertRaises(CommandError) as failure:
            CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: db)).execute(
            actor=actor, project_id=self.project_a,
                permission_code="contribution_input.create_own",
                project_ids=[self.project_a],
                resources={},
                authorization_resolver=lambda *args: facts,
                lock_backend_factory=lambda uow: Recorder(),
                handler=handler, audit_writer=failing_audit,
            )
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(failure.exception.message, "command execution failed")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM business_rows").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_rows").fetchone()[0], 0)


    def test_sql_constraint_failure_rolls_back_business_and_audit_without_driver_details(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE business_rows (value TEXT NOT NULL UNIQUE)")
        db.execute("CREATE TABLE audit_rows (value TEXT NOT NULL)")
        db.execute("INSERT INTO business_rows(value) VALUES ('already-present')")
        db.commit()
        actor = ActorContext(self.project_a)
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a, grant_permission_code="sample.write",
        )

        class Recorder(LockBackend):
            def lock_project_anchor(self, project_id):
                pass
            def lock_resource(self, resource_type, resource_id):
                pass

        def handler(context):
            context.unit_of_work.execute(
                "INSERT INTO business_rows(value) VALUES ('already-present')"
            )
            return "created"

        def audit(context, result):
            context.unit_of_work.execute(
                "INSERT INTO audit_rows(value) VALUES (?)", (result,)
            )

        with self.assertRaises(CommandError) as failure:
            CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: db)).execute(
                actor=actor, project_id=self.project_a,
                permission_code="sample.write", project_ids=[self.project_a],
                resources={}, authorization_resolver=lambda *args: facts,
                lock_backend_factory=lambda uow: Recorder(),
                handler=handler, audit_writer=audit,
            )
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(failure.exception.message, "command execution failed")
        self.assertNotIn("UNIQUE constraint", failure.exception.message)
        self.assertEqual(
            db.execute("SELECT value FROM business_rows ORDER BY value").fetchall(),
            [("already-present",)],
        )
        self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_rows").fetchone()[0], 0)


    def test_deferred_commit_constraint_failure_rolls_back_business_and_audit(self):
        db = sqlite3.connect(":memory:")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("CREATE TABLE parent_rows (id INTEGER PRIMARY KEY)")
        db.execute("""CREATE TABLE business_rows (
            id INTEGER PRIMARY KEY,
            parent_id INTEGER NOT NULL,
            FOREIGN KEY(parent_id) REFERENCES parent_rows(id)
                DEFERRABLE INITIALLY DEFERRED
        )""")
        db.execute("CREATE TABLE audit_rows (value TEXT NOT NULL)")
        db.commit()
        actor = ActorContext(self.project_a)
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.project_b, participant_user_id=self.project_a,
            participant_project_id=self.project_a, direct_grant_valid=True,
            grant_project_id=self.project_a, grant_permission_code="sample.write",
        )

        class Recorder(LockBackend):
            def lock_project_anchor(self, project_id):
                pass
            def lock_resource(self, resource_type, resource_id):
                pass

        def handler(context):
            context.unit_of_work.execute(
                "INSERT INTO business_rows(id,parent_id) VALUES (1,999)"
            )
            return "created"

        def audit(context, result):
            context.unit_of_work.execute(
                "INSERT INTO audit_rows(value) VALUES (?)", (result,)
            )

        with self.assertRaises(CommandError) as failure:
            CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: db)).execute(
                actor=actor, project_id=self.project_a,
                permission_code="sample.write", project_ids=[self.project_a],
                resources={}, authorization_resolver=lambda *args: facts,
                lock_backend_factory=lambda uow: Recorder(),
                handler=handler, audit_writer=audit,
            )
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertEqual(failure.exception.message, "command execution failed")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM business_rows").fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM audit_rows").fetchone()[0], 0)
        self.assertFalse(db.in_transaction)

    def test_pipeline_normalizes_unexpected_authorization_resolver_failure(self):
        db = sqlite3.connect(":memory:")
        actor = ActorContext(self.project_a)
        class Recorder(LockBackend):
            def lock_project_anchor(self, project_id):
                pass
            def lock_resource(self, resource_type, resource_id):
                pass

        def broken_resolver(*args):
            raise RuntimeError("database adapter detail")

        with self.assertRaises(CommandError) as failure:
            CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: db)).execute(
            actor=actor, project_id=self.project_a,
                permission_code="sample.write", project_ids=[self.project_a],
                resources={}, authorization_resolver=broken_resolver,
                lock_backend_factory=lambda uow: Recorder(),
                handler=lambda context: "must not run",
                audit_writer=lambda context, result: None,
            )
        self.assertEqual(failure.exception.code, "INTERNAL_ERROR")
        self.assertNotIn("database adapter detail", failure.exception.message)
        self.assertFalse(db.in_transaction)

    def test_execution_pipeline_requires_authorization_project_anchor(self):
        db = sqlite3.connect(":memory:")
        actor = ActorContext(self.project_a)
        with self.assertRaises(CommandError):
            CommandExecutionPipeline(SQLiteUnitOfWorkFactory(lambda: db)).execute(
            actor=actor, project_id=self.project_a,
                permission_code="contribution_input.create_own",
                project_ids=[self.project_b], resources={},
                authorization_resolver=lambda *args: None,
                lock_backend_factory=lambda uow: None,
                handler=lambda context: None, audit_writer=lambda context, result: None,
            )



class CommandRegistryDispatcherTests(unittest.TestCase):
    def setUp(self):
        self.project = bytes.fromhex("01890f3e7c007cc398c4dc0c0c07398f")
        self.actor_id = bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f")

    def _definition(self, handler=None):
        from tools.command_layer.core import CommandDefinition
        return CommandDefinition(
            name="contribution_input.create",
            permission_code="contribution_input.create_own",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=handler or (lambda context, payload: payload["value"]),
        )

    def test_registry_rejects_duplicate_and_mutation_after_freeze(self):
        from tools.command_layer.core import CommandRegistry
        registry = CommandRegistry()
        registry.register(self._definition())
        with self.assertRaises(CommandError) as duplicate:
            registry.register(self._definition())
        self.assertEqual(duplicate.exception.code, "STATE_CONFLICT")
        registry.freeze()
        with self.assertRaises(CommandError) as frozen:
            registry.register(self._definition())
        self.assertEqual(frozen.exception.code, "STATE_CONFLICT")
        self.assertFalse(hasattr(registry, "_definitions"))
        self.assertEqual(tuple(registry.definitions), ("contribution_input.create",))
        with self.assertRaises(TypeError):
            registry.definitions["replacement"] = self._definition()
        with self.assertRaises(CommandError) as unfrozen_lookup:
            CommandRegistry().get("contribution_input.create")
        self.assertEqual(unfrozen_lookup.exception.code, "STATE_CONFLICT")

    def test_dispatcher_uses_registered_permission_and_shared_pipeline(self):
        from tools.command_layer.core import CommandRegistry, CommandDispatcher, CommandRequest
        db = sqlite3.connect(":memory:")
        actor = ActorContext(self.actor_id)
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=self.project, participant_user_id=self.actor_id,
            participant_project_id=self.project, direct_grant_valid=True,
            grant_project_id=self.project,
            grant_permission_code="contribution_input.create_own",
        )
        events = []

        class Recorder(LockBackend):
            def lock_project_anchor(self, project_id):
                events.append("project")
            def lock_resource(self, resource_type, resource_id):
                events.append("resource")

        registry = CommandRegistry()
        registry.register(self._definition(
            lambda context, payload: events.append(("handler", payload["value"])) or "created"
        ))
        registry.freeze()
        dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: db),
            authorization_resolver=lambda *args: events.append("authorization") or facts,
            lock_backend_factory=lambda uow: Recorder(),
            audit_writer=lambda context, result: events.append(("audit", result)),
        )
        request = CommandRequest(
            command_name="contribution_input.create",
            project_id=self.project,
            payload={"value": "sample", "permission_code": "forged.permission"},
        )
        result = dispatcher.dispatch(request, actor)
        self.assertEqual(result, "created")
        self.assertEqual(events, [
            "project", "authorization", ("handler", "sample"), ("audit", "created")
        ])

    def test_dispatcher_rejects_unregistered_command_before_transaction(self):
        from tools.command_layer.core import CommandRegistry, CommandDispatcher, CommandRequest
        db = sqlite3.connect(":memory:")
        registry = CommandRegistry()
        registry.freeze()
        dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: db),
            authorization_resolver=lambda *args: None,
            lock_backend_factory=lambda uow: None,
            audit_writer=lambda context, result: None,
        )
        request = CommandRequest("unknown.command", self.project, {})
        with self.assertRaises(CommandError) as failure:
            dispatcher.dispatch(request, ActorContext(self.actor_id))
        self.assertEqual(failure.exception.code, "INVALID_REQUEST")
        self.assertFalse(db.in_transaction)

    def test_command_request_does_not_accept_trusted_actor_as_field(self):
        from tools.command_layer.core import CommandRequest
        request = CommandRequest("x.y", self.project, {"actor_user_id": self.actor_id})
        self.assertEqual(request.payload["actor_user_id"], self.actor_id)
        self.assertFalse(hasattr(request, "actor_user_id"))


    def test_dispatcher_enforces_own_subject_resolver_for_registered_command(self):
        from tools.command_layer.core import CommandDefinition, CommandRegistry, CommandDispatcher, CommandRequest
        db = sqlite3.connect(":memory:")
        actor = ActorContext(self.actor_id)
        own_participant = self.project
        other_participant = bytes.fromhex("01890f3e7c027cc398c4dc0c0c07398f")
        facts = AuthorizationFacts(
            user_active=True, participant_active=True,
            participant_id=own_participant, participant_user_id=self.actor_id,
            participant_project_id=self.project, direct_grant_valid=True,
            grant_project_id=self.project,
            grant_permission_code="project.decision.acknowledge",
        )
        events = []
        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="project.decision.acknowledge",
            permission_code="project.decision.acknowledge",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=lambda context, payload: events.append("handler") or "acknowledged",
            own_subject_only=True,
            subject_participant_id_resolver=lambda uow, payload, actor, project:
                events.append(("subject", uow.active, db.in_transaction)) or payload["subject_participant_id"],
        ))
        registry.freeze()
        dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: db),
            authorization_resolver=lambda *args: facts,
            lock_backend_factory=lambda uow: type("Noop", (LockBackend,), {
                "lock_project_anchor": lambda self, project_id: events.append("project_lock"),
                "lock_resource": lambda self, resource_type, resource_id: events.append("resource_lock"),
            })(),
            audit_writer=lambda context, result: events.append("audit"),
        )

        accepted = dispatcher.dispatch(CommandRequest("project.decision.acknowledge", self.project,
                           {"subject_participant_id": own_participant}),
            actor,
        )
        self.assertEqual(accepted, "acknowledged")
        self.assertEqual(events, [
            "project_lock", ("subject", True, True), "handler", "audit"
        ])

        with self.assertRaises(CommandError) as denied:
            dispatcher.dispatch(CommandRequest("project.decision.acknowledge", self.project,
                               {"subject_participant_id": other_participant}),
                actor,
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertEqual(events[-1], ("subject", True, True))
        self.assertFalse(db.in_transaction)

    def test_own_subject_command_requires_server_owned_subject_resolver(self):
        from tools.command_layer.core import CommandDefinition
        with self.assertRaises(ValueError):
            CommandDefinition(
                name="project.decision.acknowledge",
                permission_code="project.decision.acknowledge",
                lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
                handler=lambda context, payload: None,
                own_subject_only=True,
            )


class RepositoryUnitOfWorkContractTests(unittest.TestCase):
    def test_repository_uses_active_uow_without_transaction_controls(self):
        from tools.command_layer.core import UnitOfWorkRepository
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE records (value TEXT NOT NULL)")

        class SampleRepository(UnitOfWorkRepository):
            def add(self, value):
                self.execute("INSERT INTO records(value) VALUES (?)", (value,))

        with SQLiteUnitOfWork(db) as uow:
            repository = SampleRepository(uow)
            repository.add("inside")
            self.assertTrue(uow.active)
            self.assertFalse(hasattr(uow, "connection"))
            self.assertFalse(hasattr(uow, "commit"))
            self.assertFalse(hasattr(uow, "rollback"))
            with self.assertRaises(CommandError):
                SampleRepository(SQLiteUnitOfWork(db))
        self.assertEqual(db.execute("SELECT value FROM records").fetchall(), [])

    def test_repository_rejects_inactive_uow(self):
        from tools.command_layer.core import UnitOfWorkRepository
        db = sqlite3.connect(":memory:")
        uow = SQLiteUnitOfWork(db)
        with self.assertRaises(CommandError) as failure:
            UnitOfWorkRepository(uow)
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")

    def test_repository_failure_rolls_back_all_writes(self):
        from tools.command_layer.core import UnitOfWorkRepository
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE records (value TEXT NOT NULL)")

        class SampleRepository(UnitOfWorkRepository):
            def add(self, value):
                self.execute("INSERT INTO records(value) VALUES (?)", (value,))

        with self.assertRaises(RuntimeError):
            with SQLiteUnitOfWork(db) as uow:
                SampleRepository(uow).add("must rollback")
                raise RuntimeError("abort command")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)



if __name__ == "__main__":
    unittest.main()
