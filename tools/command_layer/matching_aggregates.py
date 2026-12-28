"""Immutable versioned RoleTemplate and ProjectRequirementSet aggregates.

The aggregates deliberately contain published-version identifiers and typed property
snapshots only. Persistence adapters remain responsible for loading current authority,
checking project scope, and atomically assigning publication sequence numbers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import re

from .core import CommandError, canonical_uuid_bytes
from .participant_matching import (
    ComparisonOperator,
    EvidencePolicy,
    RequirementLevel,
    TypedPropertyDefinition,
    TypedPropertyRequirement,
)


def _id(value: bytes, field: str) -> bytes:
    try:
        return canonical_uuid_bytes(value)
    except (TypeError, ValueError) as exc:
        raise CommandError("INVALID_REQUEST", f"{field} must be a canonical UUIDv7 identifier") from exc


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


@dataclass(frozen=True)
class RoleTemplatePropertySnapshot:
    property_definition_version_id: bytes
    recommended_requirement_level: RequirementLevel
    display_order: int
    recommendation_rationale: str | None = None

    def __post_init__(self):
        object.__setattr__(
            self, "property_definition_version_id",
            _id(self.property_definition_version_id, "property_definition_version_id"),
        )
        if not isinstance(self.recommended_requirement_level, RequirementLevel):
            raise CommandError("INVALID_REQUEST", "invalid recommended requirement level")
        if type(self.display_order) is not int or self.display_order < 0:
            raise CommandError("INVALID_REQUEST", "display_order must be a non-negative integer")
        if self.recommendation_rationale is not None and (
            not isinstance(self.recommendation_rationale, str)
            or len(self.recommendation_rationale) > 2000
        ):
            raise CommandError("INVALID_REQUEST", "recommendation_rationale exceeds 2000 characters")


@dataclass(frozen=True)
class RoleTemplateVersion:
    role_template_version_id: bytes
    role_template_id: bytes
    version_no: int
    created_by_user_id: bytes
    created_at: str
    published_by_user_id: bytes
    published_at: str
    publication_reason: str
    properties: tuple[RoleTemplatePropertySnapshot, ...]

    def __post_init__(self):
        for field in ("role_template_version_id", "role_template_id",
                      "created_by_user_id", "published_by_user_id"):
            object.__setattr__(self, field, _id(getattr(self, field), field))
        if type(self.version_no) is not int or self.version_no < 1:
            raise CommandError("INVALID_REQUEST", "RoleTemplateVersion number must be positive")
        created, published = _timestamp(self.created_at, "created_at"), _timestamp(self.published_at, "published_at")
        if published < created:
            raise CommandError("DOMAIN_INVARIANT", "RoleTemplateVersion publication predates creation")
        if self.created_by_user_id == self.published_by_user_id:
            raise CommandError("FORBIDDEN", "RoleTemplateVersion author and publisher must be different users")
        if not isinstance(self.publication_reason, str) or not self.publication_reason.strip():
            raise CommandError("INVALID_REQUEST", "publication_reason is required")
        if not isinstance(self.properties, tuple) or any(
            not isinstance(item, RoleTemplatePropertySnapshot) for item in self.properties
        ):
            raise CommandError("INVALID_REQUEST", "properties must be an immutable tuple of snapshots")
        ids = [item.property_definition_version_id for item in self.properties]
        orders = [item.display_order for item in self.properties]
        if len(ids) != len(set(ids)) or len(orders) != len(set(orders)):
            raise CommandError("DOMAIN_INVARIANT", "RoleTemplateVersion properties and display orders must be unique")


class RequirementSourceMarker(str, Enum):
    ROLE_TEMPLATE_DEFAULT = "ROLE_TEMPLATE_DEFAULT"
    PROJECT_OVERRIDE = "PROJECT_OVERRIDE"
    PROJECT_ADDITION = "PROJECT_ADDITION"


@dataclass(frozen=True)
class ProjectRequirementSet:
    project_requirement_set_id: bytes
    project_id: bytes
    role_template_id: bytes
    created_by_user_id: bytes
    created_at: str

    def __post_init__(self):
        for field in ("project_requirement_set_id", "project_id", "role_template_id", "created_by_user_id"):
            object.__setattr__(self, field, _id(getattr(self, field), field))
        _timestamp(self.created_at, "created_at")


@dataclass(frozen=True)
class RequirementItem:
    requirement_item_id: bytes
    property_definition_version_id: bytes
    requirement: TypedPropertyRequirement
    source_marker: RequirementSourceMarker
    applicability_state: str = "APPLICABLE"
    rationale: str | None = None

    def __post_init__(self):
        object.__setattr__(self, "requirement_item_id", _id(self.requirement_item_id, "requirement_item_id"))
        object.__setattr__(
            self, "property_definition_version_id",
            _id(self.property_definition_version_id, "property_definition_version_id"),
        )
        if not isinstance(self.requirement, TypedPropertyRequirement):
            raise CommandError("INVALID_REQUEST", "RequirementItem requires a typed property requirement")
        if not isinstance(self.source_marker, RequirementSourceMarker):
            raise CommandError("INVALID_REQUEST", "invalid RequirementItem source marker")
        if not isinstance(self.applicability_state, str) or not re.fullmatch(
            r"[A-Z][A-Z0-9_]{0,31}", self.applicability_state
        ):
            raise CommandError("INVALID_REQUEST", "invalid applicability_state")
        if self.rationale is not None and (
            not isinstance(self.rationale, str) or len(self.rationale) > 4000
        ):
            raise CommandError("INVALID_REQUEST", "rationale exceeds 4000 characters")


@dataclass(frozen=True)
class RequirementVersion:
    requirement_version_id: bytes
    project_requirement_set_id: bytes
    project_id: bytes
    role_template_id: bytes
    role_template_version_id: bytes
    version_no: int
    created_by_user_id: bytes
    created_at: str
    published_by_user_id: bytes
    published_at: str
    publication_reason: str
    items: tuple[RequirementItem, ...]

    def __post_init__(self):
        for field in ("requirement_version_id", "project_requirement_set_id", "project_id",
                      "role_template_id", "role_template_version_id", "created_by_user_id",
                      "published_by_user_id"):
            object.__setattr__(self, field, _id(getattr(self, field), field))
        if type(self.version_no) is not int or self.version_no < 1:
            raise CommandError("INVALID_REQUEST", "RequirementVersion number must be positive")
        created, published = _timestamp(self.created_at, "created_at"), _timestamp(self.published_at, "published_at")
        if published < created:
            raise CommandError("DOMAIN_INVARIANT", "RequirementVersion publication predates creation")
        if not isinstance(self.publication_reason, str) or not self.publication_reason.strip():
            raise CommandError("INVALID_REQUEST", "publication_reason is required")
        if not isinstance(self.items, tuple) or any(not isinstance(item, RequirementItem) for item in self.items):
            raise CommandError("INVALID_REQUEST", "items must be an immutable tuple of RequirementItem snapshots")
        item_ids = [item.requirement_item_id for item in self.items]
        property_ids = [item.property_definition_version_id for item in self.items]
        if len(item_ids) != len(set(item_ids)) or len(property_ids) != len(set(property_ids)):
            raise CommandError("DOMAIN_INVARIANT", "RequirementVersion cannot repeat an item or property definition")
        if self.created_by_user_id == self.published_by_user_id:
            raise CommandError("FORBIDDEN", "RequirementVersion author and publisher must be different users")


def requirement_from_snapshot(
    *,
    property_definition_version_id: bytes,
    definition: TypedPropertyDefinition,
    level: RequirementLevel,
    operator: ComparisonOperator,
    accepted_values: tuple[object, ...],
    evidence_policy: EvidencePolicy,
    negotiable: bool,
) -> TypedPropertyRequirement:
    """Single validated construction path shared by draft and persisted snapshots."""
    try:
        return TypedPropertyRequirement(
            definition=definition, level=level, operator=operator,
            accepted_values=accepted_values, evidence_policy=evidence_policy,
            negotiable=negotiable,
        )
    except (TypeError, ValueError) as exc:
        raise CommandError("DOMAIN_INVARIANT", f"invalid typed requirement snapshot: {exc}") from exc
