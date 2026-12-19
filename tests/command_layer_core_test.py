"""Contract tests for the CI Command Layer core primitives."""
import sqlite3
import unittest
import uuid

from tools.command_layer.core import (
    CommandError,
    ERROR_CODES,
    LOCK_ORDER,
    LockPlan,
    SQLiteUnitOfWork,
    canonical_uuid_bytes,
    run_in_unit_of_work,
)


def uid(n: int) -> str:
    # Stable UUIDv7-shaped test value with RFC variant.
    return str(uuid.UUID(int=(0x01890F3E7C007000 | (n & 0xFFF)) << 64 | (0x80000000000000000000000000000000 >> 64)))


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


if __name__ == "__main__":
    unittest.main()
