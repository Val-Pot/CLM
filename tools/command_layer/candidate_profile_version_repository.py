"""SQLite persistence for immutable, source-bound CandidateProfileVersion snapshots.

All writes run inside the caller's active Unit of Work. Multi-row property writes
use a savepoint so a failed provenance check cannot leave a partial draft snapshot.
"""
from __future__ import annotations

import json
import sqlite3
from decimal import Decimal, InvalidOperation

from .core import ActorContext, CommandError, canonical_uuid_bytes
from .candidate_profile import (
    CandidateProfileOwnershipStatus,
    require_confirmed_candidate_profile_owner,
)
from .candidate_profile_version import (
    CandidateProfilePropertySnapshot,
    CandidateProfileSourceBinding,
    CandidateProfileSourceRole,
    CandidateProfileValueProvenance,
    CandidateProfileVersion,
    ValueState,
)
from .participant_matching import (
    PropertyCardinality,
    PropertyValueType,
    TypedPropertyDefinition,
)


def _json_value(value):
    if isinstance(value, tuple):
        return [_json_value(item) for item in value]
    return value


def _source_scalar(raw, definition):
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


class SQLiteCandidateProfileVersionRepository:
    """Persist profile versions and verify every provenance pin against live SQLite facts."""

    def __init__(self, unit_of_work, *, authorize):
        if not getattr(unit_of_work, "active", False):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        if not callable(authorize):
            raise CommandError("FORBIDDEN", "a trusted CandidateProfile authorization resolver is required")
        self._uow = unit_of_work
        self._authorize = authorize

    def _one(self, sql, parameters=()):
        return self._uow.execute(sql, parameters).fetchone()

    def _all(self, sql, parameters=()):
        return tuple(self._uow.execute(sql, parameters).fetchall())

    def _authorized_owner(self, *, actor, project_id, candidate_profile_id, action):
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted authenticated ActorContext is required")
        project_id = canonical_uuid_bytes(project_id)
        profile_id = canonical_uuid_bytes(candidate_profile_id)
        row = self._one(
            """SELECT cp.candidate_profile_id,cp.project_id,cp.project_participant_id,
                      cp.owner_user_id,cp.ownership_status,cp.created_by_user_id,cp.created_at,
                      cp.ownership_confirmed_by_user_id,cp.ownership_confirmed_at,
                      pp.project_id,pp.project_participant_id,pp.user_id,pp.status,pp.left_at,u.status,
                      (SELECT p.status FROM projects p WHERE p.project_id=cp.project_id)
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
            raise CommandError("NOT_FOUND", "CandidateProfile or its current owner membership was not found")
        from .candidate_profile import CandidateProfile
        profile = CandidateProfile(
            candidate_profile_id=row[0], project_id=row[1], project_participant_id=row[2],
            owner_user_id=row[3], ownership_status=CandidateProfileOwnershipStatus(row[4]),
            created_by_user_id=row[5], created_at=row[6],
            ownership_confirmed_by_user_id=row[7], ownership_confirmed_at=row[8],
        )
        require_confirmed_candidate_profile_owner(
            profile, actor=actor, participant_project_id=row[9],
            participant_id_fact=row[10], participant_user_id=row[11],
            participant_status=row[12], participant_left_at=row[13], user_status=row[14],
        )
        if row[15] != "ACTIVE":
            raise CommandError("FORBIDDEN", "CandidateProfile version changes require an active Project")
        try:
            allowed = self._authorize(
                action=action, actor_user_id=actor.actor_user_id, project_id=project_id,
                candidate_profile_id=profile_id, project_participant_id=profile.project_participant_id,
            )
        except Exception as exc:
            raise CommandError("FORBIDDEN", "CandidateProfile authorization could not be resolved") from exc
        if allowed is not True:
            raise CommandError("FORBIDDEN", "actor is not authorized for this CandidateProfile action")
        return profile

    def create_draft(self, *, actor, project_id, candidate_profile_id,
                     candidate_profile_version_id, created_at):
        profile = self._authorized_owner(
            actor=actor, project_id=project_id, candidate_profile_id=candidate_profile_id,
            action="matching.candidate_profile.manage",
        )
        version_id = canonical_uuid_bytes(candidate_profile_version_id)
        if not isinstance(created_at, str) or len(created_at) != 27:
            raise CommandError("INVALID_REQUEST", "created_at must be a canonical UTC timestamp")
        try:
            from .candidate_profile import _timestamp
            created_at = _timestamp(created_at, "created_at")
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "created_at must be a canonical UTC timestamp") from exc
        if profile.ownership_confirmed_at is None or created_at < profile.ownership_confirmed_at:
            raise CommandError("DOMAIN_INVARIANT", "CandidateProfileVersion cannot predate confirmed ownership")
        try:
            self._uow.execute(
                """INSERT INTO candidate_profile_versions
                   (candidate_profile_version_id,project_id,candidate_profile_id,
                    project_participant_id,owner_user_id,version_no,status,
                    created_by_user_id,created_at,published_by_user_id,published_at,publication_reason)
                   VALUES(?,?,?,?,?,NULL,'DRAFT',?,?,NULL,NULL,NULL)""",
                (version_id, profile.project_id, profile.candidate_profile_id,
                 profile.project_participant_id, profile.owner_user_id,
                 profile.owner_user_id, created_at),
            )
        except sqlite3.IntegrityError as exc:
            raise CommandError("STATE_CONFLICT", "CandidateProfileVersion already exists or owner is no longer active") from exc
        return version_id

    def _definition(self, property_version_id, project_id, *, require_active=False):
        row = self._one(
            """SELECT pd.scope,pd.owner_project_id,pd.property_code,pv.value_type,pv.cardinality,
                      pv.unit_code,pv.enum_values_json,pv.allow_empty_collection,
                      pv.candidate_declaration_allowed,pv.input_value_allowed,
                      pv.display_name,pv.description,pv.semantic_meaning,pd.lifecycle_status
                 FROM property_definition_versions pv
                 JOIN property_definitions pd ON pd.property_definition_id=pv.property_definition_id
                WHERE pv.property_definition_version_id=? AND pv.status='PUBLISHED'""",
            (property_version_id,),
        )
        if (row is None or (require_active and row[13] != "ACTIVE")
                or not (row[0] == "GLOBAL" or (row[0] == "PROJECT" and row[1] == project_id))):
            raise CommandError("FORBIDDEN", "property definition is not published and visible in this project")
        try:
            definition = TypedPropertyDefinition(
                property_code=row[2], value_type=PropertyValueType(row[3]),
                cardinality=PropertyCardinality(row[4]), unit_code=row[5],
                enum_values=frozenset(json.loads(row[6])),
                allow_empty_collection=bool(row[7]),
                candidate_declaration_allowed=bool(row[8]), input_value_allowed=bool(row[9]),
                display_name=row[10], description=row[11], semantic_meaning=row[12],
            )
        except (ValueError, TypeError) as exc:
            raise CommandError("DOMAIN_INVARIANT", "published property definition is invalid") from exc
        return definition

    def _validate_binding(self, binding, definition, *, project_id, participant_id, owner_user_id):
        if not isinstance(binding, CandidateProfileSourceBinding):
            raise CommandError("INVALID_REQUEST", "invalid CandidateProfile source binding")
        if binding.project_id != project_id or binding.project_participant_id != participant_id:
            raise CommandError("FORBIDDEN", "source binding belongs to another project participant")
        if binding.unit_code != definition.unit_code and binding.source_role != CandidateProfileSourceRole.SUPPORTING_RECORD:
            raise CommandError("DOMAIN_INVARIANT", "source unit differs from the pinned property definition")
        input_row = self._one(
            """SELECT i.project_id,i.project_participant_id,i.status,i.submitted_by_user_id,
                      pp.user_id,pp.status,pp.left_at,u.status
                 FROM contribution_inputs i
                 JOIN project_participants pp
                   ON pp.project_id=i.project_id AND pp.project_participant_id=i.project_participant_id
                 JOIN users u ON u.user_id=pp.user_id
                WHERE i.project_id=? AND i.contribution_input_id=?""",
            (project_id, binding.contribution_input_id),
        )
        if input_row is None or input_row[0] != project_id or input_row[1] != participant_id:
            raise CommandError("FORBIDDEN", "source ContributionInput is not owned by this project participant")
        if input_row[4] != owner_user_id:
            raise CommandError("FORBIDDEN", "source participant owner differs from the CandidateProfile owner")
        if input_row[5] != "ACTIVE" or input_row[6] is not None or input_row[7] != "ACTIVE":
            raise CommandError("FORBIDDEN", "source participant or user is no longer active")
        if input_row[2] in {"CANCELLED", "REJECTED", "WITHDRAWN", "VOID"}:
            raise CommandError("FORBIDDEN", "source ContributionInput is no longer eligible")

        if binding.source_role == CandidateProfileSourceRole.SUPPORTING_RECORD:
            if any(v is not None for v in (
                binding.contribution_input_value_id, binding.measurement_record_id,
                binding.method_version_id, binding.source_value, binding.unit_code,
                binding.source_status,
            )):
                raise CommandError("DOMAIN_INVARIANT", "supporting source cannot carry a value")
            return

        if binding.source_role == CandidateProfileSourceRole.DECLARATION:
            row = self._one(
                """SELECT v.value,v.unit,v.currency_code
                     FROM contribution_input_values v
                    WHERE v.contribution_input_id=? AND v.contribution_input_value_id=?""",
                (binding.contribution_input_id, binding.contribution_input_value_id),
            )
            if row is None:
                raise CommandError("NOT_FOUND", "bound ContributionInputValue was not found")
            unit = row[1] if row[1] is not None else row[2]
            source_value = _source_scalar(row[0], definition)
            if source_value != binding.source_value or unit != binding.unit_code:
                raise CommandError("DOMAIN_INVARIANT", "declaration binding does not match its persisted source value")
            if binding.source_status is not None:
                raise CommandError("DOMAIN_INVARIANT", "declaration source cannot pin a lifecycle status")
            return

        row = self._one(
            """SELECT m.measured_value,m.unit,m.status,m.method_version_id,m.project_id,
                      m.contribution_input_id
                 FROM measurement_records m
                WHERE m.project_id=? AND m.measurement_record_id=?""",
            (project_id, binding.measurement_record_id),
        )
        if row is None or row[2] != "CURRENT" or row[3] != binding.method_version_id:
            raise CommandError("FORBIDDEN", "measurement binding must reference the exact current measurement and method")
        if row[4] != project_id or row[5] != binding.contribution_input_id:
            raise CommandError("FORBIDDEN", "measurement does not belong to the bound ContributionInput")
        source_value = _source_scalar(row[0], definition)
        if source_value != binding.source_value or row[1] != binding.unit_code or binding.source_status != "CURRENT":
            raise CommandError("DOMAIN_INVARIANT", "measurement binding differs from the persisted current measurement")

    def add_property(self, *, actor, project_id, candidate_profile_id,
                     candidate_profile_version_id, snapshot, created_at):
        profile = self._authorized_owner(
            actor=actor, project_id=project_id, candidate_profile_id=candidate_profile_id,
            action="matching.candidate_profile.manage",
        )
        version_id = canonical_uuid_bytes(candidate_profile_version_id)
        row = self._one(
            """SELECT status,project_id,candidate_profile_id,project_participant_id,owner_user_id
                 FROM candidate_profile_versions WHERE candidate_profile_version_id=?""",
            (version_id,),
        )
        if row is None or row[1:] != (
            profile.project_id, profile.candidate_profile_id,
            profile.project_participant_id, profile.owner_user_id,
        ):
            raise CommandError("NOT_FOUND", "CandidateProfileVersion draft was not found")
        if row[0] != "DRAFT":
            raise CommandError("STATE_CONFLICT", "published CandidateProfileVersion is immutable")
        if not isinstance(snapshot, CandidateProfilePropertySnapshot):
            raise CommandError("INVALID_REQUEST", "CandidateProfilePropertySnapshot is required")
        definition = self._definition(snapshot.property_definition_version_id, profile.project_id, require_active=True)
        if snapshot.definition != definition:
            raise CommandError("DOMAIN_INVARIANT", "snapshot definition differs from the pinned published definition")
        if snapshot.provenance == CandidateProfileValueProvenance.DIRECT_DECLARATION and not definition.candidate_declaration_allowed:
            raise CommandError("FORBIDDEN", "direct candidate declaration is not permitted")
        if snapshot.provenance == CandidateProfileValueProvenance.CONTRIBUTION_INPUT and not definition.input_value_allowed:
            raise CommandError("FORBIDDEN", "ContributionInput values are not permitted")
        for binding in snapshot.source_bindings:
            self._validate_binding(
                binding, definition, project_id=profile.project_id,
                participant_id=profile.project_participant_id,
                owner_user_id=profile.owner_user_id,
            )

        from .candidate_profile import _timestamp
        created_at = _timestamp(created_at, "created_at")
        source_keys = [
            (item.source_role, item.contribution_input_id, item.contribution_input_value_id,
             item.measurement_record_id)
            for item in snapshot.source_bindings
        ]
        if len(set(source_keys)) != len(source_keys):
            raise CommandError("DOMAIN_INVARIANT", "duplicate source binding is not permitted")
        savepoint = "candidate_profile_property_write"
        self._uow.execute(f"SAVEPOINT {savepoint}")
        try:
            self._uow.execute(
                """INSERT INTO candidate_profile_values
                   (project_id,candidate_profile_version_id,property_definition_version_id,
                    value_state,value_json,provenance)
                   VALUES(?,?,?,?,?,?)""",
                (profile.project_id, version_id, snapshot.property_definition_version_id,
                 snapshot.value_state.value,
                 None if snapshot.value_state == ValueState.NOT_PROVIDED else
                    json.dumps(_json_value(snapshot.value), ensure_ascii=False, separators=(",", ":")),
                 None if snapshot.provenance is None else snapshot.provenance.value),
            )
            for binding in snapshot.source_bindings:
                self._uow.execute(
                    """INSERT INTO candidate_profile_source_bindings
                       (candidate_profile_source_binding_id,project_id,candidate_profile_version_id,
                        project_participant_id,property_definition_version_id,source_role,
                        contribution_input_id,contribution_input_value_id,measurement_record_id,
                        method_version_id,created_by_user_id,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (binding.binding_id, profile.project_id, version_id,
                     profile.project_participant_id, binding.property_definition_version_id,
                     binding.source_role.value, binding.contribution_input_id,
                     binding.contribution_input_value_id, binding.measurement_record_id,
                     binding.method_version_id, profile.owner_user_id, created_at),
                )
            self._uow.execute(f"RELEASE SAVEPOINT {savepoint}")
        except Exception as exc:
            self._uow.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            self._uow.execute(f"RELEASE SAVEPOINT {savepoint}")
            if isinstance(exc, CommandError):
                raise
            if isinstance(exc, sqlite3.IntegrityError):
                raise CommandError("STATE_CONFLICT", "duplicate or invalid CandidateProfile property/source binding") from exc
            raise

    def _validate_draft_snapshot_sources(self, *, profile, version_id):
        """Re-read every exact source immediately before immutable publication."""
        orphan = self._one(
            """SELECT 1 FROM candidate_profile_source_bindings b
                LEFT JOIN candidate_profile_values v
                  ON v.project_id=b.project_id
                 AND v.candidate_profile_version_id=b.candidate_profile_version_id
                 AND v.property_definition_version_id=b.property_definition_version_id
               WHERE b.project_id=? AND b.candidate_profile_version_id=?
                 AND v.property_definition_version_id IS NULL LIMIT 1""",
            (profile.project_id, version_id),
        )
        if orphan is not None:
            raise CommandError("DOMAIN_INVARIANT", "source bindings cannot exist without a CandidateProfile property snapshot")

        value_rows = self._all(
            """SELECT property_definition_version_id,value_state,value_json,provenance
                 FROM candidate_profile_values
                WHERE project_id=? AND candidate_profile_version_id=?
                ORDER BY property_definition_version_id""",
            (profile.project_id, version_id),
        )
        for value_row in value_rows:
            definition_id = value_row[0]
            definition = self._definition(definition_id, profile.project_id, require_active=True)
            binding_rows = self._all(
                """SELECT b.candidate_profile_source_binding_id,b.project_id,b.project_participant_id,
                          b.property_definition_version_id,b.source_role,b.contribution_input_id,
                          b.contribution_input_value_id,b.measurement_record_id,b.method_version_id,
                          iv.value,iv.unit,iv.currency_code,m.measured_value,m.unit
                     FROM candidate_profile_source_bindings b
                     LEFT JOIN contribution_input_values iv
                       ON iv.contribution_input_id=b.contribution_input_id
                      AND iv.contribution_input_value_id=b.contribution_input_value_id
                     LEFT JOIN measurement_records m
                       ON m.project_id=b.project_id AND m.measurement_record_id=b.measurement_record_id
                    WHERE b.project_id=? AND b.candidate_profile_version_id=?
                      AND b.property_definition_version_id=?
                    ORDER BY b.candidate_profile_source_binding_id""",
                (profile.project_id, version_id, definition_id),
            )
            bindings = []
            for row in binding_rows:
                role = CandidateProfileSourceRole(row[4])
                raw = row[9] if role == CandidateProfileSourceRole.DECLARATION else row[12]
                unit = (row[10] if row[10] is not None else row[11]) if role == CandidateProfileSourceRole.DECLARATION else row[13]
                source_value = None if role == CandidateProfileSourceRole.SUPPORTING_RECORD else _source_scalar(raw, definition)
                binding = CandidateProfileSourceBinding(
                    binding_id=row[0], project_id=row[1], project_participant_id=row[2],
                    property_definition_version_id=row[3], source_role=role,
                    contribution_input_id=row[5], contribution_input_value_id=row[6],
                    measurement_record_id=row[7], method_version_id=row[8],
                    source_value=source_value, unit_code=unit,
                    source_status="CURRENT" if role == CandidateProfileSourceRole.MEASURED_FACT else None,
                )
                self._validate_binding(
                    binding, definition, project_id=profile.project_id,
                    participant_id=profile.project_participant_id,
                    owner_user_id=profile.owner_user_id,
                )
                bindings.append(binding)

            state = ValueState(value_row[1])
            decoded = None if value_row[2] is None else json.loads(value_row[2])
            if definition.cardinality.value == "COLLECTION" and decoded is not None:
                decoded = tuple(decoded)
            CandidateProfilePropertySnapshot(
                property_definition_version_id=definition_id, definition=definition,
                value_state=state, value=decoded,
                provenance=None if value_row[3] is None else CandidateProfileValueProvenance(value_row[3]),
                source_bindings=tuple(bindings),
            )

    def publish(self, *, actor, project_id, candidate_profile_id,
                candidate_profile_version_id, published_at, publication_reason):
        profile = self._authorized_owner(
            actor=actor, project_id=project_id, candidate_profile_id=candidate_profile_id,
            action="matching.candidate_profile.manage",
        )
        version_id = canonical_uuid_bytes(candidate_profile_version_id)
        if not isinstance(publication_reason, str) or not publication_reason.strip():
            raise CommandError("INVALID_REQUEST", "publication_reason is required")
        row = self._one(
            """SELECT status,created_at FROM candidate_profile_versions
                WHERE project_id=? AND candidate_profile_id=? AND candidate_profile_version_id=?
                  AND project_participant_id=? AND owner_user_id=?""",
            (profile.project_id, profile.candidate_profile_id, version_id,
             profile.project_participant_id, profile.owner_user_id),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "CandidateProfileVersion was not found")
        if row[0] != "DRAFT":
            raise CommandError("STATE_CONFLICT", "CandidateProfileVersion is not a draft")
        from .candidate_profile import _timestamp
        published_at = _timestamp(published_at, "published_at")
        if published_at < row[1]:
            raise CommandError("INVALID_REQUEST", "publication cannot predate version creation")
        self._validate_draft_snapshot_sources(profile=profile, version_id=version_id)
        version_no = self._one(
            """SELECT COALESCE(MAX(version_no),0)+1 FROM candidate_profile_versions
                WHERE candidate_profile_id=? AND status='PUBLISHED'""",
            (profile.candidate_profile_id,),
        )[0]
        try:
            cursor = self._uow.execute(
                """UPDATE candidate_profile_versions
                      SET version_no=?,status='PUBLISHED',published_by_user_id=?,
                          published_at=?,publication_reason=?
                    WHERE project_id=? AND candidate_profile_id=?
                      AND candidate_profile_version_id=? AND status='DRAFT'""",
                (version_no, profile.owner_user_id, published_at, publication_reason.strip(),
                 profile.project_id, profile.candidate_profile_id, version_id),
            )
        except sqlite3.IntegrityError as exc:
            raise CommandError("STATE_CONFLICT", "publication failed: owner, sequence, or provenance changed") from exc
        if cursor.rowcount != 1:
            raise CommandError("STATE_CONFLICT", "CandidateProfileVersion changed concurrently")
        return self.get_published_version(
            project_id=profile.project_id, candidate_profile_version_id=version_id,
        )

    def get_published_version(self, *, project_id, candidate_profile_version_id):
        project_id = canonical_uuid_bytes(project_id)
        version_id = canonical_uuid_bytes(candidate_profile_version_id)
        version = self._one(
            """SELECT candidate_profile_version_id,candidate_profile_id,project_id,
                      project_participant_id,owner_user_id,version_no,created_by_user_id,
                      created_at,published_by_user_id,published_at,status
                 FROM candidate_profile_versions
                WHERE project_id=? AND candidate_profile_version_id=?""",
            (project_id, version_id),
        )
        if version is None or version[10] != "PUBLISHED":
            return None
        value_rows = self._all(
            """SELECT property_definition_version_id,value_state,value_json,provenance
                 FROM candidate_profile_values
                WHERE project_id=? AND candidate_profile_version_id=?
                ORDER BY property_definition_version_id""",
            (project_id, version_id),
        )
        properties = []
        for value_row in value_rows:
            definition_id = value_row[0]
            definition = self._definition(definition_id, project_id)
            binding_rows = self._all(
                """SELECT b.candidate_profile_source_binding_id,b.project_id,b.project_participant_id,
                          b.property_definition_version_id,b.source_role,b.contribution_input_id,
                          b.contribution_input_value_id,b.measurement_record_id,b.method_version_id,
                          iv.value,iv.unit,iv.currency_code,m.measured_value,m.unit,m.status
                     FROM candidate_profile_source_bindings b
                     LEFT JOIN contribution_input_values iv
                       ON iv.contribution_input_id=b.contribution_input_id
                      AND iv.contribution_input_value_id=b.contribution_input_value_id
                     LEFT JOIN measurement_records m
                       ON m.project_id=b.project_id AND m.measurement_record_id=b.measurement_record_id
                    WHERE b.project_id=? AND b.candidate_profile_version_id=?
                      AND b.property_definition_version_id=?
                    ORDER BY b.candidate_profile_source_binding_id""",
                (project_id, version_id, definition_id),
            )
            bindings = []
            for b in binding_rows:
                role = CandidateProfileSourceRole(b[4])
                raw = b[9] if role == CandidateProfileSourceRole.DECLARATION else b[12]
                unit = (b[10] if b[10] is not None else b[11]) if role == CandidateProfileSourceRole.DECLARATION else b[13]
                source_value = None if role == CandidateProfileSourceRole.SUPPORTING_RECORD else _source_scalar(raw, definition)
                bindings.append(CandidateProfileSourceBinding(
                    binding_id=b[0], project_id=b[1], project_participant_id=b[2],
                    property_definition_version_id=b[3], source_role=role,
                    contribution_input_id=b[5], contribution_input_value_id=b[6],
                    measurement_record_id=b[7], method_version_id=b[8],
                    source_value=source_value, unit_code=unit,
                    source_status="CURRENT" if role == CandidateProfileSourceRole.MEASURED_FACT else None,
                ))
            state = ValueState(value_row[1])
            decoded = None if value_row[2] is None else json.loads(value_row[2])
            if definition.cardinality == PropertyCardinality.COLLECTION and decoded is not None:
                decoded = tuple(decoded)
            properties.append(CandidateProfilePropertySnapshot(
                property_definition_version_id=definition_id, definition=definition,
                value_state=state, value=decoded,
                provenance=None if value_row[3] is None else CandidateProfileValueProvenance(value_row[3]),
                source_bindings=tuple(bindings),
            ))
        return CandidateProfileVersion(
            candidate_profile_version_id=version[0], candidate_profile_id=version[1],
            project_id=version[2], project_participant_id=version[3], owner_user_id=version[4],
            version_no=version[5], created_by_user_id=version[6], created_at=version[7],
            published_by_user_id=version[8], published_at=version[9], properties=tuple(properties),
        )

