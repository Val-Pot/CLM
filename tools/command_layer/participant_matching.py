"""Participant matching policy and session lifecycle primitives.

This module is deliberately persistence-agnostic. Callers must supply trusted,
project-scoped facts and re-authorize delegated actions at every use.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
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


def create_matching_session(
    *,
    session_id: bytes,
    project_id: bytes,
    requirements_version_id: bytes,
    candidate_profile_version_id: bytes,
    role_template_version_id: bytes,
    requirements: Iterable[PropertyRequirement],
    candidate_properties: Mapping[str, CandidateProperty],
) -> MatchingSession:
    """Create a version-pinned session, blocked immediately by missing verified Evidence."""
    identifiers = (
        session_id, project_id, requirements_version_id,
        candidate_profile_version_id, role_template_version_id,
    )
    if any(not isinstance(value, bytes) or len(value) != 16 for value in identifiers):
        raise CommandError("INVALID_REQUEST", "Matching Session identifiers must be 16-byte IDs")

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
    )


def refresh_session_evidence(
    session: MatchingSession,
    *,
    requirements: Iterable[PropertyRequirement],
    candidate_properties: Mapping[str, CandidateProperty],
) -> MatchingSession:
    """Re-evaluate current trusted Evidence states; preserve all pinned versions."""
    if session.status in {SessionStatus.COMPLETED, SessionStatus.CANCELLED}:
        raise CommandError("STATE_CONFLICT", "a terminal Matching Session cannot be refreshed")
    refreshed = create_matching_session(
        session_id=session.session_id,
        project_id=session.project_id,
        requirements_version_id=session.requirements_version_id,
        candidate_profile_version_id=session.candidate_profile_version_id,
        role_template_version_id=session.role_template_version_id,
        requirements=requirements,
        candidate_properties=candidate_properties,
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
    return MatchingSession(
        session.session_id, session.project_id, session.requirements_version_id,
        session.candidate_profile_version_id, session.role_template_version_id,
        SessionStatus.COMPLETED, (),
    )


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
