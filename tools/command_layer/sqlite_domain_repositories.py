"""Concrete SQLite domain repository adapters for the CI reference.

These adapters implement the domain ports over the existing transaction and
read-only session contracts. They are CI/reference adapters only: SQLite locking
is not a production concurrency guarantee and no MySQL behavior is implied.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from .core import ActorContext, AuthorizationFacts, DelegationFacts
from .role_permissions import ApprovedRolePermissionResolver, RoleAssignment

from .domain_ports import (
    ProjectRepository, MembershipRepository, ContributionInputRepository,
    EvidenceRepository, ReviewRepository, AgreementRepository,
    ContributionRepository, ValuationRepository, LedgerRepository,
    AuditRepository, AuthorizationRepository, LockRepository,
    WriteRepositoryBundle, ReadRepositoryBundle, RepositoryBundleFactory,
)
from .persistence import UnitOfWork, ReadOnlySession
from .core import CommandError


class _WriteBase:
    def __init__(self, uow: UnitOfWork):
        if not isinstance(uow, UnitOfWork) or not uow.active:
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


class SQLiteMembershipRepository(_WriteBase, MembershipRepository):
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
            """SELECT contribution_input_id,project_participant_id,contribution_type_id,
                      input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status
               FROM contribution_inputs WHERE project_id=? AND project_participant_id=?
               ORDER BY submitted_at,contribution_input_id""", (project_id, participant_id),
        ))

    def list_project_inputs(self, project_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
        return tuple(self._all(
            """SELECT contribution_input_id,project_participant_id,contribution_type_id,
                      input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status
               FROM contribution_inputs WHERE project_id=?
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


class SQLiteEvidenceRepository(_WriteBase, EvidenceRepository):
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


