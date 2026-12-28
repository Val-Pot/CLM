"""SQLite property catalogue with split global and project publishing authority.

The module deliberately consumes trusted authorization adapters. It does not seed
ACL grants or persist platform principal assignments in the application database.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import json
import re
import sqlite3

from .core import ActorContext, AuthorizationFacts, AuthorizationGuard, CommandError, canonical_uuid_bytes
from .participant_matching import TypedPropertyDefinition, PropertyValueType, PropertyCardinality
from .platform_identity import ApprovedPlatformPermissionResolver, PlatformAuthorizationError, require_separation_of_duties

PROJECT_PERMISSION = "matching.property_definition.manage_project"
GLOBAL_AUTHOR_PERMISSION = "matching.catalog.author"
GLOBAL_PUBLISH_PERMISSION = "matching.catalog.publish"


class PropertyDefinitionScope(str, Enum):
    GLOBAL = "GLOBAL"
    PROJECT = "PROJECT"


class PropertyDefinitionLifecycle(str, Enum):
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"


class PropertyDefinitionVersionStatus(str, Enum):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"


def _id(value: bytes, field: str) -> bytes:
    try:
        return canonical_uuid_bytes(value)
    except (TypeError, ValueError) as exc:
        raise CommandError("INVALID_REQUEST", f"{field} must be a canonical UUIDv7 ID") from exc


def _timestamp(value: str, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", value
    ):
        raise CommandError("INVALID_REQUEST", f"{field} must be a canonical UTC timestamp")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError as exc:
        raise CommandError("INVALID_REQUEST", f"{field} is not a valid UTC timestamp") from exc
    return value


def _reason(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 2000:
        raise CommandError("INVALID_REQUEST", "publication reason must contain 1..2000 characters")
    return value.strip()


def _property_code(value: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", value):
        raise CommandError("INVALID_REQUEST", "property code must be lower snake_case")
    return value


def _definition_payload(definition: TypedPropertyDefinition) -> tuple[object, ...]:
    if not isinstance(definition, TypedPropertyDefinition):
        raise CommandError("INVALID_REQUEST", "a typed property definition is required")
    metadata = (
        definition.display_name, definition.description, definition.semantic_meaning,
    )
    for name, value, limit in (
        ("display_name", metadata[0], 120),
        ("description", metadata[1], 2000),
        ("semantic_meaning", metadata[2], 4000),
    ):
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
            raise CommandError("INVALID_REQUEST", f"{name} must contain 1..{limit} characters")
    return (
        metadata[0].strip(), metadata[1].strip(), metadata[2].strip(),
        definition.value_type.value,
        definition.cardinality.value,
        definition.unit_code,
        json.dumps(sorted(definition.enum_values), ensure_ascii=False, separators=(",", ":")),
        int(definition.allow_empty_collection),
        int(definition.candidate_declaration_allowed),
        int(definition.input_value_allowed),
    )


@dataclass(frozen=True)
class PropertyDefinition:
    property_definition_id: bytes
    scope: PropertyDefinitionScope
    owner_project_id: bytes | None
    property_code: str
    lifecycle_status: PropertyDefinitionLifecycle
    created_by_user_id: bytes
    created_at: str

    def __post_init__(self):
        object.__setattr__(self, "property_definition_id", _id(self.property_definition_id, "property_definition_id"))
        object.__setattr__(self, "created_by_user_id", _id(self.created_by_user_id, "created_by_user_id"))
        if not isinstance(self.scope, PropertyDefinitionScope):
            raise CommandError("INVALID_REQUEST", "invalid property definition scope")
        if not isinstance(self.lifecycle_status, PropertyDefinitionLifecycle):
            raise CommandError("INVALID_REQUEST", "invalid property definition lifecycle")
        if self.scope == PropertyDefinitionScope.GLOBAL:
            if self.owner_project_id is not None:
                raise CommandError("DOMAIN_INVARIANT", "global property definitions cannot have a Project owner")
        else:
            if self.owner_project_id is None:
                raise CommandError("DOMAIN_INVARIANT", "project property definitions require a Project owner")
            object.__setattr__(self, "owner_project_id", _id(self.owner_project_id, "owner_project_id"))
        object.__setattr__(self, "property_code", _property_code(self.property_code))
        _timestamp(self.created_at, "created_at")


@dataclass(frozen=True)
class PropertyDefinitionVersion:
    property_definition_version_id: bytes
    property_definition_id: bytes
    version_no: int | None
    status: PropertyDefinitionVersionStatus
    definition: TypedPropertyDefinition
    created_by_user_id: bytes
    created_at: str
    published_by_user_id: bytes | None = None
    published_at: str | None = None
    publication_reason: str | None = None

    def __post_init__(self):
        for field in ("property_definition_version_id", "property_definition_id", "created_by_user_id"):
            object.__setattr__(self, field, _id(getattr(self, field), field))
        if not isinstance(self.status, PropertyDefinitionVersionStatus):
            raise CommandError("INVALID_REQUEST", "invalid property definition version status")
        if not isinstance(self.definition, TypedPropertyDefinition):
            raise CommandError("INVALID_REQUEST", "typed property definition snapshot is required")
        _timestamp(self.created_at, "created_at")
        if self.status == PropertyDefinitionVersionStatus.DRAFT:
            if self.version_no is not None or self.published_by_user_id is not None or self.published_at is not None or self.publication_reason is not None:
                raise CommandError("DOMAIN_INVARIANT", "draft version cannot carry publication metadata")
        else:
            if type(self.version_no) is not int or self.version_no < 1:
                raise CommandError("DOMAIN_INVARIANT", "published version requires a positive sequential number")
            if self.published_by_user_id is None or self.published_at is None or self.publication_reason is None:
                raise CommandError("DOMAIN_INVARIANT", "published version requires complete publication metadata")
            object.__setattr__(self, "published_by_user_id", _id(self.published_by_user_id, "published_by_user_id"))
            _timestamp(self.published_at, "published_at")
            _reason(self.publication_reason)
            if self.published_at < self.created_at:
                raise CommandError("DOMAIN_INVARIANT", "publication cannot predate draft creation")


class SQLitePropertyDefinitionCatalog:
    """Transaction-scoped repository; authorization facts must come from trusted adapters."""

    def __init__(
        self, unit_of_work, *,
        platform_permission_resolver: ApprovedPlatformPermissionResolver | None = None,
        project_authorization_resolver=None,
        authorization_guard: AuthorizationGuard | None = None,
    ):
        if not getattr(unit_of_work, "active", False) or not callable(getattr(unit_of_work, "execute", None)):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        if platform_permission_resolver is not None and not callable(getattr(platform_permission_resolver, "resolve", None)):
            raise CommandError("INVALID_REQUEST", "trusted platform permission resolver is required")
        if project_authorization_resolver is not None and not callable(project_authorization_resolver):
            raise CommandError("INVALID_REQUEST", "trusted project authorization resolver is required")
        self._uow = unit_of_work
        self._platform = platform_permission_resolver
        self._project_resolver = project_authorization_resolver
        self._guard = authorization_guard or AuthorizationGuard()

    def _one(self, sql, params=()):
        return self._uow.execute(sql, params).fetchone()

    def _write(self, sql, params=()):
        return self._uow.execute(sql, params)

    def _require_platform(self, actor: ActorContext, permission: str, now: str) -> None:
        if not isinstance(actor, ActorContext) or self._platform is None:
            raise CommandError("FORBIDDEN", "trusted platform identity authorization is unavailable")
        try:
            decision = self._platform.resolve(
                user_id=actor.actor_user_id, permission_code=permission, now=_timestamp(now, "now")
            )
        except PlatformAuthorizationError as exc:
            raise CommandError("FORBIDDEN", "platform identity authorization failed") from exc
        if decision is None or decision.user_id != actor.actor_user_id or decision.permission_code != permission:
            raise CommandError("FORBIDDEN", "required platform catalogue permission is not assigned")

    def _require_project(self, actor: ActorContext, project_id: bytes, now: str) -> None:
        if not isinstance(actor, ActorContext) or self._project_resolver is None:
            raise CommandError("FORBIDDEN", "trusted Project authorization is unavailable")
        project_id = _id(project_id, "project_id")
        project = self._one("SELECT status FROM projects WHERE project_id=?", (project_id,))
        if project is None or project[0] != "ACTIVE":
            raise CommandError("FORBIDDEN", "an active Project is required for project property catalogue operations")
        facts = self._project_resolver(
            self._uow, actor, project_id, PROJECT_PERMISSION, _timestamp(now, "now")
        )
        if not isinstance(facts, AuthorizationFacts):
            raise CommandError("FORBIDDEN", "Founder or current Project delegation is required")
        self._guard.require(actor, project_id, PROJECT_PERMISSION, facts, delegation_allowed=True)

    @staticmethod
    def _version_from_row(row) -> PropertyDefinitionVersion:
        try:
            enum_values = json.loads(row[10])
            if not isinstance(enum_values, list) or any(not isinstance(item, str) for item in enum_values):
                raise ValueError("invalid enum values")
            definition = TypedPropertyDefinition(
                property_code=row[13], value_type=PropertyValueType(row[7]),
                cardinality=PropertyCardinality(row[8]), unit_code=row[9],
                enum_values=frozenset(enum_values), allow_empty_collection=bool(row[11]),
                candidate_declaration_allowed=bool(row[12]), input_value_allowed=bool(row[14]),
                display_name=row[4], description=row[5], semantic_meaning=row[6],
            )
            return PropertyDefinitionVersion(
                property_definition_version_id=row[0], property_definition_id=row[1],
                version_no=row[2], status=PropertyDefinitionVersionStatus(row[3]),
                definition=definition, created_by_user_id=row[15], created_at=row[16],
                published_by_user_id=row[17], published_at=row[18], publication_reason=row[19],
            )
        except (ValueError, TypeError, IndexError) as exc:
            raise CommandError("DOMAIN_INVARIANT", "stored PropertyDefinitionVersion is malformed") from exc

    _VERSION_SELECT = """
        SELECT v.property_definition_version_id,v.property_definition_id,v.version_no,v.status,
               v.display_name,v.description,v.semantic_meaning,
               v.value_type,v.cardinality,v.unit_code,v.enum_values_json,v.allow_empty_collection,
               v.candidate_declaration_allowed,d.property_code,v.input_value_allowed,
               v.created_by_user_id,v.created_at,v.published_by_user_id,v.published_at,
               v.publication_reason
          FROM property_definition_versions v
          JOIN property_definitions d ON d.property_definition_id=v.property_definition_id
    """

    def create_global_definition(
        self, *, actor: ActorContext, property_definition_id: bytes,
        property_definition_version_id: bytes, definition: TypedPropertyDefinition, created_at: str,
    ) -> tuple[PropertyDefinition, PropertyDefinitionVersion]:
        self._require_platform(actor, GLOBAL_AUTHOR_PERMISSION, created_at)
        return self._create(
            actor=actor, scope=PropertyDefinitionScope.GLOBAL, owner_project_id=None,
            property_definition_id=property_definition_id,
            property_definition_version_id=property_definition_version_id,
            definition=definition, created_at=created_at,
        )

    def create_project_definition(
        self, *, actor: ActorContext, project_id: bytes, property_definition_id: bytes,
        property_definition_version_id: bytes, definition: TypedPropertyDefinition, created_at: str,
    ) -> tuple[PropertyDefinition, PropertyDefinitionVersion]:
        self._require_project(actor, project_id, created_at)
        return self._create(
            actor=actor, scope=PropertyDefinitionScope.PROJECT, owner_project_id=project_id,
            property_definition_id=property_definition_id,
            property_definition_version_id=property_definition_version_id,
            definition=definition, created_at=created_at,
        )

    def _create(self, *, actor, scope, owner_project_id, property_definition_id,
                property_definition_version_id, definition, created_at):
        if not isinstance(definition, TypedPropertyDefinition):
            raise CommandError("INVALID_REQUEST", "typed property definition is required")
        created_at = _timestamp(created_at, "created_at")
        definition_id = _id(property_definition_id, "property_definition_id")
        version_id = _id(property_definition_version_id, "property_definition_version_id")
        code = _property_code(definition.property_code)
        payload = _definition_payload(definition)
        parent = PropertyDefinition(
            definition_id, scope, owner_project_id, code,
            PropertyDefinitionLifecycle.ACTIVE, actor.actor_user_id, created_at,
        )
        draft = PropertyDefinitionVersion(
            version_id, definition_id, None, PropertyDefinitionVersionStatus.DRAFT,
            definition, actor.actor_user_id, created_at,
        )
        try:
            self._write(
                """INSERT INTO property_definitions
                   (property_definition_id,scope,owner_project_id,property_code,lifecycle_status,created_by_user_id,created_at)
                   VALUES(?,?,?,?, 'ACTIVE',?,?)""",
                (parent.property_definition_id, parent.scope.value, parent.owner_project_id,
                 parent.property_code, parent.created_by_user_id, parent.created_at),
            )
            self._write(
                """INSERT INTO property_definition_versions
                   (property_definition_version_id,property_definition_id,version_no,status,
                    display_name,description,semantic_meaning,value_type,cardinality,unit_code,
                    enum_values_json,allow_empty_collection,candidate_declaration_allowed,
                    input_value_allowed,created_by_user_id,created_at,published_by_user_id,
                    published_at,publication_reason)
                   VALUES(?,?,NULL,'DRAFT',?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL)""",
                (draft.property_definition_version_id, draft.property_definition_id,
                 *payload, draft.created_by_user_id, draft.created_at),
            )
        except sqlite3.IntegrityError as exc:
            raise CommandError("STATE_CONFLICT", "property code, identity, or project scope conflicts with an existing definition") from exc
        return parent, draft

    def create_global_version(
        self, *, actor: ActorContext, property_definition_id: bytes,
        property_definition_version_id: bytes, definition: TypedPropertyDefinition,
        created_at: str,
    ) -> PropertyDefinitionVersion:
        self._require_platform(actor, GLOBAL_AUTHOR_PERMISSION, created_at)
        return self._create_version(
            actor=actor, property_definition_id=property_definition_id,
            property_definition_version_id=property_definition_version_id,
            definition=definition, created_at=created_at, expected_scope="GLOBAL",
        )

    def create_project_version(
        self, *, actor: ActorContext, project_id: bytes, property_definition_id: bytes,
        property_definition_version_id: bytes, definition: TypedPropertyDefinition,
        created_at: str,
    ) -> PropertyDefinitionVersion:
        self._require_project(actor, project_id, created_at)
        return self._create_version(
            actor=actor, property_definition_id=property_definition_id,
            property_definition_version_id=property_definition_version_id,
            definition=definition, created_at=created_at, expected_scope="PROJECT",
            expected_project_id=project_id,
        )

    def _create_version(
        self, *, actor, property_definition_id, property_definition_version_id,
        definition, created_at, expected_scope, expected_project_id=None,
    ):
        definition_id = _id(property_definition_id, "property_definition_id")
        version_id = _id(property_definition_version_id, "property_definition_version_id")
        created_at = _timestamp(created_at, "created_at")
        if not isinstance(definition, TypedPropertyDefinition):
            raise CommandError("INVALID_REQUEST", "typed property definition is required")
        parent = self._one(
            "SELECT scope,owner_project_id,property_code,lifecycle_status FROM property_definitions WHERE property_definition_id=?",
            (definition_id,),
        )
        if parent is None or parent[3] != "ACTIVE":
            raise CommandError("NOT_FOUND", "active property definition was not found")
        if parent[0] != expected_scope or (expected_scope == "PROJECT" and parent[1] != _id(expected_project_id, "project_id")):
            raise CommandError("FORBIDDEN", "property definition belongs to another catalogue scope")
        if definition.property_code != parent[2]:
            raise CommandError("DOMAIN_INVARIANT", "a new version cannot change its stable property code")
        payload = _definition_payload(definition)
        draft = PropertyDefinitionVersion(
            version_id, definition_id, None, PropertyDefinitionVersionStatus.DRAFT,
            definition, actor.actor_user_id, created_at,
        )
        try:
            self._write(
                """INSERT INTO property_definition_versions
                   (property_definition_version_id,property_definition_id,version_no,status,
                    display_name,description,semantic_meaning,value_type,cardinality,unit_code,
                    enum_values_json,allow_empty_collection,candidate_declaration_allowed,
                    input_value_allowed,created_by_user_id,created_at,published_by_user_id,
                    published_at,publication_reason)
                   VALUES(?,?,NULL,'DRAFT',?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL,NULL)""",
                (draft.property_definition_version_id, draft.property_definition_id,
                 *payload, draft.created_by_user_id, draft.created_at),
            )
        except sqlite3.IntegrityError as exc:
            raise CommandError("STATE_CONFLICT", "property definition version identity already exists") from exc
        return draft

    def retire_definition(
        self, *, actor: ActorContext, property_definition_id: bytes, now: str,
    ) -> None:
        definition_id = _id(property_definition_id, "property_definition_id")
        parent = self._one(
            "SELECT scope,owner_project_id,lifecycle_status FROM property_definitions WHERE property_definition_id=?",
            (definition_id,),
        )
        if parent is None:
            raise CommandError("NOT_FOUND", "PropertyDefinition was not found")
        if parent[2] != "ACTIVE":
            raise CommandError("STATE_CONFLICT", "PropertyDefinition is already retired")
        if parent[0] == "GLOBAL":
            self._require_platform(actor, GLOBAL_PUBLISH_PERMISSION, now)
        else:
            self._require_project(actor, parent[1], now)
        changed = self._write(
            """UPDATE property_definitions SET lifecycle_status='RETIRED'
                 WHERE property_definition_id=? AND lifecycle_status='ACTIVE'""",
            (definition_id,),
        )
        if changed.rowcount != 1:
            raise CommandError("STATE_CONFLICT", "PropertyDefinition changed before retirement")

    def update_draft(
        self, *, actor: ActorContext, property_definition_version_id: bytes,
        definition: TypedPropertyDefinition, now: str,
    ) -> PropertyDefinitionVersion:
        version_id = _id(property_definition_version_id, "property_definition_version_id")
        row = self._one(self._VERSION_SELECT + " WHERE v.property_definition_version_id=?", (version_id,))
        if row is None:
            raise CommandError("NOT_FOUND", "PropertyDefinitionVersion was not found")
        current = self._version_from_row(row)
        if current.status != PropertyDefinitionVersionStatus.DRAFT:
            raise CommandError("STATE_CONFLICT", "published property definition versions are immutable")
        if current.created_by_user_id != actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the draft author may edit this version")
        parent = self._one(
            "SELECT scope,owner_project_id,property_code,lifecycle_status FROM property_definitions WHERE property_definition_id=?",
            (current.property_definition_id,),
        )
        if parent is None or parent[3] != "ACTIVE":
            raise CommandError("STATE_CONFLICT", "property definition is not active")
        if definition.property_code != parent[2]:
            raise CommandError("DOMAIN_INVARIANT", "a draft cannot change its stable property code")
        if parent[0] == "GLOBAL":
            self._require_platform(actor, GLOBAL_AUTHOR_PERMISSION, now)
        else:
            self._require_project(actor, parent[1], now)
        payload = _definition_payload(definition)
        try:
            self._write(
                """UPDATE property_definition_versions
                      SET display_name=?,description=?,semantic_meaning=?,value_type=?,
                          cardinality=?,unit_code=?,enum_values_json=?,allow_empty_collection=?,
                          candidate_declaration_allowed=?,input_value_allowed=?
                    WHERE property_definition_version_id=? AND status='DRAFT'""",
                (*payload, version_id),
            )
        except sqlite3.IntegrityError as exc:
            raise CommandError("INVALID_REQUEST", "updated property definition is invalid") from exc
        return self._version_from_row(self._one(self._VERSION_SELECT + " WHERE v.property_definition_version_id=?", (version_id,)))

    def publish_version(
        self, *, actor: ActorContext, property_definition_version_id: bytes,
        published_at: str, publication_reason: str,
    ) -> PropertyDefinitionVersion:
        version_id = _id(property_definition_version_id, "property_definition_version_id")
        published_at = _timestamp(published_at, "published_at")
        reason = _reason(publication_reason)
        row = self._one(self._VERSION_SELECT + " WHERE v.property_definition_version_id=?", (version_id,))
        if row is None:
            raise CommandError("NOT_FOUND", "PropertyDefinitionVersion was not found")
        draft = self._version_from_row(row)
        if draft.status != PropertyDefinitionVersionStatus.DRAFT:
            raise CommandError("STATE_CONFLICT", "only a draft property definition can be published")
        if published_at < draft.created_at:
            raise CommandError("INVALID_REQUEST", "publication cannot predate draft creation")
        parent = self._one(
            "SELECT scope,owner_project_id,lifecycle_status FROM property_definitions WHERE property_definition_id=?",
            (draft.property_definition_id,),
        )
        if parent is None or parent[2] != "ACTIVE":
            raise CommandError("STATE_CONFLICT", "retired or missing property definition cannot be published")
        if parent[0] == "GLOBAL":
            self._require_platform(actor, GLOBAL_PUBLISH_PERMISSION, published_at)
            try:
                require_separation_of_duties(
                    prepared_by_user_id=draft.created_by_user_id,
                    published_by_user_id=actor.actor_user_id,
                )
            except PlatformAuthorizationError as exc:
                raise CommandError("FORBIDDEN", "global catalogue author and publisher must be different Users") from exc
        else:
            self._require_project(actor, parent[1], published_at)
        # Acquire the SQLite writer lock on this draft before reading the next sequence
        # number. The unique key and publish trigger remain the final race guard.
        locked = self._write(
            """UPDATE property_definition_versions SET created_at=created_at
                 WHERE property_definition_version_id=? AND status='DRAFT'""",
            (version_id,),
        )
        if locked.rowcount != 1:
            raise CommandError("STATE_CONFLICT", "draft changed before publication")
        next_no = self._one(
            """SELECT COALESCE(MAX(version_no),0)+1 FROM property_definition_versions
                WHERE property_definition_id=? AND status='PUBLISHED'""",
            (draft.property_definition_id,),
        )[0]
        try:
            updated = self._write(
                """UPDATE property_definition_versions
                      SET status='PUBLISHED',version_no=?,published_by_user_id=?,
                          published_at=?,publication_reason=?
                    WHERE property_definition_version_id=? AND status='DRAFT'""",
                (next_no, actor.actor_user_id, published_at, reason, version_id),
            )
            if updated.rowcount != 1:
                raise CommandError("STATE_CONFLICT", "draft changed before publication")
        except sqlite3.IntegrityError as exc:
            raise CommandError("STATE_CONFLICT", "concurrent publication or version integrity conflict") from exc
        return self._version_from_row(self._one(
            self._VERSION_SELECT + " WHERE v.property_definition_version_id=?", (version_id,)
        ))

    def get_version(self, *, property_definition_version_id: bytes) -> PropertyDefinitionVersion | None:
        version_id = _id(property_definition_version_id, "property_definition_version_id")
        row = self._one(
            self._VERSION_SELECT + " WHERE v.property_definition_version_id=? AND v.status='PUBLISHED'",
            (version_id,),
        )
        return None if row is None else self._version_from_row(row)

    def get_draft(self, *, actor: ActorContext, property_definition_version_id: bytes, now: str) -> PropertyDefinitionVersion:
        version_id = _id(property_definition_version_id, "property_definition_version_id")
        row = self._one(self._VERSION_SELECT + " WHERE v.property_definition_version_id=? AND v.status='DRAFT'", (version_id,))
        if row is None:
            raise CommandError("NOT_FOUND", "draft PropertyDefinitionVersion was not found")
        draft = self._version_from_row(row)
        if draft.created_by_user_id != actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the draft author may read an unpublished version")
        parent = self._one(
            "SELECT scope,owner_project_id FROM property_definitions WHERE property_definition_id=?",
            (draft.property_definition_id,),
        )
        if parent[0] == "GLOBAL":
            self._require_platform(actor, GLOBAL_AUTHOR_PERMISSION, now)
        else:
            self._require_project(actor, parent[1], now)
        return draft
