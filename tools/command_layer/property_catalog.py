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



# Backward-compatible public import; implementation lives in the SQLite adapter.
from .sqlite_property_catalog import SQLitePropertyDefinitionCatalog  # noqa: E402
