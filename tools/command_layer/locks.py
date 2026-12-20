"""Deterministic PT-03 lock planning and orchestration model.

This is a CI contract harness, not a production database lock implementation.
IDs are canonical 16-byte UUID values in RFC byte order (no byte swapping).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence


RESOURCE_ORDER = (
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
)
_RESOURCE_RANK = {name: rank for rank, name in enumerate(RESOURCE_ORDER)}


class LockPlanError(ValueError):
    """The requested lock set violates the PT-03 lock contract."""


@dataclass(frozen=True)
class ResourceLock:
    resource_type: str
    resource_id: bytes


@dataclass(frozen=True)
class LockPlan:
    project_ids: tuple[bytes, ...]
    resources: tuple[ResourceLock, ...]


class LockBackend(Protocol):
    def lock_project(self, project_id: bytes) -> None: ...
    def lock_resource(self, resource_type: str, resource_id: bytes) -> None: ...


def _canonical_id(value: bytes, label: str) -> bytes:
    if not isinstance(value, bytes) or len(value) != 16:
        raise LockPlanError(f"{label} must be exactly 16 canonical UUID bytes")
    return value


def build_lock_plan(
    project_ids: Sequence[bytes],
    resources: Sequence[ResourceLock],
) -> LockPlan:
    """Validate, deduplicate and canonically order the complete lock set."""
    projects = tuple(sorted({_canonical_id(v, "project_id") for v in project_ids}))
    if not projects:
        raise LockPlanError("at least one Project anchor is required")

    unique: set[tuple[str, bytes]] = set()
    for item in resources:
        if not isinstance(item, ResourceLock):
            raise LockPlanError("resources must contain ResourceLock values")
        if item.resource_type not in _RESOURCE_RANK:
            raise LockPlanError(f"resource type is not in PT-03 whitelist: {item.resource_type}")
        rid = _canonical_id(item.resource_id, f"{item.resource_type} resource_id")
        unique.add((item.resource_type, rid))

    ordered = tuple(
        ResourceLock(kind, rid)
        for kind, rid in sorted(
            unique, key=lambda pair: (_RESOURCE_RANK[pair[0]], pair[1])
        )
    )
    return LockPlan(project_ids=projects, resources=ordered)


class PT03LockCoordinator:
    """Acquire the entire validated plan in Project-first, PT-03 order."""

    def __init__(self, backend: LockBackend) -> None:
        self._backend = backend
        self._started = False
        self._complete = False

    def acquire(self, project_ids: Sequence[bytes], resources: Sequence[ResourceLock]) -> LockPlan:
        if self._started:
            raise LockPlanError("a lock plan may be acquired only once per command transaction")

        # Validate the full set before taking the first lock: malformed/unknown
        # later resources must not leave a partially acquired lock set.
        plan = build_lock_plan(project_ids, resources)
        self._started = True

        for project_id in plan.project_ids:
            self._backend.lock_project(project_id)
        for item in plan.resources:
            self._backend.lock_resource(item.resource_type, item.resource_id)

        self._complete = True
        return plan

    @property
    def complete(self) -> bool:
        return self._complete
