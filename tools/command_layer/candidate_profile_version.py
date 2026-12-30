"""Immutable CandidateProfileVersion domain snapshot and explicit source bindings.

This module is persistence-agnostic. It does not publish ACL grants, resolve source
rows, or persist versions; adapters must load trusted source facts in the same
transaction and later persist this validated snapshot atomically.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import json
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation

from .candidate_profile import (
    CandidateProfile,
    CandidateProfileOwnershipStatus,
    require_confirmed_candidate_profile_owner,
)
from .core import ActorContext, CommandError, canonical_uuid_bytes
from .participant_matching import (
    PropertyValueType,
    TypedPropertyDefinition,
    ValueState,
    _validate_property_value,
    _validate_scalar_value,
)


class CandidateProfileValueProvenance(str, Enum):
    DIRECT_DECLARATION = "DIRECT_DECLARATION"
    CONTRIBUTION_INPUT = "CONTRIBUTION_INPUT"


class CandidateProfileSourceRole(str, Enum):
    DECLARATION = "DECLARATION"
    SUPPORTING_RECORD = "SUPPORTING_RECORD"
    MEASURED_FACT = "MEASURED_FACT"


_VALUE_SOURCE_ROLES = frozenset({
    CandidateProfileSourceRole.DECLARATION,
    CandidateProfileSourceRole.MEASURED_FACT,
})


def _id(value: bytes, field: str) -> bytes:
    try:
        return canonical_uuid_bytes(value)
    except (TypeError, ValueError) as exc:
        raise CommandError("INVALID_REQUEST", f"{field} must be a canonical 16-byte ID") from exc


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


def source_scalar(raw, definition):
    """Decode a canonical persisted source scalar using its pinned property type."""
    if definition.value_type == PropertyValueType.INTEGER:
        try:
            value = int(raw)
        except (TypeError, ValueError) as exc:
            raise CommandError("DOMAIN_INVARIANT", "source value is not a canonical INTEGER") from exc
        if str(value) != raw:
            raise CommandError("DOMAIN_INVARIANT", "source INTEGER is not canonical")
        return value
    if definition.value_type == PropertyValueType.BOOLEAN:
        if raw not in ("true", "false", "1", "0"):
            raise CommandError("DOMAIN_INVARIANT", "source value is not a canonical BOOLEAN")
        return raw in ("true", "1")
    if definition.value_type == PropertyValueType.DECIMAL:
        if not isinstance(raw, str):
            raise CommandError("DOMAIN_INVARIANT", "source DECIMAL must be text")
        try:
            parsed = Decimal(raw)
        except InvalidOperation as exc:
            raise CommandError("DOMAIN_INVARIANT", "source DECIMAL is invalid") from exc
        if not parsed.is_finite() or format(parsed.normalize(), "f") != raw or raw == "-0":
            raise CommandError("DOMAIN_INVARIANT", "source DECIMAL is not canonical")
        return raw
    return raw


def _canonical_collection(values: tuple[object, ...]) -> tuple[object, ...]:
    return tuple(sorted(values, key=lambda item: json.dumps(item, ensure_ascii=False, separators=(",", ":"))))


@dataclass(frozen=True)
class CandidateProfileSourceBinding:
    binding_id: bytes
    project_id: bytes
    project_participant_id: bytes
    property_definition_version_id: bytes
    source_role: CandidateProfileSourceRole
    contribution_input_id: bytes
    contribution_input_value_id: bytes | None = None
    measurement_record_id: bytes | None = None
    method_version_id: bytes | None = None
    source_value: object = None
    unit_code: str | None = None
    source_status: str | None = None

    def __post_init__(self):
        for field in (
            "binding_id", "project_id", "project_participant_id",
            "property_definition_version_id", "contribution_input_id",
        ):
            object.__setattr__(self, field, _id(getattr(self, field), field))
        if not isinstance(self.source_role, CandidateProfileSourceRole):
            raise CommandError("INVALID_REQUEST", "invalid CandidateProfile source role")
        if self.contribution_input_value_id is not None:
            object.__setattr__(
                self, "contribution_input_value_id",
                _id(self.contribution_input_value_id, "contribution_input_value_id"),
            )
        if self.measurement_record_id is not None:
            object.__setattr__(
                self, "measurement_record_id",
                _id(self.measurement_record_id, "measurement_record_id"),
            )
        if self.method_version_id is not None:
            object.__setattr__(
                self, "method_version_id", _id(self.method_version_id, "method_version_id")
            )

        if self.source_role == CandidateProfileSourceRole.SUPPORTING_RECORD:
            if (self.contribution_input_value_id is not None
                    or self.measurement_record_id is not None
                    or self.method_version_id is not None
                    or self.source_value is not None or self.unit_code is not None
                    or self.source_status is not None):
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "SUPPORTING_RECORD is provenance only and cannot supply a value",
                )
        elif self.source_role == CandidateProfileSourceRole.DECLARATION:
            if (self.contribution_input_value_id is None
                    or self.measurement_record_id is not None
                    or self.method_version_id is not None
                    or self.source_value is None):
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "DECLARATION must pin one exact ContributionInputValue",
                )
            if self.source_status is not None:
                raise CommandError("INVALID_REQUEST", "DECLARATION has no lifecycle status pin")
        elif self.source_role == CandidateProfileSourceRole.MEASURED_FACT:
            if (self.measurement_record_id is None
                    or self.method_version_id is None
                    or self.contribution_input_value_id is not None
                    or self.source_value is None
                    or self.source_status != "CURRENT"):
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "MEASURED_FACT must pin one exact CURRENT MeasurementRecord",
                )


@dataclass(frozen=True)
class CandidateProfilePropertySnapshot:
    property_definition_version_id: bytes
    definition: TypedPropertyDefinition
    value_state: ValueState
    value: object = None
    provenance: CandidateProfileValueProvenance | None = None
    source_bindings: tuple[CandidateProfileSourceBinding, ...] = ()

    def __post_init__(self):
        object.__setattr__(
            self, "property_definition_version_id",
            _id(self.property_definition_version_id, "property_definition_version_id"),
        )
        if not isinstance(self.definition, TypedPropertyDefinition):
            raise CommandError("INVALID_REQUEST", "a pinned typed property definition is required")
        if not isinstance(self.value_state, ValueState):
            raise CommandError("INVALID_REQUEST", "invalid CandidateProfile value state")
        if not isinstance(self.source_bindings, tuple):
            raise CommandError("INVALID_REQUEST", "source_bindings must be an immutable tuple")
        if any(not isinstance(item, CandidateProfileSourceBinding) for item in self.source_bindings):
            raise CommandError("INVALID_REQUEST", "invalid CandidateProfile source binding")
        if self.provenance is not None and not isinstance(
            self.provenance, CandidateProfileValueProvenance
        ):
            raise CommandError("INVALID_REQUEST", "invalid CandidateProfile value provenance")

        binding_ids = [item.binding_id for item in self.source_bindings]
        if len(set(binding_ids)) != len(binding_ids):
            raise CommandError("DOMAIN_INVARIANT", "source binding IDs must be unique within a property")
        value_bindings = tuple(
            item for item in self.source_bindings if item.source_role in _VALUE_SOURCE_ROLES
        )
        if self.value_state == ValueState.NOT_PROVIDED:
            if self.value is not None or self.provenance is not None or value_bindings:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "NOT_PROVIDED cannot carry a value, provenance, or value-supplying binding",
                )
        else:
            try:
                _validate_property_value(self.definition, self.value)
            except ValueError as exc:
                raise CommandError("INVALID_REQUEST", str(exc)) from exc
            if self.provenance is None:
                raise CommandError("DOMAIN_INVARIANT", "DECLARED requires explicit provenance")
            if self.provenance == CandidateProfileValueProvenance.DIRECT_DECLARATION:
                if not self.definition.candidate_declaration_allowed:
                    raise CommandError(
                        "FORBIDDEN", "the pinned property definition does not permit candidate declarations"
                    )
                if value_bindings:
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "DIRECT_DECLARATION cannot have value-supplying source bindings",
                    )
            else:
                if not self.definition.input_value_allowed:
                    raise CommandError(
                        "FORBIDDEN", "the pinned property definition does not permit ContributionInput values"
                    )
                if not value_bindings:
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "CONTRIBUTION_INPUT provenance requires exact value-supplying bindings",
                    )
                if self.definition.cardinality.value == "SINGLE" and len(value_bindings) != 1:
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "SINGLE property permits exactly one value-supplying binding",
                    )
                if any(item.unit_code != self.definition.unit_code for item in value_bindings):
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "source binding unit does not match the pinned property definition",
                    )
                supplied = tuple(item.source_value for item in value_bindings)
                try:
                    for source_value in supplied:
                        _validate_scalar_value(self.definition, source_value)
                except ValueError as exc:
                    raise CommandError("INVALID_REQUEST", str(exc)) from exc
                if self.definition.cardinality.value == "SINGLE":
                    normalized = supplied[0]
                else:
                    if len(set(supplied)) != len(supplied):
                        raise CommandError("DOMAIN_INVARIANT", "source bindings contain duplicate values")
                    normalized = _canonical_collection(supplied)
                    if not isinstance(self.value, tuple) or _canonical_collection(self.value) != normalized:
                        raise CommandError(
                            "DOMAIN_INVARIANT",
                            "CandidateProfile snapshot must equal its normalized bound source values",
                        )
                if self.definition.cardinality.value == "SINGLE" and self.value != normalized:
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "CandidateProfile snapshot must equal its exact bound source value",
                    )

        for binding in self.source_bindings:
            if binding.property_definition_version_id != self.property_definition_version_id:
                raise CommandError("DOMAIN_INVARIANT", "source binding references another property definition")
            if binding.source_role in _VALUE_SOURCE_ROLES and binding.unit_code != self.definition.unit_code:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "source binding unit does not match the pinned property definition",
                )


@dataclass(frozen=True)
class CandidateProfileVersion:
    candidate_profile_version_id: bytes
    candidate_profile_id: bytes
    project_id: bytes
    project_participant_id: bytes
    owner_user_id: bytes
    version_no: int
    created_by_user_id: bytes
    created_at: str
    published_by_user_id: bytes
    published_at: str
    properties: tuple[CandidateProfilePropertySnapshot, ...]

    def __post_init__(self):
        for field in (
            "candidate_profile_version_id", "candidate_profile_id", "project_id",
            "project_participant_id", "owner_user_id", "created_by_user_id",
            "published_by_user_id",
        ):
            object.__setattr__(self, field, _id(getattr(self, field), field))
        if type(self.version_no) is not int or self.version_no < 1:
            raise CommandError("INVALID_REQUEST", "CandidateProfileVersion number must be positive")
        _timestamp(self.created_at, "created_at")
        _timestamp(self.published_at, "published_at")
        if self.published_at < self.created_at:
            raise CommandError("INVALID_REQUEST", "publication cannot predate version creation")
        if self.created_by_user_id != self.owner_user_id or self.published_by_user_id != self.owner_user_id:
            raise CommandError("FORBIDDEN", "only the CandidateProfile owner may prepare and publish a version")
        if not isinstance(self.properties, tuple):
            raise CommandError("INVALID_REQUEST", "properties must be an immutable tuple")
        if any(not isinstance(item, CandidateProfilePropertySnapshot) for item in self.properties):
            raise CommandError("INVALID_REQUEST", "invalid CandidateProfile property snapshot")
        definition_ids = [item.property_definition_version_id for item in self.properties]
        binding_ids = [binding.binding_id for item in self.properties for binding in item.source_bindings]
        if len(set(binding_ids)) != len(binding_ids):
            raise CommandError("DOMAIN_INVARIANT", "a source binding cannot be reused across properties")
        if len(set(definition_ids)) != len(definition_ids):
            raise CommandError("DOMAIN_INVARIANT", "a version may contain one entry per property definition")
        for item in self.properties:
            for binding in item.source_bindings:
                if (binding.project_id != self.project_id
                        or binding.project_participant_id != self.project_participant_id):
                    raise CommandError(
                        "FORBIDDEN",
                        "source binding must belong to the CandidateProfile's ProjectParticipant",
                    )


def publish_candidate_profile_version(
    profile: CandidateProfile,
    *,
    actor: ActorContext,
    participant_project_id: bytes,
    participant_id_fact: bytes,
    participant_user_id: bytes,
    participant_status: str,
    participant_left_at: str | None,
    user_status: str,
    candidate_profile_version_id: bytes,
    version_no: int,
    created_at: str,
    published_at: str,
    properties: tuple[CandidateProfilePropertySnapshot, ...],
) -> CandidateProfileVersion:
    """Build an immutable published snapshot after rechecking current ownership facts."""
    if not isinstance(profile, CandidateProfile):
        raise CommandError("INVALID_REQUEST", "CandidateProfile aggregate is required")
    if profile.ownership_status != CandidateProfileOwnershipStatus.CONFIRMED:
        raise CommandError("FORBIDDEN", "CandidateProfile ownership must be confirmed before publication")
    require_confirmed_candidate_profile_owner(
        profile, actor=actor, participant_project_id=participant_project_id,
        participant_id_fact=participant_id_fact, participant_user_id=participant_user_id,
        participant_status=participant_status, participant_left_at=participant_left_at,
        user_status=user_status,
    )
    if not isinstance(properties, tuple):
        raise CommandError("INVALID_REQUEST", "properties must be an immutable tuple")
    created_at = _timestamp(created_at, "created_at")
    if profile.ownership_confirmed_at is None or created_at < profile.ownership_confirmed_at:
        raise CommandError(
            "DOMAIN_INVARIANT", "CandidateProfileVersion cannot predate confirmed profile ownership"
        )
    return CandidateProfileVersion(
        candidate_profile_version_id=candidate_profile_version_id,
        candidate_profile_id=profile.candidate_profile_id,
        project_id=profile.project_id,
        project_participant_id=profile.project_participant_id,
        owner_user_id=profile.owner_user_id,
        version_no=version_no,
        created_by_user_id=profile.owner_user_id,
        created_at=created_at,
        published_by_user_id=actor.actor_user_id,
        published_at=published_at,
        properties=properties,
    )
