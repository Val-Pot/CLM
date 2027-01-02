"""Concrete SQLite domain repository adapters for the CI reference.

These adapters implement the domain ports over the existing transaction and
read-only session contracts. They are CI/reference adapters only: SQLite locking
is not a production concurrency guarantee and no MySQL behavior is implied.
"""
from __future__ import annotations

from collections.abc import Mapping
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import json
import re
from pathlib import Path
from typing import Any

from .core import ActorContext, AuthorizationFacts, DelegationFacts
from .role_permissions import ApprovedRolePermissionResolver, RoleAssignment

from .domain_ports import (
    ProjectRepository, ProjectDecisionRepository, ProjectDecisionReadRepository,
    MembershipRepository, ContributionInputRepository,
    EvidenceRepository, MeasurementRepository, MeasurementReadRepository,
    ReviewRepository, AgreementRepository, WorkRepository, WorkReadRepository,
    ContributionRepository, ValuationRepository, LedgerRepository,
    ProjectIncomeRepository, ProjectIncomeReadRepository,
    CompensationRepository, CompensationReadRepository,
    SettlementRepository, SettlementReadRepository,
    AuditRepository, AuthorizationRepository, LockRepository, OnboardingRepository, ProjectAccessRepository,
    MatchingAggregateRepository,
    WriteRepositoryBundle, ReadRepositoryBundle, RepositoryBundleFactory, OnboardingReadRepository,
)
from .persistence import UnitOfWork, ReadOnlySession
from .sqlite_contract_economics import SQLiteContractEconomicsRepository
from .core import CommandError
from .sqlite_authorization_repository import SQLiteAuthorizationRepository, SQLiteDelegationRepository
from .candidate_profile import SQLiteCandidateProfileRepository
from .candidate_profile_version_repository import SQLiteCandidateProfileVersionRepository
from .matching_aggregates import (
    RoleTemplatePropertySnapshot, RoleTemplateVersion, RequirementSourceMarker,
    ProjectRequirementSet, RequirementItem, RequirementVersion,
    requirement_from_snapshot, _id, _timestamp,
)
from .participant_matching import (
    ComparisonOperator, EvidencePolicy, PropertyCardinality, PropertyValueType,
    RequirementLevel, TypedPropertyDefinition, TypedPropertyRequirement,
)


class _WriteBase:
    def __init__(self, uow: UnitOfWork):
        # Depend on the UnitOfWork port, not the concrete SQLite wrapper. Test
        # harnesses and alternate transaction owners may implement the same
        # active/execute contract while retaining identical transaction scope.
        if not getattr(uow, "active", False) or not callable(getattr(uow, "execute", None)):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        self._uow = uow

    def _one(self, sql: str, params=()):
        return self._uow.execute(sql, params).fetchone()

    def _all(self, sql: str, params=()):
        return self._uow.execute(sql, params).fetchall()

    def _write(self, sql: str, params=()):
        return self._uow.execute(sql, params)


class _ReadBase:
    def __init__(self, session: ReadOnlySession):
        if not isinstance(session, ReadOnlySession) or not session.active:
            raise CommandError("STATE_CONFLICT", "active read-only session is required")
        self._session = session

    def _one(self, sql: str, params=()):
        return self._session.fetch_one(sql, params)

    def _all(self, sql: str, params=()):
        return self._session.fetch_all(sql, params)


class SQLiteProjectRepository(_WriteBase, ProjectRepository):
    def get_workspace_id(self, project_id: bytes) -> bytes:
        row = self._one("SELECT workspace_id FROM projects WHERE project_id=?", (project_id,))
        if row is None:
            raise CommandError("NOT_FOUND", "Project was not found")
        return row[0]

    def get_project(self, project_id: bytes) -> Any:
        return self._one(
            "SELECT project_id,workspace_id,name,status,created_at FROM projects WHERE project_id=?",
            (project_id,),
        )

    def get_status(self, project_id: bytes) -> str | None:
        row = self._one(
            "SELECT status FROM projects WHERE project_id=?",
            (project_id,),
        )
        return None if row is None else row[0]

    def append_status_transition(self, record: Any) -> None:
        """Atomically move the Project status and append its immutable history row."""
        cursor = self._write(
            """UPDATE projects SET status=?
               WHERE project_id=? AND status=?""",
            (record["to_status"], record["project_id"], record["from_status"]),
        )
        if cursor.rowcount != 1:
            raise CommandError("STATE_CONFLICT", "project status changed before lifecycle transition")
        self._write(
            """INSERT INTO project_status_transitions
               (project_status_transition_id,project_id,from_status,to_status,
                changed_by_user_id,changed_at,reason)
               VALUES(?,?,?,?,?,?,?)""",
            (record["id"], record["project_id"], record["from_status"],
             record["to_status"], record["changed_by_user_id"],
             record["changed_at"], record["reason"]),
        )


class SQLiteProjectDecisionRepository(_WriteBase, ProjectDecisionRepository):
    def get_active_participant(self, project_id: bytes, user_id: bytes) -> Any:
        return self._one(
            """SELECT project_participant_id FROM project_participants
               WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (project_id, user_id),
        )

    def get_active_participant_in_project(self, participant_id: bytes) -> Any:
        return self._one(
            """SELECT project_id FROM project_participants
               WHERE project_participant_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (participant_id,),
        )

    def list_project_decisions(self, project_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT pd.project_decision_id,pd.title,pd.decision_text,pd.rationale,
                      pd.recorded_by_user_id,pd.recorded_at,pd.status,pd.supersedes_decision_id,
                      previous.project_id,previous.project_decision_id
               FROM project_decisions pd
               LEFT JOIN project_decisions previous
                 ON previous.project_decision_id=pd.supersedes_decision_id
               WHERE pd.project_id=?
               ORDER BY pd.recorded_at,pd.project_decision_id""",
            (project_id,),
        ))

    def list_decision_participants(self, project_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT pdp.project_decision_id,pdp.project_decision_participant_id,
                      pdp.project_participant_id,pdp.participation_role,
                      pdp.acknowledgement_status,pdp.acknowledged_at,
                      pp.project_id,pp.project_participant_id
               FROM project_decision_participants pdp
               JOIN project_decisions pd ON pd.project_decision_id=pdp.project_decision_id
               LEFT JOIN project_participants pp
                 ON pp.project_id=pdp.project_id
                AND pp.project_participant_id=pdp.project_participant_id
               WHERE pd.project_id=?
               ORDER BY pdp.project_decision_id,pdp.project_decision_participant_id""",
            (project_id,),
        ))

    def get_decision_in_project(self, project_id: bytes, decision_id: bytes) -> Any:
        return self._one(
            """SELECT project_id,status,supersedes_decision_id
               FROM project_decisions WHERE project_id=? AND project_decision_id=?""",
            (project_id, decision_id),
        )

    def decision_id_exists(self, decision_id: bytes) -> bool:
        return self._one(
            "SELECT 1 FROM project_decisions WHERE project_decision_id=? LIMIT 1",
            (decision_id,),
        ) is not None

    def get_decision_participant_for_response(self, project_id: bytes, participant_row_id: bytes) -> Any:
        return self._one(
            """SELECT pdp.project_id,pdp.project_decision_id,pdp.project_participant_id,
                      pp.user_id,pp.status,pp.left_at,pdp.acknowledgement_status,
                      pdp.acknowledged_at
               FROM project_decision_participants pdp
               JOIN project_decisions pd
                 ON pd.project_id=pdp.project_id
                AND pd.project_decision_id=pdp.project_decision_id
               JOIN project_participants pp
                 ON pp.project_id=pdp.project_id
                AND pp.project_participant_id=pdp.project_participant_id
               WHERE pdp.project_id=? AND pdp.project_decision_participant_id=?""",
            (project_id, participant_row_id),
        )

    def has_successor(self, project_id: bytes, predecessor_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM project_decisions
               WHERE project_id=? AND supersedes_decision_id=? LIMIT 1""",
            (project_id, predecessor_id),
        ) is not None

    def list_active_participant_ids(self, project_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT project_participant_id FROM project_participants
               WHERE project_id=? AND status='ACTIVE' AND left_at IS NULL
               ORDER BY project_participant_id""",
            (project_id,),
        ))

    def update_acknowledgement(self, project_id: bytes, participant_row_id: bytes,
                               outcome: str, comment: str | None, occurred_at: str) -> int:
        cursor = self._write(
            """UPDATE project_decision_participants
               SET acknowledgement_status=?,
                   acknowledged_at=COALESCE(acknowledged_at,?),
                   comment=?
               WHERE project_id=? AND project_decision_participant_id=?
                 AND acknowledgement_status<>'NOT_REQUIRED'""",
            (outcome, occurred_at, comment, project_id, participant_row_id),
        )
        return cursor.rowcount

    def get_latest_response_event(self, project_id: bytes, participant_row_id: bytes) -> Any:
        return self._one(
            """SELECT response_id,project_decision_id,project_decision_participant_id,project_id
               FROM project_decision_participant_responses
               WHERE project_id=? AND project_decision_participant_id=?
               ORDER BY occurred_at DESC,response_id DESC LIMIT 1""",
            (project_id, participant_row_id),
        )

    def append_response_event(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_decision_participant_responses
               (response_id,project_id,project_decision_id,project_decision_participant_id,
                outcome,comment,responded_by_user_id,occurred_at,supersedes_response_id)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (record["id"],record["project_id"],record["decision_id"],
             record["participant_row_id"],record["outcome"],record.get("comment"),
             record["responded_by_user_id"],record["occurred_at"],
             record.get("supersedes_response_id")),
        )

    def list_response_history(self, project_id: bytes, participant_row_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT response_id,outcome,comment,responded_by_user_id,occurred_at,supersedes_response_id
               FROM project_decision_participant_responses
               WHERE project_id=? AND project_decision_participant_id=?
               ORDER BY occurred_at,response_id""",
            (project_id, participant_row_id),
        ))

    def create_successor_decision(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',?)""",
            (record["id"], record["project_id"], record["title"],
             record["decision_text"], record.get("rationale"),
             record["recorded_by_user_id"], record["recorded_at"],
             record["supersedes_decision_id"]),
        )

    def mark_decision_superseded(self, project_id: bytes, decision_id: bytes) -> int:
        cursor = self._write(
            """UPDATE project_decisions SET status='SUPERSEDED'
               WHERE project_id=? AND project_decision_id=? AND status='RECORDED'""",
            (project_id, decision_id),
        )
        return cursor.rowcount

    def create_decision(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_decisions
               (project_decision_id,project_id,title,decision_text,rationale,
                recorded_by_user_id,recorded_at,status,supersedes_decision_id)
               VALUES(?,?,?,?,?,?,?,'RECORDED',NULL)""",
            (record["id"],record["project_id"],record["title"],record["decision_text"],
             record.get("rationale"),record["recorded_by_user_id"],record["recorded_at"]),
        )

    def create_decision_participant(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_decision_participants
               (project_decision_participant_id,project_id,project_decision_id,
                project_participant_id,participation_role,acknowledgement_status,
                acknowledged_at,comment)
               VALUES(?,?,?,?,?,'PENDING',NULL,NULL)""",
            (record["id"],record["project_id"],record["decision_id"],
             record["participant_id"],record["participation_role"]),
        )


class SQLiteReadProjectDecisionRepository(_ReadBase, ProjectDecisionReadRepository):
    get_active_participant = SQLiteProjectDecisionRepository.get_active_participant
    get_active_participant_in_project = SQLiteProjectDecisionRepository.get_active_participant_in_project
    list_project_decisions = SQLiteProjectDecisionRepository.list_project_decisions
    list_decision_participants = SQLiteProjectDecisionRepository.list_decision_participants
    list_response_history = SQLiteProjectDecisionRepository.list_response_history


