"""Participant matching policy and session lifecycle primitives.

This module is deliberately persistence-agnostic. Callers must supply trusted,
project-scoped facts and re-authorize delegated actions at every use.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from enum import Enum
import re
from typing import Callable, Iterable, Mapping

try:
    from .core import CommandError
except ImportError:
    from core import CommandError


class RequirementLevel(str, Enum):
    MANDATORY = "MANDATORY"
    CONTRACTUAL = "CONTRACTUAL"
    PREFERRED = "PREFERRED"
    OPTIONAL = "OPTIONAL"
    INFORMATIONAL = "INFORMATIONAL"


class ValueState(str, Enum):
    NOT_PROVIDED = "NOT_PROVIDED"
    DECLARED = "DECLARED"


class EvidenceState(str, Enum):
    NOT_REQUIRED = "NOT_REQUIRED"
    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class NegotiationState(str, Enum):
    NOT_STARTED = "NOT_STARTED"
    PROPOSED = "PROPOSED"
    COUNTERPROPOSED = "COUNTERPROPOSED"
    AGREED = "AGREED"
    REJECTED = "REJECTED"
    WITHDRAWN = "WITHDRAWN"


class PropertyMatchStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    NEGOTIABLE = "NEGOTIABLE"
    UNKNOWN = "UNKNOWN"
    UNVERIFIED = "UNVERIFIED"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class SessionStatus(str, Enum):
    BLOCKED_EVIDENCE = "BLOCKED_EVIDENCE"
    ACTIVE = "ACTIVE"
    STALE = "STALE"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class PropertyRequirement:
    property_code: str
    level: RequirementLevel
    accepted_values: tuple[object, ...] = ()
    evidence_required: bool = False
    negotiable: bool = False

    def __post_init__(self):
        if not isinstance(self.property_code, str) or not self.property_code.strip():
            raise ValueError("property_code is required")
        if not isinstance(self.level, RequirementLevel):
            raise ValueError("level must be a RequirementLevel")
        if not isinstance(self.accepted_values, tuple):
            raise ValueError("accepted_values must be a tuple")
        if self.negotiable and self.level == RequirementLevel.MANDATORY:
            raise ValueError("MANDATORY requirements cannot be made negotiable")


@dataclass(frozen=True)
class CandidateProperty:
    value_state: ValueState
    value: object = None
    evidence_state: EvidenceState = EvidenceState.NOT_REQUIRED

    def __post_init__(self):
        if not isinstance(self.value_state, ValueState):
            raise ValueError("value_state must be a ValueState")
        if not isinstance(self.evidence_state, EvidenceState):
            raise ValueError("evidence_state must be an EvidenceState")
        if self.value_state == ValueState.NOT_PROVIDED and self.value is not None:
            raise ValueError("an unprovided property cannot carry a value")


@dataclass(frozen=True)
class PropertyMatch:
    property_code: str
    level: RequirementLevel
    status: PropertyMatchStatus
    value: object
    evidence_state: EvidenceState
    explanation: str


@dataclass(frozen=True)
class MatchingResult:
    properties: tuple[PropertyMatch, ...]
    eligible: bool
    contract_ready: bool
    blocking_properties: tuple[str, ...]
    unresolved_contractual_properties: tuple[str, ...]
    unresolved_mandatory_properties: tuple[str, ...]
    contractual_properties: tuple[str, ...]


def evaluate_property(
    requirement: PropertyRequirement,
    candidate: CandidateProperty | None,
) -> PropertyMatch:
    """Evaluate one property without conflating value, evidence and negotiation."""
    if candidate is None:
        candidate = CandidateProperty(ValueState.NOT_PROVIDED)

    if requirement.evidence_required and candidate.evidence_state != EvidenceState.VERIFIED:
        return PropertyMatch(
            requirement.property_code, requirement.level,
            PropertyMatchStatus.UNVERIFIED, candidate.value,
            candidate.evidence_state,
            "Required Evidence is not VERIFIED.",
        )

    if candidate.value_state == ValueState.NOT_PROVIDED:
        if requirement.level == RequirementLevel.CONTRACTUAL:
            return PropertyMatch(
                requirement.property_code, requirement.level,
                PropertyMatchStatus.UNKNOWN, None, candidate.evidence_state,
                "A contractual value has not been supplied; the candidate is not rejected, but the Agreement is not ready.",
            )
        return PropertyMatch(
            requirement.property_code, requirement.level,
            PropertyMatchStatus.UNKNOWN, None, candidate.evidence_state,
            "The candidate has not supplied this property.",
        )

    if requirement.accepted_values and candidate.value not in requirement.accepted_values:
        if requirement.negotiable or requirement.level == RequirementLevel.CONTRACTUAL:
            status = PropertyMatchStatus.NEGOTIABLE
            explanation = "The value is outside the preferred set and can be negotiated."
        elif requirement.level == RequirementLevel.MANDATORY:
            status = PropertyMatchStatus.MISMATCH
            explanation = "The value does not satisfy a mandatory requirement."
        else:
            status = PropertyMatchStatus.MISMATCH
            explanation = "The value differs from the configured accepted values."
        return PropertyMatch(
            requirement.property_code, requirement.level, status,
            candidate.value, candidate.evidence_state, explanation,
        )

    return PropertyMatch(
        requirement.property_code, requirement.level,
        PropertyMatchStatus.MATCH, candidate.value, candidate.evidence_state,
        "The supplied value satisfies the configured property policy.",
    )


def evaluate_matching(
    requirements: Iterable[PropertyRequirement],
    candidate_properties: Mapping[str, CandidateProperty],
) -> MatchingResult:
    """Run deterministic matching; mandatory failures are never score-compensated."""
    results = tuple(
        evaluate_property(requirement, candidate_properties.get(requirement.property_code))
        for requirement in requirements
    )
    blocking = tuple(
        item.property_code for item in results
        if item.level == RequirementLevel.MANDATORY
        and item.status in {PropertyMatchStatus.MISMATCH, PropertyMatchStatus.UNVERIFIED}
    )
    unresolved_contractual = tuple(
        item.property_code for item in results
        if item.level == RequirementLevel.CONTRACTUAL
        and item.status in {PropertyMatchStatus.UNKNOWN, PropertyMatchStatus.UNVERIFIED}
    )
    unresolved_mandatory = tuple(
        item.property_code for item in results
        if item.level == RequirementLevel.MANDATORY
        and item.status in {PropertyMatchStatus.UNKNOWN, PropertyMatchStatus.UNVERIFIED}
    )
    contractual = tuple(
        item.property_code for item in results
        if item.level == RequirementLevel.CONTRACTUAL
    )
    return MatchingResult(
        properties=results,
        eligible=not blocking,
        contract_ready=not unresolved_contractual and not blocking,
        blocking_properties=blocking,
        unresolved_contractual_properties=unresolved_contractual,
        unresolved_mandatory_properties=unresolved_mandatory,
        contractual_properties=contractual,
    )


@dataclass(frozen=True)
class MatchingSession:
    session_id: bytes
    project_id: bytes
    requirements_version_id: bytes
    candidate_profile_version_id: bytes
    role_template_version_id: bytes
    status: SessionStatus
    blocked_evidence_properties: tuple[str, ...] = ()
    candidate_project_participant_id: bytes | None = None
    supersedes_session_id: bytes | None = None
    stale_source_type: str | None = None
    stale_source_id: bytes | None = None


def create_matching_session(
    *,
    session_id: bytes,
    project_id: bytes,
    requirements_version_id: bytes,
    candidate_profile_version_id: bytes,
    role_template_version_id: bytes,
    requirements: Iterable[PropertyRequirement],
    candidate_properties: Mapping[str, CandidateProperty],
    candidate_project_participant_id: bytes | None = None,
) -> MatchingSession:
    """Create a version-pinned session, blocked immediately by missing verified Evidence."""
    identifiers = (
        session_id, project_id, requirements_version_id,
        candidate_profile_version_id, role_template_version_id,
    )
    if any(not isinstance(value, bytes) or len(value) != 16 for value in identifiers):
        raise CommandError("INVALID_REQUEST", "Matching Session identifiers must be 16-byte IDs")
    if candidate_project_participant_id is not None and (
        not isinstance(candidate_project_participant_id, bytes)
        or len(candidate_project_participant_id) != 16
    ):
        raise CommandError("INVALID_REQUEST", "candidate ProjectParticipant ID must be a 16-byte ID")

    required_evidence = tuple(
        requirement.property_code for requirement in requirements
        if requirement.evidence_required
        and (
            candidate_properties.get(requirement.property_code) is None
            or candidate_properties[requirement.property_code].evidence_state != EvidenceState.VERIFIED
        )
    )
    return MatchingSession(
        session_id, project_id, requirements_version_id,
        candidate_profile_version_id, role_template_version_id,
        SessionStatus.BLOCKED_EVIDENCE if required_evidence else SessionStatus.ACTIVE,
        required_evidence,
        candidate_project_participant_id=candidate_project_participant_id,
    )


def refresh_session_evidence(
    session: MatchingSession,
    *,
    requirements: Iterable[PropertyRequirement],
    candidate_properties: Mapping[str, CandidateProperty],
) -> MatchingSession:
    """Re-evaluate current trusted Evidence states; preserve all pinned versions."""
    if session.status in {SessionStatus.STALE, SessionStatus.COMPLETED, SessionStatus.CANCELLED}:
        raise CommandError("STATE_CONFLICT", "a stale or terminal Matching Session cannot be refreshed in place")
    refreshed = create_matching_session(
        session_id=session.session_id,
        project_id=session.project_id,
        requirements_version_id=session.requirements_version_id,
        candidate_profile_version_id=session.candidate_profile_version_id,
        role_template_version_id=session.role_template_version_id,
        requirements=requirements,
        candidate_properties=candidate_properties,
        candidate_project_participant_id=session.candidate_project_participant_id,
    )
    return refreshed


def complete_matching_session(
    session: MatchingSession,
    matching_result: MatchingResult,
    *,
    contractual_decisions: Mapping[str, NegotiationState],
) -> MatchingSession:
    if session.status != SessionStatus.ACTIVE:
        raise CommandError("STATE_CONFLICT", "only an ACTIVE Matching Session can be completed")
    if session.blocked_evidence_properties:
        raise CommandError("DOMAIN_INVARIANT", "required Evidence must be VERIFIED before completion")
    if not matching_result.eligible:
        raise CommandError("DOMAIN_INVARIANT", "mandatory matching requirements are not satisfied")
    if matching_result.unresolved_mandatory_properties:
        raise CommandError(
            "DOMAIN_INVARIANT",
            "mandatory properties require values and verified Evidence: "
            + ", ".join(matching_result.unresolved_mandatory_properties),
        )
    if not matching_result.contract_ready:
        raise CommandError("DOMAIN_INVARIANT", "contractual properties are not ready")
    unresolved = [
        code for code in matching_result.contractual_properties
        if contractual_decisions.get(code) != NegotiationState.AGREED
    ]
    if unresolved:
        raise CommandError(
            "DOMAIN_INVARIANT",
            "contractual properties require AGREED decisions: " + ", ".join(unresolved),
        )
    return replace(
        session, status=SessionStatus.COMPLETED, blocked_evidence_properties=(),
        stale_source_type=None, stale_source_id=None,
    )



_MATCHING_STALE_SOURCE_TYPES = frozenset({
    "CONTRIBUTION_INPUT",
    "CONTRIBUTION_INPUT_VALUE",
    "EVIDENCE_ATTACHMENT",
    "VERIFICATION_RECORD",
    "MEASUREMENT_RECORD",
})


def mark_matching_session_stale(
    session: MatchingSession,
    *,
    changed_source_type: str,
    changed_source_id: bytes,
) -> MatchingSession:
    """Return an ACTIVE session's stale state with the exact changed source reference.

    Persistence must append the matching session event and perform this transition
    atomically with the source mutation, or through a durable idempotent consumer.
    """
    if session.status != SessionStatus.ACTIVE:
        raise CommandError("STATE_CONFLICT", "only an ACTIVE Matching Session can become STALE")
    if changed_source_type not in _MATCHING_STALE_SOURCE_TYPES:
        raise CommandError("INVALID_REQUEST", "unsupported Matching stale-source type")
    if not isinstance(changed_source_id, bytes) or len(changed_source_id) != 16:
        raise CommandError("INVALID_REQUEST", "stale-source ID must be a 16-byte ID")
    return replace(
        session,
        status=SessionStatus.STALE,
        stale_source_type=changed_source_type,
        stale_source_id=changed_source_id,
    )


def create_successor_matching_session(
    prior_session: MatchingSession,
    *,
    session_id: bytes,
    requirements_version_id: bytes,
    candidate_profile_version_id: bytes,
    role_template_version_id: bytes,
    candidate_project_participant_id: bytes,
    requirements: Iterable[PropertyRequirement],
    candidate_properties: Mapping[str, CandidateProperty],
) -> MatchingSession:
    """Create a new session linked to a stale/completed predecessor.

    Evidence attachment or verification changes may reuse the same immutable
    CandidateProfileVersion. Changes to the bound input/value or measured fact
    require a newly published CandidateProfileVersion.
    """
    if prior_session.status not in {SessionStatus.STALE, SessionStatus.COMPLETED}:
        raise CommandError(
            "STATE_CONFLICT",
            "only a STALE or COMPLETED Matching Session can have a successor",
        )
    if prior_session.session_id == session_id:
        raise CommandError("INVALID_REQUEST", "a Matching Session cannot supersede itself")
    if prior_session.candidate_project_participant_id is None:
        raise CommandError(
            "DOMAIN_INVARIANT",
            "the predecessor must pin its candidate ProjectParticipant",
        )
    if candidate_project_participant_id != prior_session.candidate_project_participant_id:
        raise CommandError(
            "DOMAIN_INVARIANT",
            "a successor must retain the same candidate ProjectParticipant",
        )
    if prior_session.status == SessionStatus.STALE and (
        prior_session.stale_source_type in {
            "CONTRIBUTION_INPUT", "CONTRIBUTION_INPUT_VALUE", "MEASUREMENT_RECORD"
        }
        and candidate_profile_version_id == prior_session.candidate_profile_version_id
    ):
        raise CommandError(
            "DOMAIN_INVARIANT",
            "a changed input/value/measurement requires a new CandidateProfileVersion",
        )
    successor = create_matching_session(
        session_id=session_id,
        project_id=prior_session.project_id,
        requirements_version_id=requirements_version_id,
        candidate_profile_version_id=candidate_profile_version_id,
        role_template_version_id=role_template_version_id,
        requirements=requirements,
        candidate_properties=candidate_properties,
        candidate_project_participant_id=candidate_project_participant_id,
    )
    return replace(successor, supersedes_session_id=prior_session.session_id)


@dataclass(frozen=True)
class IncludedAgreementParameter:
    property_code: str
    value: object


@dataclass(frozen=True)
class AgreementComposition:
    parameters: tuple[IncludedAgreementParameter, ...]
    blocking_properties: tuple[str, ...]
    omitted_optional_properties: tuple[str, ...]


def compose_included_parameters(
    requirements: Iterable[PropertyRequirement],
    candidate_properties: Mapping[str, CandidateProperty],
    *,
    include_property_codes: Iterable[str],
) -> AgreementComposition:
    """INCLUDE is explicit, but absent OPTIONAL values are omitted, not draft blockers.

    Missing MANDATORY/CONTRACTUAL values remain blockers. OPTIONAL values are
    never fabricated and do not make an otherwise valid draft incomplete.
    """
    requested = tuple(dict.fromkeys(include_property_codes))
    requirement_by_code = {item.property_code: item for item in requirements}
    unknown = tuple(code for code in requested if code not in requirement_by_code)
    if unknown:
        raise CommandError("INVALID_REQUEST", "unknown properties in INCLUDE: " + ", ".join(unknown))

    parameters = []
    blockers = []
    omitted_optional = []
    for code in requested:
        requirement = requirement_by_code[code]
        candidate = candidate_properties.get(code)
        if candidate is None or candidate.value_state == ValueState.NOT_PROVIDED:
            if requirement.level == RequirementLevel.OPTIONAL:
                omitted_optional.append(code)
            elif requirement.level in {RequirementLevel.MANDATORY, RequirementLevel.CONTRACTUAL}:
                blockers.append(code)
            continue
        if requirement.evidence_required and candidate.evidence_state != EvidenceState.VERIFIED:
            blockers.append(code)
            continue
        parameters.append(IncludedAgreementParameter(code, candidate.value))

    return AgreementComposition(
        tuple(parameters), tuple(blockers), tuple(omitted_optional),
    )


def require_session_authority(
    authorize: Callable[..., bool],
    *,
    action: str,
    actor_user_id: bytes,
    project_id: bytes,
    delegation_id: bytes | None,
) -> None:
    """Invoke the trusted authorization resolver on every session action.

    The callback must load current project membership, direct permissions and,
    when supplied, the persisted Delegation inside the command transaction.
    """
    if not callable(authorize):
        raise CommandError("FORBIDDEN", "a trusted authorization resolver is required")
    allowed = authorize(
        action=action,
        actor_user_id=actor_user_id,
        project_id=project_id,
        delegation_id=delegation_id,
    )
    if allowed is not True:
        raise CommandError("FORBIDDEN", "actor is not authorized for this Matching Session action")


# Typed property evaluation (PM-D04/PM-D05/PM-D07).
# This layer is intentionally independent of persistence and ACL. Published
# aggregate validation must call these constructors before storing a snapshot.

class PropertyValueType(str, Enum):
    BOOLEAN = "BOOLEAN"
    INTEGER = "INTEGER"
    DECIMAL = "DECIMAL"
    STRING = "STRING"
    DATE = "DATE"
    DATETIME = "DATETIME"
    ENUM = "ENUM"


class PropertyCardinality(str, Enum):
    SINGLE = "SINGLE"
    COLLECTION = "COLLECTION"


class ComparisonOperator(str, Enum):
    ANY = "ANY"
    ALL = "ALL"
    EXACT = "EXACT"
    MIN = "MIN"
    MAX = "MAX"


class EvidencePolicy(str, Enum):
    NONE = "NONE"
    ATTACHED = "ATTACHED"
    VERIFIED_INPUT = "VERIFIED_INPUT"
    ATTACHED_AND_VERIFIED = "ATTACHED_AND_VERIFIED"


@dataclass(frozen=True)
class TypedPropertyDefinition:
    property_code: str
    value_type: PropertyValueType
    cardinality: PropertyCardinality = PropertyCardinality.SINGLE
    unit_code: str | None = None
    enum_values: frozenset[str] = frozenset()
    allow_empty_collection: bool = False
    candidate_declaration_allowed: bool = True
    input_value_allowed: bool = True
    display_name: str | None = None
    description: str | None = None
    semantic_meaning: str | None = None

    def __post_init__(self):
        if not isinstance(self.property_code, str) or not self.property_code.strip():
            raise ValueError("property_code is required")
        if not isinstance(self.value_type, PropertyValueType):
            raise ValueError("value_type must be a PropertyValueType")
        if not isinstance(self.cardinality, PropertyCardinality):
            raise ValueError("cardinality must be a PropertyCardinality")
        if self.value_type == PropertyValueType.ENUM:
            if not self.enum_values or any(not isinstance(item, str) or not item for item in self.enum_values):
                raise ValueError("ENUM properties require non-empty enum codes")
        elif self.enum_values:
            raise ValueError("enum_values are valid only for ENUM properties")
        if self.unit_code is not None and (not isinstance(self.unit_code, str) or not self.unit_code.strip()):
            raise ValueError("unit_code must be a non-empty string when supplied")
        if self.unit_code is not None and self.value_type not in {
            PropertyValueType.INTEGER, PropertyValueType.DECIMAL
        }:
            raise ValueError("unit_code is supported only for numeric property types")
        if self.allow_empty_collection and self.cardinality != PropertyCardinality.COLLECTION:
            raise ValueError("allow_empty_collection requires COLLECTION cardinality")
        if type(self.candidate_declaration_allowed) is not bool or type(self.input_value_allowed) is not bool:
            raise ValueError("property source permissions must be boolean")
        for field_name, field_value, max_length in (
            ("display_name", self.display_name, 120),
            ("description", self.description, 2000),
            ("semantic_meaning", self.semantic_meaning, 4000),
        ):
            if field_value is not None and (
                not isinstance(field_value, str) or not field_value.strip()
                or len(field_value.strip()) > max_length
            ):
                raise ValueError(f"{field_name} must contain 1..{max_length} characters when supplied")


@dataclass(frozen=True)
class TypedPropertyRequirement:
    definition: TypedPropertyDefinition
    level: RequirementLevel
    operator: ComparisonOperator
    accepted_values: tuple[object, ...]
    evidence_policy: EvidencePolicy = EvidencePolicy.NONE
    negotiable: bool = False

    def __post_init__(self):
        if not isinstance(self.definition, TypedPropertyDefinition):
            raise ValueError("definition must be a TypedPropertyDefinition")
        if not isinstance(self.level, RequirementLevel):
            raise ValueError("level must be a RequirementLevel")
        if not isinstance(self.operator, ComparisonOperator):
            raise ValueError("operator must be a ComparisonOperator")
        if not isinstance(self.evidence_policy, EvidencePolicy):
            raise ValueError("evidence_policy must be an EvidencePolicy")
        if not isinstance(self.accepted_values, tuple):
            raise ValueError("accepted_values must be a tuple")
        if type(self.negotiable) is not bool:
            raise ValueError("negotiable must be boolean")
        if self.negotiable and self.level != RequirementLevel.CONTRACTUAL:
            raise ValueError("only CONTRACTUAL requirements may be negotiable")
        _validate_operator_shape(self.definition, self.operator, self.accepted_values)
        for value in self.accepted_values:
            _validate_scalar_value(self.definition, value)


@dataclass(frozen=True)
class TypedCandidateProperty:
    value_state: ValueState
    value: object = None
    unit_code: str | None = None
    evidence_attached: bool = False
    verification_result: str | None = None

    def __post_init__(self):
        if not isinstance(self.value_state, ValueState):
            raise ValueError("value_state must be a ValueState")
        if type(self.evidence_attached) is not bool:
            raise ValueError("evidence_attached must be boolean")
        if self.verification_result not in {
            None, "VERIFIED", "NOT_VERIFIED", "NEEDS_CLARIFICATION"
        }:
            raise ValueError("invalid current VerificationRecord result")
        if self.value_state == ValueState.NOT_PROVIDED:
            if self.value is not None or self.unit_code is not None:
                raise ValueError("an unprovided property cannot carry a value or unit")


def _validate_scalar_value(definition: TypedPropertyDefinition, value: object) -> None:
    value_type = definition.value_type
    valid = False
    if value_type == PropertyValueType.BOOLEAN:
        valid = type(value) is bool
    elif value_type == PropertyValueType.INTEGER:
        valid = type(value) is int
    elif value_type == PropertyValueType.DECIMAL:
        if isinstance(value, str) and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:[.][0-9]+)?", value):
            try:
                parsed = Decimal(value)
                valid = parsed.is_finite() and format(parsed.normalize(), "f") == value and value != "-0"
            except InvalidOperation:
                valid = False
    elif value_type == PropertyValueType.STRING:
        valid = isinstance(value, str)
    elif value_type == PropertyValueType.DATE:
        if isinstance(value, str):
            try:
                valid = date.fromisoformat(value).isoformat() == value
            except ValueError:
                valid = False
    elif value_type == PropertyValueType.DATETIME:
        if isinstance(value, str) and value.endswith("Z"):
            try:
                parsed = datetime.fromisoformat(value[:-1] + "+00:00")
                valid = parsed.utcoffset() is not None and parsed.utcoffset().total_seconds() == 0
            except ValueError:
                valid = False
    elif value_type == PropertyValueType.ENUM:
        valid = isinstance(value, str) and value in definition.enum_values
    if not valid:
        raise ValueError(f"value is not a valid {value_type.value} value for {definition.property_code}")


def _validate_property_value(definition: TypedPropertyDefinition, value: object) -> None:
    if definition.cardinality == PropertyCardinality.SINGLE:
        if isinstance(value, (tuple, list, set, frozenset)):
            raise ValueError("SINGLE property requires one scalar value")
        _validate_scalar_value(definition, value)
        return
    if not isinstance(value, tuple):
        raise ValueError("COLLECTION property requires an immutable tuple of values")
    if not value and not definition.allow_empty_collection:
        raise ValueError("empty collection is not permitted for this property")
    if len(set(value)) != len(value):
        raise ValueError("COLLECTION property values must be distinct")
    for item in value:
        _validate_scalar_value(definition, item)


def _validate_operator_shape(
    definition: TypedPropertyDefinition,
    operator: ComparisonOperator,
    accepted_values: tuple[object, ...],
) -> None:
    cardinality = definition.cardinality
    if operator == ComparisonOperator.ALL and cardinality != PropertyCardinality.COLLECTION:
        raise ValueError("ALL is valid only for COLLECTION properties")
    if operator in {ComparisonOperator.MIN, ComparisonOperator.MAX}:
        if cardinality != PropertyCardinality.SINGLE or definition.value_type not in {
            PropertyValueType.INTEGER, PropertyValueType.DECIMAL
        }:
            raise ValueError("MIN/MAX require a SINGLE numeric property")
        if len(accepted_values) != 1:
            raise ValueError("MIN/MAX require exactly one bound")
        return
    if operator == ComparisonOperator.EXACT and cardinality == PropertyCardinality.SINGLE:
        if len(accepted_values) != 1:
            raise ValueError("EXACT on SINGLE requires exactly one target")
    elif operator == ComparisonOperator.EXACT and cardinality == PropertyCardinality.COLLECTION:
        if not accepted_values and not definition.allow_empty_collection:
            raise ValueError("empty EXACT target requires allow_empty_collection")
        if len(set(accepted_values)) != len(accepted_values):
            raise ValueError("EXACT collection target must contain distinct values")
    elif operator in {ComparisonOperator.ANY, ComparisonOperator.ALL} and not accepted_values:
        raise ValueError(f"{operator.value} requires at least one accepted value")
    if cardinality == PropertyCardinality.COLLECTION and len(set(accepted_values)) != len(accepted_values):
        raise ValueError("collection accepted values must be distinct")


def _typed_evidence_state(candidate: TypedCandidateProperty) -> EvidenceState:
    if candidate.verification_result == "VERIFIED":
        return EvidenceState.VERIFIED
    if candidate.verification_result == "NOT_VERIFIED":
        return EvidenceState.REJECTED
    if candidate.evidence_attached:
        return EvidenceState.SUBMITTED
    if candidate.verification_result == "NEEDS_CLARIFICATION":
        return EvidenceState.PENDING
    return EvidenceState.NOT_REQUIRED


def _evidence_policy_satisfied(policy: EvidencePolicy, candidate: TypedCandidateProperty) -> bool:
    attached = candidate.evidence_attached
    verified = candidate.verification_result == "VERIFIED"
    if policy == EvidencePolicy.NONE:
        return True
    if policy == EvidencePolicy.ATTACHED:
        return attached
    if policy == EvidencePolicy.VERIFIED_INPUT:
        return verified
    return attached and verified


def evaluate_typed_property(
    requirement: TypedPropertyRequirement,
    candidate: TypedCandidateProperty | None,
) -> PropertyMatch:
    """Evaluate typed scalar/set semantics and evidence predicates deterministically.

    This function rejects invalid type/operator/cardinality combinations instead
    of converting malformed source data into a candidate MISMATCH.
    """
    if candidate is None:
        candidate = TypedCandidateProperty(ValueState.NOT_PROVIDED)
    if not isinstance(candidate, TypedCandidateProperty):
        raise ValueError("candidate must be a TypedCandidateProperty")
    definition = requirement.definition
    evidence_state = _typed_evidence_state(candidate)

    if candidate.value_state == ValueState.DECLARED:
        _validate_property_value(definition, candidate.value)
        if candidate.unit_code != definition.unit_code:
            raise ValueError("candidate unit does not match the pinned property definition")
    elif candidate.unit_code is not None:
        raise ValueError("missing property cannot carry a unit")

    if not _evidence_policy_satisfied(requirement.evidence_policy, candidate):
        return PropertyMatch(
            definition.property_code, requirement.level,
            PropertyMatchStatus.UNVERIFIED, candidate.value, evidence_state,
            f"Evidence policy {requirement.evidence_policy.value} is not satisfied.",
        )
    if candidate.value_state == ValueState.NOT_PROVIDED:
        return PropertyMatch(
            definition.property_code, requirement.level,
            PropertyMatchStatus.UNKNOWN, None, evidence_state,
            "The candidate has not supplied this property.",
        )

    actual = candidate.value
    accepted = requirement.accepted_values
    operator = requirement.operator
    if operator == ComparisonOperator.ANY:
        matched = actual in accepted if definition.cardinality == PropertyCardinality.SINGLE else bool(set(actual).intersection(accepted))
    elif operator == ComparisonOperator.ALL:
        matched = set(accepted).issubset(set(actual))
    elif operator == ComparisonOperator.EXACT:
        matched = actual == accepted[0] if definition.cardinality == PropertyCardinality.SINGLE else set(actual) == set(accepted)
    elif operator == ComparisonOperator.MIN:
        matched = Decimal(actual) >= Decimal(str(accepted[0]))
    else:  # MAX
        matched = Decimal(actual) <= Decimal(str(accepted[0]))

    if matched:
        return PropertyMatch(
            definition.property_code, requirement.level,
            PropertyMatchStatus.MATCH, actual, evidence_state,
            "The typed value satisfies the configured comparison operator.",
        )
    if requirement.level == RequirementLevel.CONTRACTUAL:
        return PropertyMatch(
            definition.property_code, requirement.level,
            PropertyMatchStatus.NEGOTIABLE, actual, evidence_state,
            "The contractual value differs from the configured target and requires an explicit agreement.",
        )
    return PropertyMatch(
        definition.property_code, requirement.level,
        PropertyMatchStatus.MISMATCH, actual, evidence_state,
        "The typed value does not satisfy the configured comparison operator.",
    )
