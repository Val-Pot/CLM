"""CandidateProfile ownership aggregate and SQLite reference persistence."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
import re

from .core import ActorContext, CommandError, canonical_uuid_bytes


class CandidateProfileOwnershipStatus(str, Enum):
    PENDING_CONFIRMATION = "PENDING_CONFIRMATION"
    CONFIRMED = "CONFIRMED"


@dataclass(frozen=True)
class CandidateProfile:
    candidate_profile_id: bytes
    project_id: bytes
    project_participant_id: bytes
    owner_user_id: bytes
    ownership_status: CandidateProfileOwnershipStatus
    created_by_user_id: bytes
    created_at: str
    ownership_confirmed_by_user_id: bytes | None = None
    ownership_confirmed_at: str | None = None

    def __post_init__(self):
        for name in ("candidate_profile_id", "project_id", "project_participant_id",
                     "owner_user_id", "created_by_user_id"):
            object.__setattr__(self, name, canonical_uuid_bytes(getattr(self, name)))
        if not isinstance(self.ownership_status, CandidateProfileOwnershipStatus):
            raise CommandError("INVALID_REQUEST", "invalid CandidateProfile ownership status")
        if self.created_by_user_id != self.owner_user_id:
            raise CommandError("FORBIDDEN", "CandidateProfile must be created by its owner")
        _timestamp(self.created_at, "created_at")
        if self.ownership_status == CandidateProfileOwnershipStatus.PENDING_CONFIRMATION:
            if self.ownership_confirmed_by_user_id is not None or self.ownership_confirmed_at is not None:
                raise CommandError("DOMAIN_INVARIANT", "pending CandidateProfile cannot carry confirmation facts")
        else:
            if self.ownership_confirmed_by_user_id is None or self.ownership_confirmed_at is None:
                raise CommandError("DOMAIN_INVARIANT", "confirmed CandidateProfile requires confirmation facts")
            object.__setattr__(self, "ownership_confirmed_by_user_id",
                               canonical_uuid_bytes(self.ownership_confirmed_by_user_id))
            _timestamp(self.ownership_confirmed_at, "ownership_confirmed_at")
            if self.ownership_confirmed_by_user_id != self.owner_user_id:
                raise CommandError("FORBIDDEN", "only the CandidateProfile owner can confirm ownership")


def _actor_id(actor: ActorContext) -> bytes:
    if not isinstance(actor, ActorContext):
        raise CommandError("FORBIDDEN", "trusted authenticated ActorContext is required")
    return canonical_uuid_bytes(actor.actor_user_id)


def _timestamp(value: object, field: str) -> str:
    if not isinstance(value, str) or not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z", value
    ):
        raise CommandError("INVALID_REQUEST", f"{field} must be a canonical UTC timestamp")
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError as exc:
        raise CommandError("INVALID_REQUEST", f"{field} is not a valid UTC timestamp") from exc
    return value


def create_candidate_profile(
    *, actor: ActorContext, candidate_profile_id: bytes, project_id: bytes,
    project_participant_id: bytes, participant_project_id: bytes,
    participant_id_fact: bytes, participant_user_id: bytes,
    participant_status: str, participant_left_at: str | None,
    user_status: str, created_at: str,
) -> CandidateProfile:
    """Create a pending profile only for the active participant represented by actor."""
    actor_id = _actor_id(actor)
    project_id = canonical_uuid_bytes(project_id)
    participant_id = canonical_uuid_bytes(project_participant_id)
    if (canonical_uuid_bytes(participant_project_id) != project_id
            or canonical_uuid_bytes(participant_id_fact) != participant_id):
        raise CommandError("NOT_FOUND", "ProjectParticipant does not belong to the requested Project")
    owner_id = canonical_uuid_bytes(participant_user_id)
    if participant_status != "ACTIVE" or participant_left_at is not None or user_status != "ACTIVE":
        raise CommandError("FORBIDDEN", "an active User and ProjectParticipant are required")
    if actor_id != owner_id:
        raise CommandError("FORBIDDEN", "only the authenticated ProjectParticipant owner can create this profile")
    return CandidateProfile(
        candidate_profile_id=canonical_uuid_bytes(candidate_profile_id),
        project_id=project_id, project_participant_id=participant_id,
        owner_user_id=owner_id, ownership_status=CandidateProfileOwnershipStatus.PENDING_CONFIRMATION,
        created_by_user_id=actor_id, created_at=_timestamp(created_at, "created_at"),
    )


def confirm_candidate_profile_ownership(
    profile: CandidateProfile, *, actor: ActorContext,
    participant_project_id: bytes, participant_id_fact: bytes,
    participant_user_id: bytes, participant_status: str,
    participant_left_at: str | None, user_status: str, confirmed_at: str,
) -> CandidateProfile:
    """Confirm the owner binding from a fresh trusted identity/membership read."""
    actor_id = _actor_id(actor)
    if not isinstance(profile, CandidateProfile):
        raise CommandError("INVALID_REQUEST", "CandidateProfile aggregate is required")
    if profile.ownership_status != CandidateProfileOwnershipStatus.PENDING_CONFIRMATION:
        raise CommandError("STATE_CONFLICT", "CandidateProfile ownership is not pending confirmation")
    if (canonical_uuid_bytes(participant_project_id) != profile.project_id
            or canonical_uuid_bytes(participant_id_fact) != profile.project_participant_id
            or canonical_uuid_bytes(participant_user_id) != profile.owner_user_id):
        raise CommandError("FORBIDDEN", "current ProjectParticipant ownership facts do not match the profile")
    if actor_id != profile.owner_user_id:
        raise CommandError("FORBIDDEN", "only the authenticated CandidateProfile owner can confirm ownership")
    if participant_status != "ACTIVE" or participant_left_at is not None or user_status != "ACTIVE":
        raise CommandError("FORBIDDEN", "ownership cannot be confirmed for an inactive User or ProjectParticipant")
    confirmed_at = _timestamp(confirmed_at, "confirmed_at")
    if confirmed_at < profile.created_at:
        raise CommandError("INVALID_REQUEST", "ownership confirmation cannot predate profile creation")
    return replace(profile, ownership_status=CandidateProfileOwnershipStatus.CONFIRMED,
                   ownership_confirmed_by_user_id=actor_id, ownership_confirmed_at=confirmed_at)


def require_confirmed_candidate_profile_owner(
    profile: CandidateProfile, *, actor: ActorContext,
    participant_project_id: bytes, participant_id_fact: bytes,
    participant_user_id: bytes, participant_status: str,
    participant_left_at: str | None, user_status: str,
) -> CandidateProfile:
    """Fail closed unless actor is the confirmed, currently active profile owner."""
    actor_id = _actor_id(actor)
    if not isinstance(profile, CandidateProfile):
        raise CommandError("INVALID_REQUEST", "CandidateProfile aggregate is required")
    if profile.ownership_status != CandidateProfileOwnershipStatus.CONFIRMED:
        raise CommandError("FORBIDDEN", "CandidateProfile ownership has not been confirmed")
    if (actor_id != profile.owner_user_id
            or canonical_uuid_bytes(participant_project_id) != profile.project_id
            or canonical_uuid_bytes(participant_id_fact) != profile.project_participant_id
            or canonical_uuid_bytes(participant_user_id) != profile.owner_user_id
            or participant_status != "ACTIVE" or participant_left_at is not None
            or user_status != "ACTIVE"):
        raise CommandError("FORBIDDEN", "actor is not the active confirmed CandidateProfile owner")
    return profile


# Backward-compatible import; persistence implementation lives in sqlite_candidate_profile.
from .sqlite_candidate_profile import SQLiteCandidateProfileRepository  # noqa: E402