class SQLiteMembershipRepository(_WriteBase, MembershipRepository):
    def get_query_membership_facts(self, project_id: bytes, user_id: bytes) -> Any:
        return self._one(
            """SELECT u.status,pp.status,pp.user_id,pp.project_id,pp.project_participant_id
                 FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                WHERE pp.project_id=? AND pp.user_id=? AND pp.status='ACTIVE'
                  AND pp.left_at IS NULL""",
            (project_id, user_id),
        )

    def list_active_project_roles(self, participant_id: bytes, now: str) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT pr.code FROM project_role_assignments pra
                 JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                WHERE pra.project_participant_id=?
                  AND pra.valid_from<=? AND (pra.valid_to IS NULL OR pra.valid_to>?)
                ORDER BY pr.code""",
            (participant_id, now, now),
        ))

    def get_active_participant(self, project_id: bytes, user_id: bytes) -> Any:
        return self._one(
            """SELECT project_participant_id,project_id,user_id,status,joined_at,left_at
               FROM project_participants WHERE project_id=? AND user_id=?
                 AND status='ACTIVE' AND left_at IS NULL
               ORDER BY joined_at DESC LIMIT 1""", (project_id, user_id),
        )

    def get_participant(self, project_id: bytes, participant_id: bytes) -> Any:
        return self._one(
            """SELECT project_participant_id,project_id,user_id,status,joined_at,left_at
               FROM project_participants WHERE project_id=? AND project_participant_id=?""",
            (project_id, participant_id),
        )

    def is_active_member(self, project_id: bytes, participant_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM project_participants WHERE project_id=?
               AND project_participant_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (project_id, participant_id),
        ) is not None


class SQLiteContributionInputRepository(_WriteBase, ContributionInputRepository):
    def get_contract_input(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT project_participant_id,status,contribution_type_id,agreement_contribution_rule_id
               FROM contribution_inputs WHERE project_id=? AND contribution_input_id=?""",
            (project_id, input_id),
        )

    def set_contract_input_rule(self, project_id: bytes, input_id: bytes, rule_id: bytes) -> int:
        return self._write(
            """UPDATE contribution_inputs SET agreement_contribution_rule_id=?
               WHERE project_id=? AND contribution_input_id=? AND agreement_contribution_rule_id IS NULL""",
            (rule_id, project_id, input_id),
        )

    def set_contract_input_status(self, project_id: bytes, input_id: bytes, status: str) -> int:
        return self._write(
            "UPDATE contribution_inputs SET status=? WHERE project_id=? AND contribution_input_id=?",
            (status, project_id, input_id),
        )

    def get_own_input_owner(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT pp.user_id,pp.status,pp.left_at
               FROM contribution_inputs ci
               JOIN project_participants pp
                 ON pp.project_id=ci.project_id
                AND pp.project_participant_id=ci.project_participant_id
               WHERE ci.project_id=? AND ci.contribution_input_id=?""",
            (project_id, input_id),
        )

    def list_current_rule_assignments(self, project_id: bytes, input_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT a.contribution_input_rule_assignment_id
               FROM contribution_input_rule_assignments a
               WHERE a.project_id=? AND a.contribution_input_id=?
                 AND NOT EXISTS (
                   SELECT 1 FROM contribution_input_rule_assignments successor
                   WHERE successor.supersedes_assignment_id=a.contribution_input_rule_assignment_id
                 )""",
            (project_id, input_id),
        ))

    def get_rule_assignment_context(self, project_id: bytes, input_id: bytes, rule_id: bytes) -> Any:
        return self._one(
            """SELECT i.project_id,i.contribution_type_id,i.submitted_at,i.status,
                      r.contribution_type_id,av.status,av.valid_from,av.valid_to,
                      a.project_id,a.status
               FROM contribution_inputs i
               JOIN agreement_contribution_rules r
                 ON r.agreement_contribution_rule_id=?
               JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
               JOIN agreements a ON a.agreement_id=av.agreement_id
               WHERE i.project_id=? AND i.contribution_input_id=?""",
            (rule_id, project_id, input_id),
        )

    def get_profile_code_at_submission(self, project_id: bytes, input_id: bytes, submitted_at: str) -> Any:
        return self._one(
            """SELECT ppv.profile_code
               FROM contribution_input_profile_assignments pia
               JOIN project_process_profile_versions ppv
                 ON ppv.project_process_profile_version_id=pia.project_process_profile_version_id
               WHERE pia.project_id=? AND pia.contribution_input_id=?
                 AND pia.valid_from<=? AND (pia.valid_to IS NULL OR pia.valid_to>?)
               ORDER BY pia.valid_from DESC LIMIT 1""",
            (project_id, input_id, submitted_at, submitted_at),
        )

    def get_rule_assignment_flags(self, rule_id: bytes) -> Any:
        return self._one(
            """SELECT measurement_required,valuation_required
               FROM agreement_contribution_rules WHERE agreement_contribution_rule_id=?""",
            (rule_id,),
        )

    def has_rule_assignment_downstream(self, input_id: bytes) -> bool:
        row = self._one(
            """SELECT
               EXISTS(SELECT 1 FROM measurement_records WHERE contribution_input_id=?)
               OR EXISTS(SELECT 1 FROM verification_records WHERE contribution_input_id=?)
               OR EXISTS(SELECT 1 FROM acceptances WHERE contribution_input_id=?)
               OR EXISTS(SELECT 1 FROM contribution_sources WHERE contribution_input_id=?)""",
            (input_id, input_id, input_id, input_id),
        )
        return bool(row and row[0])

    def create_rule_assignment(self, record: Any) -> None:
        self._write(
            """INSERT INTO contribution_input_rule_assignments
               (contribution_input_rule_assignment_id,project_id,contribution_input_id,
                agreement_contribution_rule_id,supersedes_assignment_id,assigned_by_user_id,
                assigned_at,reason)
               VALUES(?,?,?,?,?,?,?,?)""",
            (record["id"], record["project_id"], record["input_id"], record["rule_id"],
             record.get("supersedes_id"), record["assigned_by_user_id"],
             record["assigned_at"], record["reason"]),
        )

    def get_active_contribution_type(self, contribution_type_id: bytes) -> Any:
        return self._one("SELECT contribution_type_id FROM contribution_types WHERE contribution_type_id=? AND status='ACTIVE'", (contribution_type_id,))

    def get_effective_process_profile_version(self, project_id: bytes, at: str) -> Any:
        return self._one("""SELECT project_process_profile_version_id
            FROM project_process_profile_versions WHERE project_id=? AND valid_from<=?
            ORDER BY valid_from DESC, version_no DESC LIMIT 1""", (project_id, at))

    def get_value_role_and_unit_code(self, value_role: str, dimension_code: str) -> Any:
        return self._one("""SELECT vr.dimension_kind,uc.dimension_kind,uc.is_currency
            FROM value_roles vr CROSS JOIN unit_codes uc
            WHERE vr.value_role=? AND uc.unit_code=?""", (value_role, dimension_code))

    def create_input(self, record: Any) -> None:
        self._write(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,
                agreement_contribution_rule_id,contribution_type_id,input_kind,
                description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,NULL,?,?,?,?,?,?,'SUBMITTED',?)""",
            (record["id"], record["project_id"], record["participant_id"],
             record["type_id"], record["input_kind"], record.get("description"),
             record.get("occurred_at"), record["submitted_at"],
             record["submitted_by_user_id"], record["parameters_json"]),
        )

    def add_input_values(self, input_id: bytes, values: tuple[Any, ...]) -> None:
        self._uow.executemany(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
               VALUES(?,?,?,?,?,?)""",
            tuple((v["id"], input_id, v["value"], v.get("unit"),
                   v["value_role"], v.get("currency_code")) for v in values),
        )

    def assign_process_profile(self, assignment: Any) -> None:
        self._write(
            """INSERT INTO contribution_input_profile_assignments
               (contribution_input_profile_assignment_id,project_id,contribution_input_id,
                project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason)
               VALUES(?,?,?,?,?,NULL,?,?)""",
            (assignment["id"], assignment["project_id"], assignment["input_id"],
             assignment["profile_version_id"], assignment["valid_from"],
             assignment["assigned_by_user_id"], assignment["reason"]),
        )

    def create_process_profile_version(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,specification_revision,
                profile_config_json,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (record["id"],record["project_id"],record["version_no"],record["profile_code"],
             record["specification_revision"],record["profile_config_json"],record["valid_from"],
             record["created_by_user_id"],record["created_at"],record["reason"]),
        )

    def list_process_profile_versions(self, project_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT project_process_profile_version_id,version_no,profile_code,specification_revision,
                      profile_config_json,valid_from,created_by_user_id,created_at,reason
                 FROM project_process_profile_versions WHERE project_id=? ORDER BY version_no DESC""",
            (project_id,),
        ))

    def list_process_profile_assignments(self, project_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT contribution_input_profile_assignment_id,contribution_input_id,
                      project_process_profile_version_id,valid_from,valid_to,
                      assigned_by_user_id,reason
                 FROM contribution_input_profile_assignments
                WHERE project_id=? ORDER BY contribution_input_id,valid_from""",
            (project_id,),
        ))

    def get_process_profile_version(self, project_id: bytes, version_id: bytes) -> Any:
        return self._one(
            """SELECT project_process_profile_version_id,version_no,profile_code,valid_from
                 FROM project_process_profile_versions WHERE project_id=? AND project_process_profile_version_id=?""",
            (project_id,version_id),
        )

    def get_current_process_profile_assignment(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT contribution_input_profile_assignment_id,project_process_profile_version_id,valid_from
                 FROM contribution_input_profile_assignments
                WHERE project_id=? AND contribution_input_id=? AND valid_to IS NULL
                ORDER BY valid_from DESC LIMIT 1""", (project_id,input_id),
        )

    def reassign_process_profile(self, project_id: bytes, input_id: bytes, assignment_id: bytes,
                                 version_id: bytes, actor_user_id: bytes, at: str, reason: str) -> None:
        changed = self._write(
            """UPDATE contribution_input_profile_assignments SET valid_to=?
                WHERE project_id=? AND contribution_input_id=? AND valid_to IS NULL""",
            (at,project_id,input_id),
        )
        if changed.rowcount != 1:
            raise CommandError("STATE_CONFLICT", "exactly one current profile assignment is required")
        self.assign_process_profile({
            "id":assignment_id,"project_id":project_id,"input_id":input_id,
            "profile_version_id":version_id,"valid_from":at,
            "assigned_by_user_id":actor_user_id,"reason":reason,
        })

    def get_input_in_project(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT contribution_input_id,project_id,project_participant_id,
                      contribution_type_id,input_kind,description,occurred_at,
                      submitted_at,submitted_by_user_id,status,parameters_json
               FROM contribution_inputs WHERE project_id=? AND contribution_input_id=?""",
            (project_id, input_id),
        )

    def list_own_inputs(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
        return tuple(self._all(
            """SELECT i.contribution_input_id,i.project_participant_id,i.contribution_type_id,
                      i.input_kind,i.description,i.occurred_at,i.submitted_at,i.submitted_by_user_id,i.status,
                      pp.project_id,pp.project_participant_id
               FROM contribution_inputs i
               LEFT JOIN project_participants pp
                 ON pp.project_participant_id=i.project_participant_id
               WHERE i.project_id=? AND i.project_participant_id=?
               ORDER BY submitted_at,contribution_input_id""", (project_id, participant_id),
        ))

    def list_project_inputs(self, project_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
        return tuple(self._all(
            """SELECT i.contribution_input_id,i.project_participant_id,i.contribution_type_id,
                      i.input_kind,i.description,i.occurred_at,i.submitted_at,i.submitted_by_user_id,i.status,
                      pp.project_id,pp.project_participant_id
               FROM contribution_inputs i
               LEFT JOIN project_participants pp
                 ON pp.project_participant_id=i.project_participant_id
               WHERE i.project_id=?
               ORDER BY submitted_at,contribution_input_id""", (project_id,),
        ))

    def list_input_values(self, input_ids: tuple[bytes, ...]) -> tuple[Any, ...]:
        if not input_ids:
            return ()
        marks = ",".join("?" for _ in input_ids)
        return tuple(self._all(
            f"""SELECT contribution_input_value_id,contribution_input_id,
                       value,unit,value_role,currency_code
                FROM contribution_input_values
                WHERE contribution_input_id IN ({marks})
                ORDER BY contribution_input_id,contribution_input_value_id""",
            input_ids,
        ))


class SQLiteMatchingSessionRepository(_WriteBase):
    """SQLite persistence for version-pinned Matching Session lifecycle state."""

    def get_project_user_status(self, project_id: bytes, user_id: bytes):
        return self._one(
            """SELECT p.status,u.status FROM projects p CROSS JOIN users u
                WHERE p.project_id=? AND u.user_id=?""",
            (project_id, user_id),
        )

    def get_candidate_pin(self, project_id: bytes, candidate_profile_version_id: bytes):
        return self._one(
            """SELECT candidate_profile_id,project_participant_id,owner_user_id,status
                 FROM candidate_profile_versions
                WHERE project_id=? AND candidate_profile_version_id=?""",
            (project_id, candidate_profile_version_id),
        )

    def get_candidate_owner(self, project_id: bytes, candidate_profile_id: bytes,
                            participant_id: bytes, owner_user_id: bytes):
        return self._one(
            """SELECT cp.ownership_status,pp.user_id,pp.status,pp.left_at,u.status
                 FROM candidate_profiles cp
                 JOIN project_participants pp
                   ON pp.project_id=cp.project_id AND pp.project_participant_id=cp.project_participant_id
                  AND pp.user_id=cp.owner_user_id
                 JOIN users u ON u.user_id=pp.user_id
                WHERE cp.project_id=? AND cp.candidate_profile_id=?
                  AND cp.project_participant_id=? AND cp.owner_user_id=?""",
            (project_id, candidate_profile_id, participant_id, owner_user_id),
        )

    def get_declaration_source(self, project_id: bytes, participant_id: bytes,
                               input_id: bytes, input_value_id: bytes):
        return self._one(
            """SELECT v.value,COALESCE(v.unit,v.currency_code)
                 FROM contribution_input_values v
                 JOIN contribution_inputs i ON i.contribution_input_id=v.contribution_input_id
                WHERE i.project_id=? AND i.project_participant_id=?
                  AND v.contribution_input_id=? AND v.contribution_input_value_id=?""",
            (project_id, participant_id, input_id, input_value_id),
        )

    def is_current_candidate_input(self, project_id: bytes, participant_id: bytes,
                                   input_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM contribution_inputs i
                JOIN project_participants pp
                  ON pp.project_id=i.project_id AND pp.project_participant_id=i.project_participant_id
                JOIN users u ON u.user_id=pp.user_id
               WHERE i.contribution_input_id=? AND i.project_id=? AND i.project_participant_id=?
                 AND i.status NOT IN ('CANCELLED','REJECTED','WITHDRAWN','VOID')
                 AND pp.status='ACTIVE' AND pp.left_at IS NULL AND u.status='ACTIVE'""",
            (input_id, project_id, participant_id),
        ) is not None

    def get_measurement_source(self, project_id: bytes, measurement_id: bytes):
        return self._one(
            """SELECT m.status,m.project_id,m.contribution_input_id,m.method_version_id,
                      m.measured_value,m.unit
                 FROM measurement_records m
                WHERE m.project_id=? AND m.measurement_record_id=?""",
            (project_id, measurement_id),
        )

    def has_supporting_evidence(self, project_id: bytes, input_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM contribution_input_evidence
                WHERE project_id=? AND contribution_input_id=? LIMIT 1""",
            (project_id, input_id),
        ) is not None

    def list_current_verification_results(self, input_id: bytes):
        return tuple(self._all(
            """SELECT result FROM verification_records
                WHERE contribution_input_id=? AND record_status='CURRENT'""",
            (input_id,),
        ))

    def begin_session_creation(self) -> None:
        self._write("SAVEPOINT matching_session_application_create")

    def insert_provisional_session(self, record: Mapping[str, Any]) -> None:
        try:
            self._write(
                """INSERT INTO matching_sessions
                   (matching_session_id,project_id,requirements_version_id,
                    candidate_profile_version_id,role_template_version_id,status,
                    blocked_evidence_properties_json,contractual_decisions_json,
                    created_by_user_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,'BLOCKED_EVIDENCE','[]','{}',?,?,?)""",
                (record["session_id"], record["project_id"], record["requirements_version_id"],
                 record["candidate_profile_version_id"], record["role_template_version_id"],
                 record["created_by_user_id"], record["created_at"], record["updated_at"]),
            )
        except sqlite3.IntegrityError as exc:
            raise CommandError(
                "STATE_CONFLICT",
                "Matching Session creation conflicted with current version pins or uniqueness",
            ) from exc

    def set_blocked_evidence(self, project_id: bytes, session_id: bytes,
                             properties: tuple[str, ...]) -> None:
        self._write(
            """UPDATE matching_sessions SET blocked_evidence_properties_json=?
                WHERE project_id=? AND matching_session_id=? AND status='BLOCKED_EVIDENCE'""",
            (json.dumps(properties, separators=(",", ":")), project_id, session_id),
        )

    def activate_provisional_session(self, project_id: bytes, session_id: bytes,
                                     updated_at: str) -> int:
        cursor = self._write(
            """UPDATE matching_sessions
                  SET status='ACTIVE',blocked_evidence_properties_json='[]',updated_at=?
                WHERE project_id=? AND matching_session_id=? AND status='BLOCKED_EVIDENCE'""",
            (updated_at, project_id, session_id),
        )
        return cursor.rowcount

    def rollback_session_creation(self) -> None:
        self._write("ROLLBACK TO SAVEPOINT matching_session_application_create")

    def release_session_creation(self) -> None:
        self._write("RELEASE SAVEPOINT matching_session_application_create")

    def create_session(self, record: Mapping[str, Any]) -> None:
        self._write(
            """INSERT INTO matching_sessions
               (matching_session_id,project_id,requirements_version_id,
                candidate_profile_version_id,role_template_version_id,status,
                blocked_evidence_properties_json,contractual_decisions_json,
                created_by_user_id,created_at,updated_at,completed_at,cancelled_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (record["session_id"], record["project_id"], record["requirements_version_id"],
             record["candidate_profile_version_id"], record["role_template_version_id"],
             record["status"], json.dumps(record.get("blocked_evidence_properties", ()),
                                          separators=(",", ":"), ensure_ascii=False),
             json.dumps(record.get("contractual_decisions", {}), sort_keys=True,
                        separators=(",", ":"), ensure_ascii=False),
             record["created_by_user_id"], record["created_at"], record["updated_at"],
             record.get("completed_at"), record.get("cancelled_at")),
        )

    def create_successor_session(self, record: Mapping[str, Any]) -> None:
        """Create one linked successor; SQLite enforces predecessor and owner scope."""
        if record.get("supersedes_session_id") is None:
            raise CommandError("INVALID_REQUEST", "supersedes_session_id is required")
        self._write(
            """INSERT INTO matching_sessions
               (matching_session_id,project_id,requirements_version_id,
                candidate_profile_version_id,role_template_version_id,status,
                blocked_evidence_properties_json,contractual_decisions_json,
                created_by_user_id,created_at,updated_at,completed_at,cancelled_at,
                supersedes_session_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (record["session_id"], record["project_id"], record["requirements_version_id"],
             record["candidate_profile_version_id"], record["role_template_version_id"],
             record["status"], json.dumps(record.get("blocked_evidence_properties", ()),
                                          separators=(",", ":"), ensure_ascii=False),
             json.dumps(record.get("contractual_decisions", {}), sort_keys=True,
                        separators=(",", ":"), ensure_ascii=False),
             record["created_by_user_id"], record["created_at"], record["updated_at"],
             record.get("completed_at"), record.get("cancelled_at"),
             record["supersedes_session_id"]),
        )

    def mark_session_stale(
        self, *, project_id: bytes, session_id: bytes,
        source_type: str, source_id: bytes, updated_at: str,
    ) -> bool:
        """Optimistically mark an active session stale and append its event atomically."""
        allowed = {
            "CONTRIBUTION_INPUT", "CONTRIBUTION_INPUT_VALUE", "MEASUREMENT_RECORD",
            "EVIDENCE_ATTACHMENT", "VERIFICATION_RECORD",
        }
        if source_type not in allowed or not isinstance(source_id, bytes) or len(source_id) != 16:
            raise CommandError("INVALID_REQUEST", "a supported exact Matching source reference is required")
        cursor = self._write(
            """UPDATE matching_sessions
                  SET status='STALE',stale_source_type=?,stale_source_id=?,updated_at=?
                WHERE project_id=? AND matching_session_id=? AND status='ACTIVE'""",
            (source_type, source_id, updated_at, project_id, session_id),
        )
        return cursor.rowcount == 1

    def list_session_events(self, project_id: bytes, session_id: bytes):
        return tuple(self._all(
            """SELECT matching_session_event_id,event_type,source_type,source_id,details_json,created_at
                 FROM matching_session_events
                WHERE project_id=? AND matching_session_id=?
                ORDER BY sequence_no""",
            (project_id, session_id),
        ))

    def evaluate_and_append_snapshot(
        self, *, project_id: bytes, session_id: bytes, evaluation_id: bytes,
        evaluated_by_user_id: bytes, evaluated_at: str,
    ) -> Mapping[str, Any]:
        """Resolve pinned SQLite facts, run the typed evaluator, and append one immutable snapshot.

        This is a repository operation, not an authorization boundary. It must only
        be called from a future CommandDispatcher handler after the canonical ACL
        resolver has authorized the actor and candidate/source visibility.
        """
        from .participant_matching import (
            ComparisonOperator, EvidencePolicy, EvidenceState, PropertyCardinality,
            PropertyMatch, PropertyMatchStatus, PropertyValueType, RequirementLevel,
            TypedCandidateProperty, TypedPropertyDefinition, TypedPropertyRequirement,
            ValueState, evaluate_typed_property,
        )

        identifiers = (project_id, session_id, evaluation_id, evaluated_by_user_id)
        if any(not isinstance(value, bytes) or len(value) != 16 for value in identifiers):
            raise CommandError("INVALID_REQUEST", "Matching evaluation identifiers must be 16-byte IDs")
        session = self._one(
            """SELECT s.status,s.requirements_version_id,s.candidate_profile_version_id,
                      s.role_template_version_id,s.created_at,rv.role_template_version_id,
                      cpv.project_participant_id
                 FROM matching_sessions s
                 JOIN requirement_versions rv
                   ON rv.project_id=s.project_id
                  AND rv.requirement_version_id=s.requirements_version_id
                  AND rv.status='PUBLISHED'
                 JOIN candidate_profile_versions cpv
                   ON cpv.project_id=s.project_id
                  AND cpv.candidate_profile_version_id=s.candidate_profile_version_id
                  AND cpv.status='PUBLISHED'
                WHERE s.project_id=? AND s.matching_session_id=?""",
            (project_id, session_id),
        )
        if session is None:
            raise CommandError("NOT_FOUND", "Matching Session or its published version pins were not found")
        if session[0] not in {"BLOCKED_EVIDENCE", "ACTIVE"}:
            raise CommandError("STATE_CONFLICT", "only a live Matching Session can be evaluated")
        if session[3] != session[5]:
            raise CommandError("DOMAIN_INVARIANT", "Matching Session role pin differs from its RequirementVersion")
        actor = self._one(
            "SELECT status FROM users WHERE user_id=?",
            (evaluated_by_user_id,),
        )
        if actor is None or actor[0] != "ACTIVE":
            raise CommandError("FORBIDDEN", "an active registered User is required to record an evaluation")

        rows = self._all(
            """SELECT ri.property_definition_version_id,ri.requirement_level,
                      ri.comparison_operator,ri.accepted_value_json,ri.evidence_policy,
                      ri.negotiable,ri.applicability_state,
                      pd.property_code,pv.value_type,pv.cardinality,pv.unit_code,
                      pv.enum_values_json,pv.allow_empty_collection,
                      pv.candidate_declaration_allowed,pv.input_value_allowed,
                      pv.display_name,pv.description,pv.semantic_meaning,
                      cv.value_state,cv.value_json,cv.provenance
                 FROM requirement_items ri
                 JOIN property_definition_versions pv
                   ON pv.property_definition_version_id=ri.property_definition_version_id
                  AND pv.status='PUBLISHED'
                 JOIN property_definitions pd
                   ON pd.property_definition_id=pv.property_definition_id
                 LEFT JOIN candidate_profile_values cv
                   ON cv.project_id=ri.project_id
                  AND cv.candidate_profile_version_id=?
                  AND cv.property_definition_version_id=ri.property_definition_version_id
                WHERE ri.project_id=? AND ri.requirement_version_id=?
                ORDER BY pd.property_code""",
            (session[2], project_id, session[1]),
        )

        def source_scalar(raw: str, value_type: str):
            if value_type == "INTEGER":
                try:
                    parsed = int(raw)
                except (TypeError, ValueError) as exc:
                    raise CommandError("DOMAIN_INVARIANT", "bound source is not a canonical INTEGER") from exc
                if str(parsed) != raw:
                    raise CommandError("DOMAIN_INVARIANT", "bound INTEGER source is not canonical")
                return parsed
            return raw

        def json_value(value):
            if isinstance(value, tuple):
                return [json_value(item) for item in value]
            if isinstance(value, list):
                return [json_value(item) for item in value]
            return value

        matches = []
        for row in rows:
            (definition_id, level, operator, accepted_json, evidence_policy,
             negotiable, applicability, property_code, value_type, cardinality,
             unit_code, enum_json, allow_empty, declaration_allowed, input_allowed,
             display_name, description, semantic_meaning, value_state, value_json,
             provenance) = row
            try:
                definition = TypedPropertyDefinition(
                    property_code=property_code,
                    value_type=PropertyValueType(value_type),
                    cardinality=PropertyCardinality(cardinality),
                    unit_code=unit_code,
                    enum_values=frozenset(json.loads(enum_json)),
                    allow_empty_collection=bool(allow_empty),
                    candidate_declaration_allowed=bool(declaration_allowed),
                    input_value_allowed=bool(input_allowed),
                    display_name=display_name, description=description,
                    semantic_meaning=semantic_meaning,
                )
                level_value = RequirementLevel(level)
                operator_value = ComparisonOperator(operator)
                evidence_value = EvidencePolicy(evidence_policy)
                accepted = json.loads(accepted_json)
                accepted_values = tuple(accepted) if isinstance(accepted, list) else (accepted,)
                requirement = TypedPropertyRequirement(
                    definition=definition, level=level_value,
                    operator=operator_value, accepted_values=accepted_values,
                    evidence_policy=evidence_value, negotiable=bool(negotiable),
                )
            except (TypeError, ValueError, KeyError) as exc:
                raise CommandError("DOMAIN_INVARIANT", f"published RequirementItem {property_code} is invalid") from exc

            if applicability == "NOT_APPLICABLE":
                matches.append(PropertyMatch(
                    property_code, level_value, PropertyMatchStatus.NOT_APPLICABLE,
                    None, EvidenceState.NOT_REQUIRED, "The published RequirementItem is not applicable.",
                ))
                continue
            if applicability != "APPLICABLE":
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    f"unsupported RequirementItem applicability state: {applicability}",
                )

            candidate_value = None
            candidate_state = ValueState.NOT_PROVIDED
            if value_state is not None:
                candidate_state = ValueState(value_state)
                if value_json is not None:
                    candidate_value = json.loads(value_json)
                    if cardinality == "COLLECTION":
                        if not isinstance(candidate_value, list):
                            raise CommandError("DOMAIN_INVARIANT", "stored COLLECTION snapshot must be a JSON array")
                        candidate_value = tuple(candidate_value)

            bindings = self._all(
                """SELECT b.source_role,b.contribution_input_id,b.contribution_input_value_id,
                          b.measurement_record_id,b.method_version_id
                     FROM candidate_profile_source_bindings b
                    WHERE b.project_id=? AND b.candidate_profile_version_id=?
                      AND b.property_definition_version_id=?
                    ORDER BY b.candidate_profile_source_binding_id""",
                (project_id, session[2], definition_id),
            )
            input_ids = set()
            supporting_input_ids = set()
            measurements_by_input = {}
            source_values = []
            for binding in bindings:
                source_role, input_id, input_value_id, measurement_id, method_id = binding
                input_row = self._one(
                    """SELECT project_id,project_participant_id
                         FROM contribution_inputs
                        WHERE project_id=? AND contribution_input_id=?""",
                    (project_id, input_id),
                )
                if input_row is None or input_row[1] != session[6]:
                    raise CommandError("DOMAIN_INVARIANT", "bound ContributionInput is outside the candidate ProjectParticipant")
                input_ids.add(input_id)
                if source_role == "DECLARATION":
                    if not input_allowed:
                        raise CommandError("DOMAIN_INVARIANT", "pinned property does not permit input-value bindings")
                    source = self._one(
                        """SELECT v.value,COALESCE(v.unit,v.currency_code)
                             FROM contribution_input_values v
                             JOIN contribution_inputs i ON i.contribution_input_id=v.contribution_input_id
                            WHERE i.project_id=? AND i.project_participant_id=?
                              AND v.contribution_input_id=? AND v.contribution_input_value_id=?""",
                        (project_id, session[6], input_id, input_value_id),
                    )
                    if source is None:
                        raise CommandError("DOMAIN_INVARIANT", "exact bound ContributionInputValue is missing")
                    if source[1] != unit_code:
                        raise CommandError("DOMAIN_INVARIANT", "bound ContributionInputValue unit differs from the pinned property")
                    source_values.append(source_scalar(source[0], value_type))
                elif source_role == "MEASURED_FACT":
                    if not input_allowed:
                        raise CommandError("DOMAIN_INVARIANT", "pinned property does not permit measured input values")
                    source = self._one(
                        """SELECT measured_value,unit,status,method_version_id
                             FROM measurement_records
                            WHERE project_id=? AND contribution_input_id=?
                              AND measurement_record_id=?""",
                        (project_id, input_id, measurement_id),
                    )
                    if source is None or source[2] != "CURRENT" or source[3] != method_id:
                        raise CommandError("DOMAIN_INVARIANT", "exact bound MeasurementRecord is not CURRENT")
                    if source[1] != unit_code:
                        raise CommandError("DOMAIN_INVARIANT", "bound MeasurementRecord unit differs from the pinned property")
                    measured_ids.add(measurement_id)
                    measurements_by_input.setdefault(input_id, set()).add(measurement_id)
                    source_values.append(source_scalar(source[0], value_type))
                elif source_role == "SUPPORTING_RECORD":
                    supporting_input_ids.add(input_id)
                else:
                    raise CommandError("DOMAIN_INVARIANT", "unknown CandidateProfile source role")

            if candidate_state == ValueState.DECLARED and provenance == "DIRECT_DECLARATION" and not declaration_allowed:
                raise CommandError("DOMAIN_INVARIANT", "pinned property does not permit direct candidate declarations")
            if candidate_state == ValueState.DECLARED and provenance == "CONTRIBUTION_INPUT":
                if not input_allowed:
                    raise CommandError("DOMAIN_INVARIANT", "pinned property does not permit ContributionInput values")
                if not source_values:
                    raise CommandError("DOMAIN_INVARIANT", "CONTRIBUTION_INPUT snapshot has no value-supplying source")
                if cardinality == "SINGLE":
                    if len(source_values) != 1 or candidate_value != source_values[0]:
                        raise CommandError("DOMAIN_INVARIANT", "CandidateProfile value differs from its exact source")
                else:
                    normalized_sources = sorted(source_values, key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":")))
                    normalized_snapshot = sorted(candidate_value, key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":")))
                    if normalized_sources != normalized_snapshot:
                        raise CommandError("DOMAIN_INVARIANT", "CandidateProfile collection differs from its exact sources")
            elif source_values:
                raise CommandError("DOMAIN_INVARIANT", "direct or missing CandidateProfile value has value-supplying bindings")

            all_inputs = tuple(input_ids)
            attached_flags = []
            verification_values = []
            for input_id in all_inputs:
                current = self._all(
                    """SELECT result FROM verification_records
                        WHERE contribution_input_id=? AND record_status='CURRENT'""",
                    (input_id,),
                )
                if len(current) > 1:
                    raise CommandError("DOMAIN_INVARIANT", "multiple CURRENT VerificationRecords exist for one bound input")
                verification_values.append(current[0][0] if current else None)
            for input_id in supporting_input_ids:
                attached = self._one(
                    """SELECT EXISTS(SELECT 1 FROM contribution_input_evidence
                                      WHERE project_id=? AND contribution_input_id=?)""",
                    (project_id, input_id),
                )[0]
                attached_flags.append(bool(attached))
                current = self._all(
                    """SELECT result FROM verification_records
                        WHERE contribution_input_id=? AND record_status='CURRENT'""",
                    (input_id,),
                )
                if len(current) > 1:
                    raise CommandError("DOMAIN_INVARIANT", "multiple CURRENT VerificationRecords exist for one bound input")
                verification_values.append(current[0][0] if current else None)

            evidence_attached = any(attached_flags)
            if all_inputs and all(value == "VERIFIED" for value in verification_values):
                verification_result = "VERIFIED"
            elif any(value == "NOT_VERIFIED" for value in verification_values):
                verification_result = "NOT_VERIFIED"
            elif any(value == "NEEDS_CLARIFICATION" for value in verification_values):
                verification_result = "NEEDS_CLARIFICATION"
            else:
                verification_result = None

            candidate = TypedCandidateProperty(
                value_state=candidate_state, value=candidate_value,
                unit_code=unit_code if candidate_state == ValueState.DECLARED else None,
                evidence_attached=evidence_attached,
                verification_result=verification_result,
            )
            try:
                matches.append(evaluate_typed_property(requirement, candidate))
            except (TypeError, ValueError) as exc:
                raise CommandError("DOMAIN_INVARIANT", f"CandidateProfile property {property_code} is invalid") from exc

        blocking = tuple(
            item.property_code for item in matches
            if item.level == RequirementLevel.MANDATORY
            and item.status in {PropertyMatchStatus.MISMATCH, PropertyMatchStatus.UNVERIFIED}
        )
        unresolved_contractual = tuple(
            item.property_code for item in matches
            if item.level == RequirementLevel.CONTRACTUAL
            and item.status in {PropertyMatchStatus.UNKNOWN, PropertyMatchStatus.UNVERIFIED}
        )
        unresolved_mandatory = tuple(
            item.property_code for item in matches
            if item.level == RequirementLevel.MANDATORY
            and item.status in {PropertyMatchStatus.UNKNOWN, PropertyMatchStatus.UNVERIFIED}
        )
        contractual = tuple(
            item.property_code for item in matches
            if item.level == RequirementLevel.CONTRACTUAL
        )
        result = {
            "properties": [{
                "property_code": item.property_code,
                "level": item.level.value,
                "status": item.status.value,
                "value": json_value(item.value),
                "evidence_state": item.evidence_state.value,
                "explanation": item.explanation,
            } for item in matches],
            "eligible": not blocking,
            "contract_ready": not unresolved_contractual and not blocking,
            "blocking_properties": list(blocking),
            "unresolved_contractual_properties": list(unresolved_contractual),
            "unresolved_mandatory_properties": list(unresolved_mandatory),
            "contractual_properties": list(contractual),
        }
        number = self.append_evaluation_snapshot(
            project_id=project_id, session_id=session_id,
            evaluation_id=evaluation_id, evaluated_by_user_id=evaluated_by_user_id,
            evaluated_at=evaluated_at, result=result,
        )
        return {**result, "evaluation_no": number}

    def append_evaluation_snapshot(
        self, *, project_id: bytes, session_id: bytes, evaluation_id: bytes,
        evaluated_by_user_id: bytes, evaluated_at: str, result: Mapping[str, Any],
    ) -> int:
        """Append one immutable evaluation result to a live, version-pinned session."""
        identifiers = (project_id, session_id, evaluation_id, evaluated_by_user_id)
        if any(not isinstance(value, bytes) or len(value) != 16 for value in identifiers):
            raise CommandError("INVALID_REQUEST", "Matching evaluation identifiers must be 16-byte IDs")
        if not isinstance(evaluated_at, str) or len(evaluated_at) != 27 or not evaluated_at.endswith("Z"):
            raise CommandError("INVALID_REQUEST", "evaluated_at must be a canonical UTC timestamp")
        required = {
            "properties", "eligible", "contract_ready", "blocking_properties",
            "unresolved_contractual_properties", "unresolved_mandatory_properties",
            "contractual_properties",
        }
        if not isinstance(result, Mapping) or not required.issubset(result):
            raise CommandError("INVALID_REQUEST", "evaluation result is missing required snapshot fields")
        next_no = self._one(
            """SELECT COALESCE(MAX(evaluation_no),0)+1
                 FROM matching_session_evaluations
                WHERE project_id=? AND matching_session_id=?""",
            (project_id, session_id),
        )[0]
        self._write(
            """INSERT INTO matching_session_evaluations
               (matching_session_evaluation_id,project_id,matching_session_id,evaluation_no,
                result_json,evaluated_by_user_id,evaluated_at)
               VALUES(?,?,?,?,?,?,?)""",
            (evaluation_id, project_id, session_id, next_no,
             json.dumps(dict(result), sort_keys=True, separators=(",", ":"), ensure_ascii=False),
             evaluated_by_user_id, evaluated_at),
        )
        return next_no

    def list_session_evaluations(self, project_id: bytes, session_id: bytes):
        return tuple(self._all(
            """SELECT matching_session_evaluation_id,evaluation_no,result_json,
                      evaluated_by_user_id,evaluated_at
                 FROM matching_session_evaluations
                WHERE project_id=? AND matching_session_id=?
                ORDER BY evaluation_no""",
            (project_id, session_id),
        ))

    def get_session(self, project_id: bytes, session_id: bytes):
        row = self._one(
            """SELECT matching_session_id,project_id,requirements_version_id,
                      candidate_profile_version_id,role_template_version_id,status,
                      blocked_evidence_properties_json,contractual_decisions_json,
                      created_by_user_id,created_at,updated_at,completed_at,cancelled_at,
                      supersedes_session_id,stale_source_type,stale_source_id
                 FROM matching_sessions
                WHERE project_id=? AND matching_session_id=?""",
            (project_id, session_id),
        )
        if row is None:
            return None
        return {
            "session_id": row[0], "project_id": row[1],
            "requirements_version_id": row[2], "candidate_profile_version_id": row[3],
            "role_template_version_id": row[4], "status": row[5],
            "blocked_evidence_properties": tuple(json.loads(row[6])),
            "contractual_decisions": json.loads(row[7]),
            "created_by_user_id": row[8], "created_at": row[9], "updated_at": row[10],
            "completed_at": row[11], "cancelled_at": row[12],
            "supersedes_session_id": row[13], "stale_source_type": row[14],
            "stale_source_id": row[15],
        }

    def transition_session(
        self, *, project_id: bytes, session_id: bytes, expected_status: str,
        new_status: str, blocked_evidence_properties=(), contractual_decisions=None,
        updated_at: str, completed_at: str | None = None, cancelled_at: str | None = None,
    ) -> bool:
        cursor = self._write(
            """UPDATE matching_sessions
                  SET status=?,blocked_evidence_properties_json=?,
                      contractual_decisions_json=?,updated_at=?,completed_at=?,cancelled_at=?
                WHERE project_id=? AND matching_session_id=? AND status=?""",
            (new_status,
             json.dumps(tuple(blocked_evidence_properties), separators=(",", ":"), ensure_ascii=False),
             json.dumps(contractual_decisions or {}, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
             updated_at, completed_at, cancelled_at, project_id, session_id, expected_status),
        )
        return cursor.rowcount == 1


class SQLiteEvidenceRepository(_WriteBase, EvidenceRepository):
    def find_registered_storage_object(self, project_id: bytes, storage_provider: str, storage_key: str) -> Any:
        return self._one(
            """SELECT evidence_id FROM evidence
               WHERE project_id=? AND storage_provider=? AND uri_or_storage_key=?""",
            (project_id, storage_provider, storage_key),
        )

    def has_input_attachment(self, input_id: bytes, evidence_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM contribution_input_evidence
               WHERE contribution_input_id=? AND evidence_id=?""",
            (input_id, evidence_id),
        ) is not None

    def has_measurement_attachment(self, measurement_id: bytes, evidence_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM measurement_evidence
               WHERE measurement_record_id=? AND evidence_id=?""",
            (measurement_id, evidence_id),
        ) is not None

    def get_attached_storage_locator(self, project_id: bytes, parent_kind: str, parent_id: bytes, evidence_id: bytes) -> Any:
        if parent_kind == "CONTRIBUTION_INPUT":
            table, parent_column = "contribution_input_evidence", "contribution_input_id"
        elif parent_kind == "MEASUREMENT_RECORD":
            table, parent_column = "measurement_evidence", "measurement_record_id"
        else:
            raise CommandError("INVALID_REQUEST", "supported Evidence parent is required")
        return self._one(
            f"""SELECT e.storage_provider,e.uri_or_storage_key
                FROM {table} l
                JOIN evidence e ON e.project_id=l.project_id AND e.evidence_id=l.evidence_id
                WHERE l.project_id=? AND l.{parent_column}=? AND l.evidence_id=?""",
            (project_id, parent_id, evidence_id),
        )

    def register_evidence(self, record: Any) -> None:
        self._write(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,filename,mime_type,size_bytes,description,created_at,checksum)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (record["id"], record["project_id"], record["owner_user_id"],
             record["evidence_type"], record["storage_provider"], record["storage_key"],
             record.get("filename"), record.get("mime_type"), record.get("size_bytes"),
             record.get("description"), record["created_at"], record.get("checksum")),
        )

    def get_evidence_in_project(self, project_id: bytes, evidence_id: bytes) -> Any:
        return self._one(
            """SELECT evidence_id,project_id,owner_user_id,evidence_type,filename,mime_type,
                      size_bytes,description,created_at
               FROM evidence WHERE project_id=? AND evidence_id=?""", (project_id, evidence_id),
        )

    def attach_to_contribution_input(self, link: Any) -> None:
        self._write(
            """INSERT INTO contribution_input_evidence
               (contribution_input_evidence_id,project_id,contribution_input_id,evidence_id,relation_description)
               VALUES(?,?,?,?,?)""",
            (link["id"], link["project_id"], link["input_id"], link["evidence_id"],
             link.get("relation_description")),
        )

    def attach_to_measurement(self, link: Any) -> None:
        self._write(
            """INSERT INTO measurement_evidence
               (measurement_evidence_id,project_id,measurement_record_id,evidence_id,relation_description)
               VALUES(?,?,?,?,?)""",
            (link["id"], link["project_id"], link["measurement_id"], link["evidence_id"],
             link.get("relation_description")),
        )

    def list_evidence_for_input(self, project_id: bytes, input_ids: tuple[bytes, ...]) -> tuple[Any, ...]:
        if not input_ids:
            return ()
        marks = ",".join("?" for _ in input_ids)
        return tuple(self._all(
            f"""SELECT cie.contribution_input_id,e.evidence_id,e.evidence_type,e.filename,
                       e.mime_type,e.size_bytes,e.description,e.created_at
                FROM contribution_input_evidence cie JOIN evidence e
                  ON e.project_id=cie.project_id AND e.evidence_id=cie.evidence_id
                WHERE cie.project_id=? AND cie.contribution_input_id IN ({marks})
                ORDER BY cie.contribution_input_id,e.created_at,e.evidence_id""",
            (project_id, *input_ids),
        ))
    def list_evidence_for_measurement(self, project_id: bytes, measurement_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT me.measurement_record_id,e.evidence_id,e.evidence_type,e.filename,
                      e.mime_type,e.size_bytes,e.description,e.created_at
                 FROM measurement_evidence me JOIN evidence e
                   ON e.project_id=me.project_id AND e.evidence_id=me.evidence_id
                WHERE me.project_id=? AND me.measurement_record_id=?
                ORDER BY e.created_at,e.evidence_id""",
            (project_id, measurement_id),
        ))



class SQLiteAgreementRepository(_WriteBase, AgreementRepository):
    """SQLite CI implementation of the Agreement draft domain port."""

    def get_allocation_dimension(self, unit_or_currency: str, value_role: str) -> Any:
        return self._one(
            """SELECT vr.dimension_kind,uc.dimension_kind,uc.is_currency
                 FROM value_roles vr JOIN unit_codes uc ON uc.unit_code=?
                WHERE vr.value_role=?""",
            (unit_or_currency, value_role),
        )

    def get_actor_party_query_access(self, project_id: bytes, agreement_id: bytes, user_id: bytes) -> Any:
        return self._one(
            """SELECT u.status,pp.status,pp.user_id,pp.project_id,ap.party_role,
                      pp.project_participant_id
               FROM agreement_parties ap
               JOIN project_participants pp
                 ON pp.project_participant_id=ap.project_participant_id
                AND pp.project_id=ap.project_id
               JOIN users u ON u.user_id=pp.user_id
               WHERE ap.project_id=? AND ap.agreement_id=? AND pp.user_id=?
                 AND pp.status='ACTIVE' AND pp.left_at IS NULL""",
            (project_id, agreement_id, user_id),
        )

    def get_actor_party(self, project_id: bytes, agreement_id: bytes, user_id: bytes) -> Any:
        rows = self._all(
            """SELECT ap.agreement_party_id,ap.party_role,pp.project_participant_id
               FROM agreement_parties ap
               JOIN project_participants pp
                 ON pp.project_id=ap.project_id
                AND pp.project_participant_id=ap.project_participant_id
               WHERE ap.project_id=? AND ap.agreement_id=? AND pp.user_id=?
                 AND pp.status='ACTIVE' AND pp.left_at IS NULL
               ORDER BY ap.party_role""",
            (project_id, agreement_id, user_id),
        )
        return rows[0] if len(rows) == 1 else None

    def get_version_for_lifecycle(self, project_id: bytes, agreement_id: bytes, version_id: bytes) -> Any:
        return self._one(
            """SELECT a.status,v.status,v.raw_text_hash,v.parameterized_text_hash
               FROM agreements a JOIN agreement_versions v ON v.agreement_id=a.agreement_id
               WHERE a.project_id=? AND a.agreement_id=? AND v.agreement_version_id=?""",
            (project_id, agreement_id, version_id),
        )

    def get_version_confirmation(self, version_id: bytes, party_id: bytes) -> Any:
        return self._one(
            """SELECT c.raw_text_hash,COALESCE(r.parameterized_text_hash,c.parameterized_text_hash)
               FROM agreement_version_confirmations c
               LEFT JOIN agreement_version_reconfirmations r
                 ON r.agreement_version_id=c.agreement_version_id
                AND r.agreement_party_id=c.agreement_party_id
               WHERE c.agreement_version_id=? AND c.agreement_party_id=?""",
            (version_id, party_id),
        )

    def has_repayment_policy(self, version_id: bytes) -> bool:
        return self._one(
            "SELECT 1 FROM repayment_policies WHERE agreement_version_id=?",
            (version_id,),
        ) is not None

    def has_contribution_rules(self, version_id: bytes) -> bool:
        return self._one(
            "SELECT 1 FROM agreement_contribution_rules WHERE agreement_version_id=? LIMIT 1",
            (version_id,),
        ) is not None

    def list_agreement_parties(self, project_id: bytes, agreement_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT agreement_party_id,party_role FROM agreement_parties
               WHERE project_id=? AND agreement_id=?""",
            (project_id, agreement_id),
        ))

    def list_version_confirmations(self, version_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT c.agreement_party_id,c.party_role,c.raw_text_hash,
                      COALESCE(r.parameterized_text_hash,c.parameterized_text_hash)
               FROM agreement_version_confirmations c
               LEFT JOIN agreement_version_reconfirmations r
                 ON r.agreement_version_id=c.agreement_version_id
                AND r.agreement_party_id=c.agreement_party_id
               WHERE c.agreement_version_id=?""",
            (version_id,),
        ))

    def get_latest_published_version_id(self, agreement_id: bytes) -> bytes | None:
        row = self._one(
            """SELECT agreement_version_id FROM agreement_versions
               WHERE agreement_id=? AND status='PUBLISHED'
               ORDER BY version_no DESC LIMIT 1""",
            (agreement_id,),
        )
        return row[0] if row is not None else None

    def get_repayment_policy(self, version_id: bytes) -> Any:
        return self._one(
            """SELECT currency,principal
               FROM repayment_policies WHERE agreement_version_id=?""",
            (version_id,),
        )

    def list_contribution_rules(self, version_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT agreement_contribution_rule_id,contribution_type_id,method_version_id,
                      measurement_required,acceptance_required,valuation_required,
                      shared_result_allocation_required,allocation_unit_or_currency,
                      allocation_value_role,full_allocation_required,rule_parameters
               FROM agreement_contribution_rules
               WHERE agreement_version_id=?
               ORDER BY contribution_type_id,agreement_contribution_rule_id""",
            (version_id,),
        ))

    def get_agreement_status(self, project_id: bytes, agreement_id: bytes) -> Any:
        return self._one(
            "SELECT status FROM agreements WHERE project_id=? AND agreement_id=?",
            (project_id, agreement_id),
        )

    def get_agreement_version_parent(self, project_id: bytes, version_id: bytes) -> Any:
        return self._one(
            """SELECT v.agreement_id,v.status FROM agreement_versions v
               JOIN agreements a ON a.agreement_id=v.agreement_id
               WHERE a.project_id=? AND v.agreement_version_id=?""",
            (project_id, version_id),
        )

    def get_recognition_source_context(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT ci.project_participant_id,av.agreement_id,av.status
               FROM contribution_inputs ci
               JOIN agreement_contribution_rules r
                 ON r.agreement_contribution_rule_id=ci.agreement_contribution_rule_id
               JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=av.agreement_id
                                  AND ag.project_id=ci.project_id
               WHERE ci.project_id=? AND ci.contribution_input_id=?""",
            (project_id, input_id),
        )

    def is_executor_party(self, project_id: bytes, agreement_id: bytes, participant_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM agreement_parties
               WHERE project_id=? AND agreement_id=? AND project_participant_id=?
                 AND party_role='EXECUTOR'""",
            (project_id, agreement_id, participant_id),
        ) is not None

    def get_latest_version_summary(self, project_id: bytes, agreement_id: bytes) -> Any:
        return self._one(
            """SELECT a.agreement_id,a.agreement_type,a.status,v.agreement_version_id,
                      v.version_no,v.status,v.valid_from,v.valid_to
               FROM agreements a LEFT JOIN agreement_versions v
                 ON v.agreement_id=a.agreement_id
               WHERE a.project_id=? AND a.agreement_id=?
                 AND (v.agreement_version_id IS NULL OR v.status<>'WITHDRAWN')
               ORDER BY v.version_no DESC LIMIT 1""",
            (project_id, agreement_id),
        )

    def get_agreement_in_project(self, project_id: bytes, agreement_id: bytes) -> Any:
        return self._one(
            "SELECT agreement_id,project_id,status,agreement_type FROM agreements "
            "WHERE agreement_id=? AND project_id=?",
            (agreement_id, project_id),
        )

    def has_non_draft_version(self, agreement_id: bytes) -> bool:
        return self._one(
            "SELECT 1 FROM agreement_versions WHERE agreement_id=? AND status<>'DRAFT' LIMIT 1",
            (agreement_id,),
        ) is not None

    def has_draft_version(self, agreement_id: bytes) -> bool:
        # Only the latest draft is a pending amendment. Superseded historical
        # drafts remain immutable audit history and must not block a later version.
        return self._one(
            """SELECT 1 FROM agreement_versions v
               WHERE v.agreement_id=? AND v.status IN ('DRAFT','PROPOSED')
                 AND v.version_no=(SELECT MAX(latest.version_no)
                                   FROM agreement_versions latest
                                   WHERE latest.agreement_id=v.agreement_id)
               LIMIT 1""",
            (agreement_id,),
        ) is not None

    def count_parties(self, agreement_id: bytes) -> int:
        row = self._one("SELECT COUNT(*) FROM agreement_parties WHERE agreement_id=?", (agreement_id,))
        return int(row[0])

    def party_exists(self, project_id: bytes, agreement_id: bytes, party_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM agreement_parties
               WHERE agreement_party_id=? AND agreement_id=? AND project_id=?""",
            (party_id, agreement_id, project_id),
        ) is not None

    def next_version_number(self, agreement_id: bytes) -> int:
        row = self._one(
            "SELECT COALESCE(MAX(version_no),0)+1 FROM agreement_versions WHERE agreement_id=?",
            (agreement_id,),
        )
        return int(row[0])

    def create_version_confirmation(self, record: Any) -> None:
        self._write(
            """INSERT INTO agreement_version_confirmations
               (agreement_version_id,agreement_party_id,party_role,raw_text_hash,
                parameterized_text_hash,confirmed_by_user_id,confirmed_at)
               VALUES(?,?,?,?,?,?,?)""",
            (record["version_id"],record["party_id"],record["party_role"],
             record["raw_text_hash"],record["parameterized_text_hash"],
             record["confirmed_by_user_id"],record["confirmed_at"]),
        )

    def create_version_reconfirmation(self, record: Any) -> None:
        self._write(
            """INSERT OR IGNORE INTO agreement_version_reconfirmations
               (agreement_version_id,agreement_party_id,party_role,raw_text_hash,
                parameterized_text_hash,confirmed_by_user_id,confirmed_at)
               VALUES(?,?,?,?,?,?,?)""",
            (record["version_id"],record["party_id"],record["party_role"],
             record["raw_text_hash"],record["parameterized_text_hash"],
             record["confirmed_by_user_id"],record["confirmed_at"]),
        )
        existing = self.get_version_confirmation(record["version_id"], record["party_id"])
        if existing != (record["raw_text_hash"], record["parameterized_text_hash"]):
            raise CommandError("STATE_CONFLICT", "a different structured re-consent already exists; create a new AgreementVersion")

    def withdraw_draft_version(self, project_id: bytes, agreement_id: bytes, version_id: bytes) -> int:
        # Keep the version and its confirmations as immutable audit history;
        # changing only its lifecycle status releases the single pending slot.
        cursor = self._write(
            """UPDATE agreement_versions SET status='WITHDRAWN'
               WHERE agreement_version_id=? AND agreement_id=? AND status IN ('DRAFT','PROPOSED')
                 AND EXISTS (
                   SELECT 1 FROM agreements a
                   WHERE a.agreement_id=agreement_versions.agreement_id
                     AND a.project_id=? AND a.status='ACTIVE'
                 )
                 AND version_no=(
                   SELECT MAX(latest.version_no) FROM agreement_versions latest
                   WHERE latest.agreement_id=agreement_versions.agreement_id
                 )""",
            (version_id, agreement_id, project_id),
        )
        return cursor.rowcount

    def publish_version(self, project_id: bytes, agreement_id: bytes, version_id: bytes) -> None:
        agreement = self._one(
            "SELECT status FROM agreements WHERE agreement_id=? AND project_id=?",
            (agreement_id, project_id),
        )
        if agreement is None or agreement[0] not in {"DRAFT", "ACTIVE"}:
            raise CommandError("DOMAIN_INVARIANT", "only a draft or active Agreement can publish a version")
        # Initial onboarding agreements are still DRAFT at activation time,
        # but their submitted version has already crossed the immutable PROPOSED
        # boundary. Legacy/direct initial publication may still publish a DRAFT.
        # Amendments on an ACTIVE agreement must always be PROPOSED.
        allowed_version_statuses = ("PROPOSED",) if agreement[0] == "ACTIVE" else ("DRAFT", "PROPOSED")
        # The previous publication remains authoritative until this transaction
        # atomically supersedes it and publishes the fully confirmed proposal.
        if agreement[0] == "ACTIVE":
            self._write(
                """UPDATE agreement_versions SET status='SUPERSEDED'
                   WHERE agreement_id=? AND status='PUBLISHED'""",
                (agreement_id,),
            )
        placeholders = ",".join("?" for _ in allowed_version_statuses)
        cursor = self._write(
            f"""UPDATE agreement_versions SET status='PUBLISHED'
               WHERE agreement_version_id=? AND agreement_id=?
                 AND status IN ({placeholders})""",
            (version_id, agreement_id, *allowed_version_statuses),
        )
        if cursor.rowcount != 1:
            raise CommandError("STATE_CONFLICT", "AgreementVersion changed before publication")
        self._write(
            """UPDATE agreements SET status='ACTIVE'
               WHERE agreement_id=? AND project_id=? AND status IN ('DRAFT','ACTIVE')""",
            (agreement_id, project_id),
        )

    def create_contribution_rule(self, record: Any) -> None:
        self._write(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required,
                shared_result_allocation_required,allocation_unit_or_currency,
                allocation_value_role,full_allocation_required,rule_parameters)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (record["id"],record["version_id"],record["contribution_type_id"],
             record.get("method_version_id"),int(record["measurement_required"]),
             int(record["acceptance_required"]),int(record["valuation_required"]),
             int(record["shared_result_allocation_required"]),record.get("allocation_unit_or_currency"),
             record.get("allocation_value_role"),int(record["full_allocation_required"]),
             record.get("rule_parameters")),
        )

    def create_repayment_policy(self, record: Any) -> None:
        self._write(
            """INSERT INTO repayment_policies
               (agreement_version_id,currency,principal,configured_by_user_id,configured_at)
               VALUES(?,?,?,?,?)""",
            (record["version_id"],record["currency"],record["principal"],
             record["configured_by_user_id"],record["configured_at"]),
        )

    def create_project_repayment_policy(self, record: Any) -> int:
        latest = self._one(
            """SELECT COALESCE(MAX(policy_version),0)
               FROM project_repayment_policy_versions
               WHERE project_id=? AND currency=?""",
            (record["project_id"], record["currency"]),
        )
        next_version = int(latest[0]) + 1
        self._write(
            """INSERT INTO project_repayment_policy_versions
               (project_id,currency,policy_version,allocation_rate,configured_by_user_id,configured_at)
               VALUES(?,?,?,?,?,?)""",
            (record["project_id"], record["currency"], next_version,
             record["allocation_rate"], record["configured_by_user_id"],
             record["configured_at"]),
        )
        return next_version

    def close_agreement(self, project_id: bytes, agreement_id: bytes) -> int:
        return self._write(
            """UPDATE agreements SET status='CLOSED'
               WHERE agreement_id=? AND project_id=? AND status='ACTIVE'""",
            (agreement_id, project_id),
        )

    def create_agreement(self, record: Any) -> None:
        self._write(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,?,'DRAFT',?,?)""",
            (record["id"], record["project_id"], record["agreement_type"],
             record["created_at"], record["created_by_user_id"]),
        )

    def add_party(self, record: Any) -> None:
        self._write(
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,?)""",
            (record["id"], record["project_id"], record["agreement_id"],
             record["project_participant_id"], record["party_role"]),
        )

    def remove_party(self, project_id: bytes, agreement_id: bytes, party_id: bytes) -> None:
        self._write(
            "DELETE FROM agreement_parties WHERE agreement_party_id=? AND agreement_id=? AND project_id=?",
            (party_id, agreement_id, project_id),
        )

    def propose_version(self, project_id: bytes, agreement_id: bytes, version_id: bytes) -> int:
        """Freeze one current draft as the immutable version offered for acceptance."""
        cursor = self._write(
            """UPDATE agreement_versions SET status='PROPOSED'
               WHERE agreement_version_id=? AND agreement_id=? AND status='DRAFT'
                 AND NOT EXISTS (
                   SELECT 1 FROM agreement_versions newer
                   WHERE newer.agreement_id=agreement_versions.agreement_id
                     AND newer.version_no>agreement_versions.version_no
                     AND newer.status IN ('DRAFT','PROPOSED')
                 )
                 AND EXISTS (
                   SELECT 1 FROM agreements a
                   WHERE a.agreement_id=agreement_versions.agreement_id
                     AND a.project_id=? AND a.status IN ('DRAFT','ACTIVE')
                 )""",
            (version_id, agreement_id, project_id),
        )
        return cursor.rowcount

    def withdraw_proposed_version(self, project_id: bytes, agreement_id: bytes, version_id: bytes) -> int:
        """Close an immutable proposal without changing its terms or acceptance history."""
        cursor = self._write(
            """UPDATE agreement_versions SET status='WITHDRAWN'
               WHERE agreement_version_id=? AND agreement_id=? AND status='PROPOSED'
                 AND EXISTS (
                   SELECT 1 FROM agreements a
                   WHERE a.agreement_id=agreement_versions.agreement_id
                     AND a.project_id=?
                 )""",
            (version_id, agreement_id, project_id),
        )
        return cursor.rowcount

    def create_draft_version(self, record: Any) -> None:
        self._write(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,raw_text_hash,
                parameterized_text_hash,created_at,created_by_user_id,change_reason)
               VALUES(?,?,?,'DRAFT',?,?,?,?,?,?,?,?,?)""",
            (record["id"], record["agreement_id"], record["version_no"],
             record["valid_from"], record.get("valid_to"), record["raw_agreed_text"],
             record["parameterized_agreed_text"], record["raw_text_hash"],
             record["parameterized_text_hash"], record["created_at"],
             record["created_by_user_id"], record.get("change_reason")),
        )

    def get_contribution_rule(self, project_id: bytes, rule_id: bytes) -> Any:
        return self._one(
            """SELECT r.agreement_contribution_rule_id,r.agreement_version_id,
                      r.contribution_type_id,r.method_version_id
               FROM agreement_contribution_rules r
               JOIN agreement_versions v ON v.agreement_version_id=r.agreement_version_id
               JOIN agreements a ON a.agreement_id=v.agreement_id
               WHERE a.project_id=? AND r.agreement_contribution_rule_id=?""",
            (project_id, rule_id),
        )


