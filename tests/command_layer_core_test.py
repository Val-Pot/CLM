"""Contract tests for the CI Command Layer core primitives."""
import sqlite3
import unittest

from tools.command_layer.core import (
    ActorContext,
    AuthorizationFacts,
    AuthorizationGuard,
    DelegationFacts,
    CommandError,
    ERROR_CODES,
    LOCK_ORDER,
    LockPlan,
    LockBackend,
    LockCoordinator,
    SQLiteUnitOfWork,
    canonical_uuid_bytes,
    run_in_unit_of_work,
)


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
        run_in_unit_of_work(db, lambda uow: uow.connection.execute(
            "INSERT INTO sample(value) VALUES (1)"
        ))
        self.assertEqual(db.execute("SELECT value FROM sample").fetchall(), [(1,)])

        with self.assertRaises(RuntimeError):
            with SQLiteUnitOfWork(db) as uow:
                uow.connection.execute("INSERT INTO sample(value) VALUES (2)")
                raise RuntimeError("abort")
        self.assertEqual(db.execute("SELECT value FROM sample").fetchall(), [(1,)])

    def test_uncommitted_unit_of_work_rolls_back_on_exit(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE sample (value INTEGER NOT NULL)")
        with SQLiteUnitOfWork(db) as uow:
            uow.connection.execute("INSERT INTO sample(value) VALUES (1)")
        self.assertEqual(db.execute("SELECT COUNT(*) FROM sample").fetchone()[0], 0)

    def test_stable_error_taxonomy_is_closed(self):
        self.assertEqual(ERROR_CODES, {
            "INVALID_REQUEST", "NOT_FOUND", "FORBIDDEN", "STATE_CONFLICT",
            "DOMAIN_INVARIANT", "REVIEW_LOCKED", "CONCURRENCY_RETRY_EXHAUSTED",
            "INTERNAL_ERROR",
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



if __name__ == "__main__":
    unittest.main()
