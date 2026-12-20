"""Small, dependency-injected command orchestration model for CI contract tests."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


class CommandError(RuntimeError):
    """Stable command failure with an external error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ActorContext:
    """Trusted identity established by the adapter/authentication boundary."""

    user_id: bytes
    correlation_id: str


@dataclass(frozen=True)
class CommandResult:
    command_name: str
    value: Any


class UnitOfWork(Protocol):
    def __enter__(self) -> Any: ...
    def __exit__(self, exc_type: Any, exc, tb) -> bool | None: ...


class UnitOfWorkFactory(Protocol):
    def __call__(self) -> UnitOfWork: ...


class ProjectLockCoordinator(Protocol):
    def acquire_project_anchor(self, tx: Any, project_id: bytes) -> None: ...


class PermissionCatalog(Protocol):
    def require(self, permission: str, scope: str) -> None: ...


class AuthorizationGuard(Protocol):
    def authorize(self, tx: Any, actor: ActorContext, permission: str, project_id: bytes) -> None: ...


class AuditWriter(Protocol):
    def append(self, tx: Any, *, actor: ActorContext, project_id: bytes,
               command_name: str, correlation_id: str, outcome: str) -> None: ...


class Command(Protocol):
    name: str
    permission: str
    permission_scope: str
    project_id: bytes

    def execute(self, tx: Any, actor: ActorContext) -> Any: ...


class CommandHandler:
    """CI contract model; dependencies are supplied by the test harness."""

    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        lock_coordinator: ProjectLockCoordinator,
        permission_catalog: PermissionCatalog,
        authorization: AuthorizationGuard,
        audit: AuditWriter,
    ) -> None:
        self._uow_factory = uow_factory
        self._locks = lock_coordinator
        self._permission_catalog = permission_catalog
        self._authorization = authorization
        self._audit = audit

    def handle(self, command: Command, actor: ActorContext) -> CommandResult:
        if not actor.user_id:
            raise CommandError("FORBIDDEN", "trusted actor identity is required")
        if not command.project_id:
            raise CommandError("INVALID_REQUEST", "project_id is required")
        if not command.permission:
            raise CommandError("FORBIDDEN", "an explicit permission is required")
        self._permission_catalog.require(command.permission, command.permission_scope)

        with self._uow_factory() as tx:
            # Project anchor is the first business lock. Authorization reads that
            # depend on current Project state happen after this serialization point.
            self._locks.acquire_project_anchor(tx, command.project_id)
            self._authorization.authorize(
                tx, actor, command.permission, command.project_id
            )
            value = command.execute(tx, actor)
            self._audit.append(
                tx,
                actor=actor,
                project_id=command.project_id,
                command_name=command.name,
                correlation_id=actor.correlation_id,
                outcome="SUCCEEDED",
            )
        return CommandResult(command_name=command.name, value=value)