class SQLiteOnboardingRepository(_WriteBase, OnboardingRepository):
    """SQLite adapter for Project-scoped Candidate and OnboardingCase lifecycle."""

    def create_candidate(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_candidates
               (candidate_id,project_id,display_label,contact_reference,status,
                linked_user_id,created_by_user_id,created_at,linked_at)
               VALUES(?,?,?,?,'OPEN',NULL,?,?,NULL)""",
            (record["candidate_id"], record["project_id"], record["display_label"],
             record.get("contact_reference"), record["created_by_user_id"], record["created_at"]),
        )

    def create_case(self, record: Any) -> None:
        self._write(
            """INSERT INTO onboarding_cases
               (onboarding_case_id,project_id,candidate_id,agreement_id,current_version_id,
                status,expires_at,initiated_by_user_id,created_at,updated_at,terminal_reason)
               VALUES(?,?,?,NULL,NULL,'OPEN',?,?,?,?,NULL)""",
            (record["case_id"], record["project_id"], record["candidate_id"],
             record.get("expires_at"), record["initiated_by_user_id"],
             record["created_at"], record["updated_at"]),
        )

    def get_case(self, project_id: bytes, case_id: bytes) -> Any:
        return self._one(
            """SELECT onboarding_case_id,candidate_id,agreement_id,current_version_id,status,expires_at
               FROM onboarding_cases WHERE project_id=? AND onboarding_case_id=?""",
            (project_id, case_id),
        )

    def get_case_for_version(self, project_id: bytes, agreement_id: bytes, version_id: bytes, status: str) -> Any:
        return self._one(
            """SELECT onboarding_case_id,status FROM onboarding_cases
               WHERE project_id=? AND agreement_id=? AND current_version_id=? AND status=?""",
            (project_id, agreement_id, version_id, status),
        )

    def get_active_case_for_agreement(self, project_id: bytes, agreement_id: bytes) -> Any:
        return self._one(
            """SELECT onboarding_case_id FROM onboarding_cases
               WHERE project_id=? AND agreement_id=? AND status='ACTIVATED'""",
            (project_id, agreement_id),
        )

    def get_case_for_version_in_statuses(
        self, project_id: bytes, agreement_id: bytes, version_id: bytes,
        statuses: tuple[str, ...],
    ) -> Any:
        if not statuses:
            return None
        placeholders = ",".join("?" for _ in statuses)
        return self._one(
            f"""SELECT onboarding_case_id,status FROM onboarding_cases
                WHERE project_id=? AND agreement_id=? AND current_version_id=?
                  AND status IN ({placeholders})
                ORDER BY created_at DESC LIMIT 1""",
            (project_id, agreement_id, version_id, *statuses),
        )

    def get_candidate(self, project_id: bytes, candidate_id: bytes) -> Any:
        return self._one(
            """SELECT linked_user_id,status FROM project_candidates
               WHERE project_id=? AND candidate_id=?""",
            (project_id, candidate_id),
        )

    def link_candidate_user(self, project_id: bytes, candidate_id: bytes, user_id: bytes, linked_at: str) -> int:
        return self._write(
            """UPDATE project_candidates SET status='LINKED',linked_user_id=?,linked_at=?
               WHERE project_id=? AND candidate_id=? AND status='OPEN'""",
            (user_id, linked_at, project_id, candidate_id),
        ).rowcount

    def set_candidate_status(self, project_id: bytes, candidate_id: bytes, status: str) -> int:
        return self._write(
            "UPDATE project_candidates SET status=? WHERE project_id=? AND candidate_id=?",
            (status, project_id, candidate_id),
        ).rowcount

    def list_candidate_cases(self, project_id: bytes, candidate_id: bytes, statuses: tuple[str, ...]) -> tuple[Any, ...]:
        if not statuses:
            return ()
        placeholders = ",".join("?" for _ in statuses)
        return tuple(self._all(
            f"""SELECT onboarding_case_id,status FROM onboarding_cases
                WHERE project_id=? AND candidate_id=? AND status IN ({placeholders})""",
            (project_id, candidate_id, *statuses),
        ))

    def link_case_agreement(self, project_id: bytes, case_id: bytes, agreement_id: bytes, updated_at: str) -> int:
        return self._write(
            """UPDATE onboarding_cases SET agreement_id=?,status='NEGOTIATING',updated_at=?
               WHERE project_id=? AND onboarding_case_id=?""",
            (agreement_id, updated_at, project_id, case_id),
        ).rowcount

    def submit_case_version(self, project_id: bytes, case_id: bytes, version_id: bytes, updated_at: str) -> int:
        return self._write(
            """UPDATE onboarding_cases SET current_version_id=?,status='AWAITING_ACCEPTANCE',updated_at=?
               WHERE project_id=? AND onboarding_case_id=?""",
            (version_id, updated_at, project_id, case_id),
        ).rowcount

    def set_case_status(self, project_id: bytes, case_id: bytes, expected_status: str, status: str,
                        updated_at: str, reason: str | None = None) -> int:
        return self._write(
            """UPDATE onboarding_cases SET status=?,terminal_reason=COALESCE(?,terminal_reason),updated_at=?
               WHERE project_id=? AND onboarding_case_id=? AND status=?""",
            (status, reason, updated_at, project_id, case_id, expected_status),
        ).rowcount

    def set_case_current_version(self, project_id: bytes, case_id: bytes, version_id: bytes, updated_at: str) -> int:
        return self._write(
            """UPDATE onboarding_cases SET current_version_id=?,updated_at=?
               WHERE project_id=? AND onboarding_case_id=? AND status='ACTIVATED'""",
            (version_id, updated_at, project_id, case_id),
        ).rowcount

    def append_case_event(self, record: Any) -> None:
        self._write(
            """INSERT INTO onboarding_case_events
               (onboarding_case_event_id,project_id,onboarding_case_id,from_status,
                to_status,event_type,actor_user_id,occurred_at,reason,payload_json)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (record["id"], record["project_id"], record["case_id"], record.get("from_status"),
             record["to_status"], record["event_type"], record["actor_user_id"],
             record["occurred_at"], record.get("reason"), record.get("payload_json")),
        )

    def count_agreement_parties(self, project_id: bytes, agreement_id: bytes) -> int:
        row = self._one(
            "SELECT COUNT(*) FROM agreement_parties WHERE project_id=? AND agreement_id=?",
            (project_id, agreement_id),
        )
        return int(row[0])

    def count_agreement_parties_by_role(self, project_id: bytes, agreement_id: bytes, party_role: str) -> int:
        row = self._one(
            """SELECT COUNT(*) FROM agreement_parties
               WHERE project_id=? AND agreement_id=? AND party_role=?""",
            (project_id, agreement_id, party_role),
        )
        return int(row[0])

    def list_executor_user_ids(self, project_id: bytes, agreement_id: bytes) -> tuple[bytes, ...]:
        return tuple(row[0] for row in self._all(
            """SELECT pp.user_id FROM agreement_parties ap
               JOIN project_participants pp ON pp.project_id=ap.project_id
                 AND pp.project_participant_id=ap.project_participant_id
               WHERE ap.project_id=? AND ap.agreement_id=? AND ap.party_role='EXECUTOR'""",
            (project_id, agreement_id),
        ))

    def count_version_confirmations(self, version_id: bytes) -> int:
        row = self._one(
            "SELECT COUNT(*) FROM agreement_version_confirmations WHERE agreement_version_id=?",
            (version_id,),
        )
        return int(row[0])

    def get_execution_handoff(self, project_id: bytes, case_id: bytes,
                                agreement_id: bytes, version_id: bytes) -> Any:
        return self._one(
            """SELECT execution_handoff_id FROM execution_handoffs
               WHERE project_id=? AND onboarding_case_id=? AND agreement_id=?
                 AND agreement_version_id=?""",
            (project_id, case_id, agreement_id, version_id),
        )

    def create_execution_handoff(self, record: Any) -> None:
        self._write(
            """INSERT INTO execution_handoffs
               (execution_handoff_id,project_id,onboarding_case_id,agreement_id,
                agreement_version_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,?,'READY',?,?)""",
            (record["id"], record["project_id"], record["case_id"], record["agreement_id"],
             record["version_id"], record["created_at"], record["created_by_user_id"]),
        )

    def get_latest_termination_request_actor(self, project_id: bytes, case_id: bytes) -> Any:
        return self._one(
            """SELECT e.actor_user_id FROM onboarding_case_events e
               JOIN onboarding_cases c ON c.onboarding_case_id=e.onboarding_case_id
               WHERE c.project_id=? AND e.onboarding_case_id=?
                 AND e.event_type='TERMINATION_REQUESTED'
               ORDER BY e.occurred_at DESC,e.onboarding_case_event_id DESC LIMIT 1""",
            (project_id, case_id),
        )


