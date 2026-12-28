"""Immutable versioned RoleTemplate and ProjectRequirementSet aggregates.

The aggregates deliberately contain published-version identifiers and typed property
snapshots only. Persistence adapters remain responsible for loading current authority,
checking project scope, and atomically assigning publication sequence numbers.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
import json
import re
import sqlite3

from .core import ActorContext, CommandError, canonical_uuid_bytes
from .participant_matching import (
    ComparisonOperator,
    EvidencePolicy,
    PropertyCardinality,
    PropertyValueType,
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
    _id(property_definition_version_id, "property_definition_version_id")
    try:
        return TypedPropertyRequirement(
            definition=definition, level=level, operator=operator,
            accepted_values=accepted_values, evidence_policy=evidence_policy,
            negotiable=negotiable,
        )
    except (TypeError, ValueError) as exc:
        raise CommandError("DOMAIN_INVARIANT", f"invalid typed requirement snapshot: {exc}") from exc



class SQLiteMatchingAggregateRepository:
    """Transaction-scoped SQLite persistence for versioned matching aggregates.

    Authorization is intentionally injected and fail-closed. The callback must use
    the canonical project/platform ACL resolver; this repository is not an ACL boundary
    and must not be exposed directly to transport handlers.
    """

    def __init__(self, unit_of_work, *, authorize):
        if not getattr(unit_of_work, "active", False) or not callable(getattr(unit_of_work, "execute", None)):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        if not callable(authorize):
            raise CommandError("FORBIDDEN", "canonical Matching authorization resolver is required")
        self._uow = unit_of_work
        self._authorize = authorize

    def _one(self, sql, params=()):
        return self._uow.execute(sql, params).fetchone()

    def _write(self, sql, params=()):
        return self._uow.execute(sql, params)

    def _require(self, actor, action, project_id, now):
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted authenticated actor is required")
        now = _timestamp(now, "now")
        try:
            allowed = self._authorize(
                actor=actor, action=action, project_id=project_id, occurred_at=now,
            )
        except Exception as exc:
            raise CommandError("FORBIDDEN", "Matching authorization could not be resolved") from exc
        if allowed is not True:
            raise CommandError("FORBIDDEN", "the current actor is not authorized for this Matching operation")
        return now

    @staticmethod
    def _db_conflict(exc):
        return CommandError("STATE_CONFLICT", "Matching aggregate changed or violates a persistence invariant")

    def create_role_template(
        self, *, actor, role_template_id, role_template_version_id,
        role_template_code, display_name, created_at,
    ):
        now = self._require(actor, "matching.catalog.template.author", None, created_at)
        template_id = _id(role_template_id, "role_template_id")
        version_id = _id(role_template_version_id, "role_template_version_id")
        if not isinstance(role_template_code, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", role_template_code):
            raise CommandError("INVALID_REQUEST", "role_template_code must be uppercase snake case")
        if not isinstance(display_name, str) or not 1 <= len(display_name.strip()) <= 160:
            raise CommandError("INVALID_REQUEST", "display_name must contain 1..160 characters")
        try:
            self._write(
                """INSERT INTO role_templates
                   (role_template_id,role_template_code,display_name,lifecycle_status,created_by_user_id,created_at)
                   VALUES(?,?,?,'ACTIVE',?,?)""",
                (template_id, role_template_code, display_name.strip(), actor.actor_user_id, now),
            )
            self._write(
                """INSERT INTO role_template_versions
                   (role_template_version_id,role_template_id,version_no,status,created_by_user_id,created_at)
                   VALUES(?,?,NULL,'DRAFT',?,?)""",
                (version_id, template_id, actor.actor_user_id, now),
            )
        except sqlite3.IntegrityError as exc:
            raise self._db_conflict(exc) from exc
        return {"role_template_id": template_id, "role_template_version_id": version_id, "status": "DRAFT"}

    def add_role_template_property(
        self, *, actor, role_template_version_id, property_definition_version_id,
        recommended_requirement_level, display_order, recommendation_rationale, occurred_at,
    ):
        version_id = _id(role_template_version_id, "role_template_version_id")
        property_id = _id(property_definition_version_id, "property_definition_version_id")
        now = self._require(actor, "matching.catalog.template.author", None, occurred_at)
        row = self._one(
            """SELECT v.created_by_user_id,v.status,p.status,d.scope
                 FROM role_template_versions v
                 JOIN property_definition_versions p ON p.property_definition_version_id=?
                 JOIN property_definitions d ON d.property_definition_id=p.property_definition_id
                WHERE v.role_template_version_id=?""",
            (property_id, version_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "RoleTemplateVersion or PropertyDefinitionVersion was not found")
        if row[1] != "DRAFT" or row[0] != actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the RoleTemplate draft author may edit its draft")
        if row[2] != "PUBLISHED" or row[3] != "GLOBAL":
            raise CommandError("DOMAIN_INVARIANT", "RoleTemplate properties must reference published GLOBAL definitions")
        try:
            self._write(
                """INSERT INTO role_template_version_properties
                   (role_template_version_id,property_definition_version_id,
                    recommended_requirement_level,recommendation_rationale,display_order)
                   VALUES(?,?,?,?,?)""",
                (version_id, property_id, recommended_requirement_level.value
                 if isinstance(recommended_requirement_level, RequirementLevel)
                 else recommended_requirement_level, recommendation_rationale, display_order),
            )
        except (sqlite3.IntegrityError, AttributeError) as exc:
            raise self._db_conflict(exc) from exc
        return True

    def publish_role_template(self, *, actor, role_template_version_id, published_at, publication_reason):
        version_id = _id(role_template_version_id, "role_template_version_id")
        now = self._require(actor, "matching.catalog.template.publish", None, published_at)
        reason = publication_reason.strip() if isinstance(publication_reason, str) else ""
        if not reason or len(reason) > 2000:
            raise CommandError("INVALID_REQUEST", "publication_reason must contain 1..2000 characters")
        row = self._one(
            """SELECT role_template_id,created_by_user_id,status
                 FROM role_template_versions WHERE role_template_version_id=?""",
            (version_id,),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "RoleTemplateVersion was not found")
        template_id, author_id, status = row
        if status != "DRAFT":
            raise CommandError("STATE_CONFLICT", "only a DRAFT RoleTemplateVersion can be published")
        if actor.actor_user_id == author_id:
            raise CommandError("FORBIDDEN", "RoleTemplate author cannot publish their own version")
        next_no = self._one(
            "SELECT COALESCE(MAX(version_no),0)+1 FROM role_template_versions WHERE role_template_id=?",
            (template_id,),
        )[0]
        try:
            cursor = self._write(
                """UPDATE role_template_versions
                      SET version_no=?,status='PUBLISHED',published_by_user_id=?,
                          published_at=?,publication_reason=?
                    WHERE role_template_version_id=? AND status='DRAFT'""",
                (next_no, actor.actor_user_id, now, reason, version_id),
            )
            if cursor.rowcount != 1:
                raise CommandError("STATE_CONFLICT", "RoleTemplateVersion changed before publication")
        except sqlite3.IntegrityError as exc:
            raise self._db_conflict(exc) from exc
        return self.get_role_template_version(version_id)

    def get_role_template_version(self, role_template_version_id):
        version_id = _id(role_template_version_id, "role_template_version_id")
        row = self._one(
            """SELECT role_template_version_id,role_template_id,version_no,status,
                      created_by_user_id,created_at,published_by_user_id,published_at,publication_reason
                 FROM role_template_versions WHERE role_template_version_id=?""",
            (version_id,),
        )
        if row is None:
            return None
        if row[3] != "PUBLISHED":
            raise CommandError("STATE_CONFLICT", "only published RoleTemplateVersion snapshots are readable")
        props = self._uow.execute(
            """SELECT property_definition_version_id,recommended_requirement_level,
                      display_order,recommendation_rationale
                 FROM role_template_version_properties
                WHERE role_template_version_id=? ORDER BY display_order""",
            (version_id,),
        ).fetchall()
        return RoleTemplateVersion(
            row[0], row[1], row[2], row[4], row[5], row[6], row[7], row[8],
            tuple(RoleTemplatePropertySnapshot(p[0], RequirementLevel(p[1]), p[2], p[3]) for p in props),
        )

    def create_requirement_set(
        self, *, actor, project_requirement_set_id, project_id, role_template_id, created_at,
    ):
        project = _id(project_id, "project_id")
        template = _id(role_template_id, "role_template_id")
        now = self._require(actor, "matching.requirement.manage", project, created_at)
        template_row = self._one(
            "SELECT lifecycle_status FROM role_templates WHERE role_template_id=?", (template,)
        )
        project_row = self._one("SELECT status FROM projects WHERE project_id=?", (project,))
        if template_row is None or template_row[0] != "ACTIVE" or project_row is None or project_row[0] != "ACTIVE":
            raise CommandError("FORBIDDEN", "an active Project and RoleTemplate are required")
        set_id = _id(project_requirement_set_id, "project_requirement_set_id")
        try:
            self._write(
                """INSERT INTO project_requirement_sets
                   (project_requirement_set_id,project_id,role_template_id,lifecycle_status,created_by_user_id,created_at)
                   VALUES(?,?,?,'ACTIVE',?,?)""",
                (set_id, project, template, actor.actor_user_id, now),
            )
        except sqlite3.IntegrityError as exc:
            raise self._db_conflict(exc) from exc
        return ProjectRequirementSet(set_id, project, template, actor.actor_user_id, now)

    def create_requirement_version(
        self, *, actor, requirement_version_id, project_requirement_set_id,
        role_template_version_id, created_at,
    ):
        set_id = _id(project_requirement_set_id, "project_requirement_set_id")
        role_version_id = _id(role_template_version_id, "role_template_version_id")
        set_row = self._one(
            """SELECT project_id,role_template_id,lifecycle_status
                 FROM project_requirement_sets WHERE project_requirement_set_id=?""",
            (set_id,),
        )
        if set_row is None:
            raise CommandError("NOT_FOUND", "ProjectRequirementSet was not found")
        project, template, status = set_row
        now = self._require(actor, "matching.requirement.manage", project, created_at)
        role_row = self._one(
            """SELECT status FROM role_template_versions
                WHERE role_template_id=? AND role_template_version_id=?""",
            (template, role_version_id),
        )
        if status != "ACTIVE" or role_row is None or role_row[0] != "PUBLISHED":
            raise CommandError("DOMAIN_INVARIANT", "RequirementVersion must pin an active set and published matching RoleTemplateVersion")
        version_id = _id(requirement_version_id, "requirement_version_id")
        try:
            self._write(
                """INSERT INTO requirement_versions
                   (requirement_version_id,project_id,project_requirement_set_id,role_template_id,
                    role_template_version_id,version_no,status,created_by_user_id,created_at)
                   VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
                (version_id, project, set_id, template, role_version_id, actor.actor_user_id, now),
            )
        except sqlite3.IntegrityError as exc:
            raise self._db_conflict(exc) from exc
        return {"requirement_version_id": version_id, "project_id": project, "status": "DRAFT"}

    def add_requirement_item(
        self, *, actor, requirement_version_id, requirement_item_id,
        property_definition_version_id, requirement, source_marker,
        applicability_state="APPLICABLE", rationale=None, occurred_at,
    ):
        version_id = _id(requirement_version_id, "requirement_version_id")
        item_id = _id(requirement_item_id, "requirement_item_id")
        property_id = _id(property_definition_version_id, "property_definition_version_id")
        row = self._one(
            """SELECT v.project_id,v.created_by_user_id,v.status,p.status,p.value_type,p.cardinality,
                      p.unit_code,p.enum_values_json,p.allow_empty_collection,
                      p.candidate_declaration_allowed,p.input_value_allowed,d.property_code,
                      d.scope,d.owner_project_id,v.role_template_version_id
                 FROM requirement_versions v
                 JOIN property_definition_versions p ON p.property_definition_version_id=?
                 JOIN property_definitions d ON d.property_definition_id=p.property_definition_id
                WHERE v.requirement_version_id=?""",
            (property_id, version_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "RequirementVersion or PropertyDefinitionVersion was not found")
        project, author, status = row[0], row[1], row[2]
        now = self._require(actor, "matching.requirement.manage", project, occurred_at)
        if status != "DRAFT" or author != actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the RequirementVersion draft author may edit its draft")
        if row[3] != "PUBLISHED" or (row[12] == "PROJECT" and row[13] != project):
            raise CommandError("DOMAIN_INVARIANT", "requirement must reference a published visible PropertyDefinitionVersion")
        definition = TypedPropertyDefinition(
            property_code=row[11], value_type=PropertyValueType(row[4]),
            cardinality=PropertyCardinality(row[5]), unit_code=row[6],
            enum_values=frozenset(json.loads(row[7])),
            allow_empty_collection=bool(row[8]),
            candidate_declaration_allowed=bool(row[9]), input_value_allowed=bool(row[10]),
        )
        if not isinstance(requirement, TypedPropertyRequirement):
            raise CommandError("INVALID_REQUEST", "a typed property requirement is required")
        supplied = requirement.definition
        stored_signature = (
            definition.property_code, definition.value_type, definition.cardinality,
            definition.unit_code, definition.enum_values, definition.allow_empty_collection,
            definition.candidate_declaration_allowed, definition.input_value_allowed,
        )
        supplied_signature = (
            supplied.property_code, supplied.value_type, supplied.cardinality,
            supplied.unit_code, supplied.enum_values, supplied.allow_empty_collection,
            supplied.candidate_declaration_allowed, supplied.input_value_allowed,
        )
        if supplied_signature != stored_signature:
            raise CommandError("DOMAIN_INVARIANT", "typed requirement must match the pinned PropertyDefinitionVersion")
        if not isinstance(source_marker, RequirementSourceMarker):
            raise CommandError("INVALID_REQUEST", "RequirementSourceMarker is required")
        in_template = self._one(
            """SELECT 1 FROM role_template_version_properties
                WHERE role_template_version_id=? AND property_definition_version_id=?""",
            (row[14], property_id),
        ) is not None
        if source_marker == RequirementSourceMarker.ROLE_TEMPLATE_DEFAULT and not in_template:
            raise CommandError("DOMAIN_INVARIANT", "ROLE_TEMPLATE_DEFAULT must exist in the pinned RoleTemplateVersion")
        if source_marker == RequirementSourceMarker.PROJECT_OVERRIDE and not in_template:
            raise CommandError("DOMAIN_INVARIANT", "PROJECT_OVERRIDE must replace a property from the pinned RoleTemplateVersion")
        if source_marker == RequirementSourceMarker.PROJECT_ADDITION and in_template:
            raise CommandError("DOMAIN_INVARIANT", "PROJECT_ADDITION cannot duplicate a pinned RoleTemplate property")
        try:
            accepted_json = json.dumps(
                list(requirement.accepted_values), ensure_ascii=False, separators=(",", ":"),
                allow_nan=False,
            )
            self._write(
                """INSERT INTO requirement_items
                   (requirement_item_id,project_id,requirement_version_id,property_definition_version_id,
                    requirement_level,comparison_operator,accepted_value_json,evidence_policy,
                    negotiable,applicability_state,source_marker,rationale)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (item_id, project, version_id, property_id, requirement.level.value,
                 requirement.operator.value, accepted_json, requirement.evidence_policy.value,
                 int(requirement.negotiable), applicability_state, source_marker.value, rationale),
            )
        except (sqlite3.IntegrityError, TypeError, ValueError) as exc:
            raise self._db_conflict(exc) from exc
        return RequirementItem(
            item_id, property_id, requirement, source_marker, applicability_state, rationale,
        )

    def publish_requirement_version(
        self, *, actor, requirement_version_id, published_at, publication_reason,
    ):
        version_id = _id(requirement_version_id, "requirement_version_id")
        row = self._one(
            """SELECT project_id,project_requirement_set_id,role_template_id,role_template_version_id,
                      created_by_user_id,status
                 FROM requirement_versions WHERE requirement_version_id=?""",
            (version_id,),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "RequirementVersion was not found")
        project, set_id, template_id, role_version_id, author_id, status = row
        now = self._require(actor, "matching.requirement.manage", project, published_at)
        reason = publication_reason.strip() if isinstance(publication_reason, str) else ""
        if not reason or len(reason) > 2000:
            raise CommandError("INVALID_REQUEST", "publication_reason must contain 1..2000 characters")
        if status != "DRAFT" or author_id != actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the RequirementVersion draft author may publish this draft")
        next_no = self._one(
            "SELECT COALESCE(MAX(version_no),0)+1 FROM requirement_versions WHERE project_requirement_set_id=?",
            (set_id,),
        )[0]
        try:
            cursor = self._write(
                """UPDATE requirement_versions
                      SET version_no=?,status='PUBLISHED',published_by_user_id=?,
                          published_at=?,publication_reason=?
                    WHERE requirement_version_id=? AND status='DRAFT'""",
                (next_no, actor.actor_user_id, now, reason, version_id),
            )
            if cursor.rowcount != 1:
                raise CommandError("STATE_CONFLICT", "RequirementVersion changed before publication")
        except sqlite3.IntegrityError as exc:
            raise self._db_conflict(exc) from exc
        return self.get_requirement_version(version_id)

    def get_requirement_version(self, requirement_version_id):
        version_id = _id(requirement_version_id, "requirement_version_id")
        row = self._one(
            """SELECT requirement_version_id,project_requirement_set_id,project_id,role_template_id,
                      role_template_version_id,version_no,status,created_by_user_id,created_at,
                      published_by_user_id,published_at,publication_reason
                 FROM requirement_versions WHERE requirement_version_id=?""",
            (version_id,),
        )
        if row is None:
            return None
        if row[6] != "PUBLISHED":
            raise CommandError("STATE_CONFLICT", "only published RequirementVersion snapshots are readable")
        records = self._uow.execute(
            """SELECT i.requirement_item_id,i.property_definition_version_id,
                      i.requirement_level,i.comparison_operator,i.accepted_value_json,
                      i.evidence_policy,i.negotiable,i.applicability_state,i.source_marker,i.rationale,
                      p.value_type,p.cardinality,p.unit_code,p.enum_values_json,
                      p.allow_empty_collection,p.candidate_declaration_allowed,p.input_value_allowed,
                      d.property_code
                 FROM requirement_items i
                 JOIN property_definition_versions p ON p.property_definition_version_id=i.property_definition_version_id
                 JOIN property_definitions d ON d.property_definition_id=p.property_definition_id
                WHERE i.requirement_version_id=? ORDER BY i.requirement_item_id""",
            (version_id,),
        ).fetchall()
        items = []
        for item in records:
            definition = TypedPropertyDefinition(
                property_code=item[17], value_type=PropertyValueType(item[10]),
                cardinality=PropertyCardinality(item[11]), unit_code=item[12],
                enum_values=frozenset(json.loads(item[13])),
                allow_empty_collection=bool(item[14]),
                candidate_declaration_allowed=bool(item[15]), input_value_allowed=bool(item[16]),
            )
            typed = TypedPropertyRequirement(
                definition=definition, level=RequirementLevel(item[2]),
                operator=ComparisonOperator(item[3]),
                accepted_values=tuple(json.loads(item[4])),
                evidence_policy=EvidencePolicy(item[5]), negotiable=bool(item[6]),
            )
            items.append(RequirementItem(
                item[0], item[1], typed, RequirementSourceMarker(item[8]), item[7], item[9],
            ))
        return RequirementVersion(
            row[0], row[1], row[2], row[3], row[4], row[5], row[7], row[8],
            row[9], row[10], row[11], tuple(items),
        )
