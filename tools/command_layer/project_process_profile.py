"""Project process profile lifecycle: immutable versions and guarded reassignment."""
from __future__ import annotations
import json
from collections.abc import Mapping
from datetime import datetime, timezone
from .application import CIApplication, build_ci_application
from .core import CommandDefinition, CommandError, LockPlan, _is_pipeline_authorized_context, canonical_uuid_bytes
from .query import QueryDefinition, ReadModel
from .persistence import ReadOnlySessionFactory, UnitOfWorkFactory
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

PROFILE_LIST = "project.process_profile.list"
PROFILE_CREATE = "project.process_profile.create_version"
PROFILE_REASSIGN = "project.process_profile.reassign"

def _utc(value, field):
    if not isinstance(value, str) or len(value) != 27 or not value.endswith("Z"):
        raise CommandError("INVALID_REQUEST", f"{field} must be canonical UTC")
    try: parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError: raise CommandError("INVALID_REQUEST", f"{field} must be canonical UTC") from None
    if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(parsed):
        raise CommandError("INVALID_REQUEST", f"{field} must be UTC")
    return value

def _reason(payload):
    value = payload.get("reason")
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 2000:
        raise CommandError("INVALID_REQUEST", "reason is required and must be at most 2000 characters")
    return value.strip()

