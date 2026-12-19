"""CI reference primitives for the CLM Command Layer.

This module is a test/reference implementation, not a production database adapter.
SQLite BEGIN IMMEDIATE is deliberately not presented as a MySQL/InnoDB lock proof.
"""
from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
import sqlite3
from typing import Iterable, Mapping
import uuid


ERROR_CODES = frozenset({
    "INVALID_REQUEST",
    "NOT_FOUND",
    "FORBIDDEN",
    "STATE_CONFLICT",
    "DOMAIN_INVARIANT",
    "REVIEW_LOCKED",
    "CONCURRENCY_RETRY_EXHAUSTED",
    "INTERNAL_ERROR",
})

LOCK_ORDER = (
    "ContributionInput",
    "ContributionInputValue",
    "WorkLog",
    "MeasurementRecord",
    "VerificationRecord",
    "Acceptance",
    "Contribution",
    "ContributionValuation",
    "LedgerEntry",
)


class CommandError(Exception):
    """Stable command failure; internal database details must not escape."""

    def __init__(self, code: str, message: str):
        if code not in ERROR_CODES:
            raise ValueError(f"unknown command error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message


def canonical_uuid_bytes(value: bytes | str) -> bytes:
    """Return canonical RFC/network-order UUIDv7 bytes."""
    if isinstance(value, str):
        try:
            parsed = uuid.UUID(value)
        except (ValueError, AttributeError) as exc:
            raise CommandError("INVALID_REQUEST", "invalid UUID") from exc
        if parsed.version != 7:
            raise CommandError("INVALID_REQUEST", "only UUIDv7 identifiers are accepted")
        return parsed.bytes
    if not isinstance(value, bytes) or len(value) != 16:
        raise CommandError("INVALID_REQUEST", "identifier must be 16 canonical UUID bytes")
    parsed = uuid.UUID(bytes=value)
    if parsed.version != 7:
        raise CommandError("INVALID_REQUEST", "only UUIDv7 identifiers are accepted")
    return value


@dataclass(frozen=True)
class LockPlan:
    """Complete, deduplicated lock set in the contract's global order."""

    project_ids: tuple[bytes, ...]
    resources: Mapping[str, tuple[bytes, ...]]

    @classmethod
    def build(
        cls,
        project_ids: Iterable[bytes | str],
        resources: Mapping[str, Iterable[bytes | str]] | None = None,
    ) -> "LockPlan":
        projects = tuple(sorted({canonical_uuid_bytes(v) for v in project_ids}))
        if not projects:
            raise CommandError("INVALID_REQUEST", "at least one Project anchor is required")
        supplied = resources or {}
        unknown = set(supplied) - set(LOCK_ORDER)
        if unknown:
            raise CommandError("INVALID_REQUEST", f"unknown lock resource type: {sorted(unknown)[0]}")
        ordered: dict[str, tuple[bytes, ...]] = {}
        for resource_type in LOCK_ORDER:
            ids = supplied.get(resource_type, ())
            ordered[resource_type] = tuple(sorted({canonical_uuid_bytes(v) for v in ids}))
        return cls(project_ids=projects, resources=ordered)

    def acquisition_sequence(self) -> tuple[tuple[str, bytes], ...]:
        """Project anchors first, then typed resources in canonical order."""
        sequence = [("Project", project_id) for project_id in self.project_ids]
        for resource_type in LOCK_ORDER:
            sequence.extend((resource_type, resource_id) for resource_id in self.resources[resource_type])
        return tuple(sequence)


class SQLiteUnitOfWork(AbstractContextManager["SQLiteUnitOfWork"]):
    """SQLite CI adapter with one transaction per command.

    BEGIN IMMEDIATE serializes SQLite writers; it does not emulate SELECT FOR UPDATE
    or establish InnoDB concurrency correctness.
    """

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection
        self._active = False
        self._committed = False

    def __enter__(self) -> "SQLiteUnitOfWork":
        if self.connection.in_transaction:
            raise CommandError("STATE_CONFLICT", "connection already has an active transaction")
        self.connection.execute("BEGIN IMMEDIATE")
        self._active = True
        return self

    def commit(self) -> None:
        if not self._active or self._committed:
            raise CommandError("STATE_CONFLICT", "unit of work is not active")
        self.connection.commit()
        self._committed = True
        self._active = False

    def rollback(self) -> None:
        if self._active:
            self.connection.rollback()
            self._active = False

    def __exit__(self, exc_type, exc, traceback) -> bool:
        if exc_type is not None or not self._committed:
            self.rollback()
        return False


def run_in_unit_of_work(connection: sqlite3.Connection, operation):
    """Execute one command callback atomically; callback receives the active UoW."""
    with SQLiteUnitOfWork(connection) as uow:
        result = operation(uow)
        uow.commit()
        return result



class LockBackend:
    """Minimal adapter contract consumed by LockCoordinator.

    Production adapters must issue SELECT ... FOR UPDATE for Project anchors
    and the appropriate typed rows. CI fakes may record calls only.
    """

    def lock_project_anchor(self, project_id: bytes) -> None:
        raise NotImplementedError

    def lock_resource(self, resource_type: str, resource_id: bytes) -> None:
        raise NotImplementedError


class LockCoordinator:
    """Acquire a precomputed complete lock plan in the mandatory global order."""

    def acquire(self, plan: LockPlan, backend: LockBackend) -> None:
        if not isinstance(plan, LockPlan):
            raise CommandError("INVALID_REQUEST", "a validated LockPlan is required")
        # All Project anchors are acquired first, in canonical byte order.
        for project_id in plan.project_ids:
            backend.lock_project_anchor(project_id)
        # Then each typed resource class, with IDs already deduplicated and sorted.
        for resource_type in LOCK_ORDER:
            for resource_id in plan.resources[resource_type]:
                backend.lock_resource(resource_type, resource_id)