class SQLiteAgreementRepository(_WriteBase, AgreementRepository):
    """SQLite CI implementation of the Agreement draft domain port."""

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
    def list_own_inputs(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
        return tuple(self._all(
            """SELECT contribution_input_id,project_participant_id,contribution_type_id,
                      input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status
               FROM contribution_inputs WHERE project_id=? AND project_participant_id=?
               ORDER BY submitted_at,contribution_input_id""", (project_id, participant_id),
        ))

    def list_project_inputs(self, project_id: bytes, filters: Any) -> tuple[Any, ...]:
        if filters:
            raise CommandError("INVALID_REQUEST", "unsupported ContributionInput query filters")
        return tuple(self._all(
            """SELECT contribution_input_id,project_participant_id,contribution_type_id,
                      input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status
               FROM contribution_inputs WHERE project_id=?
               ORDER BY submitted_at,contribution_input_id""", (project_id,),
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
    def get_review_subject(self, project_id: bytes, input_id: bytes) -> Any:
        return self._one("""SELECT ci.project_id,ci.project_participant_id,pp.user_id,pp.status,pp.left_at,
            COALESCE(ci.agreement_contribution_rule_id,(
                SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                WHERE ra.project_id=ci.project_id AND ra.contribution_input_id=ci.contribution_input_id
                  AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                    WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id)
                LIMIT 1))
            FROM contribution_inputs ci JOIN project_participants pp
              ON pp.project_id=ci.project_id AND pp.project_participant_id=ci.project_participant_id
            WHERE ci.project_id=? AND ci.contribution_input_id=?""",(project_id,input_id))

    def get_active_reviewer_participant(self, project_id: bytes, user_id: bytes) -> Any:
        return self._one("""SELECT project_participant_id FROM project_participants
            WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL
            ORDER BY joined_at DESC LIMIT 1""",(project_id,user_id))

    def get_acceptance_required(self, rule_id: bytes) -> Any:
        return self._one("SELECT acceptance_required FROM agreement_contribution_rules WHERE agreement_contribution_rule_id=?",(rule_id,))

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
            v.supersedes_verification_id,NULL FROM verification_records v JOIN contribution_inputs i
            ON i.contribution_input_id=v.contribution_input_id WHERE i.project_id=?""",(project_id,))
        a=self._all("""SELECT 'ACCEPTANCE',a.acceptance_id,a.contribution_input_id,a.decision,
            a.record_status,a.decided_by_participant_id,a.decided_by_user_id,a.decided_at,a.comment,
            a.supersedes_acceptance_id,a.parameters_json FROM acceptances a JOIN contribution_inputs i
            ON i.contribution_input_id=a.contribution_input_id WHERE i.project_id=?""",(project_id,))
        return tuple(sorted((*v,*a),key=lambda r:(r[7],r[1])))


class SQLiteContributionRepository(_WriteBase, ContributionRepository):
    """Transactional Contribution aggregate and source adapter."""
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
        return self._one("SELECT decision FROM acceptances WHERE contribution_input_id=? AND record_status='CURRENT'",(input_id,))

    def get_input_value(self, input_id: bytes, value_id: bytes) -> Any:
        return self._one("""SELECT value,unit,currency_code,value_role FROM contribution_input_values
            WHERE contribution_input_id=? AND contribution_input_value_id=?""",(input_id,value_id))

    def get_allocation_line(self, line_id: bytes) -> Any:
        return self._one("""SELECT l.project_id,l.project_participant_id,l.contribution_input_id,
            l.contribution_input_value_id,l.allocated_value,l.unit_or_currency,a.status,a.agreement_contribution_rule_id
            FROM shared_result_allocation_lines l JOIN shared_result_allocations a
              ON a.shared_result_allocation_id=l.shared_result_allocation_id
            WHERE l.shared_result_allocation_line_id=?""",(line_id,))

    def get_active_contribution(self, contribution_id: bytes) -> Any:
        return self._one("SELECT project_id,project_participant_id,contribution_type_id,status FROM contributions WHERE contribution_id=?",
                         (contribution_id,))

    def active_allocated_value_rows(self, value_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT cs.allocated_value FROM contribution_sources cs
            JOIN contributions c ON c.contribution_id=cs.contribution_id
            WHERE cs.contribution_input_value_id=? AND c.status='ACTIVE'""",(value_id,)))

    def get_input_value_amount(self, value_id: bytes) -> Any:
        return self._one("SELECT value FROM contribution_input_values WHERE contribution_input_value_id=?",(value_id,))

    def active_allocation_line_rows(self, line_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT cs.allocated_value FROM contribution_sources cs
            JOIN contributions c ON c.contribution_id=cs.contribution_id
            WHERE cs.shared_result_allocation_line_id=? AND c.status='ACTIVE'""",(line_id,)))

    def get_allocation_line_amount(self, line_id: bytes) -> Any:
        return self._one("SELECT allocated_value FROM shared_result_allocation_lines WHERE shared_result_allocation_line_id=?",(line_id,))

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
        return tuple(self._all("""SELECT i.contribution_input_id,i.submitted_at,
            COALESCE(i.agreement_contribution_rule_id,(
                SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                  AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                    WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1)),
            r.valuation_required,r.agreement_version_id,p.profile_code,pa.valid_from,pa.valid_to
            FROM contribution_sources cs JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
            LEFT JOIN agreement_contribution_rules r ON r.agreement_contribution_rule_id=
                COALESCE(i.agreement_contribution_rule_id,(
                    SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
                    WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                      AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                        WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1))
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
        return tuple(self._all("""SELECT contribution_id,project_participant_id,contribution_type_id,
            recognized_at,status,created_at,supersedes_contribution_id FROM contributions WHERE project_id=?
            ORDER BY recognized_at,contribution_id""",(project_id,)))
    def list_sources(self, project_id: bytes, contribution_ids: tuple[bytes,...]) -> tuple[Any,...]:
        if not contribution_ids: return ()
        marks=",".join("?" for _ in contribution_ids)
        return tuple(self._all(f"""SELECT cs.contribution_source_id,cs.contribution_id,cs.contribution_input_id,
            cs.contribution_input_value_id,cs.allocated_value,cs.unit,cs.source_role,cs.shared_result_allocation_line_id
            FROM contribution_sources cs JOIN contributions c ON c.contribution_id=cs.contribution_id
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
            v.valuation_basis,v.valued_at,v.agreement_version_id,v.created_by_user_id,v.status,v.supersedes_valuation_id
            FROM contribution_valuations v JOIN contributions c ON c.contribution_id=v.contribution_id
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
        return self._one("""SELECT project_id,project_participant_id,status,supersedes_contribution_id
            FROM contributions WHERE contribution_id=?""",(contribution_id,))

    def list_posting_sources(self, contribution_id: bytes) -> tuple[Any,...]:
        return tuple(self._all("""SELECT cs.contribution_source_id,cs.allocated_value,cs.unit,
            COALESCE((SELECT ra.agreement_contribution_rule_id FROM contribution_input_rule_assignments ra
              WHERE ra.project_id=i.project_id AND ra.contribution_input_id=i.contribution_input_id
                AND NOT EXISTS (SELECT 1 FROM contribution_input_rule_assignments nx
                  WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id) LIMIT 1),
              i.agreement_contribution_rule_id),i.occurred_at,v.value_role
            FROM contribution_sources cs JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
            LEFT JOIN contribution_input_values v ON v.contribution_input_value_id=cs.contribution_input_value_id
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
            e.balance_type_id,e.quantity,e.unit,e.amount,e.currency,e.occurred_at,e.recorded_at,e.source_reference,e.reason,bt.code,bt.name
            FROM contribution_ledger_entries e JOIN balance_types bt ON bt.balance_type_id=e.balance_type_id WHERE e.project_id=? ORDER BY e.occurred_at,e.recorded_at,e.ledger_entry_id""",(project_id,)))
    def list_own_entries(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any,...]:
        if filters: raise CommandError("INVALID_REQUEST","unsupported Ledger filters")
        return tuple(self._all("""SELECT e.ledger_entry_id,e.project_participant_id,e.contribution_id,e.entry_type,
            e.balance_type_id,e.quantity,e.unit,e.amount,e.currency,e.occurred_at,e.recorded_at,e.source_reference,e.reason,bt.code,bt.name
            FROM contribution_ledger_entries e JOIN balance_types bt ON bt.balance_type_id=e.balance_type_id WHERE e.project_id=? AND e.project_participant_id=?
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


class SQLiteReadContributionRepository(_ReadBase):
    list_project_contributions = SQLiteContributionRepository.list_project_contributions
    list_sources = SQLiteContributionRepository.list_sources


class SQLiteReadValuationRepository(_ReadBase):
    list_contribution_valuations = SQLiteValuationRepository.list_contribution_valuations


class SQLiteReadLedgerRepository(_ReadBase):
    list_project_entries = SQLiteLedgerRepository.list_project_entries
    list_own_entries = SQLiteLedgerRepository.list_own_entries
    calculate_balances = SQLiteLedgerRepository.calculate_balances


class SQLiteAuthorizationRepository:
    """SQLite CI resolver over trusted persisted membership, role and delegation facts.

    The ACL manifest remains the authority for approved grants. Candidate mappings
    in database role-permission tables are not activated by this adapter.
    """

    def __init__(self, access):
        if not getattr(access, "active", False):
            raise CommandError("STATE_CONFLICT", "authorization access must be active")
        self._access = access
        manifest_path = Path(__file__).resolve().parents[2] / "config" / "acl" / "acl-manifest.v1.json"
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self._resolver = ApprovedRolePermissionResolver(manifest)
        except (OSError, ValueError, TypeError) as exc:
            raise CommandError("INTERNAL_ERROR", "ACL manifest is unavailable or invalid") from exc

    def _one(self, sql, params=()):
        if hasattr(self._access, "execute"):
            return self._access.execute(sql, params).fetchone()
        return self._access.fetch_one(sql, params)

    def _all(self, sql, params=()):
        if hasattr(self._access, "execute"):
            return self._access.execute(sql, params).fetchall()
        return self._access.fetch_all(sql, params)

    @staticmethod
    def _now():
        return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

    def _resolve_direct(self, actor_user_id, project_id, permission_code, now):
        actor = ActorContext(actor_user_id)
        participant = self._one(
            """SELECT u.status, pp.project_participant_id, pp.user_id, pp.project_id,
                      p.workspace_id, pp.status, pp.left_at
                 FROM project_participants pp
                 JOIN users u ON u.user_id=pp.user_id
                 JOIN projects p ON p.project_id=pp.project_id
                WHERE pp.project_id=? AND pp.user_id=?""",
            (project_id, actor_user_id),
        )
        if participant is None:
            return None
        user_status, participant_id, participant_user_id, participant_project_id, workspace_id, participant_status, left_at = participant
        participant_active = participant_status == "ACTIVE" and left_at is None
        project_assignments = self._all(
            """SELECT pr.code, pra.valid_from, pra.valid_to
                 FROM project_role_assignments pra
                 JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                WHERE pra.project_participant_id=?""",
            (participant_id,),
        )
        assignments = [
            RoleAssignment(code, "PROJECT", project_id, valid_from, valid_to)
            for code, valid_from, valid_to in project_assignments
        ]
        workspace_member = self._all(
            """SELECT workspace_member_id FROM workspace_members
                WHERE workspace_id=? AND user_id=?
                  AND status='ACTIVE' AND left_at IS NULL""",
            (workspace_id, actor_user_id),
        )
        workspace_member_active = len(workspace_member) == 1
        if len(workspace_member) > 1:
            raise CommandError("FORBIDDEN", "ambiguous Workspace membership")
        if workspace_member_active:
            workspace_assignments = self._all(
                """SELECT wr.code, wra.valid_from, wra.valid_to
                     FROM workspace_role_assignments wra
                     JOIN workspace_roles wr ON wr.workspace_role_id=wra.workspace_role_id
                    WHERE wra.workspace_member_id=?""",
                (workspace_member[0][0],),
            )
            assignments.extend(
                RoleAssignment(code, "WORKSPACE", workspace_id, valid_from, valid_to)
                for code, valid_from, valid_to in workspace_assignments
            )
        if user_status != "ACTIVE" or not participant_active:
            return AuthorizationFacts(
                user_active=(user_status == "ACTIVE"), participant_active=participant_active,
                participant_id=participant_id, participant_user_id=participant_user_id,
                participant_project_id=participant_project_id, direct_grant_valid=False,
                grant_project_id=project_id, grant_permission_code=permission_code,
            )
        resolved = self._resolver.resolve(
            actor=actor, project_id=project_id, workspace_id=workspace_id,
            participant_id=participant_id, participant_user_id=participant_user_id,
            participant_project_id=participant_project_id, user_active=True,
            participant_active=True, workspace_member_active=workspace_member_active,
            permission_code=permission_code, assignments=assignments, now=now,
        )
        if resolved is not None:
            return resolved.facts
        return AuthorizationFacts(
            user_active=True, participant_active=True, participant_id=participant_id,
            participant_user_id=participant_user_id, participant_project_id=participant_project_id,
            direct_grant_valid=False, grant_project_id=project_id,
            grant_permission_code=permission_code,
        )

    def resolve_command_facts(self, actor_user_id: bytes, project_id: bytes, permission_code: str):
        return self._resolve_direct(actor_user_id, project_id, permission_code, self._now())

    def resolve_query_facts(self, actor_user_id: bytes, project_id: bytes, permission_code: str):
        return self._resolve_direct(actor_user_id, project_id, permission_code, self._now())

    def resolve_delegation(self, actor_user_id: bytes, project_id: bytes,
                           permission_code: str, object_id: bytes | None):
        now = self._now()
        if object_id is None:
            rows = self._all(
                """SELECT d.delegation_id,d.project_id,d.delegator_participant_id,
                          d.delegate_user_id,d.permission_code,d.object_id,d.valid_from,
                          d.valid_to,d.status,d.revoked_at,pp.user_id,pp.status,pp.left_at,
                          u.status
                     FROM delegations d
                     JOIN project_participants pp
                       ON pp.project_id=d.project_id
                      AND pp.project_participant_id=d.delegator_participant_id
                     JOIN users u ON u.user_id=d.delegate_user_id
                    WHERE d.project_id=? AND d.delegate_user_id=? AND d.permission_code=?
                      AND d.object_id IS NULL""",
                (project_id, actor_user_id, permission_code),
            )
        else:
            rows = self._all(
                """SELECT d.delegation_id,d.project_id,d.delegator_participant_id,
                          d.delegate_user_id,d.permission_code,d.object_id,d.valid_from,
                          d.valid_to,d.status,d.revoked_at,pp.user_id,pp.status,pp.left_at,
                          u.status
                     FROM delegations d
                     JOIN project_participants pp
                       ON pp.project_id=d.project_id
                      AND pp.project_participant_id=d.delegator_participant_id
                     JOIN users u ON u.user_id=d.delegate_user_id
                    WHERE d.project_id=? AND d.delegate_user_id=? AND d.permission_code=?
                      AND (d.object_id IS NULL OR d.object_id=?)""",
                (project_id, actor_user_id, permission_code, object_id),
            )
        if not rows:
            return None
        if len(rows) != 1:
            raise CommandError("FORBIDDEN", "ambiguous active Delegation records")
        (delegation_id, stored_project, delegator_participant_id, delegate_user_id,
         stored_permission, stored_object_id, valid_from, valid_to, status, revoked_at,
         delegator_user_id, participant_status, left_at, delegate_status) = rows[0]
        if valid_to is None:
            return None
        source = self._resolve_direct(delegator_user_id, stored_project, stored_permission, now)
        source_valid = bool(source and source.user_active and source.participant_active and source.direct_grant_valid)
        active = (status == "ACTIVE" and revoked_at is None and
                  valid_from <= now < valid_to and
                  participant_status == "ACTIVE" and left_at is None and
                  delegate_status == "ACTIVE")
        return DelegationFacts(
            delegation_id=delegation_id, delegator_user_id=delegator_user_id,
            delegate_user_id=delegate_user_id, project_id=stored_project,
            permission_code=stored_permission, object_id=stored_object_id,
            active=active, source_grant_valid=source_valid,
        )


class SQLiteLockRepository(_WriteBase, LockRepository):
    """SQLite CI lock adapter.

    BEGIN IMMEDIATE owns the database write reservation. These reads validate
    requested lock targets; they do not claim row-level or production lock parity.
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
        "LedgerEntry": ("ledger_entries", "ledger_entry_id"),
    }

    def lock_project_anchor(self, project_id: bytes) -> None:
        if self._one("SELECT project_id FROM projects WHERE project_id=?", (project_id,)) is None:
            raise CommandError("NOT_FOUND", "Project lock anchor was not found")

    def lock_resource(self, resource_type: str, resource_id: bytes) -> None:
        target = self._RESOURCE_TABLES.get(resource_type)
        if target is None:
            raise CommandError("INVALID_REQUEST", "unsupported lock resource type")
        table, column = target
        if self._one(f"SELECT {column} FROM {table} WHERE {column}=?", (resource_id,)) is None:
            raise CommandError("NOT_FOUND", "Lock resource was not found")


class SQLiteWriteRepositoryBundle:
    def __init__(self, uow: UnitOfWork):
        self.unit_of_work = uow
        self.projects = SQLiteProjectRepository(uow)
        self.memberships = SQLiteMembershipRepository(uow)
        self.contribution_inputs = SQLiteContributionInputRepository(uow)
        self.evidence = SQLiteEvidenceRepository(uow)
        self.agreements = SQLiteAgreementRepository(uow)
        self.audit = SQLiteAuditRepository(uow)
        self.reviews = SQLiteReviewRepository(uow)
        self.contributions = SQLiteContributionRepository(uow)
        self.valuations = SQLiteValuationRepository(uow)
        self.ledger = SQLiteLedgerRepository(uow)
        self.authorization = SQLiteAuthorizationRepository(uow)\n        self.locks = SQLiteLockRepository(uow)


class SQLiteReadRepositoryBundle:
    def __init__(self, session: ReadOnlySession):
        self.session = session
        self.projects = _ReadProjectRepository(session)
        self.memberships = _ReadMembershipRepository(session)
        self.contribution_inputs = SQLiteReadContributionInputRepository(session)
        self.evidence = _ReadEvidenceRepository(session)
        self.agreements = SQLiteReadAgreementRepository(session)
        self.reviews = SQLiteReadReviewRepository(session)
        self.contributions = SQLiteReadContributionRepository(session)
        self.valuations = SQLiteReadValuationRepository(session)
        self.ledger = SQLiteReadLedgerRepository(session)
        self.authorization = SQLiteAuthorizationRepository(session)


class _ReadProjectRepository(_ReadBase):
    get_workspace_id = SQLiteProjectRepository.get_workspace_id
    get_project = SQLiteProjectRepository.get_project


class _ReadMembershipRepository(_ReadBase):
    get_active_participant = SQLiteMembershipRepository.get_active_participant
    get_participant = SQLiteMembershipRepository.get_participant
    is_active_member = SQLiteMembershipRepository.is_active_member


class _ReadEvidenceRepository(_ReadBase):
    get_evidence_in_project = SQLiteEvidenceRepository.get_evidence_in_project
    list_evidence_for_input = SQLiteEvidenceRepository.list_evidence_for_input


class SQLiteDomainRepositoryBundleFactory:
    """Builds only the implemented SQLite domain repositories for each scope."""
    def for_write(self, unit_of_work: UnitOfWork) -> SQLiteWriteRepositoryBundle:
        return SQLiteWriteRepositoryBundle(unit_of_work)

    def for_read(self, session: ReadOnlySession) -> SQLiteReadRepositoryBundle:
        return SQLiteReadRepositoryBundle(session)
