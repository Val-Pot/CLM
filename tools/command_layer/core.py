"""Persistence-neutral CI reference primitives for the CLM Command Layer.

Concrete transaction and locking semantics are supplied by persistence adapters.
SQLite CI behavior is not presented as a MySQL/InnoDB lock proof.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
from functools import wraps
from types import MappingProxyType
from typing import Iterable, Mapping

from .persistence import UnitOfWork, UnitOfWorkAccess, UnitOfWorkFactory
from .immutable import freeze_value
import uuid


def _canonical_json_value(value):
    if isinstance(value, Mapping):
        return {str(key): _canonical_json_value(value[key]) for key in sorted(value, key=str)}
    if isinstance(value, (tuple, list)):
        return [_canonical_json_value(item) for item in value]
    if isinstance(value, bytes):
        return {"$bytes": value.hex()}
    if isinstance(value, float):
        raise CommandError("INVALID_REQUEST", "floating-point values are not valid in idempotency payloads")
    return value


ERROR_CODES = frozenset({
    "INVALID_REQUEST",
    "NOT_FOUND",
    "FORBIDDEN",
    "STATE_CONFLICT",
    "DOMAIN_INVARIANT",
    "REVIEW_LOCKED",
    "CONCURRENCY_RETRY_EXHAUSTED",
    "INTERNAL_ERROR",
    "IDEMPOTENCY_KEY_REUSED",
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
        return cls(project_ids=projects, resources=MappingProxyType(ordered))

    def acquisition_sequence(self) -> tuple[tuple[str, bytes], ...]:
        """Project anchors first, then typed resources in canonical order."""
        sequence = [("Project", project_id) for project_id in self.project_ids]
        for resource_type in LOCK_ORDER:
            sequence.extend((resource_type, resource_id) for resource_id in self.resources[resource_type])
        return tuple(sequence)


class UnitOfWorkRepository:
    """Base for repositories; uses an active neutral Unit of Work."""

    def __init__(self, unit_of_work: UnitOfWork):
        if not isinstance(unit_of_work, UnitOfWork) or not unit_of_work.active:
            raise CommandError("STATE_CONFLICT", "repository requires an active Unit of Work")
        self._uow = unit_of_work

    def execute(self, statement: str, parameters=()):
        return self._uow.execute(statement, parameters)

    def executemany(self, statement: str, parameters):
        return self._uow.executemany(statement, parameters)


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
        self.acquire_project_anchors(plan, backend)
        self.acquire_resources(plan, backend)

    def acquire_project_anchors(self, plan: LockPlan, backend: LockBackend) -> None:
        if not isinstance(plan, LockPlan):
            raise CommandError("INVALID_REQUEST", "a validated LockPlan is required")
        for project_id in plan.project_ids:
            backend.lock_project_anchor(project_id)

    def acquire_resources(self, plan: LockPlan, backend: LockBackend) -> None:
        if not isinstance(plan, LockPlan):
            raise CommandError("INVALID_REQUEST", "a validated LockPlan is required")
        for resource_type in LOCK_ORDER:
            for resource_id in plan.resources[resource_type]:
                backend.lock_resource(resource_type, resource_id)


@dataclass(frozen=True)
class ActorContext:
    """Identity established by a trusted authentication adapter, never request JSON."""

    actor_user_id: bytes

    def __post_init__(self):
        object.__setattr__(self, "actor_user_id", canonical_uuid_bytes(self.actor_user_id))


@dataclass(frozen=True)
class DelegationFacts:
    """Server-resolved delegation state; callers must not populate this from transport."""

    delegation_id: bytes
    delegator_user_id: bytes
    delegate_user_id: bytes
    project_id: bytes
    permission_code: str
    object_id: bytes | None
    active: bool
    source_grant_valid: bool


@dataclass(frozen=True)
class AuthorizationFacts:
    """Authorization facts resolved from current server-side records after Project lock."""

    user_active: bool
    participant_active: bool
    participant_id: bytes
    participant_user_id: bytes
    participant_project_id: bytes
    direct_grant_valid: bool
    grant_project_id: bytes
    grant_permission_code: str
    grant_scope: str = "PROJECT"
    grant_object_id: bytes | None = None
    delegation: DelegationFacts | None = None


class AuthorizationGuard:
    """Deny-by-default evaluator over facts loaded by the trusted authorization adapter.

    The caller must acquire the Project anchor before resolving AuthorizationFacts.
    This class deliberately performs no database reads and trusts no role supplied
    by the command request.
    """

    def require(
        self,
        actor: ActorContext,
        project_id: bytes,
        permission_code: str,
        facts: AuthorizationFacts,
        *,
        subject_participant_id: bytes | None = None,
        object_id: bytes | None = None,
        own_subject_only: bool = False,
        delegation_allowed: bool = False,
    ) -> bytes | None:
        if not isinstance(actor, ActorContext) or not isinstance(facts, AuthorizationFacts):
            raise CommandError("FORBIDDEN", "trusted actor and resolved authorization facts are required")
        canonical_uuid_bytes(project_id)
        if not permission_code or not isinstance(permission_code, str):
            raise CommandError("INVALID_REQUEST", "exact permission code is required")
        canonical_uuid_bytes(facts.participant_id)
        canonical_uuid_bytes(facts.participant_user_id)
        canonical_uuid_bytes(facts.participant_project_id)
        canonical_uuid_bytes(facts.grant_project_id)
        if object_id is not None:
            canonical_uuid_bytes(object_id)
        if facts.grant_object_id is not None:
            canonical_uuid_bytes(facts.grant_object_id)

        if not facts.user_active or not facts.participant_active:
            raise CommandError("FORBIDDEN", "active User and ProjectParticipant are required")
        if facts.participant_user_id != actor.actor_user_id:
            raise CommandError("FORBIDDEN", "actor identity does not match active ProjectParticipant")
        if facts.participant_project_id != project_id:
            raise CommandError("FORBIDDEN", "ProjectParticipant belongs to another Project")

        if own_subject_only:
            if subject_participant_id is None:
                raise CommandError("INVALID_REQUEST", "subject participant is required")
            canonical_uuid_bytes(subject_participant_id)
            if subject_participant_id != facts.participant_id:
                raise CommandError("FORBIDDEN", "own-subject permission cannot target another participant")

        if facts.direct_grant_valid:
            if (facts.grant_project_id != project_id
                    or facts.grant_permission_code != permission_code
                    or facts.grant_scope not in ("PROJECT", "OBJECT")):
                raise CommandError("FORBIDDEN", "exact permission and Project scope are required")
            if facts.grant_scope == "OBJECT":
                if object_id is None or facts.grant_object_id != object_id:
                    raise CommandError("FORBIDDEN", "object scope mismatch")
            elif facts.grant_object_id is not None:
                raise CommandError("FORBIDDEN", "Project grant must not carry object scope")
            return None

        delegation = facts.delegation
        if not delegation_allowed or delegation is None:
            raise CommandError("FORBIDDEN", "no direct grant or permitted delegation")
        canonical_uuid_bytes(delegation.delegation_id)
        canonical_uuid_bytes(delegation.delegator_user_id)
        canonical_uuid_bytes(delegation.delegate_user_id)
        canonical_uuid_bytes(delegation.project_id)
        if object_id is not None and delegation.object_id is not None:
            canonical_uuid_bytes(delegation.object_id)
        if (not delegation.active or not delegation.source_grant_valid
                or delegation.delegate_user_id != actor.actor_user_id
                or delegation.project_id != project_id
                or delegation.permission_code != permission_code
                or delegation.delegator_user_id == delegation.delegate_user_id):
            raise CommandError("FORBIDDEN", "delegation is inactive, mismatched or invalid")
        if delegation.object_id is not None and delegation.object_id != object_id:
            raise CommandError("FORBIDDEN", "delegation object scope mismatch")
        if object_id is not None and delegation.object_id is None:
            raise CommandError("FORBIDDEN", "object-scoped command requires object-scoped delegation")
        return delegation.delegation_id


_PIPELINE_CONTEXT_CAPABILITY = object()


@dataclass(frozen=True)
class CommandExecutionContext:
    """Trusted execution context supplied to one named domain command."""

    actor: ActorContext
    project_id: bytes
    permission_code: str
    delegation_id: bytes | None
    unit_of_work: UnitOfWork
    repositories: object | None = field(default=None, repr=False, compare=False)
    command_name: str | None = None
    idempotency_key: str | None = None
    request_hash: str | None = None
    _pipeline_capability: object | None = field(default=None, repr=False, compare=False)


def _is_pipeline_authorized_context(context: CommandExecutionContext) -> bool:
    """Internal CI contract marker; Python privacy is not a security boundary."""
    return (isinstance(context, CommandExecutionContext)
            and context._pipeline_capability is _PIPELINE_CONTEXT_CAPABILITY
            and context.unit_of_work.active)


def _sanitize_unexpected_command_errors(method):
    """Sanitize adapter/context-manager failures across the complete pipeline boundary."""
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        try:
            return method(self, *args, **kwargs)
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError("INTERNAL_ERROR", "command execution failed") from exc
    return wrapped


class CommandExecutionPipeline:
    """Shared CI reference orchestration for one atomic application command.

    Callback contracts:
      authorization_resolver(uow, actor, project_id, permission_code) -> AuthorizationFacts
      lock_backend_factory(uow) -> LockBackend
      handler(context) -> result
      audit_writer(context, result) -> None

    Project anchors are locked before authorization reads. Typed locks are acquired
    only after authorization succeeds. The audit callback runs before commit.
    """

    def __init__(self, unit_of_work_factory: UnitOfWorkFactory, authorization_guard: AuthorizationGuard | None = None, repository_bundle_factory=None):
        if not isinstance(unit_of_work_factory, UnitOfWorkFactory):
            raise CommandError("INVALID_REQUEST", "UnitOfWorkFactory is required")
        self.unit_of_work_factory = unit_of_work_factory
        self.authorization_guard = authorization_guard or AuthorizationGuard()
        self.lock_coordinator = LockCoordinator()
        self.repository_bundle_factory = repository_bundle_factory

    @_sanitize_unexpected_command_errors
    def execute(
        self,
        *,
        actor: ActorContext,
        project_id: bytes,
        permission_code: str,
        project_ids: Iterable[bytes | str],
        resources: Mapping[str, Iterable[bytes | str]] | None,
        authorization_resolver,
        lock_backend_factory,
        handler,
        audit_writer,
        subject_participant_id: bytes | None = None,
        object_id: bytes | None = None,
        subject_participant_id_resolver=None,
        object_id_resolver=None,
        own_subject_only: bool = False,
        delegation_allowed: bool = False,
        command_name: str | None = None,
        idempotency_key: str | None = None,
        request_hash: str | None = None,
    ):
        canonical_uuid_bytes(project_id)
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted ActorContext is required")
        plan = LockPlan.build(project_ids, resources)
        if project_id not in plan.project_ids:
            raise CommandError("INVALID_REQUEST", "authorization Project must be included in lock anchors")
        if not callable(authorization_resolver) or not callable(lock_backend_factory):
            raise CommandError("INVALID_REQUEST", "authorization and lock backend adapters are required")
        if not callable(handler) or not callable(audit_writer):
            raise CommandError("INVALID_REQUEST", "handler and audit writer are required")
        if subject_participant_id_resolver is not None and not callable(subject_participant_id_resolver):
            raise CommandError("INVALID_REQUEST", "subject resolver must be callable")
        if object_id_resolver is not None and not callable(object_id_resolver):
            raise CommandError("INVALID_REQUEST", "object resolver must be callable")

        with self.unit_of_work_factory.begin() as transaction:
            uow = UnitOfWorkAccess(transaction)
            try:
                backend = lock_backend_factory(uow)
                self.lock_coordinator.acquire_project_anchors(plan, backend)
                resolved_subject_id = (
                    subject_participant_id_resolver(uow, actor, project_id)
                    if subject_participant_id_resolver is not None else subject_participant_id
                )
                resolved_object_id = (
                    object_id_resolver(uow, actor, project_id)
                    if object_id_resolver is not None else object_id
                )
                facts = authorization_resolver(uow, actor, project_id, permission_code)
                delegation_id = self.authorization_guard.require(
                    actor, project_id, permission_code, facts,
                    subject_participant_id=resolved_subject_id,
                    object_id=resolved_object_id,
                    own_subject_only=own_subject_only,
                    delegation_allowed=delegation_allowed,
                )
                self.lock_coordinator.acquire_resources(plan, backend)
                context = CommandExecutionContext(
                    actor=actor,
                    project_id=project_id,
                    permission_code=permission_code,
                    delegation_id=delegation_id,
                    unit_of_work=uow,
                    repositories=(self.repository_bundle_factory.for_write(uow)
                                  if self.repository_bundle_factory is not None
                                  and callable(getattr(self.repository_bundle_factory, "for_write", None))
                                  else None),
                    command_name=command_name,
                    idempotency_key=idempotency_key,
                    request_hash=request_hash,
                    _pipeline_capability=_PIPELINE_CONTEXT_CAPABILITY,
                )
                receipt_repo = getattr(context.repositories, "idempotency", None)
                if idempotency_key is not None:
                    if receipt_repo is None or not request_hash or not command_name:
                        raise CommandError("INTERNAL_ERROR", "idempotency repository is not configured")
                    receipt = receipt_repo.find_receipt(project_id, actor.actor_user_id, command_name, idempotency_key)
                    if receipt is not None:
                        if receipt[0] != request_hash:
                            raise CommandError("IDEMPOTENCY_KEY_REUSED", "idempotency key was already used for a different request")
                        replay = json.loads(receipt[1])
                        transaction._commit()
                        return replay
                result = handler(context)
                audit_writer(context, result)
                if idempotency_key is not None:
                    from datetime import datetime, timezone
                    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
                    receipt_repo.append_completed_receipt({
                        "receipt_id": uuid.uuid4().bytes,
                        "project_id": project_id,
                        "actor_user_id": actor.actor_user_id,
                        "command_name": command_name,
                        "idempotency_key": idempotency_key,
                        "request_hash": request_hash,
                        "response_json": json.dumps(result, sort_keys=True, separators=(",", ":"), default=lambda value: {"$bytes": value.hex()} if isinstance(value, bytes) else str(value)),
                        "created_at": now,
                        "completed_at": now,
                    })
                transaction._commit()
                return result
            except CommandError:
                raise
            except Exception as exc:
                raise CommandError("INTERNAL_ERROR", "command execution failed") from exc

@dataclass(frozen=True)
class CommandRequest:
    """Transport-independent request; trusted actor identity is passed separately."""

    command_name: str
    project_id: bytes
    payload: Mapping[str, object]
    idempotency_key: str | None = None

    def __post_init__(self):
        if not isinstance(self.command_name, str) or not self.command_name.strip():
            raise CommandError("INVALID_REQUEST", "command name is required")
        object.__setattr__(self, "project_id", canonical_uuid_bytes(self.project_id))
        if not isinstance(self.payload, Mapping):
            raise CommandError("INVALID_REQUEST", "command payload must be a mapping")
        object.__setattr__(self, "payload", freeze_value(dict(self.payload)))
        if self.idempotency_key is not None:
            if not isinstance(self.idempotency_key, str) or not self.idempotency_key.strip() or len(self.idempotency_key) > 128:
                raise CommandError("INVALID_REQUEST", "idempotency_key must contain 1..128 characters")
            object.__setattr__(self, "idempotency_key", self.idempotency_key.strip())


@dataclass(frozen=True)
class CommandDefinition:
    """Server-owned command metadata; permission is never selected by the caller."""

    name: str
    permission_code: str
    lock_plan_resolver: object
    handler: object
    own_subject_only: bool = False
    delegation_allowed: bool = False
    subject_participant_id_resolver: object | None = None
    object_id_resolver: object | None = None

    def __post_init__(self):
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("command name is required")
        if not isinstance(self.permission_code, str) or not self.permission_code.strip():
            raise ValueError("fixed permission code is required")
        if not callable(self.lock_plan_resolver) or not callable(self.handler):
            raise ValueError("lock plan resolver and handler must be callable")
        if self.own_subject_only and not callable(self.subject_participant_id_resolver):
            raise ValueError("own-subject commands require a server-owned subject resolver")
        if self.subject_participant_id_resolver is not None and not callable(self.subject_participant_id_resolver):
            raise ValueError("subject participant resolver must be callable")
        if self.object_id_resolver is not None and not callable(self.object_id_resolver):
            raise ValueError("object resolver must be callable")


class CommandRegistry:
    """Explicit allow-list of commands, frozen before dispatch begins."""

    def __init__(self):
        self.__definitions: dict[str, CommandDefinition] | Mapping[str, CommandDefinition] = {}
        self.__frozen = False

    def register(self, definition: CommandDefinition) -> None:
        if self.__frozen:
            raise CommandError("STATE_CONFLICT", "command registry is frozen")
        if not isinstance(definition, CommandDefinition):
            raise CommandError("INVALID_REQUEST", "a CommandDefinition is required")
        if definition.name in self.__definitions:
            raise CommandError("STATE_CONFLICT", "command is already registered")
        self.__definitions[definition.name] = definition

    def freeze(self) -> None:
        if not self.__frozen:
            self.__definitions = MappingProxyType(dict(self.__definitions))
            self.__frozen = True

    def get(self, name: str) -> CommandDefinition:
        if not self.__frozen:
            raise CommandError("STATE_CONFLICT", "command registry must be frozen before execution")
        definition = self.__definitions.get(name)
        if definition is None:
            raise CommandError("INVALID_REQUEST", "command is not registered")
        return definition

    @property
    def definitions(self) -> Mapping[str, CommandDefinition]:
        return self.__definitions

    @property
    def frozen(self) -> bool:
        return self.__frozen


class CommandDispatcher:
    """Routes registered commands through the shared execution pipeline only.

    The registry owns the permission and handler. The request contains neither
    trusted actor identity nor an authorization selector. Adapters receive no
    repository or transaction bypass through this dispatcher.
    """

    def __init__(
        self,
        registry: CommandRegistry,
        *,
        authorization_resolver,
        lock_backend_factory,
        audit_writer,
        unit_of_work_factory: UnitOfWorkFactory,
        pipeline: CommandExecutionPipeline | None = None,
        repository_bundle_factory=None,
    ):
        if not isinstance(registry, CommandRegistry) or not registry.frozen:
            raise ValueError("a frozen CommandRegistry is required")
        if not all(callable(item) for item in (
            authorization_resolver, lock_backend_factory, audit_writer
        )):
            raise ValueError("shared authorization, lock and audit adapters are required")
        self.registry = registry
        self.authorization_resolver = authorization_resolver
        self.lock_backend_factory = lock_backend_factory
        self.audit_writer = audit_writer
        if pipeline is not None and pipeline.unit_of_work_factory is not unit_of_work_factory:
            raise ValueError("dispatcher and pipeline must share the same UnitOfWorkFactory")
        self.pipeline = pipeline or CommandExecutionPipeline(
            unit_of_work_factory, repository_bundle_factory=repository_bundle_factory,
        )

    def dispatch(self, request: CommandRequest, actor: ActorContext):
        if not isinstance(request, CommandRequest):
            raise CommandError("INVALID_REQUEST", "a CommandRequest is required")
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted ActorContext is required")
        try:
            definition = self.registry.get(request.command_name)
            plan = definition.lock_plan_resolver(request.payload, actor, request.project_id)
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError("INTERNAL_ERROR", "command preparation failed") from exc
        if not isinstance(plan, LockPlan):
            raise CommandError("INVALID_REQUEST", "command lock resolver must return a LockPlan")

        def invoke(context):
            return definition.handler(context, request.payload)

        subject_resolver = (
            lambda uow, resolved_actor, project_id:
                definition.subject_participant_id_resolver(
                    uow, request.payload, resolved_actor, project_id
                )
            if definition.subject_participant_id_resolver is not None else None
        )
        object_resolver = (
            lambda uow, resolved_actor, project_id:
                definition.object_id_resolver(
                    uow, request.payload, resolved_actor, project_id
                )
            if definition.object_id_resolver is not None else None
        )

        request_hash = None
        if request.idempotency_key is not None:
            canonical_request = json.dumps(
                _canonical_json_value({
                    "project_id": request.project_id.hex(),
                    "command_name": request.command_name,
                    "payload": request.payload,
                }),
                sort_keys=True, separators=(",", ":"), ensure_ascii=False,
            )
            request_hash = hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()
        return self.pipeline.execute(
            actor=actor,
            project_id=request.project_id,
            permission_code=definition.permission_code,
            project_ids=plan.project_ids,
            resources=plan.resources,
            authorization_resolver=self.authorization_resolver,
            lock_backend_factory=self.lock_backend_factory,
            handler=invoke,
            audit_writer=self.audit_writer,
            subject_participant_id_resolver=subject_resolver,
            object_id_resolver=object_resolver,
            own_subject_only=definition.own_subject_only,
            delegation_allowed=definition.delegation_allowed,
            command_name=request.command_name,
            idempotency_key=request.idempotency_key,
            request_hash=request_hash,
        )


class CommandEndpoint:
    """Delivery-facing façade exposing registered command dispatch only.

    The connection and dispatcher remain implementation details. This is an
    application-boundary convention, not hostile-code isolation in Python.
    """

    def __init__(self, dispatcher: CommandDispatcher):
        if not isinstance(dispatcher, CommandDispatcher):
            raise CommandError("INVALID_REQUEST", "a CommandDispatcher is required")
        self.__dispatcher = dispatcher

    def handle(self, request: CommandRequest, actor: ActorContext):
        return self.__dispatcher.dispatch(request, actor)
