"""CandidateProfile ownership aggregate and SQLite reference persistence."""
from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from enum import Enum
import re
import sqlite3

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


class SQLiteCandidateProfileRepository:
    """SQLite CI adapter; use only inside the shared command transaction."""

    def __init__(self, unit_of_work):
        if not getattr(unit_of_work, "active", False):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        self._uow = unit_of_work

    def _one(self, sql, parameters=()):
        return self._uow.execute(sql, parameters).fetchone()

    def create_profile(self, *, actor: ActorContext, project_id: bytes,
                       project_participant_id: bytes, candidate_profile_id: bytes,
                       created_at: str) -> CandidateProfile:
        project_id = canonical_uuid_bytes(project_id)
        participant_id = canonical_uuid_bytes(project_participant_id)
        row = self._one(
            """SELECT pp.project_id,pp.project_participant_id,pp.user_id,
                      pp.status,pp.left_at,u.status
                 FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                WHERE pp.project_id=? AND pp.project_participant_id=?""",
            (project_id, participant_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "ProjectParticipant was not found")
        profile = create_candidate_profile(
            actor=actor, candidate_profile_id=candidate_profile_id,
            project_id=project_id, project_participant_id=participant_id,
            participant_project_id=row[0], participant_id_fact=row[1],
            participant_user_id=row[2], participant_status=row[3],
            participant_left_at=row[4], user_status=row[5], created_at=created_at,
        )
        try:
            self._uow.execute(
                """INSERT INTO candidate_profiles
                   (candidate_profile_id,project_id,project_participant_id,owner_user_id,
                    ownership_status,created_by_user_id,created_at,
                    ownership_confirmed_by_user_id,ownership_confirmed_at)
                   VALUES(?,?,?,?,'PENDING_CONFIRMATION',?,?,NULL,NULL)""",
                (profile.candidate_profile_id, profile.project_id, profile.project_participant_id,
                 profile.owner_user_id, profile.created_by_user_id, profile.created_at),
            )
        except sqlite3.IntegrityError as exc:
            raise CommandError("STATE_CONFLICT", "CandidateProfile already exists or ownership anchor changed") from exc
        return profile

    def get_profile(self, *, project_id: bytes, candidate_profile_id: bytes) -> CandidateProfile | None:
        row = self._one(
            """SELECT candidate_profile_id,project_id,project_participant_id,owner_user_id,
                      ownership_status,created_by_user_id,created_at,
                      ownership_confirmed_by_user_id,ownership_confirmed_at
                 FROM candidate_profiles WHERE project_id=? AND candidate_profile_id=?""",
            (canonical_uuid_bytes(project_id), canonical_uuid_bytes(candidate_profile_id)),
        )
        if row is None:
            return None
        return CandidateProfile(
            candidate_profile_id=row[0], project_id=row[1], project_participant_id=row[2],
            owner_user_id=row[3], ownership_status=CandidateProfileOwnershipStatus(row[4]),
            created_by_user_id=row[5], created_at=row[6],
            ownership_confirmed_by_user_id=row[7], ownership_confirmed_at=row[8],
        )

    def confirm_ownership(self, *, actor: ActorContext, project_id: bytes,
                          candidate_profile_id: bytes, ownership_confirmation_id: bytes,
                          confirmed_at: str) -> CandidateProfile:
        project_id = canonical_uuid_bytes(project_id)
        profile_id = canonical_uuid_bytes(candidate_profile_id)
        confirmation_id = canonical_uuid_bytes(ownership_confirmation_id)
        row = self._one(
            """SELECT cp.candidate_profile_id,cp.project_id,cp.project_participant_id,
                      cp.owner_user_id,cp.ownership_status,cp.created_by_user_id,cp.created_at,
                      cp.ownership_confirmed_by_user_id,cp.ownership_confirmed_at,
                      pp.project_id,pp.project_participant_id,pp.user_id,pp.status,pp.left_at,u.status
                 FROM candidate_profiles cp
                 JOIN project_participants pp
                   ON pp.project_id=cp.project_id
                  AND pp.project_participant_id=cp.project_participant_id
                  AND pp.user_id=cp.owner_user_id
                 JOIN users u ON u.user_id=pp.user_id
                WHERE cp.project_id=? AND cp.candidate_profile_id=?""",
            (project_id, profile_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "CandidateProfile or its ownership anchor was not found")
        profile = CandidateProfile(
            candidate_profile_id=row[0], project_id=row[1], project_participant_id=row[2],
            owner_user_id=row[3], ownership_status=CandidateProfileOwnershipStatus(row[4]),
            created_by_user_id=row[5], created_at=row[6],
            ownership_confirmed_by_user_id=row[7], ownership_confirmed_at=row[8],
        )
        confirmed = confirm_candidate_profile_ownership(
            profile, actor=actor, participant_project_id=row[9], participant_id_fact=row[10],
            participant_user_id=row[11], participant_status=row[12],
            participant_left_at=row[13], user_status=row[14], confirmed_at=confirmed_at,
        )
        try:
            self._uow.execute(
                """INSERT INTO candidate_profile_ownership_confirmations
                   (ownership_confirmation_id,project_id,candidate_profile_id,
                    project_participant_id,owner_user_id,confirmed_by_user_id,
                    confirmation_method,confirmed_at)
                   VALUES(?,?,?,?,?,?,'AUTHENTICATED_ACCOUNT_MATCH',?)""",
                (confirmation_id, confirmed.project_id, confirmed.candidate_profile_id,
                 confirmed.project_participant_id, confirmed.owner_user_id,
                 confirmed.ownership_confirmed_by_user_id, confirmed.ownership_confirmed_at),
            )
            updated = self._uow.execute(
                """UPDATE candidate_profiles SET ownership_status='CONFIRMED',
                          ownership_confirmed_by_user_id=?,ownership_confirmed_at=?
                    WHERE project_id=? AND candidate_profile_id=?
                      AND ownership_status='PENDING_CONFIRMATION'""",
                (confirmed.ownership_confirmed_by_user_id, confirmed.ownership_confirmed_at,
                 confirmed.project_id, confirmed.candidate_profile_id),
            )
            if updated.rowcount != 1:
                raise CommandError("STATE_CONFLICT", "CandidateProfile ownership changed concurrently")
        except sqlite3.IntegrityError as exc:
            raise CommandError("STATE_CONFLICT", "CandidateProfile ownership confirmation conflicted") from exc
        return confirmed
