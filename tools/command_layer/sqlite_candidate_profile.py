"""SQLite persistence adapter for the CandidateProfile ownership aggregate."""
from __future__ import annotations

import sqlite3

from .core import ActorContext, CommandError, canonical_uuid_bytes
from .candidate_profile import (
    CandidateProfile, CandidateProfileOwnershipStatus,
    create_candidate_profile, confirm_candidate_profile_ownership,
)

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

