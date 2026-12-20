"""Concrete SQLite domain repository adapters for the CI reference.

These adapters implement the domain ports over the existing transaction and
read-only session contracts. They are CI/reference adapters only: SQLite locking
is not a production concurrency guarantee and no MySQL behavior is implied.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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


class SQLiteAuditRepository(_WriteBase, AuditRepository):
    def append_event(self, event: Any) -> None:
        self._write(
            """INSERT INTO audit_events
               (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                object_type,object_id,occurred_at,result,delegation_id)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (event["id"], event["workspace_id"], event["project_id"],
             event["actor_user_id"], event["action_code"], event["object_type"],
             event["object_id"], event["occurred_at"], event["result"],
             event.get("delegation_id")),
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


class SQLiteWriteRepositoryBundle:
    def __init__(self, uow: UnitOfWork):
        self.unit_of_work = uow
        self.projects = SQLiteProjectRepository(uow)
        self.memberships = SQLiteMembershipRepository(uow)
        self.contribution_inputs = SQLiteContributionInputRepository(uow)
        self.evidence = SQLiteEvidenceRepository(uow)
        self.audit = SQLiteAuditRepository(uow)
        # These ports are deliberately not fabricated: their implementations
        # must be added with the corresponding domain vertical slice.
        self.reviews = self.agreements = self.contributions = None
        self.valuations = self.ledger = self.authorization = self.locks = None


class SQLiteReadRepositoryBundle:
    def __init__(self, session: ReadOnlySession):
        self.session = session
        self.projects = _ReadProjectRepository(session)
        self.memberships = _ReadMembershipRepository(session)
        self.contribution_inputs = SQLiteReadContributionInputRepository(session)
        self.evidence = _ReadEvidenceRepository(session)
        self.reviews = self.agreements = self.contributions = None
        self.valuations = self.ledger = self.authorization = None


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
