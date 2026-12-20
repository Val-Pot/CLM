"""CI-only Project archive/restore command models.

These models exercise the shared CommandHandler contract. They are not a
production persistence adapter and do not implement database locking, ACL
resolution, or the full Project lifecycle.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Protocol

from .handler import ActorContext, CommandError


class ProjectLifecycleRepository(Protocol):
    def get_status(self, tx: object, project_id: bytes) -> str | None: ...

    def append_transition(
        self, tx: object, *, project_id: bytes, from_status: str,
        to_status: str, actor_user_id: bytes, changed_at: str, reason: str,
    ) -> object: ...


LifecycleGuard = Callable[[object, bytes, bytes], bool]


@dataclass(frozen=True)
class ArchiveProjectCommand:
    project_id: bytes
    expected_from_status: str
    changed_at: str
    reason: str
    repository: ProjectLifecycleRepository
    archive_eligibility: LifecycleGuard
    name: str = "project.archive"
    permission: str = "project.archive"
    permission_scope: str = "PROJECT"

    def execute(self, tx: object, actor: ActorContext) -> object:
        if self.expected_from_status not in {"COMPLETED", "CANCELLED"}:
            raise CommandError("STATE_CONFLICT", "only COMPLETED or CANCELLED projects can be archived")
        if not self.reason.strip():
            raise CommandError("INVALID_REQUEST", "transition reason is mandatory")
        current = self.repository.get_status(tx, self.project_id)
        if current is None:
            raise CommandError("NOT_FOUND", "project not found")
        if current != self.expected_from_status:
            raise CommandError("STATE_CONFLICT", "stale expected project status")
        if not self.archive_eligibility(tx, self.project_id, actor.user_id):
            raise CommandError("DOMAIN_INVARIANT", "archive prerequisites are not satisfied")
        return self.repository.append_transition(
            tx, project_id=self.project_id, from_status=current, to_status="ARCHIVED",
            actor_user_id=actor.user_id, changed_at=self.changed_at, reason=self.reason,
        )


@dataclass(frozen=True)
class RestoreProjectCommand:
    project_id: bytes
    restore_to_status: str
    changed_at: str
    reason: str
    repository: ProjectLifecycleRepository
    restore_integrity: LifecycleGuard
    name: str = "project.restore"
    permission: str = "project.restore"
    permission_scope: str = "PROJECT"

    def execute(self, tx: object, actor: ActorContext) -> object:
        if self.restore_to_status not in {"COMPLETED", "CANCELLED"}:
            raise CommandError("STATE_CONFLICT", "restore target must be COMPLETED or CANCELLED")
        if not self.reason.strip():
            raise CommandError("INVALID_REQUEST", "transition reason is mandatory")
        current = self.repository.get_status(tx, self.project_id)
        if current is None:
            raise CommandError("NOT_FOUND", "project not found")
        if current != "ARCHIVED":
            raise CommandError("STATE_CONFLICT", "project is not archived")
        if not self.restore_integrity(tx, self.project_id, actor.user_id):
            raise CommandError("DOMAIN_INVARIANT", "restore integrity checks failed")
        return self.repository.append_transition(
            tx, project_id=self.project_id, from_status="ARCHIVED",
            to_status=self.restore_to_status, actor_user_id=actor.user_id,
            changed_at=self.changed_at, reason=self.reason,
        )