class SQLiteProjectAccessRepository(_WriteBase, ProjectAccessRepository):
    """SQLite adapter for Project invitation, verified claim and participant-role lifecycle."""

    def create_invitation(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_invitations
               (invitation_id,project_id,token_hash,target_role_code,invitation_type,
                target_email_salt,target_email_hash,status,expires_at,created_at,created_by_user_id)
               VALUES(?,?,?,?,?,?,?,'PENDING',?,?,?)""",
            (record["invitation_id"], record["project_id"], record["token_hash"],
             record["target_role_code"], record["invitation_type"],
             record.get("target_email_salt"), record.get("target_email_hash"),
             record["expires_at"], record["created_at"], record["created_by_user_id"]),
        )

    def revoke_invitation(self, project_id: bytes, invitation_id: bytes,
                          revoked_at: str, actor_user_id: bytes) -> int:
        return self._write(
            """UPDATE project_invitations
                  SET status='REVOKED',revoked_at=?,revoked_by_user_id=?
                WHERE invitation_id=? AND project_id=? AND status='PENDING'""",
            (revoked_at, actor_user_id, invitation_id, project_id),
        ).rowcount

    def get_invitation_claim_context(self, token_hash: bytes) -> Any:
        return self._one(
            """SELECT i.invitation_id,i.project_id,i.target_role_code,i.status,
                      i.expires_at,p.workspace_id,i.created_by_user_id,p.status,
                      i.invitation_type,i.target_email_salt,i.target_email_hash
                 FROM project_invitations i JOIN projects p ON p.project_id=i.project_id
                WHERE i.token_hash=?""",
            (token_hash,),
        )

    def get_project_role_id(self, role_code: str) -> Any:
        return self._one(
            "SELECT project_role_id FROM project_roles WHERE code=? COLLATE BINARY",
            (role_code,),
        )

    def get_external_identity_mapping(self, issuer: str, subject: str) -> Any:
        rows = self._all(
            """SELECT m.user_id,m.status,u.status FROM external_identity_mappings m
                 JOIN users u ON u.user_id=m.user_id
                WHERE m.issuer=? COLLATE BINARY AND m.subject=? COLLATE BINARY LIMIT 2""",
            (issuer, subject),
        )
        if len(rows) > 1:
            raise CommandError("INTERNAL_ERROR", "external identity uniqueness invariant failed")
        return rows[0] if rows else None

    def create_user_and_identity_mapping(self, *, user_id: bytes, mapping_id: bytes,
                                         issuer: str, subject: str, created_at: str,
                                         created_by_user_id: bytes) -> None:
        self._write(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            (user_id, created_at),
        )
        self._write(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,'ACTIVE',?,?)""",
            (mapping_id, issuer, subject, user_id, created_at, created_by_user_id),
        )

    def has_active_participant(self, project_id: bytes, user_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM project_participants
                WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (project_id, user_id),
        ) is not None

    def has_pending_join_request(self, project_id: bytes, user_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM project_join_requests
                WHERE project_id=? AND user_id=? AND status='PENDING'""",
            (project_id, user_id),
        ) is not None

    def create_join_request(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_join_requests
               (join_request_id,invitation_id,project_id,user_id,target_role_code,status,requested_at)
               VALUES(?,?,?,?,?,'PENDING',?)""",
            (record["join_request_id"], record["invitation_id"], record["project_id"],
             record["user_id"], record["target_role_code"], record["requested_at"]),
        )

    def claim_personal_invitation(self, invitation_id: bytes, user_id: bytes,
                                  claimed_at: str) -> int:
        return self._write(
            """UPDATE project_invitations
                  SET status='CLAIMED',claimed_at=?,claimed_by_user_id=?
                WHERE invitation_id=? AND status='PENDING' AND expires_at>?""",
            (claimed_at, user_id, invitation_id, claimed_at),
        ).rowcount

    def get_join_request(self, project_id: bytes, join_request_id: bytes) -> Any:
        return self._one(
            """SELECT user_id,target_role_code,status FROM project_join_requests
                WHERE join_request_id=? AND project_id=?""",
            (join_request_id, project_id),
        )

    def get_project_status(self, project_id: bytes) -> str | None:
        row = self._one("SELECT status FROM projects WHERE project_id=?", (project_id,))
        return None if row is None else row[0]

    def list_participant_lifecycle(self, project_id: bytes, user_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT project_participant_id,status,left_at FROM project_participants
                WHERE project_id=? AND user_id=?""",
            (project_id, user_id),
        ))

    def reactivate_participant(self, project_id: bytes, participant_id: bytes,
                               user_id: bytes) -> int:
        return self._write(
            """UPDATE project_participants SET status='ACTIVE',left_at=NULL
                WHERE project_participant_id=? AND project_id=? AND user_id=?
                  AND status='LEFT' AND left_at IS NOT NULL""",
            (participant_id, project_id, user_id),
        ).rowcount

    def create_participant(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            (record["participant_id"], record["project_id"], record["user_id"],
             record["joined_at"]),
        )

    def create_role_assignment(self, record: Any) -> None:
        self._write(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            (record["assignment_id"], record["participant_id"], record["role_id"],
             record["valid_from"], record["assigned_by_user_id"]),
        )

    def set_join_request_status(self, project_id: bytes, join_request_id: bytes, status: str,
                                reviewed_at: str, reviewed_by_user_id: bytes, reason: str) -> int:
        return self._write(
            """UPDATE project_join_requests SET status=?,reviewed_at=?,
                   reviewed_by_user_id=?,decision_reason=?
                WHERE join_request_id=? AND project_id=? AND status='PENDING'""",
            (status, reviewed_at, reviewed_by_user_id, reason, join_request_id, project_id),
        ).rowcount

    def is_active_participant(self, project_id: bytes, participant_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM project_participants
                WHERE project_participant_id=? AND project_id=?
                  AND status='ACTIVE' AND left_at IS NULL""",
            (participant_id, project_id),
        ) is not None

    def has_active_role_assignment(self, participant_id: bytes, role_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM project_role_assignments
                WHERE project_participant_id=? AND project_role_id=? AND valid_to IS NULL""",
            (participant_id, role_id),
        ) is not None

    def list_active_role_assignments(self, participant_id: bytes, role_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT role_assignment_id FROM project_role_assignments
                WHERE project_participant_id=? AND project_role_id=? AND valid_to IS NULL
                LIMIT 2""",
            (participant_id, role_id),
        ))

    def revoke_role_assignment(self, assignment_id: bytes, revoked_at: str) -> int:
        return self._write(
            "UPDATE project_role_assignments SET valid_to=? WHERE role_assignment_id=? AND valid_to IS NULL",
            (revoked_at, assignment_id),
        ).rowcount

    def get_participant_role_facts(self, project_id: bytes, participant_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT pp.user_id,pr.code
                 FROM project_participants pp
                 LEFT JOIN project_role_assignments pra
                   ON pra.project_participant_id=pp.project_participant_id
                  AND pra.valid_to IS NULL
                 LEFT JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                WHERE pp.project_participant_id=? AND pp.project_id=?
                  AND pp.status='ACTIVE' AND pp.left_at IS NULL""",
            (participant_id, project_id),
        ))

    def revoke_active_role_assignments(self, participant_id: bytes, revoked_at: str) -> int:
        return self._write(
            """UPDATE project_role_assignments SET valid_to=?
                WHERE project_participant_id=? AND valid_to IS NULL""",
            (revoked_at, participant_id),
        ).rowcount

    def close_reviewer_assignments(self, project_id: bytes, reviewer_participant_id: bytes,
                                   actor_user_id: bytes, now: str, reason: str) -> int:
        actor = self._one(
            """SELECT project_participant_id FROM project_participants
                WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (project_id, actor_user_id),
        )
        if actor is None:
            raise CommandError("FORBIDDEN", "active actor Project membership is required")
        pending = self._all(
            """SELECT work_log_correction_reviewer_assignment_id,assigned_at
                 FROM work_log_correction_reviewer_assignments
                WHERE project_id=? AND reviewer_project_participant_id=?
                  AND revoked_at IS NULL""",
            (project_id, reviewer_participant_id),
        )
        if any(row[1] >= now for row in pending):
            raise CommandError("STATE_CONFLICT", "clock must advance beyond reviewer assignment time")
        if not pending:
            return 0
        return self._write(
            """UPDATE work_log_correction_reviewer_assignments
                  SET revoked_at=?,revoked_by_project_participant_id=?,revocation_reason=?
                WHERE project_id=? AND reviewer_project_participant_id=? AND revoked_at IS NULL""",
            (now, actor[0], reason, project_id, reviewer_participant_id),
        ).rowcount

    def mark_participant_left(self, project_id: bytes, participant_id: bytes, left_at: str) -> int:
        return self._write(
            """UPDATE project_participants SET status='LEFT',left_at=?
                WHERE project_participant_id=? AND project_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (left_at, participant_id, project_id),
        ).rowcount


class SQLiteWorkRepository(_WriteBase, WorkRepository):
    def get_shared_result_allocation(self, project_id: bytes, allocation_id: bytes) -> Any:
        return self._one(
            """SELECT shared_result_allocation_id,work_item_id,agreement_version_id,
                      agreement_contribution_rule_id,allocation_version_no,total_value,
                      unit_or_currency,status,created_by_user_id,created_at,confirmed_at,
                      reason,supersedes_allocation_id
                 FROM shared_result_allocations
                WHERE project_id=? AND shared_result_allocation_id=?""",
            (project_id, allocation_id),
        )

    def get_latest_shared_result_allocation(
        self, project_id: bytes, work_item_id: bytes, rule_id: bytes,
    ) -> Any:
        return self._one(
            """SELECT shared_result_allocation_id,allocation_version_no,status,agreement_contribution_rule_id
                 FROM shared_result_allocations
                WHERE project_id=? AND work_item_id=?
                  AND agreement_contribution_rule_id=?
                ORDER BY allocation_version_no DESC LIMIT 1""",
            (project_id, work_item_id, rule_id),
        )

    
    def get_current_confirmed_shared_result_allocation(self, project_id: bytes, work_item_id: bytes) -> Any:
        return self._one(
            """SELECT shared_result_allocation_id,allocation_version_no,status,agreement_contribution_rule_id
                 FROM shared_result_allocations
                WHERE project_id=? AND work_item_id=? AND status='CONFIRMED'
                LIMIT 1""",
            (project_id, work_item_id),
        )

    def get_current_confirmed_shared_result_allocation_for_rule(
        self, project_id: bytes, work_item_id: bytes, rule_id: bytes,
    ) -> Any:
        return self._one(
            """SELECT shared_result_allocation_id,allocation_version_no,status,agreement_contribution_rule_id
                 FROM shared_result_allocations
                WHERE project_id=? AND work_item_id=?
                  AND agreement_contribution_rule_id=? AND status='CONFIRMED'
                ORDER BY allocation_version_no DESC LIMIT 1""",
            (project_id, work_item_id, rule_id),
        )

    def create_shared_result_allocation(self, record: Any) -> None:
        self._write(
            """INSERT INTO shared_result_allocations
               (shared_result_allocation_id,project_id,work_item_id,agreement_version_id,
                agreement_contribution_rule_id,allocation_version_no,total_value,unit_or_currency,
                status,created_by_user_id,created_at,confirmed_at,reason,supersedes_allocation_id)
               VALUES(?,?,?,?,?,?,?,?,'DRAFT',?,?,NULL,?,?)""",
            (record["id"], record["project_id"], record["work_item_id"],
             record["agreement_version_id"], record["agreement_contribution_rule_id"],
             record["allocation_version_no"], str(record["total_value"]), record["unit_or_currency"],
             record["created_by_user_id"], record["created_at"], record["reason"],
             record.get("supersedes_allocation_id")),
        )

    def add_shared_result_allocation_line(self, record: Any) -> None:
        self._write(
            """INSERT INTO shared_result_allocation_lines
               (shared_result_allocation_line_id,project_id,shared_result_allocation_id,
                project_participant_id,contribution_input_id,contribution_input_value_id,
                allocated_value,unit_or_currency,rationale)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (record["id"], record["project_id"], record["allocation_id"],
             record["project_participant_id"], record["contribution_input_id"],
             record["contribution_input_value_id"], str(record["allocated_value"]),
             record["unit_or_currency"], record["rationale"]),
        )

    def list_shared_result_allocation_lines(self, project_id: bytes, allocation_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT shared_result_allocation_line_id,project_participant_id,
                      contribution_input_id,contribution_input_value_id,allocated_value,
                      unit_or_currency,rationale
                 FROM shared_result_allocation_lines
                WHERE project_id=? AND shared_result_allocation_id=?
                ORDER BY shared_result_allocation_line_id""",
            (project_id, allocation_id),
        ))

    
    def has_work_log_for_allocation_source(self, project_id: bytes, work_item_id: bytes, input_id: bytes, participant_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM work_logs wl
                 JOIN contribution_inputs ci
                   ON ci.project_id=wl.project_id
                  AND ci.contribution_input_id=wl.contribution_input_id
                  AND ci.project_participant_id=wl.project_participant_id
                WHERE wl.project_id=? AND wl.work_item_id=?
                  AND wl.contribution_input_id=? AND wl.project_participant_id=?
                  AND wl.status='ACTIVE' LIMIT 1""",
            (project_id, work_item_id, input_id, participant_id),
        ) is not None

    def confirm_shared_result_allocation(self, project_id: bytes, allocation_id: bytes, confirmed_at: str) -> int:
        return self._write(
            """UPDATE shared_result_allocations
                  SET status='CONFIRMED',confirmed_at=?
                WHERE project_id=? AND shared_result_allocation_id=? AND status='DRAFT'""",
            (confirmed_at, project_id, allocation_id),
        ).rowcount

    def supersede_shared_result_allocation(self, project_id: bytes, allocation_id: bytes) -> int:
        return self._write(
            """UPDATE shared_result_allocations
                  SET status='SUPERSEDED',confirmed_at=NULL
                WHERE project_id=? AND shared_result_allocation_id=? AND status='CONFIRMED'""",
            (project_id, allocation_id),
        ).rowcount

    
    def withdraw_shared_result_allocation(self, project_id: bytes, allocation_id: bytes) -> int:
        return self._write(
            """UPDATE shared_result_allocations
                  SET status='WITHDRAWN',confirmed_at=NULL,
                      supersedes_allocation_id=CASE WHEN status='DRAFT' THEN NULL ELSE supersedes_allocation_id END
                WHERE project_id=? AND shared_result_allocation_id=?
                  AND status IN ('DRAFT','CONFIRMED')""",
            (project_id, allocation_id),
        ).rowcount
    
    def count_draft_shared_result_allocations(self, project_id: bytes, agreement_id: bytes) -> int:
        return self._one(
            """SELECT COUNT(*) FROM shared_result_allocations a
                 JOIN agreement_versions v ON v.agreement_version_id=a.agreement_version_id
                WHERE a.project_id=? AND v.agreement_id=? AND a.status='DRAFT'""",
            (project_id, agreement_id),
        )[0]

    
    def count_unresolved_shared_result_allocations(self, project_id: bytes, agreement_id: bytes) -> int:
        rows = self._all(
            """SELECT l.shared_result_allocation_line_id,l.allocated_value,
                      l.contribution_input_id,l.project_participant_id,
                      cs.allocated_value,c.status,o.obligation_id,o.executor_participant_id,
                      o.principal,o.currency
                 FROM shared_result_allocations a
                 JOIN agreement_versions v ON v.agreement_version_id=a.agreement_version_id
                 JOIN shared_result_allocation_lines l
                   ON l.project_id=a.project_id
                  AND l.shared_result_allocation_id=a.shared_result_allocation_id
                 LEFT JOIN contribution_sources cs
                   ON cs.shared_result_allocation_line_id=l.shared_result_allocation_line_id
                  AND cs.contribution_input_id=l.contribution_input_id
                 LEFT JOIN contributions c
                   ON c.contribution_id=cs.contribution_id AND c.project_id=a.project_id AND c.status='ACTIVE'
                 LEFT JOIN obligation_sources os
                   ON os.contribution_input_id=l.contribution_input_id
                 LEFT JOIN compensation_obligations o
                   ON o.obligation_id=os.obligation_id
                  AND o.project_id=a.project_id
                  AND o.agreement_version_id=a.agreement_version_id
                WHERE a.project_id=? AND v.agreement_id=? AND a.status='CONFIRMED'
                ORDER BY l.shared_result_allocation_line_id""",
            (project_id, agreement_id),
        )
        by_line = {}
        for row in rows:
            line_id = row[0]
            state = by_line.setdefault(line_id, {
                "allocated": Decimal(row[1]), "recognized": Decimal("0"),
                "input_id": row[2], "participant_id": row[3],
                "obligation_id": row[6], "obligation_executor_id": row[7],
                "obligation_principal": Decimal(row[8]) if row[8] is not None else None,
                "obligation_currency": row[9],
            })
            if row[5] == "ACTIVE" and row[4] is not None:
                state["recognized"] += Decimal(row[4])
            if row[6] is not None:
                state["obligation_id"] = row[6]
                state["obligation_executor_id"] = row[7]
                state["obligation_principal"] = Decimal(row[8])
                state["obligation_currency"] = row[9]

        # Reconcile each obligation against unique allocation lines, not a
        # join-expanded row count. This catches legacy underfunded obligations
        # even when every individual line was fully recognized.
        obligation_lines = {}
        for state in by_line.values():
            obligation_id = state["obligation_id"]
            if obligation_id is None:
                continue
            aggregate = obligation_lines.setdefault(obligation_id, {
                "line_total": Decimal("0.00"),
                "principal": state["obligation_principal"],
                "currency": state["obligation_currency"],
            })
            aggregate["line_total"] += state["allocated"]
            if aggregate["principal"] != state["obligation_principal"]:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "shared-result obligation principal is inconsistent across its allocation sources",
                )
        obligation_mismatches = sum(
            1 for aggregate in obligation_lines.values()
            if aggregate["line_total"] != aggregate["principal"]
        )
        line_mismatches = sum(
            1 for state in by_line.values()
            if state["recognized"] != state["allocated"]
            or state["obligation_id"] is None
            or state["obligation_executor_id"] != state["participant_id"]
        )
        return line_mismatches + obligation_mismatches


    def get_work_item_for_agreement(self, project_id: bytes, work_item_id: bytes, agreement_id: bytes) -> Any:
        """Return existing work under its originating published or superseded version."""
        return self._one(
            """SELECT wi.status,cia.agreement_version_id,av.status
               FROM work_items wi JOIN work_item_agreements cia ON cia.work_item_id=wi.work_item_id
               JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
               JOIN agreements a ON a.agreement_id=av.agreement_id AND a.project_id=wi.project_id
               WHERE wi.project_id=? AND wi.work_item_id=? AND av.agreement_id=?
                 AND av.status IN ('PUBLISHED','SUPERSEDED') AND a.status='ACTIVE'""",
            (project_id, work_item_id, agreement_id),
        )

    def get_work_item_for_completion(self, project_id: bytes, work_item_id: bytes, agreement_id: bytes) -> Any:
        """Allow completion under the originating published or superseded version."""
        return self._one(
            """SELECT wi.status,cia.agreement_version_id,av.status
               FROM work_items wi JOIN work_item_agreements cia ON cia.work_item_id=wi.work_item_id
               JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
               JOIN agreements a ON a.agreement_id=av.agreement_id AND a.project_id=wi.project_id
               WHERE wi.project_id=? AND wi.work_item_id=? AND av.agreement_id=?
                 AND av.status IN ('PUBLISHED','SUPERSEDED') AND a.status='ACTIVE'""",
            (project_id, work_item_id, agreement_id),
        )

    def get_work_item_completion_counts(self, project_id: bytes, work_item_id: bytes) -> Any:
        return self._one(
            """SELECT COUNT(*),COALESCE(SUM(
                    CASE
                      WHEN acr.acceptance_required=1 AND ci.status<>'ACCEPTED' THEN 1
                      ELSE 0
                    END
               ),0)
               FROM work_logs wl JOIN contribution_inputs ci
                 ON ci.project_id=wl.project_id AND ci.contribution_input_id=wl.contribution_input_id
                 AND ci.project_participant_id=wl.project_participant_id
               JOIN agreement_contribution_rules acr
                 ON acr.agreement_contribution_rule_id=ci.agreement_contribution_rule_id
               WHERE wl.project_id=? AND wl.work_item_id=?""",
            (project_id, work_item_id),
        )

    def get_input_for_work_log(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT project_participant_id,status,contribution_type_id,agreement_contribution_rule_id
               FROM contribution_inputs WHERE project_id=? AND contribution_input_id=?""",
            (project_id, input_id),
        )

    def get_rule_for_work_item(self, agreement_version_id: bytes, contribution_type_id: bytes) -> Any:
        return self._one(
            """SELECT agreement_contribution_rule_id FROM agreement_contribution_rules
               WHERE agreement_version_id=? AND contribution_type_id=?""",
            (agreement_version_id, contribution_type_id),
        )

    def has_work_log_under_agreement(self, project_id: bytes, input_id: bytes, agreement_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM work_logs wl JOIN work_item_agreements cia
                 ON cia.work_item_id=wl.work_item_id
               JOIN work_items wi ON wi.project_id=wl.project_id AND wi.work_item_id=wl.work_item_id
               JOIN contribution_inputs ci ON ci.project_id=wl.project_id
                 AND ci.contribution_input_id=wl.contribution_input_id
                 AND ci.project_participant_id=wl.project_participant_id
               JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
               JOIN agreements a ON a.project_id=wi.project_id AND a.agreement_id=av.agreement_id
               AND EXISTS (SELECT 1 FROM agreement_contribution_rules source_rule
                            WHERE source_rule.agreement_version_id=av.agreement_version_id
                              AND source_rule.contribution_type_id=ci.contribution_type_id
                              AND source_rule.agreement_contribution_rule_id=COALESCE(
                                ci.agreement_contribution_rule_id,
                                (SELECT ra.agreement_contribution_rule_id
                                   FROM contribution_input_rule_assignments ra
                                  WHERE ra.project_id=ci.project_id
                                    AND ra.contribution_input_id=ci.contribution_input_id
                                    AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                                      WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                                  ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1)
                              ))
               WHERE wl.project_id=? AND wl.contribution_input_id=?
                 AND av.agreement_id=? AND av.status IN ('PUBLISHED','SUPERSEDED') LIMIT 1""",
            (project_id, input_id, agreement_id),
        ) is not None

    def get_obligation_source_facts(self, project_id: bytes, agreement_version_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT ci.project_participant_id,ci.status,
                      (SELECT COUNT(*) FROM acceptances a
                       WHERE a.contribution_input_id=ci.contribution_input_id
                         AND a.record_status='CURRENT' AND a.decision='ACCEPTED'),
                      (SELECT COUNT(*) FROM work_logs wl JOIN work_item_agreements cia
                         ON cia.work_item_id=wl.work_item_id
                       JOIN work_items wi ON wi.project_id=wl.project_id AND wi.work_item_id=wl.work_item_id
                       JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
                       JOIN agreements a ON a.project_id=wi.project_id AND a.agreement_id=av.agreement_id
                       WHERE wl.project_id=ci.project_id
                         AND wl.contribution_input_id=ci.contribution_input_id
                          AND wl.project_participant_id=ci.project_participant_id
                         AND cia.agreement_version_id=?),
                      (SELECT COUNT(*) FROM verification_records v
                         WHERE v.contribution_input_id=ci.contribution_input_id
                           AND v.record_status='CURRENT' AND v.result='VERIFIED'),
                      (SELECT COUNT(*) FROM agreement_contribution_rules source_rule
                         WHERE source_rule.agreement_version_id=?
                           AND source_rule.contribution_type_id=ci.contribution_type_id
                           AND source_rule.agreement_contribution_rule_id=COALESCE(
                             ci.agreement_contribution_rule_id,
                             (SELECT ra.agreement_contribution_rule_id
                                FROM contribution_input_rule_assignments ra
                               WHERE ra.project_id=ci.project_id
                                 AND ra.contribution_input_id=ci.contribution_input_id
                                 AND NOT EXISTS (
                                   SELECT 1 FROM contribution_input_rule_assignments nx
                                    WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                                 )
                               ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1),
                             (SELECT fallback_rule.agreement_contribution_rule_id
                                FROM agreement_contribution_rules fallback_rule
                               WHERE fallback_rule.agreement_version_id=?
                                 AND fallback_rule.contribution_type_id=ci.contribution_type_id)
                           )),
                      (SELECT source_rule.acceptance_required
                         FROM agreement_contribution_rules source_rule
                        WHERE source_rule.agreement_version_id=?
                          AND source_rule.contribution_type_id=ci.contribution_type_id
                          AND source_rule.agreement_contribution_rule_id=COALESCE(
                            ci.agreement_contribution_rule_id,
                            (SELECT ra.agreement_contribution_rule_id
                               FROM contribution_input_rule_assignments ra
                              WHERE ra.project_id=ci.project_id
                                AND ra.contribution_input_id=ci.contribution_input_id
                                AND NOT EXISTS (
                                  SELECT 1 FROM contribution_input_rule_assignments nx
                                   WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                                )
                              ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1),
                            (SELECT fallback_rule.agreement_contribution_rule_id
                               FROM agreement_contribution_rules fallback_rule
                              WHERE fallback_rule.agreement_version_id=?
                                AND fallback_rule.contribution_type_id=ci.contribution_type_id)
                          )
                        LIMIT 1),
                      (SELECT COUNT(*) FROM (
                         SELECT v.verified_by_participant_id AS participant_id,
                                v.verified_by_user_id AS user_id
                           FROM verification_records v
                          WHERE v.contribution_input_id=ci.contribution_input_id
                            AND v.record_status='CURRENT'
                         UNION ALL
                         SELECT a.decided_by_participant_id,a.decided_by_user_id
                           FROM acceptances a
                          WHERE a.contribution_input_id=ci.contribution_input_id
                            AND a.record_status='CURRENT' AND a.decision='ACCEPTED'
                       ) review_actor
                       LEFT JOIN project_participants reviewer
                         ON reviewer.project_participant_id=review_actor.participant_id
                       WHERE reviewer.project_participant_id IS NULL
                          OR reviewer.project_id<>ci.project_id
                          OR reviewer.user_id<>review_actor.user_id),
                      (SELECT source_rule.shared_result_allocation_required
                         FROM agreement_contribution_rules source_rule
                        WHERE source_rule.agreement_version_id=?
                          AND source_rule.contribution_type_id=ci.contribution_type_id
                          AND source_rule.agreement_contribution_rule_id=COALESCE(
                            ci.agreement_contribution_rule_id,
                            (SELECT ra.agreement_contribution_rule_id
                               FROM contribution_input_rule_assignments ra
                              WHERE ra.project_id=ci.project_id
                                AND ra.contribution_input_id=ci.contribution_input_id
                                AND NOT EXISTS (
                                  SELECT 1 FROM contribution_input_rule_assignments nx
                                   WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                                )
                              ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1),
                            (SELECT fallback_rule.agreement_contribution_rule_id
                               FROM agreement_contribution_rules fallback_rule
                              WHERE fallback_rule.agreement_version_id=?
                                AND fallback_rule.contribution_type_id=ci.contribution_type_id)
                          )
                        LIMIT 1),
                      (SELECT source_rule.agreement_contribution_rule_id
                         FROM agreement_contribution_rules source_rule
                        WHERE source_rule.agreement_version_id=?
                          AND source_rule.contribution_type_id=ci.contribution_type_id
                          AND source_rule.agreement_contribution_rule_id=COALESCE(
                            ci.agreement_contribution_rule_id,
                            (SELECT ra.agreement_contribution_rule_id
                               FROM contribution_input_rule_assignments ra
                              WHERE ra.project_id=ci.project_id
                                AND ra.contribution_input_id=ci.contribution_input_id
                                AND NOT EXISTS (
                                  SELECT 1 FROM contribution_input_rule_assignments nx
                                   WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                                )
                              ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1),
                            (SELECT fallback_rule.agreement_contribution_rule_id
                               FROM agreement_contribution_rules fallback_rule
                              WHERE fallback_rule.agreement_version_id=?
                                AND fallback_rule.contribution_type_id=ci.contribution_type_id)
                          )
                        LIMIT 1)
               FROM contribution_inputs ci
               WHERE ci.project_id=? AND ci.contribution_input_id=?""",
            (agreement_version_id, agreement_version_id, agreement_version_id,
             agreement_version_id, agreement_version_id, agreement_version_id,
             agreement_version_id, agreement_version_id, agreement_version_id,
             project_id, input_id),
        )

    def count_open_work_items(self, project_id: bytes, agreement_id: bytes) -> int:
        row = self._one(
            """SELECT COUNT(*) FROM work_items wi
               JOIN work_item_agreements cia ON cia.work_item_id=wi.work_item_id
               JOIN agreement_versions v ON v.agreement_version_id=cia.agreement_version_id
               JOIN agreements a ON a.agreement_id=v.agreement_id AND a.project_id=wi.project_id
               WHERE wi.project_id=? AND a.project_id=? AND v.agreement_id=?
                 AND wi.status NOT IN ('COMPLETED','CANCELLED')""",
            (project_id, project_id, agreement_id),
        )
        return int(row[0])

    def get_work_item_in_project(self, project_id: bytes, work_item_id: bytes) -> Any:
        return self._one(
            "SELECT work_item_id,project_id,title,description,status FROM work_items WHERE project_id=? AND work_item_id=?",
            (project_id, work_item_id),
        )

    def list_work_items(self, project_id: bytes, filters: Any, *, participant_id: bytes | None = None) -> tuple[Any, ...]:
        agreement_id = filters.get("agreement_id") if isinstance(filters, Mapping) else None
        if not isinstance(agreement_id, bytes) or len(agreement_id) != 16:
            raise CommandError("INVALID_REQUEST", "agreement_id filter is required")
        return tuple(self._all(
            """SELECT wi.work_item_id,wi.title,wi.description,wi.status,
                      COUNT(DISTINCT CASE WHEN ci.contribution_input_id IS NOT NULL THEN wl.work_log_id END),
                      COUNT(DISTINCT CASE WHEN ci.status='ACCEPTED' THEN wl.contribution_input_id END),
                      COUNT(DISTINCT CASE WHEN wl.work_log_id IS NOT NULL
                        AND (ci.contribution_input_id IS NULL
                             OR work_participant.project_participant_id IS NULL) THEN wl.work_log_id END)
               FROM work_items wi
               JOIN work_item_agreements cia ON cia.work_item_id=wi.work_item_id
               JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
               JOIN agreements a ON a.agreement_id=av.agreement_id AND a.project_id=wi.project_id
               LEFT JOIN work_logs wl ON wl.project_id=wi.project_id AND wl.work_item_id=wi.work_item_id
                 AND (? IS NULL OR wl.project_participant_id=?)
               LEFT JOIN contribution_inputs ci
                 ON ci.project_id=wl.project_id AND ci.contribution_input_id=wl.contribution_input_id
                 AND ci.project_participant_id=wl.project_participant_id
               LEFT JOIN project_participants work_participant
                 ON work_participant.project_id=wl.project_id
                AND work_participant.project_participant_id=wl.project_participant_id
               WHERE wi.project_id=? AND a.project_id=? AND av.agreement_id=?
                 AND (? IS NULL OR EXISTS(
                     SELECT 1 FROM work_logs own_wl
                      WHERE own_wl.project_id=wi.project_id
                        AND own_wl.work_item_id=wi.work_item_id
                        AND own_wl.project_participant_id=?
                 ))
               GROUP BY wi.work_item_id,wi.title,wi.description,wi.status
               ORDER BY wi.created_at,wi.work_item_id LIMIT 100""",
            (participant_id, participant_id, project_id, project_id, agreement_id, participant_id, participant_id),
        ))

    def list_work_logs_for_work_item(self, project_id: bytes, work_item_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT wl.work_log_id,wl.project_participant_id,wl.contribution_input_id,
                      wl.started_at,wl.ended_at,wl.quantity,wl.unit,wl.description,wl.status,
                      ci.description,ci.status,pp.project_id,pp.project_participant_id,
                       ci.project_participant_id
               FROM work_logs wl
               JOIN contribution_inputs ci
                 ON ci.project_id=wl.project_id AND ci.contribution_input_id=wl.contribution_input_id
               LEFT JOIN project_participants pp
                 ON pp.project_id=wl.project_id
                AND pp.project_participant_id=wl.project_participant_id
               WHERE wl.project_id=? AND wl.work_item_id=? AND wl.status='ACTIVE'
               ORDER BY wl.created_at,wl.work_log_id LIMIT 200""",
            (project_id,work_item_id),
        ))

    def list_work_logs(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported WorkLog query filters")
        return tuple(self._all(
            """SELECT wl.work_log_id,wl.work_item_id,wl.contribution_input_id,wl.started_at,wl.ended_at,
                      wl.quantity,wl.unit,wl.description,wl.status
               FROM work_logs wl
               JOIN contribution_inputs ci ON ci.project_id=wl.project_id
                 AND ci.contribution_input_id=wl.contribution_input_id
                 AND ci.project_participant_id=wl.project_participant_id
               WHERE wl.project_id=? AND wl.project_participant_id=?
               ORDER BY wl.created_at,wl.work_log_id LIMIT 200""",
            (project_id, participant_id),
        ))

    def create_work_item(self, record: Any) -> None:
        self._write(
            """INSERT INTO work_items
               (work_item_id,project_id,title,description,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,'OPEN',?,?)""",
            (record["id"],record["project_id"],record["title"],record.get("description"),
             record["created_at"],record["created_by_user_id"]),
        )
        self._write(
            "INSERT INTO work_item_agreements(work_item_id,agreement_version_id) VALUES(?,?)",
            (record["id"],record["agreement_version_id"]),
        )

    def complete_work_item(self, project_id: bytes, work_item_id: bytes) -> int:
        return self._write(
            "UPDATE work_items SET status='COMPLETED' WHERE work_item_id=? AND project_id=?",
            (work_item_id, project_id),
        )

    def set_work_item_in_progress(self, project_id: bytes, work_item_id: bytes) -> int:
        return self._write(
            "UPDATE work_items SET status='IN_PROGRESS' WHERE work_item_id=? AND project_id=? AND status='OPEN'",
            (work_item_id, project_id),
        )

    def create_work_log(self, record: Any) -> None:
        self._write(
            """INSERT INTO work_logs
               (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
                created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'ACTIVE')""",
            (record["id"],record["project_id"],record["work_item_id"],record["participant_id"],
             record["input_id"],record["created_by_user_id"],record["started_at"],record.get("ended_at"),
             record.get("quantity"),record.get("unit"),record.get("description"),record["created_at"]),
        )


class SQLiteProjectIncomeRepository(_WriteBase, ProjectIncomeRepository):
    def __init__(self, uow: UnitOfWork):
        super().__init__(uow)
        self._economics = SQLiteContractEconomicsRepository(uow)

    def record_income_event(self, record: Any) -> Any:
        return self._economics.record_income_event(
            event_id=record["id"], project_id=record["project_id"],
            currency=record["currency"], income_amount=record["income_amount"],
            eligible_expenses=record["eligible_expenses"], occurred_at=record["occurred_at"],
            source_reference=record["source_reference"], actor_user_id=record["actor_user_id"],
        )

    def get_income_event_in_project(self, project_id: bytes, event_id: bytes) -> Any:
        return self._one(
            """SELECT income_event_id,project_id,currency,income_amount,eligible_expenses,
                      occurred_at,source_reference,created_by_user_id
               FROM project_income_events WHERE project_id=? AND income_event_id=?""",
            (project_id, event_id),
        )

    def list_income_events(self, project_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ProjectIncome query filters")
        return tuple(self._all(
            """SELECT income_event_id,currency,income_amount,eligible_expenses,occurred_at,
                      source_reference,created_by_user_id
               FROM project_income_events WHERE project_id=?
               ORDER BY occurred_at,income_event_id LIMIT 200""",
            (project_id,),
        ))


class SQLiteCompensationRepository(_WriteBase, CompensationRepository):
    def __init__(self, uow: UnitOfWork):
        super().__init__(uow)
        self._economics = SQLiteContractEconomicsRepository(uow)

    def create_obligation(self, record: Any) -> Any:
        return self._economics.create_obligation(
            obligation_id=record["id"], project_id=record["project_id"],
            agreement_version_id=record["agreement_version_id"],
            executor_participant_id=record["executor_participant_id"],
            currency=record["currency"], principal=record["principal"],
            created_at=record.get("created_at"),
        )

    def get_obligation_for_source(self, input_id: bytes) -> Any:
        return self._one(
            "SELECT obligation_id FROM obligation_sources WHERE contribution_input_id=?",
            (input_id,),
        )

    def add_obligation_source(self, record: Any) -> None:
        self._write(
            "INSERT INTO obligation_sources(obligation_id,contribution_input_id) VALUES(?,?)",
            (record["obligation_id"], record["input_id"]),
        )

    def get_obligation_in_project(self, project_id: bytes, obligation_id: bytes) -> Any:
        return self._one(
            """SELECT o.agreement_version_id,o.currency,o.principal,o.paid,o.executor_participant_id
               FROM compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               WHERE o.project_id=? AND o.obligation_id=?""",
            (project_id, obligation_id),
        )

    def sum_agreement_reserved_principal(
        self, project_id: bytes, agreement_id: bytes, currency: str, *,
        excluding_allocation_id: bytes | None = None,
    ) -> Decimal:
        """Sum obligations plus confirmed allocation lines not yet covered by an obligation.

        Decimal aggregation is performed in Python because SQLite stores exact
        monetary values as canonical decimal TEXT and REAL/SUM would lose precision.
        """
        obligations = self._all(
            """SELECT o.principal
                 FROM compensation_obligations o
                 JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
                WHERE o.project_id=? AND v.agreement_id=? AND o.currency=?""",
            (project_id, agreement_id, currency),
        )
        total = sum((Decimal(row[0]) for row in obligations), Decimal("0.00"))
        allocations = self._all(
            """SELECT l.allocated_value
                 FROM shared_result_allocation_lines l
                 JOIN shared_result_allocations a
                   ON a.project_id=l.project_id
                  AND a.shared_result_allocation_id=l.shared_result_allocation_id
                 JOIN agreement_versions v ON v.agreement_version_id=a.agreement_version_id
                 JOIN repayment_policies rp ON rp.agreement_version_id=a.agreement_version_id
                WHERE a.project_id=? AND v.agreement_id=? AND rp.currency=?
                  AND a.status='CONFIRMED'
                  AND (? IS NULL OR a.shared_result_allocation_id<>?)
                  AND NOT EXISTS (
                      SELECT 1 FROM obligation_sources os
                       WHERE os.contribution_input_id=l.contribution_input_id
                  )
                ORDER BY l.shared_result_allocation_line_id""",
            (project_id, agreement_id, currency, excluding_allocation_id, excluding_allocation_id),
        )
        return total + sum((Decimal(row[0]) for row in allocations), Decimal("0.00"))


    def list_agreement_obligations(self, project_id: bytes, agreement_id: bytes, *, executor_participant_id: bytes | None = None) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT o.obligation_id,o.currency,o.principal,o.paid,
                      o.executor_participant_id,pp.project_id,pp.project_participant_id
               FROM compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               LEFT JOIN project_participants pp
                 ON pp.project_id=o.project_id
                AND pp.project_participant_id=o.executor_participant_id
               WHERE o.project_id=? AND v.agreement_id=?
                 AND (? IS NULL OR o.executor_participant_id=?)
               ORDER BY o.obligation_id""",
            (project_id, agreement_id, executor_participant_id, executor_participant_id),
        ))

    def list_obligation_closure_facts(self, project_id: bytes, agreement_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT o.obligation_id,o.agreement_version_id,o.project_id,
                      o.executor_participant_id,o.currency,o.principal,o.paid,
                      pp.project_id,pp.project_participant_id
               FROM compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               LEFT JOIN project_participants pp
                 ON pp.project_id=o.project_id
                AND pp.project_participant_id=o.executor_participant_id
               WHERE o.project_id=? AND v.agreement_id=?""",
            (project_id, agreement_id),
        ))

    def calculate_outstanding(self, project_id: bytes, obligation_id: bytes) -> Any:
        if self.get_obligation_in_project(project_id, obligation_id) is None:
            raise CommandError("NOT_FOUND", "compensation obligation was not found in this Project")
        return self._economics.get_balance(obligation_id)


