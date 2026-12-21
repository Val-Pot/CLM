"""Project archive/restore commands composed through the shared Command Layer.

This is the SQLite CI reference composition. Eligibility and integrity policies
are injected domain services; this module does not invent their business rules.
"""
from __future__ import annotations

from collections.abc import Mapping

from .application import CIApplication, build_ci_application
from .core import (
    CommandDefinition,
    CommandError,
    LockPlan,
    _is_pipeline_authorized_context,
    canonical_uuid_bytes,
)
from .persistence import ReadOnlySessionFactory, UnitOfWorkFactory
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory


ARCHIVE = "project.archive"
RESTORE = "project.restore"


def _require_context(context):
    if not _is_pipeline_authorized_context(context):
        raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
    if context.repositories is None:
        raise CommandError("INTERNAL_ERROR", "domain repository bundle is required")
    return context.repositories


def _payload(payload, required):
    if not isinstance(payload, Mapping) or set(payload) != set(required):
        raise CommandError("INVALID_REQUEST", "invalid Project lifecycle payload")
    reason = payload.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        raise CommandError("INVALID_REQUEST", "transition reason is mandatory")
    return reason.strip()


class ArchiveProject:
    def __init__(self, *, id_factory, clock, archive_eligibility):
        if not callable(id_factory) or not callable(clock) or not callable(archive_eligibility):
            raise ValueError("Project archive dependencies must be callable")
        self._id_factory = id_factory
        self._clock = clock
        self._eligibility = archive_eligibility

    def __call__(self, context, payload):
        repositories = _require_context(context)
        reason = _payload(payload, {"expected_from_status", "reason"})
        expected = payload["expected_from_status"]
        if expected not in {"COMPLETED", "CANCELLED"}:
            raise CommandError("STATE_CONFLICT", "only COMPLETED or CANCELLED projects can be archived")
        current = repositories.projects.get_status(context.project_id)
        if current is None:
            raise CommandError("NOT_FOUND", "project not found")
        if current != expected:
            raise CommandError("STATE_CONFLICT", "stale expected project status")
        if not self._eligibility(context, context.project_id, context.actor.actor_user_id):
            raise CommandError("DOMAIN_INVARIANT", "archive prerequisites are not satisfied")
        transition_id = canonical_uuid_bytes(self._id_factory())
        changed_at = self._clock()
        repositories.projects.append_status_transition({
            "id": transition_id,
            "project_id": context.project_id,
            "from_status": current,
            "to_status": "ARCHIVED",
            "changed_by_user_id": context.actor.actor_user_id,
            "changed_at": changed_at,
            "reason": reason,
        })
        return {
            "project_status_transition_id": transition_id,
            "project_id": context.project_id,
            "from_status": current,
            "to_status": "ARCHIVED",
            "changed_at": changed_at,
        }


class RestoreProject:
    def __init__(self, *, id_factory, clock, restore_integrity):
        if not callable(id_factory) or not callable(clock) or not callable(restore_integrity):
            raise ValueError("Project restore dependencies must be callable")
        self._id_factory = id_factory
        self._clock = clock
        self._integrity = restore_integrity

    def __call__(self, context, payload):
        repositories = _require_context(context)
        reason = _payload(payload, {"restore_to_status", "reason"})
        target = payload["restore_to_status"]
        if target not in {"COMPLETED", "CANCELLED"}:
            raise CommandError("STATE_CONFLICT", "restore target must be COMPLETED or CANCELLED")
        current = repositories.projects.get_status(context.project_id)
        if current is None:
            raise CommandError("NOT_FOUND", "project not found")
        if current != "ARCHIVED":
            raise CommandError("STATE_CONFLICT", "project is not archived")
        if not self._integrity(context, context.project_id, context.actor.actor_user_id):
            raise CommandError("DOMAIN_INVARIANT", "restore integrity checks failed")
        transition_id = canonical_uuid_bytes(self._id_factory())
        changed_at = self._clock()
        repositories.projects.append_status_transition({
            "id": transition_id,
            "project_id": context.project_id,
            "from_status": "ARCHIVED",
            "to_status": target,
            "changed_by_user_id": context.actor.actor_user_id,
            "changed_at": changed_at,
            "reason": reason,
        })
        return {
            "project_status_transition_id": transition_id,
            "project_id": context.project_id,
            "from_status": "ARCHIVED",
            "to_status": target,
            "changed_at": changed_at,
        }


def build_project_lifecycle_ci_application(
    *,
    unit_of_work_factory: UnitOfWorkFactory,
    read_only_session_factory: ReadOnlySessionFactory,
    authorization_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
    archive_eligibility,
    restore_integrity,
) -> CIApplication:
    """Compose Project archive and restore with fixed ACL codes and Project locks.

    Guard callbacks receive (trusted_context, project_id, actor_user_id) and
    must evaluate existing domain prerequisites through trusted repositories.
    """
    repository_bundle_factory = SQLiteDomainRepositoryBundleFactory()
    archive = ArchiveProject(
        id_factory=id_factory, clock=clock,
        archive_eligibility=archive_eligibility,
    )
    restore = RestoreProject(
        id_factory=id_factory, clock=clock,
        restore_integrity=restore_integrity,
    )

    def project_lock_plan(payload, actor, project_id):
        if not isinstance(payload, Mapping):
            raise CommandError("INVALID_REQUEST", "payload must be an object")
        return LockPlan.build([project_id])

    def audit_writer(context, result):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        repositories = repository_bundle_factory.for_write(context.unit_of_work)
        repositories.audit.append_event({
            "id": canonical_uuid_bytes(audit_event_id_factory()),
            "workspace_id": repositories.projects.get_workspace_id(context.project_id),
            "project_id": context.project_id,
            "actor_user_id": context.actor.actor_user_id,
            "action_code": (
                "PROJECT_ARCHIVED" if result["to_status"] == "ARCHIVED"
                else "PROJECT_RESTORED"
            ),
            "object_type": "Project",
            "object_id": context.project_id,
            "occurred_at": clock(),
            "result": "SUCCESS",
            "delegation_id": context.delegation_id,
        })

    commands = (
        CommandDefinition(
            name=ARCHIVE, permission_code=ARCHIVE,
            lock_plan_resolver=project_lock_plan, handler=archive,
        ),
        CommandDefinition(
            name=RESTORE, permission_code=RESTORE,
            lock_plan_resolver=project_lock_plan, handler=restore,
        ),
    )
    return build_ci_application(
        command_definitions=commands,
        query_definitions=(),
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )
