"""Application boundary for creating version-pinned Participant Matching Sessions."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import replace

from .core import ActorContext, CommandError, canonical_uuid_bytes
from .candidate_profile_version_repository import SQLiteCandidateProfileVersionRepository
from .matching_aggregates import SQLiteMatchingAggregateRepository
from .participant_matching import (
    PropertyMatchStatus,
    SessionStatus,
    TypedCandidateProperty,
    ValueState,
    create_matching_session,
    evaluate_typed_property,
    require_session_authority,
)


def _definition_signature(definition):
    return (
        definition.property_code, definition.value_type, definition.cardinality,
        definition.unit_code, definition.enum_values, definition.allow_empty_collection,
        definition.candidate_declaration_allowed, definition.input_value_allowed,
    )


class SQLiteMatchingSessionApplicationService:
    """Create a session only from current authority and exact published snapshots.

    The session row is inserted inside a savepoint before candidate selection and
    source visibility are resolved. This lets the canonical ACL resolver evaluate
    the proposed candidate against the session's real selection scope. Any denial
    rolls the provisional row and its CREATED event back before the caller can commit.
    """

    def __init__(self, unit_of_work, *, authorize):
        if not getattr(unit_of_work, "active", False) or not callable(getattr(unit_of_work, "execute", None)):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        if not callable(authorize):
            raise CommandError("FORBIDDEN", "canonical Matching Session authorization resolver is required")
        self._uow = unit_of_work
        self._authorize = authorize

    def _one(self, sql, parameters=()):
        return self._uow.execute(sql, parameters).fetchone()

    def _all(self, sql, parameters=()):
        return tuple(self._uow.execute(sql, parameters).fetchall())

    def _source_evidence(self, profile_version, property_snapshot):
        input_ids = set()
        supporting_input_ids = set()
        measurement_bindings = {}
        source_values = []
        for binding in property_snapshot.source_bindings:
            input_ids.add(binding.contribution_input_id)
            if binding.source_role.value == "SUPPORTING_RECORD":
                supporting_input_ids.add(binding.contribution_input_id)
            elif binding.source_role.value == "DECLARATION":
                source = self._one(
                    """SELECT v.value,COALESCE(v.unit,v.currency_code)
                         FROM contribution_input_values v
                         JOIN contribution_inputs i ON i.contribution_input_id=v.contribution_input_id
                        WHERE i.project_id=? AND i.project_participant_id=?
                          AND v.contribution_input_id=? AND v.contribution_input_value_id=?""",
                    (profile_version.project_id, profile_version.project_participant_id,
                     binding.contribution_input_id, binding.contribution_input_value_id),
                )
                from .candidate_profile_version_repository import _source_scalar
                if source is None or source[1] != property_snapshot.definition.unit_code:
                    raise CommandError("STATE_CONFLICT", "a pinned ContributionInputValue or its unit is no longer current")
                source_value = _source_scalar(source[0], property_snapshot.definition)
                if source_value != binding.source_value:
                    raise CommandError("STATE_CONFLICT", "a pinned ContributionInputValue changed after profile publication")
                source_values.append(source_value)
            elif binding.source_role.value == "MEASURED_FACT":
                measurement_bindings[binding.measurement_record_id] = binding
            else:
                raise CommandError("DOMAIN_INVARIANT", "unknown CandidateProfile source role")
        attached = False
        for input_id in input_ids:
            if self._one(
                """SELECT 1 FROM contribution_inputs i
                    JOIN project_participants pp
                      ON pp.project_id=i.project_id AND pp.project_participant_id=i.project_participant_id
                    JOIN users u ON u.user_id=pp.user_id
                   WHERE i.contribution_input_id=? AND i.project_id=? AND i.project_participant_id=?
                     AND i.status NOT IN ('CANCELLED','REJECTED','WITHDRAWN','VOID')
                     AND pp.status='ACTIVE' AND pp.left_at IS NULL AND u.status='ACTIVE'""",
                (input_id, profile_version.project_id, profile_version.project_participant_id),
            ) is None:
                raise CommandError("STATE_CONFLICT", "a pinned ContributionInput is no longer current for the candidate participant")
        for measurement_id, binding in measurement_bindings.items():
            row = self._one(
                """SELECT m.status,m.project_id,m.contribution_input_id,m.method_version_id,
                          m.measured_value,m.unit
                     FROM measurement_records m
                    WHERE m.project_id=? AND m.measurement_record_id=?""",
                (profile_version.project_id, measurement_id),
            )
            from .candidate_profile_version_repository import _source_scalar
            if row is None:
                raise CommandError("STATE_CONFLICT", "a pinned MeasurementRecord is no longer current")
            measured_value = _source_scalar(row[4], property_snapshot.definition)
            if (row[0] != "CURRENT" or row[1] != profile_version.project_id
                    or row[2] != binding.contribution_input_id
                    or row[3] != binding.method_version_id
                    or measured_value != binding.source_value
                    or row[5] != binding.unit_code
                    or binding.unit_code != property_snapshot.definition.unit_code):
                raise CommandError("STATE_CONFLICT", "a pinned MeasurementRecord or its method/value/unit is no longer current")
            source_values.append(measured_value)

        if property_snapshot.value_state == ValueState.DECLARED:
            if property_snapshot.provenance.value == "CONTRIBUTION_INPUT":
                expected = (
                    source_values[0] if property_snapshot.definition.cardinality.value == "SINGLE"
                    else tuple(sorted(source_values, key=lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"))))
                )
                actual = property_snapshot.value
                if property_snapshot.definition.cardinality.value != "SINGLE":
                    actual = tuple(sorted(actual, key=lambda value: json.dumps(value, sort_keys=True, separators=(",", ":"))))
                if not source_values or actual != expected:
                    raise CommandError("STATE_CONFLICT", "CandidateProfile value no longer matches its exact source bindings")
            elif source_values:
                raise CommandError("DOMAIN_INVARIANT", "direct declaration cannot have value-supplying source bindings")

        for input_id in supporting_input_ids:
            if self._one(
                "SELECT 1 FROM contribution_input_evidence WHERE project_id=? AND contribution_input_id=? LIMIT 1",
                (profile_version.project_id, input_id),
            ) is not None:
                attached = True

        verification = []
        for input_id in sorted(input_ids):
            rows = self._all(
                """SELECT result FROM verification_records
                    WHERE contribution_input_id=? AND record_status='CURRENT'""",
                (input_id,),
            )
            if len(rows) > 1:
                raise CommandError("DOMAIN_INVARIANT", "multiple CURRENT VerificationRecords exist for one source input")
            verification.append(rows[0][0] if rows else None)
        if input_ids and all(value == "VERIFIED" for value in verification):
            verification_result = "VERIFIED"
        elif any(value == "NOT_VERIFIED" for value in verification):
            verification_result = "NOT_VERIFIED"
        elif any(value == "NEEDS_CLARIFICATION" for value in verification):
            verification_result = "NEEDS_CLARIFICATION"
        else:
            verification_result = None
        return attached, verification_result

    def _require_candidate_permission(
        self, *, permission, actor, project_id, candidate_profile_id,
        project_participant_id, matching_session_id,
    ):
        try:
            allowed = self._authorize(
                action=permission, actor_user_id=actor.actor_user_id,
                project_id=project_id, candidate_profile_id=candidate_profile_id,
                project_participant_id=project_participant_id,
                matching_session_id=matching_session_id,
            )
        except Exception as exc:
            raise CommandError("FORBIDDEN", "candidate selection/source visibility could not be resolved") from exc
        if allowed is not True:
            raise CommandError("FORBIDDEN", "actor cannot view this candidate profile or its bound sources")

    def create_session(
        self, *, actor, project_id, requirement_version_id,
        candidate_profile_version_id, session_id, created_at, delegation_id=None,
    ):
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted authenticated ActorContext is required")
        project_id = canonical_uuid_bytes(project_id)
        requirement_version_id = canonical_uuid_bytes(requirement_version_id)
        candidate_profile_version_id = canonical_uuid_bytes(candidate_profile_version_id)
        session_id = canonical_uuid_bytes(session_id)
        from .candidate_profile import _timestamp
        created_at = _timestamp(created_at, "created_at")
        try:
            require_session_authority(
                self._authorize, action="matching.session.manage",
                actor_user_id=actor.actor_user_id, project_id=project_id,
                delegation_id=delegation_id,
            )
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError("FORBIDDEN", "Matching Session authorization could not be resolved") from exc
        project = self._one("SELECT status FROM projects WHERE project_id=?", (project_id,))
        user = self._one("SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,))
        if project is None or project[0] != "ACTIVE" or user is None or user[0] != "ACTIVE":
            raise CommandError("FORBIDDEN", "an active project and authenticated user are required")

        aggregate_repo = SQLiteMatchingAggregateRepository(
            self._uow, authorize=lambda **kwargs: True,
        )
        requirement_version = aggregate_repo.get_requirement_version(requirement_version_id)
        if requirement_version is None or requirement_version.project_id != project_id:
            raise CommandError("NOT_FOUND", "published RequirementVersion was not found in this Project")
        role_version = aggregate_repo.get_role_template_version(
            requirement_version.role_template_version_id,
        )
        if role_version is None or role_version.role_template_id != requirement_version.role_template_id:
            raise CommandError("DOMAIN_INVARIANT", "RequirementVersion does not pin its exact published RoleTemplateVersion")
        if created_at < requirement_version.published_at or created_at < role_version.published_at:
            raise CommandError("INVALID_REQUEST", "Matching Session cannot predate its published requirement or role-template version")

        candidate_pin = self._one(
            """SELECT candidate_profile_id,project_participant_id,owner_user_id,status
                 FROM candidate_profile_versions
                WHERE project_id=? AND candidate_profile_version_id=?""",
            (project_id, candidate_profile_version_id),
        )
        if candidate_pin is None or candidate_pin[3] != "PUBLISHED":
            raise CommandError("NOT_FOUND", "published CandidateProfileVersion was not found in this Project")
        owner = self._one(
            """SELECT cp.ownership_status,pp.user_id,pp.status,pp.left_at,u.status
                 FROM candidate_profiles cp
                 JOIN project_participants pp
                   ON pp.project_id=cp.project_id AND pp.project_participant_id=cp.project_participant_id
                  AND pp.user_id=cp.owner_user_id
                 JOIN users u ON u.user_id=pp.user_id
                WHERE cp.project_id=? AND cp.candidate_profile_id=?
                  AND cp.project_participant_id=? AND cp.owner_user_id=?""",
            (project_id, candidate_pin[0], candidate_pin[1], candidate_pin[2]),
        )
        if (owner is None or owner[0] != "CONFIRMED" or owner[1] != candidate_pin[2]
                or owner[2] != "ACTIVE" or owner[3] is not None or owner[4] != "ACTIVE"):
            raise CommandError("FORBIDDEN", "candidate ownership and active participation must remain current")

        aggregate = create_matching_session(
            session_id=session_id, project_id=project_id,
            requirements_version_id=requirement_version.requirement_version_id,
            candidate_profile_version_id=candidate_profile_version_id,
            role_template_version_id=requirement_version.role_template_version_id,
            requirements=(), candidate_properties={},
            candidate_project_participant_id=candidate_pin[1],
        )
        # A provisional BLOCKED_EVIDENCE state is the only legal insertion state
        # from which the schema permits an atomic transition to ACTIVE.
        provisional = replace(aggregate, status=SessionStatus.BLOCKED_EVIDENCE)
        savepoint = "matching_session_application_create"
        self._uow.execute(f"SAVEPOINT {savepoint}")
        try:
            self._uow.execute(
                """INSERT INTO matching_sessions
                   (matching_session_id,project_id,requirements_version_id,
                    candidate_profile_version_id,role_template_version_id,status,
                    blocked_evidence_properties_json,contractual_decisions_json,
                    created_by_user_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,'BLOCKED_EVIDENCE','[]','{}',?,?,?)""",
                (provisional.session_id, provisional.project_id, provisional.requirements_version_id,
                 provisional.candidate_profile_version_id, provisional.role_template_version_id,
                 actor.actor_user_id, created_at, created_at),
            )
            for permission in ("matching.candidate_profile.view_selection", "matching.candidate_source.view"):
                self._require_candidate_permission(
                    permission=permission, actor=actor, project_id=project_id,
                    candidate_profile_id=candidate_pin[0], project_participant_id=candidate_pin[1],
                    matching_session_id=session_id,
                )

            candidate_repo = SQLiteCandidateProfileVersionRepository(
                self._uow, authorize=lambda **kwargs: True,
            )
            candidate_version = candidate_repo.get_published_version(
                project_id=project_id,
                candidate_profile_version_id=candidate_profile_version_id,
            )
            if candidate_version is None or created_at < candidate_version.published_at:
                raise CommandError("INVALID_REQUEST", "Matching Session cannot predate its published CandidateProfileVersion")
            candidate_by_id = {
                item.property_definition_version_id: item for item in candidate_version.properties
            }
            blocked = []
            for item in requirement_version.items:
                if item.applicability_state == "NOT_APPLICABLE":
                    continue
                if item.applicability_state != "APPLICABLE":
                    raise CommandError("DOMAIN_INVARIANT", "unsupported RequirementItem applicability state")
                snapshot = candidate_by_id.get(item.property_definition_version_id)
                if snapshot is None:
                    candidate = TypedCandidateProperty(ValueState.NOT_PROVIDED)
                else:
                    if _definition_signature(snapshot.definition) != _definition_signature(item.requirement.definition):
                        raise CommandError("DOMAIN_INVARIANT", "candidate and requirement use different pinned property definition versions")
                    attached, verification = self._source_evidence(candidate_version, snapshot)
                    candidate = TypedCandidateProperty(
                        value_state=snapshot.value_state, value=snapshot.value,
                        unit_code=(snapshot.definition.unit_code
                                   if snapshot.value_state == ValueState.DECLARED else None),
                        evidence_attached=attached, verification_result=verification,
                    )
                try:
                    result = evaluate_typed_property(item.requirement, candidate)
                except (TypeError, ValueError) as exc:
                    raise CommandError("DOMAIN_INVARIANT", "published candidate snapshot cannot be evaluated against the pinned requirement") from exc
                if result.status == PropertyMatchStatus.UNVERIFIED:
                    blocked.append(item.requirement.definition.property_code)

            blocked = tuple(sorted(set(blocked)))
            if blocked:
                self._uow.execute(
                    """UPDATE matching_sessions SET blocked_evidence_properties_json=?
                        WHERE project_id=? AND matching_session_id=? AND status='BLOCKED_EVIDENCE'""",
                    (json.dumps(blocked, separators=(",", ":")), project_id, session_id),
                )
                session = replace(provisional, blocked_evidence_properties=blocked)
            else:
                cursor = self._uow.execute(
                    """UPDATE matching_sessions
                          SET status='ACTIVE',blocked_evidence_properties_json='[]',updated_at=?
                        WHERE project_id=? AND matching_session_id=? AND status='BLOCKED_EVIDENCE'""",
                    (created_at, project_id, session_id),
                )
                if cursor.rowcount != 1:
                    raise CommandError("STATE_CONFLICT", "provisional Matching Session changed before activation")
                session = replace(provisional, status=SessionStatus.ACTIVE)
            self._uow.execute(f"RELEASE SAVEPOINT {savepoint}")
            return session
        except CommandError:
            self._uow.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            self._uow.execute(f"RELEASE SAVEPOINT {savepoint}")
            raise
        except sqlite3.IntegrityError as exc:
            self._uow.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            self._uow.execute(f"RELEASE SAVEPOINT {savepoint}")
            raise CommandError("STATE_CONFLICT", "Matching Session creation conflicted with current version pins or uniqueness") from exc
        except Exception:
            self._uow.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
            self._uow.execute(f"RELEASE SAVEPOINT {savepoint}")
            raise