class SQLiteLaborCompensationRepository(_WriteBase):
    """Append-only labor compensation persistence with project-scoped checks."""
    from decimal import Decimal as _Decimal

    @staticmethod
    def _amount(value, field="amount"):
        from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
        try:
            if isinstance(value, (float, bool)) or not isinstance(value, (str, int, Decimal)):
                raise ValueError()
            raw = str(value)
            if not raw or len(raw) > 40:
                raise ValueError()
            result = Decimal(raw)
            if not result.is_finite() or result <= 0 or result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) != result:
                raise ValueError()
            return result
        except (InvalidOperation, ValueError, TypeError):
            raise CommandError("INVALID_REQUEST", f"{field} must be a positive exact decimal with at most two places") from None

    @staticmethod
    def _identifier(value, field):
        if not isinstance(value, bytes) or len(value) != 16:
            raise CommandError("INVALID_REQUEST", f"{field} must be a 16-byte identifier")
        return value

    def _sum(self, sql, params=()):
        from decimal import Decimal
        return sum((Decimal(str(row[0])) for row in self._all(sql, params)), Decimal("0"))

    @staticmethod
    def _exact_decimal(value, field):
        from decimal import Decimal, InvalidOperation
        if isinstance(value, (float, bool)) or not isinstance(value, (str, int, Decimal)):
            raise CommandError("INVALID_REQUEST", f"{field} must be exact decimal text")
        try:
            result = Decimal(value)
        except (InvalidOperation, TypeError, ValueError):
            raise CommandError("INVALID_REQUEST", f"{field} must be a decimal") from None
        if not result.is_finite():
            raise CommandError("INVALID_REQUEST", f"{field} must be finite")
        return result

    def _membership_active(self, project_id, scope_type, scope_key, participant_id, at_time):
        if scope_type=="WORK_GROUP":
            row=self._one("SELECT e.event_type FROM project_work_group_membership_events e JOIN project_work_groups g ON g.work_group_id=e.work_group_id WHERE e.project_id=? AND g.group_key=? AND e.project_participant_id=? AND e.occurred_at<=? ORDER BY e.occurred_at DESC,e.membership_event_id DESC LIMIT 1",(project_id,scope_key,participant_id,at_time))
        else:
            row=self._one("SELECT e.event_type FROM project_participation_type_membership_events e JOIN project_participation_types t ON t.participation_type_id=e.participation_type_id WHERE e.project_id=? AND t.type_key=? AND e.project_participant_id=? AND e.occurred_at<=? ORDER BY e.occurred_at DESC,e.membership_event_id DESC LIMIT 1",(project_id,scope_key,participant_id,at_time))
        return row is not None and row[0]=="JOIN"
    def get_accrual_participant(self, project_id, accrual_id):
        row=self._one("SELECT project_participant_id FROM labor_accruals WHERE project_id=? AND labor_accrual_id=?",(project_id,accrual_id))
        return None if row is None else row[0]

    def _scope(self, project_id, scope_id):
        row = self._one("""SELECT agreement_version_id,currency,hourly_rate,risk_coefficient,cash_base_percent
            FROM compensation_scope_terms WHERE project_id=? AND compensation_scope_id=?""", (project_id,scope_id))
        if row is None:
            raise CommandError("NOT_FOUND", "compensation scope was not found in this Project")
        return row

    def _share_percent(self, project_id, scope_id, participant_id):
        from decimal import Decimal
        scope = self._one("SELECT scope_type,project_participant_id FROM compensation_scope_terms WHERE project_id=? AND compensation_scope_id=?", (project_id, scope_id))
        if scope is None:
            raise CommandError("NOT_FOUND", "compensation scope was not found in this Project")
        if scope[0] == "PARTICIPANT":
            if scope[1] != participant_id:
                raise CommandError("DOMAIN_INVARIANT", "participant does not own this compensation scope")
            return Decimal("100")
        row = self._one("SELECT share_percent FROM compensation_scope_participant_shares WHERE project_id=? AND compensation_scope_id=? AND project_participant_id=?", (project_id, scope_id, participant_id))
        if row is None:
            raise CommandError("DOMAIN_INVARIANT", "participant has no immutable share in this compensation scope")
        return Decimal(row[0])

    def _scope_cash_limit(self, project_id, scope_id, base_reduction=None):
        from decimal import Decimal, ROUND_HALF_UP
        scope = self._scope(project_id, scope_id)
        base = self._sum("SELECT amount FROM cash_base_allocations WHERE project_id=? AND compensation_scope_id=?", (project_id, scope_id))
        base -= self._sum("""SELECT ra.amount FROM cash_base_refund_allocations ra JOIN cash_base_allocations a ON a.cash_base_allocation_id=ra.cash_base_allocation_id WHERE a.project_id=? AND a.compensation_scope_id=?""", (project_id, scope_id))
        if base_reduction is not None:
            base -= base_reduction
        if base < 0:
            raise CommandError("DOMAIN_INVARIANT", "refund exceeds the remaining cash base")
        return (base * Decimal(scope[4]) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def _participant_cash_limit(self, project_id, scope_id, participant_id, base_reduction=None):
        from decimal import Decimal, ROUND_HALF_UP
        pool_limit = self._scope_cash_limit(project_id, scope_id, base_reduction)
        share = self._share_percent(project_id, scope_id, participant_id)
        return (pool_limit * share / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def _assert_scope_share_capacity(self, project_id, scope_id, base_reduction):
        from decimal import Decimal
        scope = self._scope(project_id, scope_id)
        kind = self._one("SELECT scope_type,project_participant_id FROM compensation_scope_terms WHERE project_id=? AND compensation_scope_id=?", (project_id, scope_id))
        participants = [kind[1]] if kind[0] == "PARTICIPANT" else [row[0] for row in self._all("SELECT project_participant_id FROM compensation_scope_participant_shares WHERE project_id=? AND compensation_scope_id=? ORDER BY project_participant_id", (project_id, scope_id))]
        self._assert_cash_capacity(project_id, scope_id, Decimal("0"), scope[1], base_reduction=base_reduction)
        for participant_id in participants:
            self._assert_cash_capacity(project_id, scope_id, Decimal("0"), scope[1], participant_id=participant_id, base_reduction=base_reduction)

    def apply(self, operation, project_id, actor_user_id, payload, id_factory, now):
        from decimal import Decimal, ROUND_HALF_UP
        from .labor_compensation import cash_limit
        p = payload
        if operation in ("labor_compensation.work_group.create","labor_compensation.participation_type.create"):
            is_group=operation.endswith("work_group.create")
            id_key="work_group_id" if is_group else "participation_type_id"
            key_name="group_key" if is_group else "type_key"
            table="project_work_groups" if is_group else "project_participation_types"
            ident=self._identifier(p.get(id_key),id_key)
            if set(p)!={id_key,key_name,"display_name"}: raise CommandError("INVALID_REQUEST","invalid project classification payload")
            key=p[key_name]; name=p["display_name"]
            if not isinstance(key,str) or not key.strip() or len(key)>128 or not isinstance(name,str) or not name.strip() or len(name)>200: raise CommandError("INVALID_REQUEST","classification key or display name is invalid")
            self._write(f"INSERT INTO {table}({id_key},project_id,{key_name},display_name,status,created_at,created_by_user_id) VALUES(?,?,?,?,?,?,?)",(ident,project_id,key,name,"ACTIVE",now,actor_user_id))
            return {"action_code":operation,"object_type":"PROJECT_CLASSIFICATION","object_id":ident}
        if operation in ("labor_compensation.work_group.member.join","labor_compensation.work_group.member.leave","labor_compensation.participation_type.member.join","labor_compensation.participation_type.member.leave"):
            is_group="work_group" in operation; is_join=operation.endswith(".join")
            target_key="work_group_id" if is_group else "participation_type_id"
            target_table="project_work_groups" if is_group else "project_participation_types"
            event_table="project_work_group_membership_events" if is_group else "project_participation_type_membership_events"
            event_id=self._identifier(p.get("membership_event_id"),"membership_event_id"); target=self._identifier(p.get(target_key),target_key); participant=self._identifier(p.get("project_participant_id"),"project_participant_id")
            if set(p)!={"membership_event_id",target_key,"project_participant_id","occurred_at"}: raise CommandError("INVALID_REQUEST","invalid project membership event payload")
            if not isinstance(p["occurred_at"],str) or len(p["occurred_at"])!=27: raise CommandError("INVALID_REQUEST","occurred_at must be canonical UTC with six fractional digits")
            try: datetime.strptime(p["occurred_at"],"%Y-%m-%dT%H:%M:%S.%fZ")
            except ValueError: raise CommandError("INVALID_REQUEST","occurred_at must be a valid canonical UTC timestamp") from None
            if self._one(f"SELECT 1 FROM {target_table} WHERE project_id=? AND {target_key}=? AND status=?",(project_id,target,"ACTIVE")) is None: raise CommandError("NOT_FOUND","active project classification was not found")
            if self._one("SELECT 1 FROM project_participants WHERE project_id=? AND project_participant_id=? AND status=?",(project_id,participant,"ACTIVE")) is None: raise CommandError("NOT_FOUND","active project participant was not found")
            previous=self._one(f"SELECT event_type,occurred_at FROM {event_table} WHERE project_id=? AND {target_key}=? AND project_participant_id=? ORDER BY occurred_at DESC,membership_event_id DESC LIMIT 1",(project_id,target,participant))
            active=previous is not None and previous[0]=="JOIN"
            if previous is not None and p["occurred_at"]<=previous[1]: raise CommandError("STATE_CONFLICT","membership events must be appended in strictly increasing effective-time order")
            if active==is_join: raise CommandError("STATE_CONFLICT","membership event does not change current membership state")
            self._write(f"INSERT INTO {event_table}(membership_event_id,project_id,{target_key},project_participant_id,event_type,occurred_at,recorded_at,recorded_by_user_id) VALUES(?,?,?,?,?,?,?,?)",(event_id,project_id,target,participant,"JOIN" if is_join else "LEAVE",p["occurred_at"],now,actor_user_id))
            return {"action_code":operation,"object_type":"PROJECT_MEMBERSHIP_EVENT","object_id":event_id}
        if operation == "labor_compensation.terms.configure":
            required={"compensation_scope_id","agreement_version_id","scope_type","scope_key","project_participant_id","currency","hourly_rate","risk_coefficient","cash_base_percent"}
            if set(p) not in (required, required | {"participant_shares"}): raise CommandError("INVALID_REQUEST","invalid compensation terms payload")
            shares=p.get("participant_shares", [])
            if not isinstance(shares,(list,tuple)): raise CommandError("INVALID_REQUEST","participant_shares must be a list")
            sid=self._identifier(p["compensation_scope_id"],"compensation_scope_id")
            aid=self._identifier(p["agreement_version_id"],"agreement_version_id")
            currency=p["currency"]
            if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isupper(): raise CommandError("INVALID_REQUEST","currency must be uppercase ISO-style code")
            if p["scope_type"] not in ("PARTICIPANT","WORK_GROUP","PARTICIPATION_TYPE"): raise CommandError("INVALID_REQUEST","unsupported compensation scope type")
            if not isinstance(p["scope_key"],str) or not p["scope_key"].strip() or len(p["scope_key"])>128: raise CommandError("INVALID_REQUEST","scope_key is invalid")
            participant=p["project_participant_id"]
            if p["scope_type"]=="PARTICIPANT":
                self._identifier(participant,"project_participant_id")
                if self._one("SELECT 1 FROM project_participants WHERE project_id=? AND project_participant_id=? AND status='ACTIVE'",(project_id,participant)) is None: raise CommandError("DOMAIN_INVARIANT","participant compensation scope requires an active project participant")
            else:
                if participant is not None: raise CommandError("INVALID_REQUEST","group/type scope must not carry project_participant_id")
                table,keycol = ("project_work_groups","group_key") if p["scope_type"]=="WORK_GROUP" else ("project_participation_types","type_key")
                if self._one(f"SELECT 1 FROM {table} WHERE project_id=? AND {keycol}=? AND status='ACTIVE'",(project_id,p["scope_key"])) is None: raise CommandError("DOMAIN_INVARIANT","scope key must identify an active project group or participation type")
            rate=self._amount(p["hourly_rate"],"hourly_rate")
            risk=self._exact_decimal(p["risk_coefficient"],"risk_coefficient"); percent=self._exact_decimal(p["cash_base_percent"],"cash_base_percent")
            if not risk.is_finite() or risk<=0 or not percent.is_finite() or percent<0 or percent>100: raise CommandError("INVALID_REQUEST","risk coefficient or cash-base percent is invalid")
            version=self._one("""SELECT ag.project_id,v.status FROM agreement_versions v JOIN agreements ag ON ag.agreement_id=v.agreement_id WHERE v.agreement_version_id=?""",(aid,))
            if version is None or version[0]!=project_id or version[1]!="PUBLISHED": raise CommandError("DOMAIN_INVARIANT","terms require a published AgreementVersion in this Project")
            normalized_shares=[]; share_total=Decimal("0"); seen_participants=set()
            if p["scope_type"]=="PARTICIPANT":
                if shares: raise CommandError("INVALID_REQUEST","PARTICIPANT scope uses an implicit 100% share and must not carry participant_shares")
            else:
                if not shares: raise CommandError("DOMAIN_INVARIANT","collective compensation scope requires explicit participant shares")
                for item in shares:
                    if not isinstance(item,Mapping) or set(item)!={"project_participant_id","share_percent"}: raise CommandError("INVALID_REQUEST","each participant share requires project_participant_id and share_percent")
                    share_participant=self._identifier(item["project_participant_id"],"share project_participant_id")
                    share=self._exact_decimal(item["share_percent"],"share_percent")
                    if share<=0 or share>100: raise CommandError("DOMAIN_INVARIANT","each participant share must be greater than zero and at most 100")
                    if share_participant in seen_participants: raise CommandError("INVALID_REQUEST","participant share entries must be unique")
                    if self._one("SELECT 1 FROM project_participants WHERE project_id=? AND project_participant_id=? AND status='ACTIVE'",(project_id,share_participant)) is None: raise CommandError("DOMAIN_INVARIANT","every share owner must be an active participant in this Project")
                    if not self._membership_active(project_id,p["scope_type"],p["scope_key"],share_participant,now): raise CommandError("DOMAIN_INVARIANT","every share owner must be an active member of the compensation scope when terms are configured")
                    seen_participants.add(share_participant); share_total+=share
                    normalized_shares.append((share_participant,str(share)))
                idcol="work_group_id" if p["scope_type"]=="WORK_GROUP" else "participation_type_id"
                event_table="project_work_group_membership_events" if p["scope_type"]=="WORK_GROUP" else "project_participation_type_membership_events"
                member_rows=self._all(f"SELECT DISTINCT e.project_participant_id FROM {event_table} e JOIN {table} c ON c.{idcol}=e.{idcol} WHERE e.project_id=? AND c.{keycol}=?",(project_id,p["scope_key"]))
                active_members={member_id for (member_id,) in member_rows if self._membership_active(project_id,p["scope_type"],p["scope_key"],member_id,now)}
                if active_members != seen_participants: raise CommandError("DOMAIN_INVARIANT","participant shares must cover every active member of the collective compensation scope exactly once")
                if share_total != Decimal("100"): raise CommandError("DOMAIN_INVARIANT","participant shares must sum to exactly 100 percent")
            self._write("""INSERT INTO compensation_scope_terms(compensation_scope_id,project_id,agreement_version_id,scope_type,scope_key,project_participant_id,currency,hourly_rate,risk_coefficient,cash_base_percent,created_at,created_by_user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (sid,project_id,aid,p["scope_type"],p["scope_key"],participant,currency,str(rate),str(risk),str(percent),now,actor_user_id))
            for share_participant,share_percent in normalized_shares:
                self._write("""INSERT INTO compensation_scope_participant_shares(project_id,compensation_scope_id,project_participant_id,share_percent,created_at,created_by_user_id) VALUES(?,?,?,?,?,?)""",(project_id,sid,share_participant,share_percent,now,actor_user_id))
            return {"action_code":operation,"object_type":"COMPENSATION_SCOPE","object_id":sid}

        if operation == "labor_compensation.cash.record":
            required={"cash_contribution_id","project_participant_id","currency","amount","received_at","source_reference"}
            if set(p)!=required: raise CommandError("INVALID_REQUEST","invalid cash contribution payload")
            cid=self._identifier(p["cash_contribution_id"],"cash_contribution_id"); participant=self._identifier(p["project_participant_id"],"project_participant_id")
            amount=self._amount(p["amount"]); currency=p["currency"]
            if not isinstance(p["received_at"],str) or len(p["received_at"])!=27: raise CommandError("INVALID_REQUEST","received_at must be canonical UTC with six fractional digits")
            try: datetime.strptime(p["received_at"],"%Y-%m-%dT%H:%M:%S.%fZ")
            except ValueError: raise CommandError("INVALID_REQUEST","received_at must be a valid canonical UTC timestamp") from None
            if not isinstance(currency,str) or len(currency)!=3 or not currency.isascii() or not currency.isupper() or not currency.isalpha(): raise CommandError("INVALID_REQUEST","invalid currency")
            if not isinstance(p["source_reference"],str) or not p["source_reference"].strip() or len(p["source_reference"])>200: raise CommandError("INVALID_REQUEST","source_reference is invalid")
            self._write("""INSERT INTO cash_contributions(cash_contribution_id,project_id,project_participant_id,currency,amount,received_at,source_reference,recorded_at,recorded_by_user_id) VALUES(?,?,?,?,?,?,?,?,?)""",
                (cid,project_id,participant,currency,str(amount),p["received_at"],p["source_reference"],now,actor_user_id))
            return {"action_code":operation,"object_type":"CASH_CONTRIBUTION","object_id":cid}

        if operation == "labor_compensation.cash.allocate":
            required={"cash_base_allocation_id","cash_contribution_id","compensation_scope_id","amount","allocated_at"}
            if set(p)!=required: raise CommandError("INVALID_REQUEST","invalid cash-base allocation payload")
            xid=self._identifier(p["cash_base_allocation_id"],"cash_base_allocation_id"); cid=self._identifier(p["cash_contribution_id"],"cash_contribution_id"); sid=self._identifier(p["compensation_scope_id"],"compensation_scope_id"); amount=self._amount(p["amount"])
            scope=self._scope(project_id,sid)
            cash=self._one("SELECT project_participant_id,currency,amount,received_at FROM cash_contributions WHERE project_id=? AND cash_contribution_id=?",(project_id,cid))
            scope_kind=self._one("SELECT scope_type,project_participant_id,scope_key FROM compensation_scope_terms WHERE project_id=? AND compensation_scope_id=?",(project_id,sid))
            if cash is None or cash[1]!=scope[1]: raise CommandError("DOMAIN_INVARIANT","cash contribution and compensation scope currency/project must match")
            if scope_kind[0]=="PARTICIPANT" and cash[0]!=scope_kind[1]: raise CommandError("DOMAIN_INVARIANT","participant cash can only fund that participant's compensation scope")
            if scope_kind[0]!="PARTICIPANT":
                if not self._membership_active(project_id,scope_kind[0],scope_kind[2],cash[0],cash[3]): raise CommandError("DOMAIN_INVARIANT","cash contributor must belong to the compensation scope when cash was received")
                self._share_percent(project_id,sid,cash[0])
            used=self._sum("SELECT amount FROM cash_base_allocations WHERE project_id=? AND cash_contribution_id=?",(project_id,cid))
            refunded=self._sum("""SELECT ra.amount FROM cash_base_refund_allocations ra JOIN cash_base_refunds r ON r.cash_base_refund_id=ra.cash_base_refund_id WHERE r.project_id=? AND r.cash_contribution_id=?""",(project_id,cid))
            if used+amount>Decimal(cash[2]): raise CommandError("DOMAIN_INVARIANT","cash-base allocations exceed the original contribution amount; refunded slices cannot be reallocated")
            self._write("""INSERT INTO cash_base_allocations(cash_base_allocation_id,project_id,cash_contribution_id,compensation_scope_id,currency,amount,allocated_at,allocated_by_user_id) VALUES(?,?,?,?,?,?,?,?)""",(xid,project_id,cid,sid,scope[1],str(amount),p["allocated_at"],actor_user_id))
            return {"action_code":operation,"object_type":"CASH_BASE_ALLOCATION","object_id":xid}

        if operation == "labor_compensation.cash.refund":
            required={"cash_base_refund_id","cash_contribution_id","currency","amount","refunded_at","source_reference","allocations"}
            if set(p)!=required or not isinstance(p["allocations"],(list,tuple)) or not p["allocations"]: raise CommandError("INVALID_REQUEST","invalid cash refund payload")
            rid=self._identifier(p["cash_base_refund_id"],"cash_base_refund_id"); cid=self._identifier(p["cash_contribution_id"],"cash_contribution_id"); amount=self._amount(p["amount"])
            cash=self._one("SELECT currency,amount FROM cash_contributions WHERE project_id=? AND cash_contribution_id=?",(project_id,cid))
            if cash is None or cash[0]!=p["currency"]: raise CommandError("DOMAIN_INVARIANT","refund currency/project does not match cash contribution")
            if not isinstance(p["source_reference"],str) or not p["source_reference"].strip() or len(p["source_reference"])>200: raise CommandError("INVALID_REQUEST","refund source_reference is invalid")
            parts=[]; total=Decimal("0"); seen_bases=set()
            for item in p["allocations"]:
                if not isinstance(item,Mapping) or set(item)!={"cash_base_allocation_id","amount"}: raise CommandError("INVALID_REQUEST","invalid refund allocation item")
                base=self._identifier(item["cash_base_allocation_id"],"cash_base_allocation_id")
                if base in seen_bases: raise CommandError("INVALID_REQUEST","duplicate original cash-base slice in refund allocation")
                seen_bases.add(base)
                part=self._amount(item["amount"]); total+=part
                row=self._one("SELECT amount FROM cash_base_allocations WHERE project_id=? AND cash_contribution_id=? AND cash_base_allocation_id=?",(project_id,cid,base))
                if row is None: raise CommandError("NOT_FOUND","refund target is not an original cash-base slice")
                already=self._sum("SELECT amount FROM cash_base_refund_allocations WHERE project_id=? AND cash_base_allocation_id=?",(project_id,base))
                if already+part>Decimal(row[0]): raise CommandError("DOMAIN_INVARIANT","refund exceeds original cash-base slice")
                parts.append((base,part))
            if total!=amount: raise CommandError("DOMAIN_INVARIANT","refund must be fully allocated to original cash-base slices")
            refund_by_scope={}
            for base,part in parts:
                scope_row=self._one("SELECT compensation_scope_id,currency FROM cash_base_allocations WHERE project_id=? AND cash_base_allocation_id=?",(project_id,base))
                refund_by_scope[scope_row[0]]=refund_by_scope.get(scope_row[0],Decimal("0"))+part
            for scope_id,scope_refund in refund_by_scope.items():
                self._assert_scope_share_capacity(project_id,scope_id,scope_refund)
            self._write("""INSERT INTO cash_base_refunds(cash_base_refund_id,project_id,cash_contribution_id,currency,amount,refunded_at,source_reference,recorded_at,recorded_by_user_id) VALUES(?,?,?,?,?,?,?,?,?)""",(rid,project_id,cid,p["currency"],str(amount),p["refunded_at"],p["source_reference"],now,actor_user_id))
            for base,part in parts:
                self._write("""INSERT INTO cash_base_refund_allocations(cash_base_refund_allocation_id,project_id,cash_base_refund_id,cash_base_allocation_id,amount,allocated_at,allocated_by_user_id) VALUES(?,?,?,?,?,?,?)""",(id_factory(),project_id,rid,base,str(part),now,actor_user_id))
            return {"action_code":operation,"object_type":"CASH_BASE_REFUND","object_id":rid}

        if operation == "labor_compensation.labor.accrue":
            required={"labor_accrual_id","contribution_id","compensation_scope_id"}
            if set(p)!=required: raise CommandError("INVALID_REQUEST","invalid labor accrual payload")
            aid=self._identifier(p["labor_accrual_id"],"labor_accrual_id"); cid=self._identifier(p["contribution_id"],"contribution_id"); sid=self._identifier(p["compensation_scope_id"],"compensation_scope_id")
            scope=self._scope(project_id,sid)
            existing=self._one(
                "SELECT labor_accrual_id FROM labor_accruals WHERE project_id=? AND contribution_id=?",
                (project_id,cid),
            )
            if existing is not None:
                raise CommandError("STATE_CONFLICT","recognized contribution has already been accrued in this Project")
            source_inputs=self._all("SELECT DISTINCT contribution_input_id FROM contribution_sources WHERE contribution_id=? ORDER BY contribution_input_id",(cid,))
            if not source_inputs: raise CommandError("DOMAIN_INVARIANT","recognized contribution must have at least one source input")
            source_rows=[]
            for (input_id,) in source_inputs:
                rows=self._all("SELECT c.project_participant_id,ci.contribution_input_id,mi.measurement_record_id,mi.measured_value,mi.unit,a.acceptance_id,acr.agreement_version_id,c.recognized_at FROM contributions c JOIN contribution_sources cs ON cs.contribution_id=c.contribution_id AND cs.contribution_input_id=? JOIN contribution_inputs ci ON ci.project_id=c.project_id AND ci.contribution_input_id=cs.contribution_input_id AND ci.project_participant_id=c.project_participant_id JOIN agreement_contribution_rules acr ON acr.agreement_contribution_rule_id=ci.agreement_contribution_rule_id AND acr.contribution_type_id=c.contribution_type_id JOIN measurement_records mi ON mi.project_id=c.project_id AND mi.contribution_input_id=cs.contribution_input_id AND mi.method_version_id=acr.method_version_id AND mi.status='CURRENT' JOIN acceptances a ON a.contribution_input_id=cs.contribution_input_id AND a.record_status='CURRENT' AND a.decision='ACCEPTED' WHERE c.project_id=? AND c.contribution_id=? AND c.status='ACTIVE' AND mi.unit='NORM_HOUR' ORDER BY mi.recorded_at DESC",(input_id,project_id,cid))
                if len(rows)!=1: raise CommandError("DOMAIN_INVARIANT","each source input must have exactly one current accepted NORM_HOUR measurement under its agreed method version")
                source_rows.append(rows[0])
            source=source_rows[0]
            if any(row[0]!=source[0] or row[6]!=scope[0] for row in source_rows): raise CommandError("DOMAIN_INVARIANT","all source inputs must belong to the same participant and AgreementVersion as the compensation terms")
            scope_kind=self._one("SELECT scope_type,scope_key,project_participant_id FROM compensation_scope_terms WHERE project_id=? AND compensation_scope_id=?",(project_id,sid))
            if scope_kind[0]=="PARTICIPANT":
                if scope_kind[2]!=source[0]: raise CommandError("DOMAIN_INVARIANT","participant compensation scope does not match the contribution owner")
            elif not self._membership_active(project_id,scope_kind[0],scope_kind[1],source[0],source[7]):
                raise CommandError("DOMAIN_INVARIANT","contribution owner did not belong to the compensation scope when the contribution was recognized")
            if scope_kind[0] != "PARTICIPANT": self._share_percent(project_id,sid,source[0])
            hours=sum((Decimal(str(row[3])) for row in source_rows),Decimal("0")); rate=Decimal(scope[2]); risk=Decimal(scope[3])
            if hours<=0: raise CommandError("DOMAIN_INVARIANT","accepted norm-hours must be positive")
            amount=(hours*rate*risk).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)
            self._write("INSERT INTO labor_accruals(labor_accrual_id,project_id,contribution_id,contribution_input_id,project_participant_id,agreement_version_id,compensation_scope_id,measurement_record_id,acceptance_id,currency,accepted_norm_hours,hourly_rate_snapshot,risk_coefficient_snapshot,amount,accrued_at,accrued_by_user_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(aid,project_id,cid,source[1],source[0],scope[0],sid,source[2],source[5],scope[1],str(hours),str(rate),str(risk),str(amount),now,actor_user_id))
            for row in source_rows:
                self._write("INSERT INTO labor_accrual_sources(labor_accrual_source_id,project_id,labor_accrual_id,contribution_input_id,measurement_record_id,acceptance_id,accepted_norm_hours,recorded_at) VALUES(?,?,?,?,?,?,?,?)",(id_factory(),project_id,aid,row[1],row[2],row[5],str(Decimal(str(row[3]))),now))
            return {"action_code":operation,"object_type":"LABOR_ACCRUAL","object_id":aid}

        if operation == "labor_compensation.payout.request":
            required={"payout_request_id","labor_accrual_id","amount"}
            if set(p)!=required: raise CommandError("INVALID_REQUEST","invalid payout request payload")
            rid=self._identifier(p["payout_request_id"],"payout_request_id"); aid=self._identifier(p["labor_accrual_id"],"labor_accrual_id"); amount=self._amount(p["amount"])
            accrual=self._one("SELECT project_participant_id,currency,amount,compensation_scope_id FROM labor_accruals WHERE project_id=? AND labor_accrual_id=?",(project_id,aid))
            if accrual is None: raise CommandError("NOT_FOUND","labor accrual was not found")
            self._assert_disposition_capacity(project_id,aid,amount,accrual[2],exclude_request=None)
            self._assert_cash_capacity(project_id,accrual[3],amount,accrual[1],participant_id=accrual[0])
            self._write("""INSERT INTO compensation_payout_requests(payout_request_id,project_id,labor_accrual_id,project_participant_id,currency,amount,confirmed_at,recorded_at) VALUES(?,?,?,?,?,?,?,?)""",(rid,project_id,aid,accrual[0],accrual[1],str(amount),now,now))
            return {"action_code":operation,"object_type":"PAYOUT_REQUEST","object_id":rid}

        if operation == "labor_compensation.payout.execute":
            required={"payout_execution_id","payout_request_id","amount","currency","executed_at","evidence_reference"}
            if set(p)!=required: raise CommandError("INVALID_REQUEST","invalid payout execution payload")
            eid=self._identifier(p["payout_execution_id"],"payout_execution_id"); rid=self._identifier(p["payout_request_id"],"payout_request_id"); amount=self._amount(p["amount"])
            req=self._one("""SELECT r.labor_accrual_id,r.currency,r.amount,r.project_participant_id,a.compensation_scope_id,a.amount
                FROM compensation_payout_requests r JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id
                WHERE r.project_id=? AND r.payout_request_id=?""",(project_id,rid))
            if req is None or req[1]!=p["currency"]: raise CommandError("NOT_FOUND","payout request or currency was not found")
            self._assert_fifo(project_id,req[4],req[3],rid)
            executed=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(rid,))
            cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(rid,))
            if executed+cancelled+amount>Decimal(req[2]): raise CommandError("DOMAIN_INVARIANT","execution exceeds remaining payout reservation")
            self._assert_cash_capacity(project_id,req[4],amount,req[1],participant_id=req[3],current_request=rid,execution=True)
            self._write("""INSERT INTO compensation_payout_executions(payout_execution_id,payout_request_id,amount,currency,executed_at,evidence_reference,recorded_by_user_id) VALUES(?,?,?,?,?,?,?)""",(eid,rid,str(amount),p["currency"],p["executed_at"],p["evidence_reference"],actor_user_id))
            return {"action_code":operation,"object_type":"PAYOUT_EXECUTION","object_id":eid}

        if operation == "labor_compensation.payout.cancel":
            required={"payout_cancellation_id","payout_request_id","amount","cancelled_at","reason"}
            if set(p)!=required: raise CommandError("INVALID_REQUEST","invalid payout cancellation payload")
            xid=self._identifier(p["payout_cancellation_id"],"payout_cancellation_id"); rid=self._identifier(p["payout_request_id"],"payout_request_id"); amount=self._amount(p["amount"])
            req=self._one("SELECT labor_accrual_id,amount FROM compensation_payout_requests WHERE project_id=? AND payout_request_id=?",(project_id,rid))
            if req is None: raise CommandError("NOT_FOUND","payout request was not found")
            executed=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(rid,))
            cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(rid,))
            if executed+cancelled+amount>Decimal(req[1]): raise CommandError("DOMAIN_INVARIANT","cancellation exceeds remaining reservation")
            self._write("""INSERT INTO compensation_payout_cancellations(payout_cancellation_id,payout_request_id,amount,cancelled_at,reason,recorded_by_user_id) VALUES(?,?,?,?,?,?)""",(xid,rid,str(amount),p["cancelled_at"],p["reason"],actor_user_id))
            return {"action_code":operation,"object_type":"PAYOUT_CANCELLATION","object_id":xid}

        if operation == "labor_compensation.reinvestment.record":
            required={"reinvestment_id","labor_accrual_id","amount","decision_reference"}
            if set(p)!=required: raise CommandError("INVALID_REQUEST","invalid reinvestment payload")
            xid=self._identifier(p["reinvestment_id"],"reinvestment_id"); aid=self._identifier(p["labor_accrual_id"],"labor_accrual_id"); amount=self._amount(p["amount"])
            accrual=self._one("SELECT project_participant_id,agreement_version_id,currency,amount FROM labor_accruals WHERE project_id=? AND labor_accrual_id=?",(project_id,aid))
            if accrual is None: raise CommandError("NOT_FOUND","labor accrual was not found")
            self._assert_disposition_capacity(project_id,aid,amount,accrual[3],exclude_request=None)
            self._write("""INSERT INTO compensation_reinvestments(reinvestment_id,project_id,labor_accrual_id,project_participant_id,agreement_version_id,currency,amount,decision_reference,status,recorded_at,recorded_by_user_id) VALUES(?,?,?,?,?,?,?,?,'ACCOUNTING_ONLY',?,?)""",(xid,project_id,aid,accrual[0],accrual[1],accrual[2],str(amount),p["decision_reference"],now,actor_user_id))
            return {"action_code":operation,"object_type":"COMPENSATION_REINVESTMENT","object_id":xid}
        raise CommandError("INVALID_REQUEST","unknown labor-compensation operation")

    def _assert_disposition_capacity(self, project_id, accrual_id, amount, accrued, exclude_request=None):
        from decimal import Decimal
        paid=self._sum("""SELECT e.amount FROM compensation_payout_executions e JOIN compensation_payout_requests r ON r.payout_request_id=e.payout_request_id WHERE r.project_id=? AND r.labor_accrual_id=?""",(project_id,accrual_id))
        reinvested=self._sum("SELECT amount FROM compensation_reinvestments WHERE project_id=? AND labor_accrual_id=?",(project_id,accrual_id))
        pending=Decimal("0")
        for request_id, request_amount in self._all("SELECT payout_request_id,amount FROM compensation_payout_requests WHERE project_id=? AND labor_accrual_id=?",(project_id,accrual_id)):
            done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(request_id,))
            cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(request_id,))
            pending += Decimal(request_amount)-done-cancelled
        if paid+reinvested+pending+amount>Decimal(accrued): raise CommandError("DOMAIN_INVARIANT","payout reservations and reinvestments exceed the labor accrual")

    def _assert_cash_capacity(self, project_id, scope_id, amount, currency, participant_id=None, current_request=None, execution=False, base_reduction=None):
        from decimal import Decimal
        limit=self._scope_cash_limit(project_id,scope_id,base_reduction)
        paid=self._sum("""SELECT e.amount FROM compensation_payout_executions e JOIN compensation_payout_requests r ON r.payout_request_id=e.payout_request_id JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE r.project_id=? AND a.compensation_scope_id=?""",(project_id,scope_id))
        reserved=Decimal("0")
        requests=self._all("""SELECT r.payout_request_id,r.amount FROM compensation_payout_requests r JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE r.project_id=? AND a.compensation_scope_id=? AND (? IS NULL OR r.payout_request_id<>?)""",(project_id,scope_id,current_request,current_request))
        for request_id,request_amount in requests:
            done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(request_id,))
            cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(request_id,))
            reserved+=Decimal(request_amount)-done-cancelled
        if paid+reserved+amount>limit: raise CommandError("DOMAIN_INVARIANT","payout exceeds the net shared cash-base limit after existing payments and reservations")
        if participant_id is not None:
            participant_limit=self._participant_cash_limit(project_id,scope_id,participant_id,base_reduction)
            participant_paid=self._sum("""SELECT e.amount FROM compensation_payout_executions e JOIN compensation_payout_requests r ON r.payout_request_id=e.payout_request_id JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE r.project_id=? AND a.compensation_scope_id=? AND a.project_participant_id=?""",(project_id,scope_id,participant_id))
            participant_reserved=Decimal("0")
            participant_requests=self._all("""SELECT r.payout_request_id,r.amount FROM compensation_payout_requests r JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE r.project_id=? AND a.compensation_scope_id=? AND a.project_participant_id=? AND (? IS NULL OR r.payout_request_id<>?)""",(project_id,scope_id,participant_id,current_request,current_request))
            for request_id,request_amount in participant_requests:
                done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(request_id,))
                cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(request_id,))
                participant_reserved+=Decimal(request_amount)-done-cancelled
            if participant_paid+participant_reserved+amount>participant_limit: raise CommandError("DOMAIN_INVARIANT","payout exceeds this participant's immutable share of the compensation scope")

    def _assert_fifo(self, project_id, scope_id, participant_id, request_id):
        from decimal import Decimal
        rows=self._all("""SELECT r.payout_request_id,r.amount FROM compensation_payout_requests r
            JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id
            WHERE r.project_id=? AND a.compensation_scope_id=?
            ORDER BY r.confirmed_at,r.payout_request_id""",(project_id,scope_id))
        for row in rows:
            done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(row[0],))
            cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(row[0],))
            if Decimal(row[1])-done-cancelled>0:
                if row[0]!=request_id: raise CommandError("STATE_CONFLICT","payout execution must follow FIFO request order")
                return
        raise CommandError("STATE_CONFLICT","payout request has no remaining reservation")

    def summary(self, project_id, participant_id=None, currency=None):
        from decimal import Decimal
        groups=self._all("""SELECT DISTINCT project_participant_id,currency FROM labor_accruals WHERE project_id=? AND (? IS NULL OR project_participant_id=?) AND (? IS NULL OR currency=?) ORDER BY project_participant_id,currency""",(project_id,participant_id,participant_id,currency,currency))
        result=[]
        for participant,code in groups:
            accruals=self._sum("SELECT amount FROM labor_accruals WHERE project_id=? AND project_participant_id=? AND currency=?",(project_id,participant,code))
            paid=self._sum("""SELECT e.amount FROM compensation_payout_executions e JOIN compensation_payout_requests r ON r.payout_request_id=e.payout_request_id JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=?""",(project_id,participant,code))
            reinvested=self._sum("SELECT amount FROM compensation_reinvestments WHERE project_id=? AND project_participant_id=? AND currency=?",(project_id,participant,code))
            reserved=Decimal("0")
            requests=self._all("""SELECT r.payout_request_id,r.amount FROM compensation_payout_requests r JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=?""",(project_id,participant,code))
            for request_id,request_amount in requests:
                done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(request_id,))
                cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(request_id,))
                reserved+=Decimal(request_amount)-done-cancelled
            cash_limit=Decimal("0");available=Decimal("0")
            scopes=self._all("SELECT DISTINCT compensation_scope_id FROM labor_accruals WHERE project_id=? AND project_participant_id=? AND currency=?",(project_id,participant,code))
            for (scope_id,) in scopes:
                participant_limit=self._participant_cash_limit(project_id,scope_id,participant);cash_limit+=participant_limit
                participant_accrued=self._sum("SELECT amount FROM labor_accruals WHERE project_id=? AND project_participant_id=? AND currency=? AND compensation_scope_id=?",(project_id,participant,code,scope_id))
                participant_paid=self._sum("""SELECT e.amount FROM compensation_payout_executions e JOIN compensation_payout_requests r ON r.payout_request_id=e.payout_request_id JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=? AND a.compensation_scope_id=?""",(project_id,participant,code,scope_id))
                participant_reinvested=self._sum("SELECT amount FROM compensation_reinvestments WHERE project_id=? AND project_participant_id=? AND currency=? AND labor_accrual_id IN (SELECT labor_accrual_id FROM labor_accruals WHERE compensation_scope_id=?)",(project_id,participant,code,scope_id))
                participant_reserved=Decimal("0")
                participant_requests=self._all("""SELECT r.payout_request_id,r.amount FROM compensation_payout_requests r JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=? AND a.compensation_scope_id=?""",(project_id,participant,code,scope_id))
                for request_id,request_amount in participant_requests:
                    done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(request_id,))
                    cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(request_id,))
                    participant_reserved+=Decimal(request_amount)-done-cancelled
                accrual_capacity=participant_accrued-participant_paid-participant_reinvested-participant_reserved
                cash_capacity=participant_limit-participant_paid-participant_reserved
                available+=max(Decimal("0"),min(accrual_capacity,cash_capacity))
            money_text=lambda value: format(value.quantize(Decimal("0.01")),"f")
            result.append((participant,code,money_text(accruals),money_text(paid),money_text(reserved),money_text(reinvested),money_text(cash_limit),money_text(available)))
        return tuple(result)

class SQLiteSettlementRepository(_WriteBase, SettlementRepository):
    def __init__(self, uow: UnitOfWork):
        super().__init__(uow)
        self._economics = SQLiteContractEconomicsRepository(uow)

    def create_allocation(self, record: Any) -> Any:
        return self._economics.allocate_income_event(
            allocation_id=record["id"], event_id=record["event_id"],
            obligation_id=record["obligation_id"],
        )

    def create_settlement(self, record: Any) -> Any:
        return self._economics.create_settlement(
            settlement_id=record["id"], allocation_id=record["allocation_id"],
        )

    def cancel_settlement(self, settlement_id: bytes, actor_user_id: bytes,
                          cancelled_at: str, reason: str) -> Any:
        return self._economics.cancel_settlement(
            settlement_id=settlement_id, actor_user_id=actor_user_id,
            cancelled_at=cancelled_at, reason=reason,
        )

    def confirm_settlement(self, settlement_id: bytes, party_participant_id: bytes,
                           actor_user_id: bytes, confirmed_at: str) -> Any:
        row = self._one(
            """SELECT ap.party_role FROM settlements s
               JOIN compensation_obligations o ON o.obligation_id=s.obligation_id
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               JOIN agreement_parties ap ON ap.project_id=o.project_id
                 AND ap.agreement_id=v.agreement_id
                 AND ap.project_participant_id=?
               WHERE s.settlement_id=?""",
            (party_participant_id, settlement_id),
        )
        if row is None:
            raise CommandError("FORBIDDEN", "Settlement confirmer must be a party to its Agreement")
        return self._economics.confirm_settlement(
            settlement_id=settlement_id, party_role=row[0],
            actor_user_id=actor_user_id, confirmed_at=confirmed_at,
        )

    def get_allocation_in_project(self, project_id: bytes, allocation_id: bytes) -> Any:
        return self._one(
            """SELECT allocation_id,income_event_id,obligation_id,currency,amount
               FROM repayment_allocations WHERE project_id=? AND allocation_id=?""",
            (project_id, allocation_id),
        )

    def get_settlement_in_project(self, project_id: bytes, settlement_id: bytes) -> Any:
        return self._one(
            """SELECT s.settlement_id,s.obligation_id,s.currency,s.amount,s.status,
                      o.agreement_version_id
               FROM settlements s JOIN compensation_obligations o
                 ON o.obligation_id=s.obligation_id
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               WHERE o.project_id=? AND s.settlement_id=?""",
            (project_id, settlement_id),
        )

    def list_agreement_settlements(self, project_id: bytes, agreement_id: bytes, *, executor_participant_id: bytes | None = None) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT s.settlement_id,s.currency,s.amount,s.status,
                      EXISTS(SELECT 1 FROM settlement_confirmations c
                             WHERE c.settlement_id=s.settlement_id AND c.party_role='FOUNDER'),
                      EXISTS(SELECT 1 FROM settlement_confirmations c
                             WHERE c.settlement_id=s.settlement_id AND c.party_role='EXECUTOR'),
                      o.executor_participant_id,pp.project_id,pp.project_participant_id
               FROM settlements s
               JOIN compensation_obligations o ON o.obligation_id=s.obligation_id
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               LEFT JOIN project_participants pp
                 ON pp.project_id=o.project_id
                AND pp.project_participant_id=o.executor_participant_id
               WHERE o.project_id=? AND v.agreement_id=?
                 AND (? IS NULL OR o.executor_participant_id=?)
               ORDER BY s.settlement_id LIMIT 200""",
            (project_id, agreement_id, executor_participant_id, executor_participant_id),
        ))

    def count_unpaid_agreement_settlements(self, project_id: bytes, agreement_id: bytes) -> int:
        row = self._one(
            """SELECT COUNT(*) FROM settlements s
               JOIN compensation_obligations o ON o.obligation_id=s.obligation_id
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               WHERE o.project_id=? AND v.agreement_id=? AND s.status='PENDING'""",
            (project_id, agreement_id),
        )
        return int(row[0])

    def count_unresolved_agreement_allocations(self, project_id: bytes, agreement_id: bytes) -> int:
        row = self._one(
            """SELECT COUNT(*) FROM repayment_allocations a
               JOIN compensation_obligations o ON o.obligation_id=a.obligation_id
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               LEFT JOIN settlements s ON s.allocation_id=a.allocation_id
               WHERE o.project_id=? AND v.agreement_id=?
                 AND (s.settlement_id IS NULL OR s.status='PENDING')""",
            (project_id, agreement_id),
        )
        return int(row[0])


class SQLiteReadProjectIncomeRepository(_ReadBase, ProjectIncomeReadRepository):
    get_income_event_in_project = SQLiteProjectIncomeRepository.get_income_event_in_project
    list_income_events = SQLiteProjectIncomeRepository.list_income_events


class SQLiteReadCompensationRepository(_ReadBase, CompensationReadRepository):
    get_obligation_in_project = SQLiteCompensationRepository.get_obligation_in_project
    list_agreement_obligations = SQLiteCompensationRepository.list_agreement_obligations
    list_obligation_closure_facts = SQLiteCompensationRepository.list_obligation_closure_facts

    def calculate_outstanding(self, project_id: bytes, obligation_id: bytes) -> Any:
        row = self._one(
            """SELECT o.principal,o.paid FROM compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id AND ag.project_id=o.project_id
               WHERE o.project_id=? AND o.obligation_id=?""",
            (project_id, obligation_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "compensation obligation was not found in this Project")
        principal, paid = Decimal(str(row[0])), Decimal(str(row[1]))
        return {"principal": principal, "paid": paid, "outstanding": principal - paid}


class SQLiteReadSettlementRepository(_ReadBase, SettlementReadRepository):
    get_allocation_in_project = SQLiteSettlementRepository.get_allocation_in_project
    get_settlement_in_project = SQLiteSettlementRepository.get_settlement_in_project
    list_agreement_settlements = SQLiteSettlementRepository.list_agreement_settlements
    count_unpaid_agreement_settlements = SQLiteSettlementRepository.count_unpaid_agreement_settlements
    count_unresolved_agreement_allocations = SQLiteSettlementRepository.count_unresolved_agreement_allocations


class SQLiteAuditRepository(_WriteBase, AuditRepository):
    def append_event(self, event: Any) -> None:
        self._write(
            """INSERT INTO audit_events
               (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                object_type,object_id,occurred_at,result,delegation_id,context_reference)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (event["id"], event["workspace_id"], event["project_id"],
             event["actor_user_id"], event["action_code"], event["object_type"],
             event["object_id"], event["occurred_at"], event["result"],
             event.get("delegation_id"), event.get("context_reference")),
        )


class SQLiteReadAgreementRepository(_ReadBase):
    """Read-only Agreement repository view; no mutation methods are exposed."""

    get_actor_party_query_access = SQLiteAgreementRepository.get_actor_party_query_access
    get_actor_party = SQLiteAgreementRepository.get_actor_party
    get_version_for_lifecycle = SQLiteAgreementRepository.get_version_for_lifecycle
    get_version_confirmation = SQLiteAgreementRepository.get_version_confirmation
    has_repayment_policy = SQLiteAgreementRepository.has_repayment_policy
    list_agreement_parties = SQLiteAgreementRepository.list_agreement_parties
    list_version_confirmations = SQLiteAgreementRepository.list_version_confirmations
    get_repayment_policy = SQLiteAgreementRepository.get_repayment_policy
    list_contribution_rules = SQLiteAgreementRepository.list_contribution_rules
    get_agreement_status = SQLiteAgreementRepository.get_agreement_status
    get_agreement_version_parent = SQLiteAgreementRepository.get_agreement_version_parent
    get_recognition_source_context = SQLiteAgreementRepository.get_recognition_source_context
    is_executor_party = SQLiteAgreementRepository.is_executor_party
    get_latest_version_summary = SQLiteAgreementRepository.get_latest_version_summary

    def get_agreement_in_project(self, project_id: bytes, agreement_id: bytes) -> Any:
        return self._one(
            "SELECT agreement_id,project_id,status,agreement_type FROM agreements "
            "WHERE agreement_id=? AND project_id=?", (agreement_id, project_id),
        )

    def has_non_draft_version(self, agreement_id: bytes) -> bool:
        return self._one(
            "SELECT 1 FROM agreement_versions WHERE agreement_id=? AND status<>'DRAFT' LIMIT 1",
            (agreement_id,),
        ) is not None

    def count_parties(self, agreement_id: bytes) -> int:
        return int(self._one(
            "SELECT COUNT(*) FROM agreement_parties WHERE agreement_id=?", (agreement_id,),
        )[0])

    def party_exists(self, project_id: bytes, agreement_id: bytes, party_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM agreement_parties
               WHERE agreement_party_id=? AND agreement_id=? AND project_id=?""",
            (party_id, agreement_id, project_id),
        ) is not None

    def next_version_number(self, agreement_id: bytes) -> int:
        return int(self._one(
            "SELECT COALESCE(MAX(version_no),0)+1 FROM agreement_versions WHERE agreement_id=?",
            (agreement_id,),
        )[0])

    def get_contribution_rule(self, project_id: bytes, rule_id: bytes) -> Any:
        return self._one(
            """SELECT r.agreement_contribution_rule_id,r.agreement_version_id,
                      r.contribution_type_id,r.method_version_id
               FROM agreement_contribution_rules r
               JOIN agreement_versions v ON v.agreement_version_id=r.agreement_version_id
               JOIN agreements a ON a.agreement_id=v.agreement_id
               WHERE a.project_id=? AND r.agreement_contribution_rule_id=?""",
            (project_id, rule_id),
        )


class SQLiteReadContributionInputRepository(_ReadBase):
    def list_process_profile_versions(self, project_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT project_process_profile_version_id,version_no,profile_code,
                      specification_revision,profile_config_json,valid_from,
                      created_by_user_id,created_at,reason
                 FROM project_process_profile_versions
                WHERE project_id=? ORDER BY version_no DESC""",
            (project_id,),
        ))

    def list_process_profile_assignments(self, project_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT contribution_input_profile_assignment_id,contribution_input_id,
                      project_process_profile_version_id,valid_from,valid_to,
                      assigned_by_user_id,reason
                 FROM contribution_input_profile_assignments
                WHERE project_id=? ORDER BY contribution_input_id,valid_from""",
            (project_id,),
        ))

    def list_own_inputs(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
        return tuple(self._all(
            """SELECT i.contribution_input_id,i.project_participant_id,i.contribution_type_id,
                      i.input_kind,i.description,i.occurred_at,i.submitted_at,i.submitted_by_user_id,i.status,
                      pp.project_id,pp.project_participant_id
               FROM contribution_inputs i
               LEFT JOIN project_participants pp
                 ON pp.project_participant_id=i.project_participant_id
               WHERE i.project_id=? AND i.project_participant_id=?
               ORDER BY i.submitted_at,i.contribution_input_id""", (project_id, participant_id),
        ))

    def list_project_inputs(self, project_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
        return tuple(self._all(
            """SELECT i.contribution_input_id,i.project_participant_id,i.contribution_type_id,
                      i.input_kind,i.description,i.occurred_at,i.submitted_at,i.submitted_by_user_id,i.status,
                      pp.project_id,pp.project_participant_id
               FROM contribution_inputs i
               LEFT JOIN project_participants pp
                 ON pp.project_participant_id=i.project_participant_id
               WHERE i.project_id=?
               ORDER BY i.submitted_at,i.contribution_input_id""", (project_id,),
        ))

    def get_input_in_project(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT contribution_input_id,project_id,project_participant_id,
                      contribution_type_id,input_kind,description,occurred_at,
                      submitted_at,submitted_by_user_id,status
               FROM contribution_inputs WHERE project_id=? AND contribution_input_id=?""",
            (project_id, input_id),
        )

    def list_input_values(self, input_ids: tuple[bytes, ...]) -> tuple[Any, ...]:
        if not input_ids:
            return ()
        marks = ",".join("?" for _ in input_ids)
        return tuple(self._all(
            f"""SELECT contribution_input_value_id,contribution_input_id,
                       value,unit,value_role,currency_code
                FROM contribution_input_values
                WHERE contribution_input_id IN ({marks})
                ORDER BY contribution_input_id,contribution_input_value_id""",
            input_ids,
        ))


class SQLiteReviewRepository(_WriteBase, ReviewRepository):
    """Transactional Review adapter."""
    def get_current_verification_result(self, input_id: bytes) -> Any:
        return self._one(
            """SELECT v.result,v.verified_by_participant_id,v.verified_by_user_id,
                      i.project_id,pp.project_id,pp.project_participant_id,pp.user_id
                 FROM verification_records v
                 JOIN contribution_inputs i ON i.contribution_input_id=v.contribution_input_id
                 LEFT JOIN project_participants pp ON pp.project_participant_id=v.verified_by_participant_id
                WHERE v.contribution_input_id=? AND v.record_status='CURRENT'""", (input_id,),
        )

    def get_review_subject(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one("""SELECT ci.project_id,ci.project_participant_id,pp.user_id,pp.status,pp.left_at,
            COALESCE(ci.agreement_contribution_rule_id,(
                SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                WHERE ra.project_id=ci.project_id AND ra.contribution_input_id=ci.contribution_input_id
                  AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                    WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                LIMIT 1)),
            ci.contribution_type_id,r.contribution_type_id,a.project_id
            FROM contribution_inputs ci JOIN project_participants pp
              ON pp.project_id=ci.project_id AND pp.project_participant_id=ci.project_participant_id
            LEFT JOIN agreement_contribution_rules r
              ON r.agreement_contribution_rule_id=COALESCE(ci.agreement_contribution_rule_id,(
                SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                WHERE ra.project_id=ci.project_id AND ra.contribution_input_id=ci.contribution_input_id
                  AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                    WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                LIMIT 1))
            LEFT JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
            LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
            WHERE ci.project_id=? AND ci.contribution_input_id=?""",(project_id,input_id))

    def get_active_reviewer_participant(self, project_id: bytes, user_id: bytes) -> Any:
        return self._one("""SELECT project_participant_id FROM project_participants
            WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL
            ORDER BY joined_at DESC LIMIT 1""",(project_id,user_id))

    def create_contract_work_consultant_assignment(self, record: Any) -> None:
        self._write("""INSERT INTO contract_work_consultant_assignments
          (assignment_id,project_id,agreement_id,work_item_id,consultant_project_participant_id,
           assigned_by_project_participant_id,assigned_at,valid_until,reason)
          VALUES(?,?,?,?,?,?,?,?,?)""",
          (record["id"],record["project_id"],record["agreement_id"],record["work_item_id"],
           record["consultant_id"],record["assigned_by_id"],record["assigned_at"],
           record["valid_until"],record["reason"]))

    def get_active_contract_work_consultant_assignment(self, project_id: bytes, agreement_id: bytes,
                                                       work_item_id: bytes, consultant_id: bytes,
                                                       now: str) -> Any:
        return self._one("""SELECT assignment_id FROM contract_work_consultant_assignments
          WHERE project_id=? AND agreement_id=? AND work_item_id=?
            AND consultant_project_participant_id=? AND revoked_at IS NULL
            AND assigned_at<=? AND valid_until>?""",
          (project_id,agreement_id,work_item_id,consultant_id,now,now))

    def get_contract_work_consultant_assignment(self, project_id: bytes, agreement_id: bytes,
                                                assignment_id: bytes) -> Any:
        return self._one("""SELECT work_item_id,consultant_project_participant_id,revoked_at
          FROM contract_work_consultant_assignments
          WHERE project_id=? AND agreement_id=? AND assignment_id=?""",
          (project_id,agreement_id,assignment_id))

    def revoke_contract_work_consultant_assignment(self, project_id: bytes, assignment_id: bytes,
                                                   revoked_by_id: bytes, revoked_at: str,
                                                   reason: str) -> int:
        return self._write("""UPDATE contract_work_consultant_assignments
          SET revoked_at=?,revoked_by_project_participant_id=?,revocation_reason=?
          WHERE project_id=? AND assignment_id=? AND revoked_at IS NULL""",
          (revoked_at,revoked_by_id,reason,project_id,assignment_id)).rowcount

    def get_contract_work_review_subject(self, project_id: bytes, agreement_id: bytes, input_id: bytes) -> Any:
        return self._one("""SELECT wi.work_item_id,ci.project_participant_id
            FROM contribution_inputs ci
            JOIN work_logs wl ON wl.project_id=ci.project_id AND wl.contribution_input_id=ci.contribution_input_id
                          AND wl.project_participant_id=ci.project_participant_id
            JOIN work_items wi ON wi.project_id=wl.project_id AND wi.work_item_id=wl.work_item_id
            JOIN work_item_agreements wia ON wia.work_item_id=wi.work_item_id
            JOIN agreement_versions av ON av.agreement_version_id=wia.agreement_version_id
            JOIN agreements ag ON ag.agreement_id=av.agreement_id
                               AND ag.project_id=wi.project_id
            AND EXISTS (SELECT 1 FROM agreement_contribution_rules source_rule
                         WHERE source_rule.agreement_version_id=av.agreement_version_id
                           AND source_rule.contribution_type_id=ci.contribution_type_id
                           AND source_rule.agreement_contribution_rule_id=COALESCE(
                             ci.agreement_contribution_rule_id,
                             (SELECT ra.agreement_contribution_rule_id
                                FROM contribution_input_rule_assignments ra
                               WHERE ra.project_id=ci.project_id
                                 AND ra.contribution_input_id=ci.contribution_input_id
                                 AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                                   WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                               ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1)
                           ))
             WHERE av.agreement_id=? AND ci.project_id=? AND ci.contribution_input_id=? AND av.status='PUBLISHED'
            LIMIT 1""",(agreement_id,project_id,input_id))

    def get_active_contract_work_reviewer_assignment(self, project_id: bytes, agreement_id: bytes, input_id: bytes, reviewer_participant_id: bytes | None) -> Any:
        return self._one("""SELECT contract_work_reviewer_assignment_id
            FROM contract_work_reviewer_assignments
            WHERE project_id=? AND agreement_id=? AND contribution_input_id=?
              AND (? IS NULL OR reviewer_project_participant_id=?) AND revoked_at IS NULL""",
            (project_id,agreement_id,input_id,reviewer_participant_id,reviewer_participant_id))

    def create_contract_work_reviewer_assignment(self, record: Any) -> None:
        self._write("""INSERT INTO contract_work_reviewer_assignments
            (contract_work_reviewer_assignment_id,project_id,agreement_id,contribution_input_id,
             reviewer_project_participant_id,assigned_by_project_participant_id,assigned_at,assignment_reason)
            VALUES(?,?,?,?,?,?,?,?)""",
            (record["id"],record["project_id"],record["agreement_id"],record["input_id"],
             record["reviewer_participant_id"],record["assigned_by_participant_id"],
             record["assigned_at"],record["reason"]))

    def get_contract_work_reviewer_assignment(self, project_id: bytes, agreement_id: bytes, assignment_id: bytes) -> Any:
        return self._one("""SELECT contribution_input_id,reviewer_project_participant_id,revoked_at
            FROM contract_work_reviewer_assignments
            WHERE project_id=? AND agreement_id=? AND contract_work_reviewer_assignment_id=?""",
            (project_id,agreement_id,assignment_id))

    def revoke_contract_work_reviewer_assignment(self, project_id: bytes, assignment_id: bytes, revoked_by_participant_id: bytes, revoked_at: str, reason: str) -> int:
        return self._write("""UPDATE contract_work_reviewer_assignments
            SET revoked_at=?,revoked_by_project_participant_id=?,revocation_reason=?
            WHERE project_id=? AND contract_work_reviewer_assignment_id=? AND revoked_at IS NULL""",
            (revoked_at,revoked_by_participant_id,reason,project_id,assignment_id)).rowcount

    def list_active_contract_work_reviewer_assignments(self, project_id: bytes, agreement_id: bytes, reviewer_participant_id: bytes, now: str) -> tuple[Any, ...]:
        return tuple(self._all("""SELECT DISTINCT a.contribution_input_id,wi.work_item_id,ci.description,
                a.contract_work_reviewer_assignment_id,wl.started_at,wl.ended_at,
                wl.quantity,wl.unit,wl.description
            FROM contract_work_reviewer_assignments a
            JOIN contribution_inputs ci ON ci.project_id=a.project_id AND ci.contribution_input_id=a.contribution_input_id
            JOIN work_logs wl ON wl.project_id=ci.project_id AND wl.contribution_input_id=ci.contribution_input_id
                          AND wl.project_participant_id=ci.project_participant_id
            JOIN work_items wi ON wi.project_id=wl.project_id AND wi.work_item_id=wl.work_item_id
            JOIN work_item_agreements wia ON wia.work_item_id=wi.work_item_id
            JOIN agreement_versions av ON av.agreement_version_id=wia.agreement_version_id
              AND av.agreement_id=a.agreement_id AND av.status='PUBLISHED'
            JOIN agreements ag ON ag.agreement_id=av.agreement_id
              AND ag.project_id=wi.project_id AND ag.project_id=a.project_id
            AND EXISTS (SELECT 1 FROM agreement_contribution_rules source_rule
                         WHERE source_rule.agreement_version_id=av.agreement_version_id
                           AND source_rule.contribution_type_id=ci.contribution_type_id
                           AND source_rule.agreement_contribution_rule_id=COALESCE(
                             ci.agreement_contribution_rule_id,
                             (SELECT ra.agreement_contribution_rule_id
                                FROM contribution_input_rule_assignments ra
                               WHERE ra.project_id=ci.project_id
                                 AND ra.contribution_input_id=ci.contribution_input_id
                                 AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                                   WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                               ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1)
                           ))
            WHERE a.project_id=? AND a.agreement_id=? AND a.reviewer_project_participant_id=?
              AND a.revoked_at IS NULL AND a.assigned_at<=?
            ORDER BY wi.work_item_id,a.contribution_input_id,wl.started_at""",
            (project_id,agreement_id,reviewer_participant_id,now)))

    def get_acceptance_required(self, rule_id: bytes) -> Any:
        return self._one("SELECT acceptance_required FROM agreement_contribution_rules WHERE agreement_contribution_rule_id=?",(rule_id,))

    def get_review_process_facts(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT i.status,pp.status,pp.left_at,
                      COALESCE(i.agreement_contribution_rule_id,(
                        SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                         WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                           AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                             WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                         ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1)),
                      COALESCE(r.measurement_required,0),COALESCE(r.acceptance_required,0),r.method_version_id,
                      (SELECT m.measurement_record_id FROM measurement_records m
                        WHERE m.project_id=i.project_id AND m.contribution_input_id=i.contribution_input_id
                          AND m.status='CURRENT' ORDER BY m.recorded_at DESC,m.measurement_record_id DESC LIMIT 1),
                      (SELECT v.verification_record_id FROM verification_records v
                        WHERE v.contribution_input_id=i.contribution_input_id AND v.record_status='CURRENT'
                        ORDER BY v.verified_at DESC,v.verification_record_id DESC LIMIT 1),
                      (SELECT v.result FROM verification_records v
                        WHERE v.contribution_input_id=i.contribution_input_id AND v.record_status='CURRENT'
                        ORDER BY v.verified_at DESC,v.verification_record_id DESC LIMIT 1),
                      (SELECT a.acceptance_id FROM acceptances a
                        WHERE a.contribution_input_id=i.contribution_input_id AND a.record_status='CURRENT'
                        ORDER BY a.decided_at DESC,a.acceptance_id DESC LIMIT 1),
                      (SELECT a.decision FROM acceptances a
                        WHERE a.contribution_input_id=i.contribution_input_id AND a.record_status='CURRENT'
                        ORDER BY a.decided_at DESC,a.acceptance_id DESC LIMIT 1),
                      i.contribution_type_id,r.contribution_type_id,agreement.project_id,
                      CASE WHEN EXISTS (
                        SELECT 1 FROM contribution_input_rule_assignments history
                        LEFT JOIN agreement_contribution_rules history_rule
                          ON history_rule.agreement_contribution_rule_id=history.agreement_contribution_rule_id
                        LEFT JOIN agreement_versions history_version
                          ON history_version.agreement_version_id=history_rule.agreement_version_id
                        LEFT JOIN agreements history_agreement
                          ON history_agreement.agreement_id=history_version.agreement_id
                        LEFT JOIN contribution_input_rule_assignments predecessor
                          ON predecessor.contribution_input_rule_assignment_id=history.supersedes_assignment_id
                        WHERE history.project_id=i.project_id
                          AND history.contribution_input_id=i.contribution_input_id
                          AND (
                            history_rule.agreement_contribution_rule_id IS NULL
                            OR history_rule.contribution_type_id IS NULL
                            OR history_rule.contribution_type_id<>i.contribution_type_id
                            OR history_agreement.project_id IS NULL
                            OR history_agreement.project_id<>i.project_id
                            OR (history.supersedes_assignment_id IS NOT NULL AND (
                              predecessor.contribution_input_rule_assignment_id IS NULL
                              OR predecessor.project_id<>i.project_id
                              OR predecessor.contribution_input_id<>i.contribution_input_id
                            ))
                          )
                      ) OR EXISTS (
                        SELECT 1 FROM contribution_input_rule_assignments predecessor
                        JOIN contribution_input_rule_assignments successor
                          ON successor.supersedes_assignment_id=predecessor.contribution_input_rule_assignment_id
                        WHERE predecessor.project_id=i.project_id
                          AND predecessor.contribution_input_id=i.contribution_input_id
                          AND (successor.project_id<>i.project_id
                            OR successor.contribution_input_id<>i.contribution_input_id)
                      ) THEN 0 ELSE 1 END
                 FROM contribution_inputs i
                 JOIN project_participants pp
                   ON pp.project_id=i.project_id AND pp.project_participant_id=i.project_participant_id
                 LEFT JOIN agreement_contribution_rules r
                   ON r.agreement_contribution_rule_id=COALESCE(i.agreement_contribution_rule_id,(
                     SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                      WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                        AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                          WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                      ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1))
                 LEFT JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
                 LEFT JOIN agreements agreement ON agreement.agreement_id=av.agreement_id
                WHERE i.project_id=? AND i.contribution_input_id=?""",
            (project_id,input_id),
        )

    def list_current_review_ids(self, record_type: str, input_id: bytes) -> tuple[Any,...]:
        mapping={"VERIFICATION":("verification_records","verification_record_id"),
                 "ACCEPTANCE":("acceptances","acceptance_id")}
        if record_type not in mapping:
            raise CommandError("INVALID_REQUEST","unsupported review record type")
        table,column=mapping[record_type]
        return tuple(self._all(f"SELECT {column} FROM {table} WHERE contribution_input_id=? AND record_status='CURRENT'",(input_id,)))

    def create_verification(self, record: Any) -> None:
        self._write("""INSERT INTO verification_records
            (verification_record_id,contribution_input_id,result,record_status,
             verified_by_participant_id,verified_by_user_id,verified_at,comment,supersedes_verification_id)
            VALUES(?,?,?,'CURRENT',?,?,?,?,?)""",
            (record["id"],record["input_id"],record["result"],record["reviewer_participant_id"],
             record["reviewer_user_id"],record["recorded_at"],record.get("comment"),record.get("supersedes_id")))

    def create_acceptance(self, record: Any) -> None:
        self._write("""INSERT INTO acceptances
            (acceptance_id,contribution_input_id,decision,record_status,
             decided_by_participant_id,decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
            VALUES(?,?,?,'CURRENT',?,?,?,?,?,?)""",
            (record["id"],record["input_id"],record["decision"],record["reviewer_participant_id"],
             record["reviewer_user_id"],record["recorded_at"],record.get("comment"),
             record.get("supersedes_id"),record.get("parameters_json","{}")))

    def supersede_current_review(self, record_type: str, input_id: bytes, replacement_id: bytes) -> int:
        mapping={"VERIFICATION":("verification_records","verification_record_id"),
                 "ACCEPTANCE":("acceptances","acceptance_id")}
        if record_type not in mapping:
            raise CommandError("INVALID_REQUEST","unsupported review record type")
        table,column=mapping[record_type]
        return self._write(f"UPDATE {table} SET record_status='SUPERSEDED' WHERE {column}=? AND contribution_input_id=? AND record_status='CURRENT'",
                           (replacement_id,input_id)).rowcount

    def list_project_reviews(self, project_id: bytes, filters: Any) -> tuple[Any,...]:
        if filters: raise CommandError("INVALID_REQUEST","unsupported Review filters")
        v=self._all("""SELECT 'VERIFICATION',v.verification_record_id,v.contribution_input_id,v.result,
            v.record_status,v.verified_by_participant_id,v.verified_by_user_id,v.verified_at,v.comment,
            v.supersedes_verification_id,NULL,pp.project_id,pp.project_participant_id,pp.user_id,
            previous_input.project_id,previous.contribution_input_id
            FROM verification_records v JOIN contribution_inputs i
              ON i.contribution_input_id=v.contribution_input_id
            LEFT JOIN project_participants pp
              ON pp.project_participant_id=v.verified_by_participant_id
            LEFT JOIN verification_records previous
              ON previous.verification_record_id=v.supersedes_verification_id
            LEFT JOIN contribution_inputs previous_input
              ON previous_input.contribution_input_id=previous.contribution_input_id
            WHERE i.project_id=?""",(project_id,))
        a=self._all("""SELECT 'ACCEPTANCE',a.acceptance_id,a.contribution_input_id,a.decision,
            a.record_status,a.decided_by_participant_id,a.decided_by_user_id,a.decided_at,a.comment,
            a.supersedes_acceptance_id,a.parameters_json,pp.project_id,pp.project_participant_id,pp.user_id,
            previous_input.project_id,previous.contribution_input_id
            FROM acceptances a JOIN contribution_inputs i
              ON i.contribution_input_id=a.contribution_input_id
            LEFT JOIN project_participants pp
              ON pp.project_participant_id=a.decided_by_participant_id
            LEFT JOIN acceptances previous
              ON previous.acceptance_id=a.supersedes_acceptance_id
            LEFT JOIN contribution_inputs previous_input
              ON previous_input.contribution_input_id=previous.contribution_input_id
            WHERE i.project_id=?""",(project_id,))
        return tuple(sorted((*v,*a),key=lambda r:(r[7],r[1])))


class SQLiteContributionRepository(_WriteBase, ContributionRepository):
    """Transactional Contribution aggregate and source adapter."""
    def has_active_contribution_for_input(self, project_id: bytes, input_id: bytes) -> bool:
        return self._one(
            """SELECT 1 FROM contribution_sources cs
               JOIN contributions c ON c.contribution_id=cs.contribution_id
               JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
               WHERE cs.contribution_input_id=? AND i.project_id=? AND c.project_id=i.project_id
                 AND c.project_participant_id=i.project_participant_id
                 AND c.contribution_type_id=i.contribution_type_id AND c.status='ACTIVE'
               LIMIT 1""",
            (input_id, project_id),
        ) is not None

    def get_recognition_source(self, input_id: bytes) -> Any:
        return self._one("""SELECT i.project_id,i.project_participant_id,i.contribution_type_id,
            COALESCE(i.agreement_contribution_rule_id,(
                SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                  AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                    WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1)),
            i.status,r.measurement_required,r.acceptance_required,r.shared_result_allocation_required,
            r.agreement_version_id,a.project_id,r.allocation_unit_or_currency,r.allocation_value_role,
            r.contribution_type_id
            FROM contribution_inputs i
            LEFT JOIN agreement_contribution_rules r ON r.agreement_contribution_rule_id=
                COALESCE(i.agreement_contribution_rule_id,(
                    SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                    WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                      AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                        WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1))
            LEFT JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
            LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
            WHERE i.contribution_input_id=?""",(input_id,))

    def has_current_measurement(self, project_id: bytes, input_id: bytes) -> bool:
        return self._one("SELECT 1 FROM measurement_records WHERE contribution_input_id=? AND project_id=? AND status='CURRENT' LIMIT 1",
                         (input_id,project_id)) is not None

    def get_current_acceptance(self, input_id: bytes) -> Any:
        return self._one(
            """SELECT a.decision,a.decided_by_participant_id,a.decided_by_user_id,
                      i.project_id,pp.project_id,pp.project_participant_id,pp.user_id
                 FROM acceptances a
                 JOIN contribution_inputs i ON i.contribution_input_id=a.contribution_input_id
                 LEFT JOIN project_participants pp ON pp.project_participant_id=a.decided_by_participant_id
                WHERE a.contribution_input_id=? AND a.record_status='CURRENT'""", (input_id,),
        )

    def get_input_value(self, input_id: bytes, value_id: bytes) -> Any:
        return self._one("""SELECT value,unit,currency_code,value_role FROM contribution_input_values
            WHERE contribution_input_id=? AND contribution_input_value_id=?""",(input_id,value_id))

    def get_allocation_line(self, line_id: bytes) -> Any:
        return self._one("""SELECT l.project_id,l.project_participant_id,l.contribution_input_id,
            l.contribution_input_value_id,l.allocated_value,l.unit_or_currency,a.status,a.agreement_contribution_rule_id,
            a.project_id
            FROM shared_result_allocation_lines l JOIN shared_result_allocations a
              ON a.shared_result_allocation_id=l.shared_result_allocation_id
            WHERE l.shared_result_allocation_line_id=?""",(line_id,))

    def get_active_contribution(self, contribution_id: bytes) -> Any:
        return self._one("SELECT project_id,project_participant_id,contribution_type_id,status FROM contributions WHERE contribution_id=?",
                         (contribution_id,))

    def active_allocated_value_rows(self, value_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT cs.allocated_value FROM contribution_sources cs
            JOIN contributions c ON c.contribution_id=cs.contribution_id
            JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
            JOIN contribution_input_values v
              ON v.contribution_input_value_id=cs.contribution_input_value_id
             AND v.contribution_input_id=i.contribution_input_id
            WHERE cs.contribution_input_value_id=? AND c.status='ACTIVE'
              AND c.project_id=i.project_id
              AND c.project_participant_id=i.project_participant_id
              AND c.contribution_type_id=i.contribution_type_id""",(value_id,)))

    def get_input_value_amount(self, value_id: bytes) -> Any:
        return self._one("SELECT value FROM contribution_input_values WHERE contribution_input_value_id=?",(value_id,))

    def active_allocation_line_rows(self, line_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT cs.allocated_value FROM contribution_sources cs
            JOIN contributions c ON c.contribution_id=cs.contribution_id
            JOIN shared_result_allocation_lines l
              ON l.shared_result_allocation_line_id=cs.shared_result_allocation_line_id
            JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
            WHERE cs.shared_result_allocation_line_id=? AND c.status='ACTIVE'
              AND c.project_id=l.project_id
              AND c.project_participant_id=l.project_participant_id
              AND c.contribution_type_id=i.contribution_type_id
              AND i.project_id=l.project_id
              AND i.project_participant_id=l.project_participant_id
              AND i.contribution_input_id=l.contribution_input_id
              AND cs.contribution_input_value_id=l.contribution_input_value_id""",(line_id,)))

    def get_allocation_line_amount(self, line_id: bytes) -> Any:
        return self._one("SELECT allocated_value FROM shared_result_allocation_lines WHERE shared_result_allocation_line_id=?",(line_id,))

    
    def sum_confirmed_allocation_value(self, project_id: bytes, value_id: bytes, *,
                                       excluding_allocation_id: bytes | None = None) -> Decimal:
        """Return the exact committed amount for one source value across all WorkItems."""
        rows = self._all(
            """SELECT l.allocated_value
                 FROM shared_result_allocation_lines l
                 JOIN shared_result_allocations a
                   ON a.project_id=l.project_id
                  AND a.shared_result_allocation_id=l.shared_result_allocation_id
                WHERE l.project_id=? AND l.contribution_input_value_id=?
                  AND a.status='CONFIRMED'
                  AND (? IS NULL OR a.shared_result_allocation_id<>?)
                ORDER BY l.shared_result_allocation_line_id""",
            (project_id, value_id, excluding_allocation_id, excluding_allocation_id),
        )
        return sum((Decimal(row[0]) for row in rows), Decimal("0.00"))


    def list_confirmed_allocation_facts_for_input(self, project_id: bytes, agreement_version_id: bytes, input_id: bytes) -> tuple[Any, ...]:
        rows = self._all(
            """SELECT l.shared_result_allocation_line_id,l.project_participant_id,
                      l.allocated_value,l.unit_or_currency,a.shared_result_allocation_id,
                      a.status,cs.allocated_value,c.status
                 FROM shared_result_allocation_lines l
                 JOIN shared_result_allocations a
                   ON a.project_id=l.project_id
                  AND a.shared_result_allocation_id=l.shared_result_allocation_id
                 LEFT JOIN contribution_sources cs
                   ON cs.shared_result_allocation_line_id=l.shared_result_allocation_line_id
                  AND cs.contribution_input_id=l.contribution_input_id
                 LEFT JOIN contributions c
                   ON c.contribution_id=cs.contribution_id AND c.project_id=l.project_id AND c.status='ACTIVE'
                WHERE l.project_id=? AND a.agreement_version_id=?
                  AND l.contribution_input_id=? AND a.status='CONFIRMED'
                ORDER BY a.allocation_version_no,l.shared_result_allocation_line_id""",
            (project_id, agreement_version_id, input_id),
        )
        by_line = {}
        for row in rows:
            state = by_line.setdefault(row[0], {
                "participant_id": row[1], "line_amount": Decimal(row[2]),
                "unit": row[3], "allocation_id": row[4], "status": row[5],
                "recognized_amount": Decimal("0"),
            })
            if row[7] == "ACTIVE" and row[6] is not None:
                state["recognized_amount"] += Decimal(row[6])
        return tuple(
            (state["participant_id"], str(state["recognized_amount"]), state["unit"],
             state["allocation_id"], state["status"], str(state["line_amount"]))
            for state in by_line.values()
        )


    def list_contribution_source_inputs(self, contribution_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("SELECT contribution_input_id FROM contribution_sources WHERE contribution_id=?",(contribution_id,)))

    def get_input_profile_code(self, input_id: bytes) -> Any:
        return self._one("""SELECT p.profile_code FROM contribution_inputs i
            JOIN contribution_input_profile_assignments pa ON pa.contribution_input_id=i.contribution_input_id
              AND pa.valid_from<=i.submitted_at AND (pa.valid_to IS NULL OR pa.valid_to>i.submitted_at)
            JOIN project_process_profile_versions p ON p.project_process_profile_version_id=pa.project_process_profile_version_id
            WHERE i.contribution_input_id=?""",(input_id,))

    def get_contribution_for_valuation(self, contribution_id: bytes) -> Any:
        return self._one("""SELECT project_id,project_participant_id,contribution_type_id,status,supersedes_contribution_id
            FROM contributions WHERE contribution_id=?""",(contribution_id,))

    def list_valuation_source_rules(self, contribution_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT i.project_id,i.project_participant_id,i.contribution_type_id,
            i.contribution_input_id,i.submitted_at,
            COALESCE(i.agreement_contribution_rule_id,(
                SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                  AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                    WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1)),
            r.contribution_type_id,r.valuation_required,r.agreement_version_id,
            p.profile_code,pa.valid_from,pa.valid_to,a.project_id,p.project_id
            FROM contribution_sources cs JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
            LEFT JOIN agreement_contribution_rules r ON r.agreement_contribution_rule_id=
                COALESCE(i.agreement_contribution_rule_id,(
                    SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                    WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                      AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                        WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1))
            LEFT JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
            LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
            LEFT JOIN contribution_input_profile_assignments pa ON pa.contribution_input_id=i.contribution_input_id
              AND pa.valid_from<=i.submitted_at AND (pa.valid_to IS NULL OR pa.valid_to>i.submitted_at)
            LEFT JOIN project_process_profile_versions p ON p.project_process_profile_version_id=pa.project_process_profile_version_id
            WHERE cs.contribution_id=?""",(contribution_id,)))

    def get_agreement_project(self, agreement_version_id: bytes) -> Any:
        return self._one("""SELECT a.project_id FROM agreement_versions av
            JOIN agreements a ON a.agreement_id=av.agreement_id WHERE av.agreement_version_id=?""",
            (agreement_version_id,))

    def recognize_contribution(self, record: Any) -> None:
        self._write("""INSERT INTO contributions
            (contribution_id,project_id,project_participant_id,contribution_type_id,recognized_at,status,created_at,supersedes_contribution_id)
            VALUES(?,?,?,?,?,'ACTIVE',?,?)""",
            (record["id"],record["project_id"],record["participant_id"],record["contribution_type_id"],
             record["recognized_at"],record["created_at"],record.get("supersedes_id")))
    def add_contribution_source(self, record: Any) -> None:
        self._write("""INSERT INTO contribution_sources
            (contribution_source_id,contribution_id,contribution_input_id,contribution_input_value_id,
             allocated_value,unit,source_role,shared_result_allocation_line_id) VALUES(?,?,?,?,?,?,?,?)""",
            (record["id"],record["contribution_id"],record["input_id"],record.get("input_value_id"),
             record.get("allocated_value"),record.get("unit"),record["source_role"],record.get("allocation_line_id")))
    def get_contribution_in_project(self, project_id: bytes, contribution_id: bytes) -> Any:
        return self._one("""SELECT contribution_id,project_id,project_participant_id,contribution_type_id,
            recognized_at,status,created_at,supersedes_contribution_id FROM contributions
            WHERE project_id=? AND contribution_id=?""",(project_id,contribution_id))
    def supersede_contribution(self, contribution_id: bytes) -> int:
        return self._write("UPDATE contributions SET status='SUPERSEDED' WHERE contribution_id=? AND status='ACTIVE'",(contribution_id,)).rowcount
    def withdraw_contribution(self, contribution_id: bytes) -> int:
        return self._write("UPDATE contributions SET status='WITHDRAWN' WHERE contribution_id=? AND status='ACTIVE'",(contribution_id,)).rowcount
    def list_project_contributions(self, project_id: bytes, filters: Any) -> tuple[Any,...]:
        if filters: raise CommandError("INVALID_REQUEST","unsupported Contribution filters")
        return tuple(self._all("""SELECT c.contribution_id,c.project_participant_id,c.contribution_type_id,
            c.recognized_at,c.status,c.created_at,c.supersedes_contribution_id,
            pp.project_id,pp.project_participant_id,previous.project_id,previous.contribution_id
            FROM contributions c
            LEFT JOIN project_participants pp
              ON pp.project_id=c.project_id AND pp.project_participant_id=c.project_participant_id
            LEFT JOIN contributions previous
              ON previous.contribution_id=c.supersedes_contribution_id
            WHERE c.project_id=? ORDER BY c.recognized_at,c.contribution_id""",(project_id,)))
    def list_sources(self, project_id: bytes, contribution_ids: tuple[bytes,...]) -> tuple[Any,...]:
        if not contribution_ids: return ()
        marks=",".join("?" for _ in contribution_ids)
        return tuple(self._all(f"""SELECT cs.contribution_source_id,cs.contribution_id,cs.contribution_input_id,
            cs.contribution_input_value_id,cs.allocated_value,cs.unit,cs.source_role,cs.shared_result_allocation_line_id,
            i.project_id,i.project_participant_id,i.contribution_type_id,
            iv.contribution_input_id,allocation_line.project_id,
            allocation_line.contribution_input_id,allocation_line.contribution_input_value_id,
            COALESCE(
              i.agreement_contribution_rule_id,
              (SELECT assignment.agreement_contribution_rule_id
                 FROM contribution_input_rule_assignments assignment
                WHERE assignment.project_id=i.project_id
                  AND assignment.contribution_input_id=i.contribution_input_id
                  AND NOT EXISTS (
                    SELECT 1 FROM contribution_input_rule_assignments successor
                     WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                  )
                ORDER BY assignment.assigned_at DESC,
                         assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
            ),source_rule.contribution_type_id,
            source_agreement.project_id,
            CASE WHEN EXISTS (
              SELECT 1 FROM contribution_input_rule_assignments history
              LEFT JOIN agreement_contribution_rules history_rule
                ON history_rule.agreement_contribution_rule_id=history.agreement_contribution_rule_id
              LEFT JOIN agreement_versions history_version
                ON history_version.agreement_version_id=history_rule.agreement_version_id
              LEFT JOIN agreements history_agreement
                ON history_agreement.agreement_id=history_version.agreement_id
              LEFT JOIN contribution_input_rule_assignments predecessor
                ON predecessor.contribution_input_rule_assignment_id=history.supersedes_assignment_id
              WHERE history.project_id=i.project_id
                AND history.contribution_input_id=i.contribution_input_id
                AND (
                  history_rule.agreement_contribution_rule_id IS NULL
                  OR history_rule.contribution_type_id IS NULL
                  OR history_rule.contribution_type_id<>i.contribution_type_id
                  OR history_agreement.project_id IS NULL
                  OR history_agreement.project_id<>i.project_id
                  OR (history.supersedes_assignment_id IS NOT NULL AND (
                    predecessor.contribution_input_rule_assignment_id IS NULL
                    OR predecessor.project_id<>i.project_id
                    OR predecessor.contribution_input_id<>i.contribution_input_id
                  ))
                )
            ) OR EXISTS (
              SELECT 1 FROM contribution_input_rule_assignments predecessor
              JOIN contribution_input_rule_assignments successor
                ON successor.supersedes_assignment_id=predecessor.contribution_input_rule_assignment_id
              WHERE predecessor.project_id=i.project_id
                AND predecessor.contribution_input_id=i.contribution_input_id
                AND (successor.project_id<>i.project_id
                  OR successor.contribution_input_id<>i.contribution_input_id)
            ) THEN 0 ELSE 1 END
            FROM contribution_sources cs JOIN contributions c ON c.contribution_id=cs.contribution_id
            JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
            LEFT JOIN contribution_input_values iv
              ON iv.contribution_input_value_id=cs.contribution_input_value_id
            LEFT JOIN shared_result_allocation_lines allocation_line
              ON allocation_line.shared_result_allocation_line_id=cs.shared_result_allocation_line_id
            LEFT JOIN agreement_contribution_rules source_rule
              ON source_rule.agreement_contribution_rule_id=COALESCE(
                i.agreement_contribution_rule_id,
                (SELECT assignment.agreement_contribution_rule_id
                   FROM contribution_input_rule_assignments assignment
                  WHERE assignment.project_id=i.project_id
                    AND assignment.contribution_input_id=i.contribution_input_id
                    AND NOT EXISTS (
                      SELECT 1 FROM contribution_input_rule_assignments successor
                       WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                    )
                  ORDER BY assignment.assigned_at DESC,
                           assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
              )
            LEFT JOIN agreement_versions source_version
              ON source_version.agreement_version_id=source_rule.agreement_version_id
            LEFT JOIN agreements source_agreement
              ON source_agreement.agreement_id=source_version.agreement_id
            WHERE c.project_id=? AND cs.contribution_id IN ({marks})
            ORDER BY cs.contribution_id,cs.contribution_source_id""",(project_id,*contribution_ids)))


class SQLiteValuationRepository(_WriteBase, ValuationRepository):
    """Transactional immutable Valuation versions."""
    def get_unit_code(self, unit_code: str) -> Any:
        return self._one("SELECT unit_code FROM unit_codes WHERE unit_code=?",(unit_code,))

    def get_rule_valuation_requirements(self, rule_id: bytes) -> Any:
        return self._one("SELECT valuation_required,agreement_version_id FROM agreement_contribution_rules WHERE agreement_contribution_rule_id=?",
                         (rule_id,))

    def get_valuation_successor(self, valuation_id: bytes) -> Any:
        return self._one("""SELECT v.contribution_id,v.amount,v.currency_or_unit,v.valuation_basis,v.status,
            c.supersedes_contribution_id FROM contribution_valuations v
            JOIN contributions c ON c.contribution_id=v.contribution_id
            WHERE v.contribution_valuation_id=?""",(valuation_id,))

    def has_active_valuation(self, contribution_id: bytes, superseded_contribution_id: bytes | None,
                             unit: str, basis: str) -> bool:
        return self._one("""SELECT 1 FROM contribution_valuations v WHERE v.status='ACTIVE'
            AND (v.contribution_id=? OR v.contribution_id=?) AND v.currency_or_unit=?
            AND v.valuation_basis=? LIMIT 1""",(contribution_id,superseded_contribution_id,unit,basis)) is not None

    def create_valuation(self, record: Any) -> None:
        self._write("""INSERT INTO contribution_valuations
            (contribution_valuation_id,contribution_id,amount,currency_or_unit,valuation_basis,valued_at,
             agreement_version_id,created_by_user_id,status,supersedes_valuation_id)
            VALUES(?,?,?,?,?,?,?,?,'ACTIVE',?)""",
            (record["id"],record["contribution_id"],record["amount"],record["currency_or_unit"],
             record["valuation_basis"],record["valued_at"],record.get("agreement_version_id"),
             record["created_by_user_id"],record.get("supersedes_id")))
    def get_valuation_in_project(self, project_id: bytes, valuation_id: bytes) -> Any:
        return self._one("""SELECT v.contribution_valuation_id,v.contribution_id,v.amount,v.currency_or_unit,
            v.valuation_basis,v.valued_at,v.agreement_version_id,v.created_by_user_id,v.status,
            v.supersedes_valuation_id,c.project_id FROM contribution_valuations v JOIN contributions c
            ON c.contribution_id=v.contribution_id WHERE c.project_id=? AND v.contribution_valuation_id=?""",
            (project_id,valuation_id))
    def supersede_valuation(self, valuation_id: bytes) -> int:
        return self._write("UPDATE contribution_valuations SET status='SUPERSEDED' WHERE contribution_valuation_id=? AND status='ACTIVE'",(valuation_id,)).rowcount
    def withdraw_valuation(self, valuation_id: bytes) -> int:
        return self._write("UPDATE contribution_valuations SET status='WITHDRAWN' WHERE contribution_valuation_id=? AND status='ACTIVE'",(valuation_id,)).rowcount
    def list_contribution_valuations(self, project_id: bytes, contribution_ids: tuple[bytes,...]) -> tuple[Any,...]:
        if not contribution_ids: return ()
        marks=",".join("?" for _ in contribution_ids)
        return tuple(self._all(f"""SELECT v.contribution_valuation_id,v.contribution_id,v.amount,v.currency_or_unit,
            v.valuation_basis,v.valued_at,v.agreement_version_id,v.created_by_user_id,v.status,v.supersedes_valuation_id,
            a.project_id,previous_c.project_id,previous_v.contribution_id
            FROM contribution_valuations v JOIN contributions c ON c.contribution_id=v.contribution_id
            LEFT JOIN agreement_versions av ON av.agreement_version_id=v.agreement_version_id
            LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
            LEFT JOIN contribution_valuations previous_v ON previous_v.contribution_valuation_id=v.supersedes_valuation_id
            LEFT JOIN contributions previous_c ON previous_c.contribution_id=previous_v.contribution_id
            WHERE c.project_id=? AND v.contribution_id IN ({marks}) ORDER BY v.valued_at,v.contribution_valuation_id""",
            (project_id,*contribution_ids)))


class SQLiteLedgerRepository(_WriteBase, LedgerRepository):
    """Transactional Ledger entry and correction adapter."""
    def get_balance_type_by_code(self, code: str) -> Any:
        return self._one("SELECT balance_type_id,status FROM balance_types WHERE code=?",(code,))

    def get_balance_type_code(self, balance_type_id: bytes) -> Any:
        return self._one("SELECT code FROM balance_types WHERE balance_type_id=?",(balance_type_id,))

    def list_contribution_source_rule_ids(self, contribution_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT DISTINCT COALESCE((
            SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
            WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
              AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1),
            i.agreement_contribution_rule_id)
            FROM contribution_sources cs JOIN contribution_inputs i
              ON i.contribution_input_id=cs.contribution_input_id
            WHERE cs.contribution_id=?""",(contribution_id,)))

    def list_posted_source_references(self, contribution_id: bytes, prefix: str) -> tuple[Any,...]:
        return tuple(self._all("SELECT source_reference FROM contribution_ledger_entries WHERE contribution_id=? AND source_reference LIKE ?",
                               (contribution_id,prefix+"%")))

    def list_posting_entries(self, contribution_id: bytes, prefix: str) -> tuple[Any,...]:
        return tuple(self._all("""SELECT ledger_entry_id,source_reference FROM contribution_ledger_entries
            WHERE contribution_id=? AND source_reference LIKE ? ORDER BY ledger_entry_id""",
            (contribution_id,prefix+"%")))

    def get_correction_replacement(self, source_entry_id: bytes) -> Any:
        return self._one("SELECT replacement_entry_id FROM contribution_ledger_corrections WHERE source_entry_id=?",
                         (source_entry_id,))

    def get_contribution_for_posting(self, contribution_id: bytes) -> Any:
        return self._one("""SELECT project_id,project_participant_id,status,supersedes_contribution_id,
                                   contribution_type_id
            FROM contributions WHERE contribution_id=?""",(contribution_id,))

    def list_posting_sources(self, contribution_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT cs.contribution_source_id,cs.allocated_value,cs.unit,
            COALESCE((SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
              WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                  WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1),
              i.agreement_contribution_rule_id),i.occurred_at,v.value_role,
              i.project_id,i.project_participant_id,i.contribution_type_id,
              cs.contribution_input_id,cs.contribution_input_value_id,v.contribution_input_id,
              source_rule.contribution_type_id,source_agreement.project_id
            FROM contribution_sources cs JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
            LEFT JOIN contribution_input_values v ON v.contribution_input_value_id=cs.contribution_input_value_id
            LEFT JOIN agreement_contribution_rules source_rule
              ON source_rule.agreement_contribution_rule_id=COALESCE(
                (SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                  WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                    AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                      WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                  ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1),
                i.agreement_contribution_rule_id)
            LEFT JOIN agreement_versions source_version
              ON source_version.agreement_version_id=source_rule.agreement_version_id
            LEFT JOIN agreements source_agreement
              ON source_agreement.agreement_id=source_version.agreement_id
            WHERE cs.contribution_id=? ORDER BY cs.contribution_source_id""",(contribution_id,)))

    def list_active_valuations_for_posting(self, contribution_id: bytes, unit: str) -> tuple[Any,...]:
        return tuple(self._all("""SELECT amount,currency_or_unit,status FROM contribution_valuations
            WHERE contribution_id=? AND status='ACTIVE' AND currency_or_unit=? ORDER BY valued_at DESC""",
            (contribution_id,unit)))

    def get_entry_for_correction(self, entry_id: bytes) -> Any:
        return self._one("""SELECT project_id,project_participant_id,contribution_id,entry_type,balance_type_id,
            quantity,unit,amount,currency,occurred_at FROM contribution_ledger_entries WHERE ledger_entry_id=?""",
            (entry_id,))

    def get_correction_for_source(self, entry_id: bytes) -> Any:
        return self._one("SELECT source_entry_id,replacement_entry_id FROM contribution_ledger_corrections WHERE source_entry_id=?",
                         (entry_id,))

    def is_reversal_entry(self, entry_id: bytes) -> bool:
        return self._one("SELECT 1 FROM contribution_ledger_corrections WHERE reversal_entry_id=?",(entry_id,)) is not None

    def list_unreversed_contribution_entries(self, contribution_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT e.ledger_entry_id FROM contribution_ledger_entries e
            WHERE e.contribution_id=? AND NOT EXISTS (
              SELECT 1 FROM contribution_ledger_corrections c
              WHERE c.source_entry_id=e.ledger_entry_id OR c.reversal_entry_id=e.ledger_entry_id)
            ORDER BY e.ledger_entry_id""",(contribution_id,)))

    def post_entry(self, record: Any) -> None:
        self._write("""INSERT INTO contribution_ledger_entries
            (ledger_entry_id,project_id,project_participant_id,contribution_id,entry_type,balance_type_id,
             quantity,unit,amount,currency,occurred_at,recorded_at,source_reference,reason,created_by_user_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (record["id"],record["project_id"],record["participant_id"],record.get("contribution_id"),
             record["entry_type"],record["balance_type_id"],record.get("quantity"),record.get("unit"),
             record.get("amount"),record.get("currency"),record["occurred_at"],record["recorded_at"],
             record.get("source_reference"),record.get("reason"),record["created_by_user_id"]))
    def get_entry_in_project(self, project_id: bytes, entry_id: bytes) -> Any:
        return self._one("""SELECT ledger_entry_id,project_id,project_participant_id,contribution_id,entry_type,
            balance_type_id,quantity,unit,amount,currency,occurred_at,recorded_at,source_reference,reason,created_by_user_id
            FROM contribution_ledger_entries WHERE project_id=? AND ledger_entry_id=?""",(project_id,entry_id))
    def create_correction(self, record: Any) -> None:
        self._write("""INSERT INTO contribution_ledger_corrections
            (ledger_correction_id,project_id,source_entry_id,reversal_entry_id,replacement_entry_id,
             reason,created_by_user_id,created_at) VALUES(?,?,?,?,?,?,?,?)""",
            (record["id"],record["project_id"],record["source_entry_id"],record["reversal_entry_id"],
             record.get("replacement_entry_id"),record["reason"],record["created_by_user_id"],record["created_at"]))
    def list_project_entries(self, project_id: bytes, filters: Any) -> tuple[Any,...]:
        if filters: raise CommandError("INVALID_REQUEST","unsupported Ledger filters")
        return tuple(self._all("""SELECT e.ledger_entry_id,e.project_participant_id,e.contribution_id,e.entry_type,
            e.balance_type_id,e.quantity,e.unit,e.amount,e.currency,e.occurred_at,e.recorded_at,e.source_reference,e.reason,bt.code,bt.name,
            pp.project_id,pp.project_participant_id,c.project_id,c.contribution_id
            FROM contribution_ledger_entries e JOIN balance_types bt ON bt.balance_type_id=e.balance_type_id
            LEFT JOIN project_participants pp
              ON pp.project_id=e.project_id AND pp.project_participant_id=e.project_participant_id
            LEFT JOIN contributions c
              ON c.project_id=e.project_id AND c.contribution_id=e.contribution_id
            WHERE e.project_id=? ORDER BY e.occurred_at,e.recorded_at,e.ledger_entry_id""",(project_id,)))
    def list_own_entries(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any,...]:
        if filters: raise CommandError("INVALID_REQUEST","unsupported Ledger filters")
        return tuple(self._all("""SELECT e.ledger_entry_id,e.project_participant_id,e.contribution_id,e.entry_type,
            e.balance_type_id,e.quantity,e.unit,e.amount,e.currency,e.occurred_at,e.recorded_at,e.source_reference,e.reason,bt.code,bt.name,
            pp.project_id,pp.project_participant_id,c.project_id,c.contribution_id
            FROM contribution_ledger_entries e JOIN balance_types bt ON bt.balance_type_id=e.balance_type_id
            LEFT JOIN project_participants pp
              ON pp.project_id=e.project_id AND pp.project_participant_id=e.project_participant_id
            LEFT JOIN contributions c
              ON c.project_id=e.project_id AND c.contribution_id=e.contribution_id
            WHERE e.project_id=? AND e.project_participant_id=?
            ORDER BY e.occurred_at,e.recorded_at,e.ledger_entry_id""",(project_id,participant_id)))
    def calculate_balances(self, project_id: bytes, participant_id: bytes | None, filters: Any) -> tuple[Any,...]:
        if filters: raise CommandError("INVALID_REQUEST","unsupported balance filters")
        sql="""SELECT project_participant_id,balance_type_id,COALESCE(SUM(quantity),0),unit,
                      COALESCE(SUM(amount),0),currency FROM contribution_ledger_entries WHERE project_id=?"""
        params=(project_id,)
        if participant_id is not None:
            sql+=" AND project_participant_id=?"; params+=(participant_id,)
        sql+=" GROUP BY project_participant_id,balance_type_id,unit,currency ORDER BY project_participant_id,balance_type_id,unit,currency"
        return tuple(self._all(sql,params))



class SQLiteReadReviewRepository(_ReadBase):
    list_project_reviews = SQLiteReviewRepository.list_project_reviews
    get_review_process_facts = SQLiteReviewRepository.get_review_process_facts
    get_active_reviewer_participant = SQLiteReviewRepository.get_active_reviewer_participant

    def get_current_verification_result(self, project_id: bytes, input_id: bytes) -> Any:
        """Return the sole current verification; fail closed on broken chain cardinality."""
        rows = self._all(
            """SELECT v.result,v.verified_by_participant_id,v.verified_by_user_id,
                      i.project_id,i.contribution_input_id,
                      pp.project_id,pp.project_participant_id,pp.user_id
                 FROM contribution_inputs i
                 JOIN verification_records v
                   ON v.contribution_input_id=i.contribution_input_id
                  AND v.record_status='CURRENT'
                 LEFT JOIN project_participants pp
                   ON pp.project_participant_id=v.verified_by_participant_id
                  AND pp.project_id=i.project_id
                WHERE i.project_id=? AND i.contribution_input_id=?""",
            (project_id, input_id),
        )
        if len(rows) > 1:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "multiple current verification records exist for one ContributionInput",
            )
        return rows[0] if rows else None
    list_active_contract_work_reviewer_assignments = SQLiteReviewRepository.list_active_contract_work_reviewer_assignments
    get_active_contract_work_consultant_assignment = SQLiteReviewRepository.get_active_contract_work_consultant_assignment


class SQLiteReadContributionRepository(_ReadBase):
    list_project_contributions = SQLiteContributionRepository.list_project_contributions
    list_sources = SQLiteContributionRepository.list_sources


class SQLiteReadValuationRepository(_ReadBase):
    list_contribution_valuations = SQLiteValuationRepository.list_contribution_valuations


class SQLiteReadLedgerRepository(_ReadBase):
    list_project_entries = SQLiteLedgerRepository.list_project_entries
    list_own_entries = SQLiteLedgerRepository.list_own_entries
    calculate_balances = SQLiteLedgerRepository.calculate_balances


class SQLiteLockRepository(_WriteBase, LockRepository):
    """SQLite CI lock adapter.

    SQLiteUnitOfWork has already acquired BEGIN IMMEDIATE before this adapter
    is constructed. That is the actual coarse database-writer exclusion used
    by this reference adapter. The methods below validate scoped lock targets
    and preserve the domain lock-plan call order; they do NOT claim row-level
    locks or model production SELECT FOR UPDATE behavior.
    """

    _RESOURCE_TABLES = {
        "ContributionInput": ("contribution_inputs", "contribution_input_id"),
        "ContributionInputValue": ("contribution_input_values", "contribution_input_value_id"),
        "WorkLog": ("work_logs", "work_log_id"),
        "MeasurementRecord": ("measurement_records", "measurement_record_id"),
        "VerificationRecord": ("verification_records", "verification_record_id"),
        "Acceptance": ("acceptances", "acceptance_id"),
        "Contribution": ("contributions", "contribution_id"),
        "ContributionValuation": ("contribution_valuations", "contribution_valuation_id"),
        "LedgerEntry": ("contribution_ledger_entries", "ledger_entry_id"),
    }

    def lock_project_anchor(self, project_id: bytes) -> None:
        row = self._one("SELECT project_id FROM projects WHERE project_id=?", (project_id,))
        if row is None:
            raise CommandError("NOT_FOUND", "Project lock anchor was not found")

    def lock_resource(self, resource_type: str, resource_id: bytes) -> None:
        target = self._RESOURCE_TABLES.get(resource_type)
        if target is None:
            raise CommandError("INVALID_REQUEST", "unsupported lock resource type")
        table, column = target
        row = self._one(f"SELECT {column} FROM {table} WHERE {column}=?", (resource_id,))
        if row is None:
            raise CommandError("NOT_FOUND", "lock resource was not found")


class SQLiteReadWorkRepository(_ReadBase, WorkReadRepository):
    count_open_work_items = SQLiteWorkRepository.count_open_work_items
    get_work_item_for_agreement = SQLiteWorkRepository.get_work_item_for_agreement
    get_work_item_completion_counts = SQLiteWorkRepository.get_work_item_completion_counts
    get_input_for_work_log = SQLiteWorkRepository.get_input_for_work_log
    get_rule_for_work_item = SQLiteWorkRepository.get_rule_for_work_item
    has_work_log_under_agreement = SQLiteWorkRepository.has_work_log_under_agreement
    get_obligation_source_facts = SQLiteWorkRepository.get_obligation_source_facts
    get_work_item_in_project = SQLiteWorkRepository.get_work_item_in_project
    list_work_items = SQLiteWorkRepository.list_work_items
    list_work_logs = SQLiteWorkRepository.list_work_logs
    list_work_logs_for_work_item = SQLiteWorkRepository.list_work_logs_for_work_item


class SQLiteCommandIdempotencyRepository(_WriteBase):
    def find_receipt(self, project_id: bytes, actor_user_id: bytes,
                     command_name: str, idempotency_key: str) -> Any:
        return self._one(
            """SELECT request_hash,response_json FROM command_idempotency_receipts
               WHERE project_id=? AND actor_user_id=? AND command_name=? AND idempotency_key=?""",
            (project_id, actor_user_id, command_name, idempotency_key),
        )

    def append_completed_receipt(self, record: Any) -> None:
        self._write(
            """INSERT INTO command_idempotency_receipts
               (receipt_id,project_id,actor_user_id,command_name,idempotency_key,
                request_hash,state,response_json,created_at,completed_at)
               VALUES(?,?,?,?,?,?,'COMPLETED',?,?,?)""",
            (record["receipt_id"], record["project_id"], record["actor_user_id"],
             record["command_name"], record["idempotency_key"], record["request_hash"],
             record["response_json"], record["created_at"], record["completed_at"]),
        )


class SQLiteMatchingAggregateRepository(_WriteBase, MatchingAggregateRepository):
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


class SQLiteWriteRepositoryBundle:
    def __init__(self, uow: UnitOfWork, *, matching_authorize=None):
        self.unit_of_work = uow
        self.projects = SQLiteProjectRepository(uow)
        self.project_decisions = SQLiteProjectDecisionRepository(uow)
        self.idempotency = SQLiteCommandIdempotencyRepository(uow)
        self.memberships = SQLiteMembershipRepository(uow)
        self.contribution_inputs = SQLiteContributionInputRepository(uow)
        self.evidence = SQLiteEvidenceRepository(uow)
        self.matching_sessions = SQLiteMatchingSessionRepository(uow)
        self.candidate_profiles = SQLiteCandidateProfileRepository(uow)
        authorize = matching_authorize or (lambda **_facts: False)
        self.candidate_profile_versions = SQLiteCandidateProfileVersionRepository(
            uow, authorize=authorize,
        )
        self.matching_aggregates = SQLiteMatchingAggregateRepository(
            uow, authorize=authorize,
        )
        self.measurements = SQLiteMeasurementRepository(uow)
        self.agreements = SQLiteAgreementRepository(uow)
        self.onboarding = SQLiteOnboardingRepository(uow)
        self.project_access = SQLiteProjectAccessRepository(uow)
        self.work = SQLiteWorkRepository(uow)
        self.project_income = SQLiteProjectIncomeRepository(uow)
        self.compensation = SQLiteCompensationRepository(uow)
        self.labor_compensation = SQLiteLaborCompensationRepository(uow)
        self.settlements = SQLiteSettlementRepository(uow)
        self.audit = SQLiteAuditRepository(uow)
        self.reviews = SQLiteReviewRepository(uow)
        self.contributions = SQLiteContributionRepository(uow)
        self.valuations = SQLiteValuationRepository(uow)
        self.ledger = SQLiteLedgerRepository(uow)
        self.delegations = SQLiteDelegationRepository(uow)
        self.authorization = SQLiteAuthorizationRepository(uow, delegation_repository=self.delegations)
        self.locks = SQLiteLockRepository(uow)


class SQLiteReadLaborCompensationRepository(_ReadBase):
    _scope = SQLiteLaborCompensationRepository._scope
    _share_percent = SQLiteLaborCompensationRepository._share_percent
    _scope_cash_limit = SQLiteLaborCompensationRepository._scope_cash_limit
    _participant_cash_limit = SQLiteLaborCompensationRepository._participant_cash_limit

    def get_accrual_participant(self, project_id, accrual_id):
        row=self._one("SELECT project_participant_id FROM labor_accruals WHERE project_id=? AND labor_accrual_id=?",(project_id,accrual_id))
        return None if row is None else row[0]

    def _sum(self, sql, params=()):
        from decimal import Decimal
        return sum((Decimal(str(row[0])) for row in self._all(sql,params)),Decimal("0"))

    def summary(self, project_id, participant_id=None, currency=None):
        from decimal import Decimal
        groups=self._all("""SELECT DISTINCT project_participant_id,currency FROM labor_accruals WHERE project_id=? AND (? IS NULL OR project_participant_id=?) AND (? IS NULL OR currency=?) ORDER BY project_participant_id,currency""",(project_id,participant_id,participant_id,currency,currency))
        result=[]
        for participant,code in groups:
            accruals=self._sum("SELECT amount FROM labor_accruals WHERE project_id=? AND project_participant_id=? AND currency=?",(project_id,participant,code))
            paid=self._sum("""SELECT e.amount FROM compensation_payout_executions e JOIN compensation_payout_requests r ON r.payout_request_id=e.payout_request_id JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=?""",(project_id,participant,code))
            reinvested=self._sum("SELECT amount FROM compensation_reinvestments WHERE project_id=? AND project_participant_id=? AND currency=?",(project_id,participant,code))
            reserved=Decimal("0")
            requests=self._all("""SELECT r.payout_request_id,r.amount FROM compensation_payout_requests r JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=?""",(project_id,participant,code))
            for request_id,request_amount in requests:
                done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(request_id,))
                cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(request_id,))
                reserved+=Decimal(request_amount)-done-cancelled
            cash_limit=Decimal("0");available=Decimal("0")
            scopes=self._all("SELECT DISTINCT compensation_scope_id FROM labor_accruals WHERE project_id=? AND project_participant_id=? AND currency=?",(project_id,participant,code))
            for (scope_id,) in scopes:
                participant_limit=self._participant_cash_limit(project_id,scope_id,participant);cash_limit+=participant_limit
                participant_accrued=self._sum("SELECT amount FROM labor_accruals WHERE project_id=? AND project_participant_id=? AND currency=? AND compensation_scope_id=?",(project_id,participant,code,scope_id))
                participant_paid=self._sum("""SELECT e.amount FROM compensation_payout_executions e JOIN compensation_payout_requests r ON r.payout_request_id=e.payout_request_id JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=? AND a.compensation_scope_id=?""",(project_id,participant,code,scope_id))
                participant_reinvested=self._sum("SELECT amount FROM compensation_reinvestments WHERE project_id=? AND project_participant_id=? AND currency=? AND labor_accrual_id IN (SELECT labor_accrual_id FROM labor_accruals WHERE compensation_scope_id=?)",(project_id,participant,code,scope_id))
                participant_reserved=Decimal("0")
                participant_requests=self._all("""SELECT r.payout_request_id,r.amount FROM compensation_payout_requests r JOIN labor_accruals a ON a.labor_accrual_id=r.labor_accrual_id WHERE a.project_id=? AND a.project_participant_id=? AND a.currency=? AND a.compensation_scope_id=?""",(project_id,participant,code,scope_id))
                for request_id,request_amount in participant_requests:
                    done=self._sum("SELECT amount FROM compensation_payout_executions WHERE payout_request_id=?",(request_id,))
                    cancelled=self._sum("SELECT amount FROM compensation_payout_cancellations WHERE payout_request_id=?",(request_id,))
                    participant_reserved+=Decimal(request_amount)-done-cancelled
                accrual_capacity=participant_accrued-participant_paid-participant_reinvested-participant_reserved
                cash_capacity=participant_limit-participant_paid-participant_reserved
                available+=max(Decimal("0"),min(accrual_capacity,cash_capacity))
            money_text=lambda value: format(value.quantize(Decimal("0.01")),"f")
            result.append((participant,code,money_text(accruals),money_text(paid),money_text(reserved),money_text(reinvested),money_text(cash_limit),money_text(available)))
        return tuple(result)


class SQLiteReadDelegationRepository(_ReadBase):
    """Read-only Delegation projection with the D-01 least-privilege visibility rule."""

    @staticmethod
    def _select():
        return """SELECT d.delegation_id,d.delegator_participant_id,pp.user_id,
                         d.delegate_user_id,d.permission_code,d.object_type,d.object_id,
                         d.valid_from,d.valid_to,d.status,d.created_at,d.revoked_at,
                         d.reason,d.created_by_user_id,
                         wi.project_id,wi.work_item_id
                    FROM delegations d
                    JOIN project_participants pp
                      ON pp.project_id=d.project_id
                     AND pp.project_participant_id=d.delegator_participant_id
                    LEFT JOIN work_items wi
                      ON wi.project_id=d.project_id
                     AND wi.work_item_id=d.object_id"""

    def get_delegation_query_access(self, project_id: bytes, user_id: bytes):
        return self._one(
            """SELECT u.status,
                      EXISTS(
                        SELECT 1 FROM delegations d
                        JOIN project_participants pp
                          ON pp.project_id=d.project_id
                         AND pp.project_participant_id=d.delegator_participant_id
                        WHERE d.project_id=?
                          AND (d.delegate_user_id=? OR pp.user_id=?)
                      )
                 FROM users u WHERE u.user_id=?""",
            (project_id, user_id, user_id, user_id),
        )

    def has_visible_delegation(self, project_id: bytes, user_id: bytes, delegation_id: bytes | None = None) -> bool:
        sql = """SELECT 1 FROM delegations d
                   JOIN project_participants pp
                     ON pp.project_id=d.project_id
                    AND pp.project_participant_id=d.delegator_participant_id
                  WHERE d.project_id=?
                    AND (d.delegate_user_id=? OR pp.user_id=?)"""
        params = [project_id, user_id, user_id]
        if delegation_id is not None:
            sql += " AND d.delegation_id=?"
            params.append(delegation_id)
        return self._one(sql + " LIMIT 1", tuple(params)) is not None

    def list_visible_delegations(self, project_id: bytes, user_id: bytes, *, include_project: bool = False) -> tuple[Any, ...]:
        sql = self._select() + " WHERE d.project_id=?"
        params = [project_id]
        if not include_project:
            sql += " AND (d.delegate_user_id=? OR pp.user_id=?)"
            params.extend((user_id, user_id))
        sql += " ORDER BY d.created_at,d.delegation_id"
        return tuple(self._all(sql, tuple(params)))

    def get_visible_delegation(self, project_id: bytes, delegation_id: bytes, user_id: bytes, *, include_project: bool = False):
        sql = self._select() + " WHERE d.project_id=? AND d.delegation_id=?"
        params = [project_id, delegation_id]
        if not include_project:
            sql += " AND (d.delegate_user_id=? OR pp.user_id=?)"
            params.extend((user_id, user_id))
        return self._one(sql, tuple(params))



class SQLiteReadOnboardingRepository(_ReadBase, OnboardingReadRepository):
    """Read-only SQL adapter for Project onboarding projections."""

    def get_access_membership(self, project_id, user_id):
        return self._all(
            """SELECT u.status,pp.project_participant_id,pp.user_id,pp.project_id,
                      p.workspace_id,pp.status,pp.left_at
                 FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                 JOIN projects p ON p.project_id=pp.project_id
                WHERE pp.project_id=? AND pp.user_id=?""", (project_id,user_id))

    def list_project_role_assignments(self, participant_id):
        return tuple(self._all(
            """SELECT pr.code,pra.valid_from,pra.valid_to
                 FROM project_role_assignments pra JOIN project_roles pr
                   ON pr.project_role_id=pra.project_role_id
                WHERE pra.project_participant_id=?""", (participant_id,)))

    def list_workspace_members(self, workspace_id, user_id):
        return tuple(self._all(
            """SELECT workspace_member_id FROM workspace_members
                WHERE workspace_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL""",
            (workspace_id,user_id)))

    def list_workspace_role_assignments(self, workspace_member_id):
        return tuple(self._all(
            """SELECT wr.code,wra.valid_from,wra.valid_to
                 FROM workspace_role_assignments wra JOIN workspace_roles wr
                   ON wr.workspace_role_id=wra.workspace_role_id
                WHERE wra.workspace_member_id=?""", (workspace_member_id,)))

    def list_active_project_role_codes(self, project_id, user_id, now):
        return tuple(self._all(
            """SELECT pr.code FROM project_participants pp
                 JOIN project_role_assignments pra ON pra.project_participant_id=pp.project_participant_id
                 JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                WHERE pp.project_id=? AND pp.user_id=? AND pp.status='ACTIVE'
                  AND pp.left_at IS NULL AND pra.valid_from<=?
                  AND (pra.valid_to IS NULL OR pra.valid_to>?)""",
            (project_id,user_id,now,now)))

    def list_invitations(self, project_id, status, limit, offset):
        sql = """SELECT invitation_id,target_role_code,invitation_type,status,expires_at,created_at,
                        created_by_user_id,claimed_at,claimed_by_user_id,revoked_at,revoked_by_user_id
                   FROM project_invitations WHERE project_id=?"""
        params=[project_id]
        if status is not None:
            sql += " AND status=?"; params.append(status)
        sql += " ORDER BY created_at DESC,invitation_id DESC LIMIT ? OFFSET ?"
        params.extend((limit+1,offset))
        return tuple(self._all(sql,tuple(params)))

    def get_invitation(self, project_id, invitation_id):
        return self._one(
            """SELECT invitation_id,target_role_code,invitation_type,status,expires_at,created_at,
                      created_by_user_id,claimed_at,claimed_by_user_id,revoked_at,revoked_by_user_id
                 FROM project_invitations WHERE project_id=? AND invitation_id=?""",
            (project_id,invitation_id))

    def list_join_requests(self, project_id, status, limit, offset):
        return tuple(self._all(
            """SELECT join_request_id,invitation_id,user_id,target_role_code,status,
                      requested_at,reviewed_at,reviewed_by_user_id,decision_reason
                 FROM project_join_requests WHERE project_id=? AND (?='ALL' OR status=?)
                 ORDER BY requested_at DESC,join_request_id DESC LIMIT ? OFFSET ?""",
            (project_id,status,status,limit+1,offset)))

    def list_participants(self, project_id, status, role_code, now, limit, offset):
        sql = """SELECT pp.project_participant_id,pp.user_id,pp.status,pp.joined_at,pp.left_at,
                        GROUP_CONCAT(DISTINCT pr.code)
                   FROM project_participants pp
                   LEFT JOIN project_role_assignments pra ON pra.project_participant_id=pp.project_participant_id
                    AND pra.valid_from<=? AND (pra.valid_to IS NULL OR pra.valid_to>?)
                   LEFT JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                  WHERE pp.project_id=?"""
        params=[now,now,project_id]
        if status != "ALL": sql += " AND pp.status=?"; params.append(status)
        if role_code is not None:
            sql += """ AND EXISTS (SELECT 1 FROM project_role_assignments r2
                      JOIN project_roles p2 ON p2.project_role_id=r2.project_role_id
                     WHERE r2.project_participant_id=pp.project_participant_id
                       AND p2.code=? COLLATE BINARY AND r2.valid_from<=?
                       AND (r2.valid_to IS NULL OR r2.valid_to>?))"""
            params.extend((role_code,now,now))
        sql += """ GROUP BY pp.project_participant_id,pp.user_id,pp.status,pp.joined_at,pp.left_at
                   ORDER BY pp.joined_at DESC,pp.project_participant_id DESC LIMIT ? OFFSET ?"""
        params.extend((limit+1,offset))
        return tuple(self._all(sql,tuple(params)))

    def list_candidates(self, project_id, status, limit, offset):
        sql="""SELECT candidate_id,display_label,contact_reference,status,linked_user_id,
                      created_by_user_id,created_at,linked_at FROM project_candidates WHERE project_id=?"""
        params=[project_id]
        if status is not None: sql+=" AND status=?"; params.append(status)
        sql+=" ORDER BY created_at DESC,candidate_id DESC LIMIT ? OFFSET ?"
        params.extend((limit+1,offset))
        return tuple(self._all(sql,tuple(params)))

    def list_cases(self, project_id, status, candidate_id, limit, offset):
        sql="""SELECT c.onboarding_case_id,c.candidate_id,pc.display_label,c.agreement_id,
                      c.current_version_id,c.status,c.expires_at,c.initiated_by_user_id,
                      c.created_at,c.updated_at,c.terminal_reason
                 FROM onboarding_cases c JOIN project_candidates pc
                   ON pc.project_id=c.project_id AND pc.candidate_id=c.candidate_id
                WHERE c.project_id=?"""
        params=[project_id]
        if status is not None: sql+=" AND c.status=?"; params.append(status)
        if candidate_id is not None: sql+=" AND c.candidate_id=?"; params.append(candidate_id)
        sql+=" ORDER BY c.updated_at DESC,c.onboarding_case_id DESC LIMIT ? OFFSET ?"
        params.extend((limit+1,offset))
        return tuple(self._all(sql,tuple(params)))

    def get_case(self, project_id, case_id):
        return self._one(
            """SELECT c.onboarding_case_id,c.candidate_id,pc.display_label,c.agreement_id,
                      c.current_version_id,c.status,c.expires_at,c.initiated_by_user_id,
                      c.created_at,c.updated_at,c.terminal_reason
                 FROM onboarding_cases c JOIN project_candidates pc
                   ON pc.project_id=c.project_id AND pc.candidate_id=c.candidate_id
                WHERE c.project_id=? AND c.onboarding_case_id=?""", (project_id,case_id))

    def list_case_events(self, project_id, case_id):
        return tuple(self._all(
            """SELECT event_type,from_status,to_status,actor_user_id,occurred_at,reason
                 FROM onboarding_case_events WHERE project_id=? AND onboarding_case_id=?
                ORDER BY occurred_at,onboarding_case_event_id""", (project_id,case_id)))

    def list_agreements(self, project_id, status, limit, offset):
        sql="""SELECT a.agreement_id,a.agreement_type,a.status,a.created_at,
                    (SELECT av.agreement_version_id FROM agreement_versions av
                      WHERE av.agreement_id=a.agreement_id ORDER BY av.version_no DESC LIMIT 1),
                    (SELECT av.version_no FROM agreement_versions av
                      WHERE av.agreement_id=a.agreement_id ORDER BY av.version_no DESC LIMIT 1)
                 FROM agreements a WHERE a.project_id=?"""
        params=[project_id]
        if status is not None: sql+=" AND a.status=?"; params.append(status)
        sql+=" ORDER BY a.created_at DESC,a.agreement_id DESC LIMIT ? OFFSET ?"
        params.extend((limit+1,offset))
        return tuple(self._all(sql,tuple(params)))

    def get_agreement(self, project_id, agreement_id):
        return self._one(
            """SELECT agreement_id,agreement_type,status,created_at,created_by_user_id
                 FROM agreements WHERE project_id=? AND agreement_id=?""", (project_id,agreement_id))

    def list_agreement_parties(self, project_id, agreement_id):
        return tuple(self._all(
            """SELECT ap.agreement_party_id,ap.project_participant_id,ap.party_role,pp.user_id
                 FROM agreement_parties ap JOIN project_participants pp
                   ON pp.project_id=ap.project_id AND pp.project_participant_id=ap.project_participant_id
                WHERE ap.project_id=? AND ap.agreement_id=? ORDER BY ap.party_role,ap.agreement_party_id""",
            (project_id,agreement_id)))

    def list_agreement_versions(self, agreement_id):
        return tuple(self._all(
            """SELECT agreement_version_id,version_no,status,valid_from,valid_to,raw_agreed_text,
                      parameterized_agreed_text,created_at,created_by_user_id
                 FROM agreement_versions WHERE agreement_id=? ORDER BY version_no""", (agreement_id,)))

    def list_version_confirmations(self, version_id):
        return tuple(self._all(
            """SELECT c.agreement_party_id,c.party_role,c.confirmed_by_user_id,c.confirmed_at,
                      ap.agreement_id,ap.party_role
                 FROM agreement_version_confirmations c LEFT JOIN agreement_parties ap
                   ON ap.agreement_party_id=c.agreement_party_id
                WHERE c.agreement_version_id=? ORDER BY c.party_role,c.agreement_party_id""", (version_id,)))

    def list_execution_handoffs(self, project_id, agreement_id):
        return tuple(self._all(
            """SELECT execution_handoff_id,agreement_version_id,status,created_at,created_by_user_id
                 FROM execution_handoffs WHERE project_id=? AND agreement_id=?
                ORDER BY created_at,execution_handoff_id""", (project_id,agreement_id)))


class SQLiteReadRepositoryBundle:
    def __init__(self, session: ReadOnlySession):
        self.session = session
        self.delegations = SQLiteReadDelegationRepository(session)
        self.projects = _ReadProjectRepository(session)
        self.project_decisions = SQLiteReadProjectDecisionRepository(session)
        self.memberships = _ReadMembershipRepository(session)
        self.onboarding = SQLiteReadOnboardingRepository(session)
        self.contribution_inputs = SQLiteReadContributionInputRepository(session)
        self.evidence = _ReadEvidenceRepository(session)
        self.matching_sessions = _ReadMatchingSessionRepository(session)
        self.measurements = _ReadMeasurementRepository(session)
        self.agreements = SQLiteReadAgreementRepository(session)
        self.work = SQLiteReadWorkRepository(session)
        self.project_income = SQLiteReadProjectIncomeRepository(session)
        self.compensation = SQLiteReadCompensationRepository(session)
        self.labor_compensation = SQLiteReadLaborCompensationRepository(session)
        self.settlements = SQLiteReadSettlementRepository(session)
        self.reviews = SQLiteReadReviewRepository(session)
        self.contributions = SQLiteReadContributionRepository(session)
        self.valuations = SQLiteReadValuationRepository(session)
        self.ledger = SQLiteReadLedgerRepository(session)
        self.authorization = SQLiteAuthorizationRepository(session)


class _ReadProjectRepository(_ReadBase):
    get_workspace_id = SQLiteProjectRepository.get_workspace_id
    get_project = SQLiteProjectRepository.get_project


class _ReadMembershipRepository(_ReadBase):
    get_query_membership_facts = SQLiteMembershipRepository.get_query_membership_facts
    list_active_project_roles = SQLiteMembershipRepository.list_active_project_roles
    get_active_participant = SQLiteMembershipRepository.get_active_participant
    get_participant = SQLiteMembershipRepository.get_participant
    is_active_member = SQLiteMembershipRepository.is_active_member


class _ReadMatchingSessionRepository(_ReadBase):
    """Read-only Matching Session, event, and immutable evaluation projections."""

    def get_session(self, project_id: bytes, session_id: bytes):
        row = self._one(
            """SELECT matching_session_id,project_id,requirements_version_id,
                      candidate_profile_version_id,role_template_version_id,status,
                      blocked_evidence_properties_json,contractual_decisions_json,
                      created_by_user_id,created_at,updated_at,completed_at,cancelled_at,
                      supersedes_session_id,stale_source_type,stale_source_id
                 FROM matching_sessions
                WHERE project_id=? AND matching_session_id=?""",
            (project_id, session_id),
        )
        if row is None:
            return None
        return {
            "session_id": row[0], "project_id": row[1],
            "requirements_version_id": row[2], "candidate_profile_version_id": row[3],
            "role_template_version_id": row[4], "status": row[5],
            "blocked_evidence_properties": tuple(json.loads(row[6])),
            "contractual_decisions": json.loads(row[7]),
            "created_by_user_id": row[8], "created_at": row[9], "updated_at": row[10],
            "completed_at": row[11], "cancelled_at": row[12],
            "supersedes_session_id": row[13], "stale_source_type": row[14],
            "stale_source_id": row[15],
        }

    def list_session_events(self, project_id: bytes, session_id: bytes):
        return tuple(self._all(
            """SELECT matching_session_event_id,event_type,source_type,source_id,
                      details_json,created_at
                 FROM matching_session_events
                WHERE project_id=? AND matching_session_id=?
                ORDER BY sequence_no""",
            (project_id, session_id),
        ))

    def list_session_evaluations(self, project_id: bytes, session_id: bytes):
        return tuple(self._all(
            """SELECT matching_session_evaluation_id,evaluation_no,result_json,
                      evaluated_by_user_id,evaluated_at
                 FROM matching_session_evaluations
                WHERE project_id=? AND matching_session_id=?
                ORDER BY evaluation_no""",
            (project_id, session_id),
        ))


class _ReadEvidenceRepository(_ReadBase):
    get_evidence_in_project = SQLiteEvidenceRepository.get_evidence_in_project
    get_attached_storage_locator = SQLiteEvidenceRepository.get_attached_storage_locator
    list_evidence_for_input = SQLiteEvidenceRepository.list_evidence_for_input
    list_evidence_for_measurement = SQLiteEvidenceRepository.list_evidence_for_measurement


class SQLiteMeasurementRepository(_WriteBase, MeasurementRepository):
    def get_measurement_in_project(self, project_id: bytes, measurement_id: bytes) -> Any:
        return self._one(
            """SELECT project_id,measurement_record_id,contribution_input_id,method_version_id,
                      measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
                      supersedes_measurement_record_id
               FROM measurement_records WHERE project_id=? AND measurement_record_id=?""",
            (project_id, measurement_id),
        )

    def list_project_measurements(self, project_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported Measurement query filters")
        return tuple(self._all(
            """SELECT m.measurement_record_id,m.contribution_input_id,m.method_version_id,
                      m.measured_value,m.unit,m.measured_at,m.recorded_at,m.status,
                      m.created_by_user_id,m.supersedes_measurement_record_id,
                      i.project_id,i.contribution_input_id,mv.method_version_id,
                      previous.project_id,previous.contribution_input_id,
                      required_rule.method_version_id,required_agreement.project_id,
                      required_rule.contribution_type_id,i.contribution_type_id
               FROM measurement_records m
               LEFT JOIN contribution_inputs i
                 ON i.project_id=m.project_id AND i.contribution_input_id=m.contribution_input_id
               LEFT JOIN method_versions mv ON mv.method_version_id=m.method_version_id
               LEFT JOIN agreement_contribution_rules required_rule
                 ON required_rule.agreement_contribution_rule_id=COALESCE(
                   i.agreement_contribution_rule_id,
                   (SELECT assignment.agreement_contribution_rule_id
                      FROM contribution_input_rule_assignments assignment
                     WHERE assignment.project_id=i.project_id
                       AND assignment.contribution_input_id=i.contribution_input_id
                       AND NOT EXISTS (
                         SELECT 1 FROM contribution_input_rule_assignments successor
                          WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                       )
                     ORDER BY assignment.assigned_at DESC,
                              assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
                 )
               LEFT JOIN agreement_versions required_version
                 ON required_version.agreement_version_id=required_rule.agreement_version_id
               LEFT JOIN agreements required_agreement
                 ON required_agreement.agreement_id=required_version.agreement_id
               LEFT JOIN measurement_records previous
                 ON previous.measurement_record_id=m.supersedes_measurement_record_id
               WHERE m.project_id=?
               ORDER BY m.recorded_at,m.measurement_record_id""",
            (project_id,),
        ))

    def get_measurement_context(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT i.project_id,i.status,r.method_version_id,r.measurement_required,
                      i.contribution_type_id,r.contribution_type_id,a.project_id
               FROM contribution_inputs i
               LEFT JOIN agreement_contribution_rules r
                 ON r.agreement_contribution_rule_id=COALESCE(i.agreement_contribution_rule_id,(
                    SELECT ra.agreement_contribution_rule_id
                      FROM contribution_input_rule_assignments ra
                     WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                       AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                         WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                     ORDER BY ra.assigned_at DESC,ra.contribution_input_rule_assignment_id DESC LIMIT 1
                 ))
               LEFT JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
               LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
               WHERE i.project_id=? AND i.contribution_input_id=?""",
            (project_id, input_id),
        )

    def get_method_version(self, method_version_id: bytes) -> Any:
        return self._one(
            """SELECT mv.measurement_method_id,mv.version_no,mv.status,mv.valid_from,
                      mv.valid_to,mv.definition,mm.status
               FROM method_versions mv
               JOIN measurement_methods mm ON mm.measurement_method_id=mv.measurement_method_id
               WHERE mv.method_version_id=?""",
            (method_version_id,),
        )

    def get_current_measurement(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one(
            """SELECT measurement_record_id,method_version_id,measured_value,unit,
                      measured_at,recorded_at,status,supersedes_measurement_record_id
               FROM measurement_records
               WHERE project_id=? AND contribution_input_id=? AND status='CURRENT'""",
            (project_id, input_id),
        )

    def list_measurement_chain(self, project_id: bytes, input_id: bytes) -> tuple[Any, ...]:
        return tuple(self._all(
            """SELECT m.measurement_record_id,m.method_version_id,m.measured_value,m.unit,
                      m.measured_at,m.recorded_at,m.status,m.created_by_user_id,
                      m.supersedes_measurement_record_id,mv.measurement_method_id,
                      mv.version_no,mm.code,mm.name
                      ,previous.project_id,previous.contribution_input_id,
                      required_rule.method_version_id,required_agreement.project_id,
                      required_rule.contribution_type_id,i.contribution_type_id
               FROM measurement_records m
               JOIN method_versions mv ON mv.method_version_id=m.method_version_id
               JOIN measurement_methods mm ON mm.measurement_method_id=mv.measurement_method_id
               JOIN contribution_inputs i
                 ON i.project_id=m.project_id AND i.contribution_input_id=m.contribution_input_id
               LEFT JOIN agreement_contribution_rules required_rule
                 ON required_rule.agreement_contribution_rule_id=COALESCE(
                   i.agreement_contribution_rule_id,
                   (SELECT assignment.agreement_contribution_rule_id
                      FROM contribution_input_rule_assignments assignment
                     WHERE assignment.project_id=i.project_id
                       AND assignment.contribution_input_id=i.contribution_input_id
                       AND NOT EXISTS (
                         SELECT 1 FROM contribution_input_rule_assignments successor
                          WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                       )
                     ORDER BY assignment.assigned_at DESC,
                              assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
                 )
               LEFT JOIN agreement_versions required_version
                 ON required_version.agreement_version_id=required_rule.agreement_version_id
               LEFT JOIN agreements required_agreement
                 ON required_agreement.agreement_id=required_version.agreement_id
               LEFT JOIN measurement_records previous
                 ON previous.measurement_record_id=m.supersedes_measurement_record_id
               WHERE m.project_id=? AND m.contribution_input_id=?
               ORDER BY m.recorded_at,m.measurement_record_id""",
            (project_id, input_id),
        ))

    def has_measurement_downstream(self, project_id: bytes, input_id: bytes) -> bool:
        return self._one(
            """SELECT 1 WHERE
               EXISTS (SELECT 1 FROM verification_records vr
                        WHERE vr.contribution_input_id=? AND vr.record_status='CURRENT')
               OR EXISTS (SELECT 1 FROM acceptances a
                           WHERE a.contribution_input_id=? AND a.record_status='CURRENT')
               OR EXISTS (SELECT 1 FROM contribution_sources cs
                           JOIN contributions c ON c.contribution_id=cs.contribution_id
                          WHERE cs.contribution_input_id=? AND c.project_id=?)""",
            (input_id,input_id,input_id,project_id),
        ) is not None

    def create_measurement(self, record: Any) -> None:
        self._write(
            """INSERT INTO measurement_records
               (measurement_record_id,project_id,contribution_input_id,method_version_id,
                measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
                supersedes_measurement_record_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (record["id"],record["project_id"],record["contribution_input_id"],
             record["method_version_id"],record["measured_value"],record["unit"],
             record["measured_at"],record["recorded_at"],"CURRENT",record["created_by_user_id"],
             record["supersedes_measurement_record_id"]),
        )

    def supersede_measurement(self, project_id: bytes, input_id: bytes, measurement_id: bytes) -> int:
        cursor = self._write(
            """UPDATE measurement_records SET status='SUPERSEDED'
               WHERE project_id=? AND contribution_input_id=?
                 AND measurement_record_id=? AND status='CURRENT'""",
            (project_id,input_id,measurement_id),
        )
        return cursor.rowcount


class _ReadMeasurementRepository(_ReadBase, MeasurementReadRepository):
    def get_measurement_in_project(self, project_id: bytes, measurement_id: bytes) -> Any:
        return self._one(
            """SELECT project_id,measurement_record_id,contribution_input_id,method_version_id,
                      measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
                      supersedes_measurement_record_id
               FROM measurement_records WHERE project_id=? AND measurement_record_id=?""",
            (project_id, measurement_id),
        )

    list_project_measurements = SQLiteMeasurementRepository.list_project_measurements
    get_measurement_context = SQLiteMeasurementRepository.get_measurement_context
    get_method_version = SQLiteMeasurementRepository.get_method_version
    get_current_measurement = SQLiteMeasurementRepository.get_current_measurement
    list_measurement_chain = SQLiteMeasurementRepository.list_measurement_chain
    has_measurement_downstream = SQLiteMeasurementRepository.has_measurement_downstream


class SQLiteDomainRepositoryBundleFactory:
    """Builds transaction-scoped SQLite repositories for the CI reference.

    PPAM write adapters require the canonical ACL callback. Without one, those
    operations fail closed; the factory never substitutes an allow-all resolver.
    """
    def __init__(self, *, matching_authorize=None):
        if matching_authorize is not None and not callable(matching_authorize):
            raise CommandError("INVALID_REQUEST", "matching_authorize must be callable")
        self._matching_authorize = matching_authorize or (lambda **_facts: False)

    def for_write(self, unit_of_work: UnitOfWork) -> SQLiteWriteRepositoryBundle:
        return SQLiteWriteRepositoryBundle(
            unit_of_work, matching_authorize=self._matching_authorize,
        )

    def for_read(self, session: ReadOnlySession) -> SQLiteReadRepositoryBundle:
        return SQLiteReadRepositoryBundle(session)