class CreateProjectProcessProfileVersion:
    def __init__(self, *, id_factory, clock): self._id_factory, self._clock = id_factory, clock
    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context): raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        required = {"profile_code", "specification_revision", "profile_config", "reason"}
        if not isinstance(payload, Mapping) or set(payload) != required: raise CommandError("INVALID_REQUEST", "invalid profile version payload")
        code, revision, config = payload["profile_code"], payload["specification_revision"], payload["profile_config"]
        if code not in {"BASIC", "EXTENDED", "FULL"}: raise CommandError("INVALID_REQUEST", "unsupported profile_code")
        if not isinstance(revision, str) or not revision.strip() or len(revision.strip()) > 32: raise CommandError("INVALID_REQUEST", "specification_revision is required")
        if not isinstance(config, dict): raise CommandError("INVALID_REQUEST", "profile_config must be an object")
        try: config_json = json.dumps(config, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc: raise CommandError("INVALID_REQUEST", "profile_config must be JSON-compatible") from exc
        reason, now = _reason(payload), _utc(self._clock(), "clock")
        repo = context.repositories.contribution_inputs
        number = max((row[1] for row in repo.list_process_profile_versions(context.project_id)), default=0) + 1
        identifier = canonical_uuid_bytes(self._id_factory())
        repo.create_process_profile_version({"id": identifier, "project_id": context.project_id, "version_no": number,
            "profile_code": code, "specification_revision": revision.strip(), "profile_config_json": config_json,
            "valid_from": now, "created_by_user_id": context.actor.actor_user_id, "created_at": now, "reason": reason})
        return {"project_process_profile_version_id": identifier, "project_id": context.project_id, "version_no": number,
            "profile_code": code, "profile_config": config, "valid_from": now}

class ReassignContributionInputProcessProfile:
    def __init__(self, *, id_factory, clock): self._id_factory, self._clock = id_factory, clock
    def __call__(self, context, payload):
        if not _is_pipeline_authorized_context(context): raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        required = {"contribution_input_id", "profile_version_id", "reason"}
        if not isinstance(payload, Mapping) or set(payload) != required: raise CommandError("INVALID_REQUEST", "invalid reassignment payload")
        try:
            input_id = canonical_uuid_bytes(payload["contribution_input_id"])
            version_id = canonical_uuid_bytes(payload["profile_version_id"])
        except (TypeError, ValueError) as exc: raise CommandError("INVALID_REQUEST", "valid IDs are required") from exc
        reason, at = _reason(payload), _utc(self._clock(), "clock")
        repo = context.repositories.contribution_inputs
        subject = repo.get_input_in_project(context.project_id, input_id)
        if subject is None: raise CommandError("NOT_FOUND", "ContributionInput not found in Project")
        if subject[9] not in {"SUBMITTED", "IN_REVIEW"}: raise CommandError("STATE_CONFLICT", "terminal input cannot be reassigned")
        target = repo.get_process_profile_version(context.project_id, version_id)
        if target is None or target[3] > at: raise CommandError("NOT_FOUND", "effective profile version not found")
        if repo.has_rule_assignment_downstream(input_id): raise CommandError("DOMAIN_INVARIANT", "downstream records prevent reassignment")
        current = repo.get_current_process_profile_assignment(context.project_id, input_id)
        if current is None: raise CommandError("STATE_CONFLICT", "current assignment not found")
        if current[1] == version_id: raise CommandError("STATE_CONFLICT", "target profile is already assigned")
        if current[2] >= at: raise CommandError("STATE_CONFLICT", "reassignment timestamp must follow current assignment")
        repo.reassign_process_profile(context.project_id, input_id, canonical_uuid_bytes(self._id_factory()),
            version_id, context.actor.actor_user_id, at, reason)
        return {"project_id": context.project_id, "contribution_input_id": input_id,
            "from_profile_version_id": current[1], "to_profile_version_id": version_id, "reassigned_at": at}

def read_project_process_profiles(repository, actor, project_id, filters):
    if filters: raise CommandError("INVALID_REQUEST", "process profile list does not accept filters")
    versions = repository.fetch_all("""SELECT project_process_profile_version_id,version_no,profile_code,
        specification_revision,profile_config_json,valid_from,created_by_user_id,created_at,reason
        FROM project_process_profile_versions WHERE project_id=? ORDER BY version_no DESC""", (project_id,))
    history = repository.fetch_all("""SELECT contribution_input_profile_assignment_id,contribution_input_id,
        project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason
        FROM contribution_input_profile_assignments WHERE project_id=? ORDER BY contribution_input_id,valid_from""", (project_id,))
    return ReadModel({"project_id": project_id, "versions": tuple({"id": r[0], "version_no": r[1],
        "profile_code": r[2], "specification_revision": r[3], "profile_config": json.loads(r[4]),
        "valid_from": r[5], "created_by_user_id": r[6], "created_at": r[7], "reason": r[8]} for r in versions),
        "assignment_history": tuple({"assignment_id": r[0], "contribution_input_id": r[1],
        "profile_version_id": r[2], "valid_from": r[3], "valid_to": r[4],
        "assigned_by_user_id": r[5], "reason": r[6]} for r in history)})

def build_project_process_profile_ci_application(*, unit_of_work_factory: UnitOfWorkFactory,
    read_only_session_factory: ReadOnlySessionFactory, authorization_resolver, query_access_resolver,
    lock_backend_factory, audit_event_id_factory, id_factory, clock) -> CIApplication:
    if not callable(query_access_resolver): raise ValueError("query_access_resolver is required")
    bundles = SQLiteDomainRepositoryBundleFactory()
    create = CreateProjectProcessProfileVersion(id_factory=id_factory, clock=clock)
    reassign = ReassignContributionInputProcessProfile(id_factory=id_factory, clock=clock)
    def project_lock(payload, actor, project_id): return LockPlan.build([project_id])
    def input_lock(payload, actor, project_id):
        if not isinstance(payload, Mapping): raise CommandError("INVALID_REQUEST", "payload must be an object")
        try: input_id = canonical_uuid_bytes(payload.get("contribution_input_id"))
        except (TypeError, ValueError) as exc: raise CommandError("INVALID_REQUEST", "ContributionInput ID is required") from exc
        return LockPlan.build([project_id], {"ContributionInput": [input_id]})
    def access(actor, project_id, filters): return query_access_resolver(actor, project_id, "project.process_profile.view")
    def audit(context, result):
        if not _is_pipeline_authorized_context(context): raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
        repos = bundles.for_write(context.unit_of_work); version = "version_no" in result
        repos.audit.append_event({"id": canonical_uuid_bytes(audit_event_id_factory()),
            "workspace_id": repos.projects.get_workspace_id(context.project_id), "project_id": context.project_id,
            "actor_user_id": context.actor.actor_user_id,
            "action_code": "PROJECT_PROCESS_PROFILE_VERSION_CREATED" if version else "CONTRIBUTION_INPUT_PROCESS_PROFILE_REASSIGNED",
            "object_type": "ProjectProcessProfileVersion" if version else "ContributionInput",
            "object_id": result["project_process_profile_version_id"] if version else result["contribution_input_id"],
            "occurred_at": clock(), "result": "SUCCESS", "delegation_id": context.delegation_id})
    commands = (
        CommandDefinition(name=PROFILE_CREATE, permission_code="project.process_profile.manage", lock_plan_resolver=project_lock, handler=create),
        CommandDefinition(name=PROFILE_REASSIGN, permission_code="project.process_profile.manage", lock_plan_resolver=input_lock, handler=reassign))
    queries = (QueryDefinition(name=PROFILE_LIST, access_resolver=access, handler=read_project_process_profiles),)
    return build_ci_application(command_definitions=commands, query_definitions=queries,
        unit_of_work_factory=unit_of_work_factory, read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver, lock_backend_factory=lock_backend_factory,
        audit_writer=audit, repository_bundle_factory=bundles)
