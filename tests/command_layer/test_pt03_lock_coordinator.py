from __future__ import annotations

import unittest

from tools.command_layer.locks import (
    RESOURCE_ORDER,
    LockPlanError,
    ResourceLock,
    PT03LockCoordinator,
    build_lock_plan,
)


def uid(number: int) -> bytes:
    return number.to_bytes(16, "big")


class RecordingBackend:
    def __init__(self):
        self.events = []

    def lock_project(self, project_id):
        self.events.append(("PROJECT", project_id))

    def lock_resource(self, resource_type, resource_id):
        self.events.append((resource_type, resource_id))


class PT03LockPlanTests(unittest.TestCase):
    def test_project_anchors_first_and_sorted_by_canonical_bytes(self):
        plan = build_lock_plan([uid(9), uid(2), uid(9)], [])
        self.assertEqual(plan.project_ids, (uid(2), uid(9)))

    def test_resources_follow_global_type_order_and_id_order(self):
        resources = [
            ResourceLock("WORK_LOG", uid(8)),
            ResourceLock("CONTRIBUTION_INPUT", uid(9)),
            ResourceLock("WORK_LOG", uid(2)),
            ResourceLock("ACCEPTANCE", uid(1)),
            ResourceLock("CONTRIBUTION_INPUT", uid(9)),
        ]
        plan = build_lock_plan([uid(1)], resources)
        self.assertEqual(
            [(r.resource_type, r.resource_id) for r in plan.resources],
            [
                ("CONTRIBUTION_INPUT", uid(9)),
                ("WORK_LOG", uid(2)),
                ("WORK_LOG", uid(8)),
                ("ACCEPTANCE", uid(1)),
            ],
        )

    def test_every_whitelisted_resource_class_has_declared_rank(self):
        self.assertEqual(
            RESOURCE_ORDER,
            (
                "CONTRIBUTION_INPUT",
                "CONTRIBUTION_INPUT_VALUE",
                "WORK_LOG",
                "MEASUREMENT_RECORD",
                "VERIFICATION_RECORD",
                "ACCEPTANCE",
                "CONTRIBUTION",
                "CONTRIBUTION_VALUATION",
                "LEDGER_ENTRY",
                "WORK_LOG_CORRECTION",
                "WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT",
                "WORK_LOG_CORRECTION_REVIEW_ITEM",
                "REVIEW_LOCK_REGISTRY",
                "PROJECT_PARTICIPANT",
                "PROJECT_ROLE_ASSIGNMENT",
            ),
        )


    def test_correction_review_and_actor_locks_follow_all_typed_resources(self):
        plan = build_lock_plan(
            [uid(1)],
            [
                ResourceLock("PROJECT_ROLE_ASSIGNMENT", uid(1)),
                ResourceLock("REVIEW_LOCK_REGISTRY", uid(1)),
                ResourceLock("WORK_LOG_CORRECTION_REVIEW_ITEM", uid(1)),
                ResourceLock("WORK_LOG_CORRECTION", uid(1)),
                ResourceLock("LEDGER_ENTRY", uid(1)),
                ResourceLock("PROJECT_PARTICIPANT", uid(1)),
                ResourceLock("WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT", uid(1)),
            ],
        )
        self.assertEqual(
            [r.resource_type for r in plan.resources],
            [
                "LEDGER_ENTRY",
                "WORK_LOG_CORRECTION",
                "WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT",
                "WORK_LOG_CORRECTION_REVIEW_ITEM",
                "REVIEW_LOCK_REGISTRY",
                "PROJECT_PARTICIPANT",
                "PROJECT_ROLE_ASSIGNMENT",
            ],
        )
\n    def test_coordinator_executes_project_then_typed_locks(self):
        backend = RecordingBackend()
        coordinator = PT03LockCoordinator(backend)
        coordinator.acquire(
            [uid(5), uid(1)],
            [
                ResourceLock("LEDGER_ENTRY", uid(4)),
                ResourceLock("CONTRIBUTION", uid(3)),
            ],
        )
        self.assertEqual(
            backend.events,
            [
                ("PROJECT", uid(1)),
                ("PROJECT", uid(5)),
                ("CONTRIBUTION", uid(3)),
                ("LEDGER_ENTRY", uid(4)),
            ],
        )
        self.assertTrue(coordinator.complete)

    def test_invalid_late_resource_fails_before_any_lock(self):
        backend = RecordingBackend()
        coordinator = PT03LockCoordinator(backend)
        with self.assertRaises(LockPlanError):
            coordinator.acquire(
                [uid(1)],
                [
                    ResourceLock("CONTRIBUTION_INPUT", uid(2)),
                    ResourceLock("SHARED_RESULT_ALLOCATION", uid(3)),
                ],
            )
        self.assertEqual(backend.events, [])

    def test_unknown_resource_type_is_rejected_not_silently_added(self):
        with self.assertRaisesRegex(LockPlanError, "not in PT-03 whitelist"):
            build_lock_plan(
                [uid(1)], [ResourceLock("SHARED_RESULT_ALLOCATION_LINE", uid(2))]
            )

    def test_project_anchor_is_mandatory(self):
        with self.assertRaisesRegex(LockPlanError, "Project anchor"):
            build_lock_plan([], [ResourceLock("WORK_LOG", uid(2))])

    def test_ids_must_be_16_byte_canonical_values(self):
        for invalid in (b"", b"short", b"x" * 15, b"x" * 17, "not-bytes"):
            with self.subTest(invalid=invalid):
                with self.assertRaises(LockPlanError):
                    build_lock_plan([invalid], [])

    def test_resource_ids_are_sorted_as_unsigned_binary_values(self):
        low = bytes.fromhex("00" + "ff" * 15)
        high = bytes.fromhex("01" + "00" * 15)
        plan = build_lock_plan(
            [uid(1)],
            [
                ResourceLock("WORK_LOG", high),
                ResourceLock("WORK_LOG", low),
            ],
        )
        self.assertEqual([r.resource_id for r in plan.resources], [low, high])

    def test_duplicate_typed_resource_is_locked_once(self):
        backend = RecordingBackend()
        PT03LockCoordinator(backend).acquire(
            [uid(1)],
            [
                ResourceLock("WORK_LOG", uid(7)),
                ResourceLock("WORK_LOG", uid(7)),
            ],
        )
        self.assertEqual(backend.events, [("PROJECT", uid(1)), ("WORK_LOG", uid(7))])

    def test_coordinator_rejects_second_plan_in_same_transaction(self):
        backend = RecordingBackend()
        coordinator = PT03LockCoordinator(backend)
        coordinator.acquire([uid(1)], [])
        with self.assertRaisesRegex(LockPlanError, "only once"):
            coordinator.acquire([uid(2)], [])
        self.assertEqual(backend.events, [("PROJECT", uid(1))])


if __name__ == "__main__":
    unittest.main()
