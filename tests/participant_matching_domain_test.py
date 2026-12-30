import unittest

from tools.command_layer.core import CommandError
from tools.command_layer.participant_matching import (
    CandidateProperty,
    EvidenceState,
    NegotiationState,
    PropertyMatchStatus,
    PropertyRequirement,
    RequirementLevel,
    SessionStatus,
    ValueState,
    ComparisonOperator,
    EvidencePolicy,
    PropertyCardinality,
    PropertyValueType,
    TypedCandidateProperty,
    TypedPropertyDefinition,
    TypedPropertyRequirement,
    evaluate_typed_property,
    mark_matching_session_stale,
    create_successor_matching_session,
    complete_matching_session,
    compose_included_parameters,
    create_matching_session,
    evaluate_matching,
    evaluate_property,
    refresh_session_evidence,
    require_session_authority,
)


def uid(number):
    return number.to_bytes(16, "big")


class ParticipantMatchingDomainTests(unittest.TestCase):
    def test_mandatory_mismatch_blocks_candidate_and_preferred_does_not(self):
        requirements = (
            PropertyRequirement("license", RequirementLevel.MANDATORY, ("A",)),
            PropertyRequirement("language", RequirementLevel.PREFERRED, ("FR",)),
        )
        result = evaluate_matching(requirements, {
            "license": CandidateProperty(ValueState.DECLARED, "B"),
            "language": CandidateProperty(ValueState.DECLARED, "EN"),
        })
        self.assertFalse(result.eligible)
        self.assertEqual(result.blocking_properties, ("license",))

    def test_missing_contractual_value_does_not_reject_candidate_but_blocks_draft(self):
        requirement = PropertyRequirement("rate", RequirementLevel.CONTRACTUAL)
        result = evaluate_matching((requirement,), {})
        self.assertTrue(result.eligible)
        self.assertFalse(result.contract_ready)
        self.assertEqual(result.unresolved_contractual_properties, ("rate",))

    def test_required_evidence_must_be_verified(self):
        requirement = PropertyRequirement(
            "license", RequirementLevel.MANDATORY, ("valid",), evidence_required=True
        )
        pending = evaluate_property(
            requirement,
            CandidateProperty(ValueState.DECLARED, "valid", EvidenceState.SUBMITTED),
        )
        verified = evaluate_property(
            requirement,
            CandidateProperty(ValueState.DECLARED, "valid", EvidenceState.VERIFIED),
        )
        self.assertEqual(pending.status, PropertyMatchStatus.UNVERIFIED)
        self.assertEqual(verified.status, PropertyMatchStatus.MATCH)

    def test_session_starts_blocked_when_required_evidence_is_not_verified(self):
        requirement = PropertyRequirement(
            "license", RequirementLevel.MANDATORY, evidence_required=True
        )
        session = create_matching_session(
            session_id=uid(1), project_id=uid(2), requirements_version_id=uid(3),
            candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
            requirements=(requirement,),
            candidate_properties={"license": CandidateProperty(ValueState.DECLARED, "valid", EvidenceState.SUBMITTED)},
        )
        self.assertEqual(session.status, SessionStatus.BLOCKED_EVIDENCE)
        self.assertEqual(session.blocked_evidence_properties, ("license",))

    def test_session_becomes_active_after_evidence_is_verified_and_can_complete(self):
        requirement = PropertyRequirement(
            "license", RequirementLevel.MANDATORY, evidence_required=True
        )
        blocked = create_matching_session(
            session_id=uid(1), project_id=uid(2), requirements_version_id=uid(3),
            candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
            requirements=(requirement,),
            candidate_properties={"license": CandidateProperty(ValueState.DECLARED, "valid", EvidenceState.SUBMITTED)},
        )
        active = refresh_session_evidence(
            blocked, requirements=(requirement,),
            candidate_properties={"license": CandidateProperty(ValueState.DECLARED, "valid", EvidenceState.VERIFIED)},
        )
        self.assertEqual(active.status, SessionStatus.ACTIVE)
        result = evaluate_matching((requirement,), {
            "license": CandidateProperty(ValueState.DECLARED, "valid", EvidenceState.VERIFIED)
        })
        completed = complete_matching_session(active, result, contractual_decisions={})
        self.assertEqual(completed.status, SessionStatus.COMPLETED)
        self.assertEqual(completed.requirements_version_id, uid(3))

    def test_missing_mandatory_value_keeps_candidate_pending_and_blocks_completion(self):
        requirement = PropertyRequirement("license", RequirementLevel.MANDATORY)
        session = create_matching_session(
            session_id=uid(1), project_id=uid(2), requirements_version_id=uid(3),
            candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
            requirements=(requirement,), candidate_properties={},
        )
        result = evaluate_matching((requirement,), {})
        self.assertTrue(result.eligible)
        self.assertEqual(result.unresolved_mandatory_properties, ("license",))
        with self.assertRaises(CommandError):
            complete_matching_session(session, result, contractual_decisions={})

    def test_contractual_property_requires_explicit_agreed_decision(self):
        requirement = PropertyRequirement("rate", RequirementLevel.CONTRACTUAL)
        session = create_matching_session(
            session_id=uid(1), project_id=uid(2), requirements_version_id=uid(3),
            candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
            requirements=(requirement,),
            candidate_properties={"rate": CandidateProperty(ValueState.DECLARED, "100 MAD/hour")},
        )
        result = evaluate_matching((requirement,), {
            "rate": CandidateProperty(ValueState.DECLARED, "100 MAD/hour")
        })
        with self.assertRaises(CommandError):
            complete_matching_session(session, result, contractual_decisions={})
        completed = complete_matching_session(
            session, result, contractual_decisions={"rate": NegotiationState.AGREED}
        )
        self.assertEqual(completed.status, SessionStatus.COMPLETED)

    def test_contractual_deviation_can_be_completed_after_explicit_agreement(self):
        requirement = PropertyRequirement(
            "rate", RequirementLevel.CONTRACTUAL, ("80 MAD/hour",)
        )
        candidate = {"rate": CandidateProperty(ValueState.DECLARED, "100 MAD/hour")}
        session = create_matching_session(
            session_id=uid(1), project_id=uid(2), requirements_version_id=uid(3),
            candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
            requirements=(requirement,), candidate_properties=candidate,
        )
        result = evaluate_matching((requirement,), candidate)
        self.assertTrue(result.contract_ready)
        self.assertEqual(result.properties[0].status, PropertyMatchStatus.NEGOTIABLE)
        with self.assertRaises(CommandError):
            complete_matching_session(session, result, contractual_decisions={})
        completed = complete_matching_session(
            session, result, contractual_decisions={"rate": NegotiationState.AGREED}
        )
        self.assertEqual(completed.status, SessionStatus.COMPLETED)

    def test_include_omits_missing_optional_without_blocking_composition(self):
        requirements = (
            PropertyRequirement("optional_note", RequirementLevel.OPTIONAL),
            PropertyRequirement("rate", RequirementLevel.CONTRACTUAL),
        )
        composition = compose_included_parameters(
            requirements,
            {"rate": CandidateProperty(ValueState.DECLARED, "100 MAD/hour")},
            include_property_codes=("optional_note", "rate"),
        )
        self.assertEqual(composition.omitted_optional_properties, ("optional_note",))
        self.assertEqual(composition.blocking_properties, ())
        self.assertEqual(
            [(item.property_code, item.value) for item in composition.parameters],
            [("rate", "100 MAD/hour")],
        )

    def test_include_keeps_missing_contractual_property_as_blocker(self):
        requirement = PropertyRequirement("rate", RequirementLevel.CONTRACTUAL)
        composition = compose_included_parameters(
            (requirement,), {}, include_property_codes=("rate",)
        )
        self.assertEqual(composition.blocking_properties, ("rate",))

    def test_include_rejects_unknown_property(self):
        with self.assertRaises(CommandError):
            compose_included_parameters((), {}, include_property_codes=("ghost",))

    def test_delegated_authority_is_checked_again_for_each_action(self):
        calls = []
        def authorize(**kwargs):
            calls.append(kwargs["action"])
            return kwargs["delegation_id"] == uid(8)
        require_session_authority(
            authorize, action="matching.session.start", actor_user_id=uid(6),
            project_id=uid(2), delegation_id=uid(8),
        )
        with self.assertRaises(CommandError):
            require_session_authority(
                authorize, action="matching.session.decision", actor_user_id=uid(6),
                project_id=uid(2), delegation_id=uid(9),
            )
        self.assertEqual(calls, ["matching.session.start", "matching.session.decision"])

    def test_session_identifiers_must_be_canonical_16_byte_values(self):
        with self.assertRaises(CommandError):
            create_matching_session(
                session_id=b"bad", project_id=uid(2), requirements_version_id=uid(3),
                candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
                requirements=(), candidate_properties={},
            )


class ParticipantMatchingSQLiteRepositoryTests(unittest.TestCase):
    def test_canonical_sqlite_schema_installs_matching_session_constraints(self):
        import sqlite3
        from pathlib import Path

        schema_path = Path(__file__).resolve().parents[1] / "db" / "sqlite" / "schema.sql"
        connection = sqlite3.connect(":memory:")
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(schema_path.read_text(encoding="utf-8"))

        foreign_keys = connection.execute(
            "PRAGMA foreign_key_list(matching_sessions)"
        ).fetchall()
        # The project scope and creator are real foreign keys; canonical published-version
        # and same-project checks are enforced by matching-session insert triggers.
        referenced_tables = {row[2] for row in foreign_keys}
        self.assertEqual(referenced_tables, {"projects", "users", "matching_sessions"})
        self.assertNotIn("project_process_profile_versions", referenced_tables)

        triggers = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='trigger'"
            )
        }
        self.assertTrue({
            "trg_matching_session_pins_immutable",
            "trg_matching_session_terminal_immutable",
            "trg_matching_session_no_delete",
        } <= triggers)
        connection.close()

    def test_session_repository_round_trips_state_and_uses_optimistic_transition(self):
        import sqlite3
        from tools.command_layer.sqlite_domain_repositories import SQLiteMatchingSessionRepository

        connection = sqlite3.connect(":memory:")
        connection.execute("""CREATE TABLE matching_sessions (
            matching_session_id BLOB PRIMARY KEY, project_id BLOB NOT NULL,
            requirements_version_id BLOB NOT NULL, candidate_profile_version_id BLOB NOT NULL,
            role_template_version_id BLOB NOT NULL, status TEXT NOT NULL,
            blocked_evidence_properties_json TEXT NOT NULL,
            contractual_decisions_json TEXT NOT NULL, created_by_user_id BLOB NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            completed_at TEXT, cancelled_at TEXT, supersedes_session_id BLOB,
            stale_source_type TEXT, stale_source_id BLOB)""")

        class FakeUnitOfWork:
            active = True
            def execute(self, sql, parameters=()):
                return connection.execute(sql, parameters)

        repository = SQLiteMatchingSessionRepository.__new__(SQLiteMatchingSessionRepository)
        repository._uow = FakeUnitOfWork()
        record = {
            "session_id": uid(10), "project_id": uid(2),
            "requirements_version_id": uid(3), "candidate_profile_version_id": uid(4),
            "role_template_version_id": uid(5), "status": "BLOCKED_EVIDENCE",
            "blocked_evidence_properties": ("license",),
            "contractual_decisions": {"rate": "PROPOSED"},
            "created_by_user_id": uid(6), "created_at": "2026-12-27T00:00:00.000000Z",
            "updated_at": "2026-12-27T00:00:00.000000Z",
        }
        repository.create_session(record)
        loaded = repository.get_session(uid(2), uid(10))
        self.assertEqual(loaded["blocked_evidence_properties"], ("license",))
        self.assertEqual(loaded["contractual_decisions"], {"rate": "PROPOSED"})
        self.assertTrue(repository.transition_session(
            project_id=uid(2), session_id=uid(10), expected_status="BLOCKED_EVIDENCE",
            new_status="ACTIVE", blocked_evidence_properties=(),
            contractual_decisions={"rate": "PROPOSED"},
            updated_at="2026-12-27T00:01:00.000000Z",
        ))
        self.assertFalse(repository.transition_session(
            project_id=uid(2), session_id=uid(10), expected_status="BLOCKED_EVIDENCE",
            new_status="ACTIVE", updated_at="2026-12-27T00:02:00.000000Z",
        ))
        self.assertEqual(repository.get_session(uid(2), uid(10))["status"], "ACTIVE")
        connection.close()


    def test_repository_marks_stale_and_creates_one_linked_successor(self):
        import sqlite3
        from tools.command_layer.sqlite_domain_repositories import SQLiteMatchingSessionRepository

        connection = sqlite3.connect(":memory:")
        connection.execute("""CREATE TABLE matching_sessions (
            matching_session_id BLOB PRIMARY KEY, project_id BLOB NOT NULL,
            requirements_version_id BLOB NOT NULL, candidate_profile_version_id BLOB NOT NULL,
            role_template_version_id BLOB NOT NULL, status TEXT NOT NULL,
            blocked_evidence_properties_json TEXT NOT NULL,
            contractual_decisions_json TEXT NOT NULL, created_by_user_id BLOB NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            completed_at TEXT, cancelled_at TEXT, supersedes_session_id BLOB,
            stale_source_type TEXT, stale_source_id BLOB)""")
        connection.execute("CREATE UNIQUE INDEX ux_one_successor ON matching_sessions(supersedes_session_id) WHERE supersedes_session_id IS NOT NULL")

        class FakeUnitOfWork:
            active = True
            def execute(self, sql, parameters=()):
                return connection.execute(sql, parameters)
            def all(self, sql, parameters=()):
                return connection.execute(sql, parameters).fetchall()

        repository = SQLiteMatchingSessionRepository.__new__(SQLiteMatchingSessionRepository)
        repository._uow = FakeUnitOfWork()
        base = {
            "session_id": uid(30), "project_id": uid(2),
            "requirements_version_id": uid(3), "candidate_profile_version_id": uid(4),
            "role_template_version_id": uid(5), "status": "ACTIVE",
            "created_by_user_id": uid(6), "created_at": "2026-12-27T00:00:00.000000Z",
            "updated_at": "2026-12-27T00:00:00.000000Z",
        }
        repository.create_session(base)
        self.assertTrue(repository.mark_session_stale(
            project_id=uid(2), session_id=uid(30), source_type="VERIFICATION_RECORD",
            source_id=uid(31), updated_at="2026-12-27T00:01:00.000000Z",
        ))
        self.assertFalse(repository.mark_session_stale(
            project_id=uid(2), session_id=uid(30), source_type="VERIFICATION_RECORD",
            source_id=uid(32), updated_at="2026-12-27T00:02:00.000000Z",
        ))
        successor = dict(base)
        successor.update({
            "session_id": uid(33), "candidate_profile_version_id": uid(34),
            "status": "ACTIVE", "created_at": "2026-12-27T00:03:00.000000Z",
            "updated_at": "2026-12-27T00:03:00.000000Z",
            "supersedes_session_id": uid(30),
        })
        repository.create_successor_session(successor)
        row = connection.execute(
            "SELECT status,stale_source_type,stale_source_id FROM matching_sessions WHERE matching_session_id=?",
            (uid(30),),
        ).fetchone()
        self.assertEqual(row, ("STALE", "VERIFICATION_RECORD", uid(31)))
        self.assertEqual(connection.execute(
            "SELECT supersedes_session_id FROM matching_sessions WHERE matching_session_id=?",
            (uid(33),),
        ).fetchone()[0], uid(30))
        with self.assertRaises(sqlite3.IntegrityError):
            duplicate = dict(successor)
            duplicate["session_id"] = uid(35)
            repository.create_successor_session(duplicate)
        connection.close()


class ParticipantMatchingTypedEvaluationTests(unittest.TestCase):
    def definition(self, code, value_type, cardinality=PropertyCardinality.SINGLE, **kwargs):
        return TypedPropertyDefinition(code, value_type, cardinality, **kwargs)

    def requirement(self, definition, operator, accepted, level=RequirementLevel.MANDATORY, **kwargs):
        return TypedPropertyRequirement(definition, level, operator, accepted, **kwargs)

    def candidate(self, value, unit_code=None, **kwargs):
        return TypedCandidateProperty(ValueState.DECLARED, value, unit_code, **kwargs)

    def test_any_matches_one_of_multiple_scalar_targets(self):
        definition = self.definition("language", PropertyValueType.ENUM, enum_values=frozenset({"FR", "EN", "ES"}))
        requirement = self.requirement(definition, ComparisonOperator.ANY, ("FR", "EN"))
        result = evaluate_typed_property(requirement, self.candidate("EN"))
        self.assertEqual(result.status, PropertyMatchStatus.MATCH)

    def test_all_requires_every_required_collection_element(self):
        definition = self.definition("skills", PropertyValueType.ENUM, PropertyCardinality.COLLECTION,
                                     enum_values=frozenset({"PHP", "SQL", "GIT", "API"}))
        requirement = self.requirement(definition, ComparisonOperator.ALL, ("PHP", "SQL"))
        matched = evaluate_typed_property(requirement, self.candidate(("PHP", "SQL", "GIT")))
        missed = evaluate_typed_property(requirement, self.candidate(("PHP", "GIT")))
        self.assertEqual(matched.status, PropertyMatchStatus.MATCH)
        self.assertEqual(missed.status, PropertyMatchStatus.MISMATCH)

    def test_exact_collection_ignores_order_but_rejects_extra_values(self):
        definition = self.definition("skills", PropertyValueType.STRING, PropertyCardinality.COLLECTION)
        requirement = self.requirement(definition, ComparisonOperator.EXACT, ("PHP", "SQL"))
        matched = evaluate_typed_property(requirement, self.candidate(("SQL", "PHP")))
        missed = evaluate_typed_property(requirement, self.candidate(("PHP", "SQL", "GIT")))
        self.assertEqual(matched.status, PropertyMatchStatus.MATCH)
        self.assertEqual(missed.status, PropertyMatchStatus.MISMATCH)

    def test_min_and_max_compare_numeric_values_without_float_coercion(self):
        definition = self.definition("experience", PropertyValueType.DECIMAL, unit_code="YEAR")
        minimum = self.requirement(definition, ComparisonOperator.MIN, ("5.5",))
        maximum = self.requirement(definition, ComparisonOperator.MAX, ("8",))
        self.assertEqual(evaluate_typed_property(minimum, self.candidate("6.25", "YEAR")).status,
                         PropertyMatchStatus.MATCH)
        self.assertEqual(evaluate_typed_property(maximum, self.candidate("9", "YEAR")).status,
                         PropertyMatchStatus.MISMATCH)
        with self.assertRaises(ValueError):
            evaluate_typed_property(minimum, self.candidate(6.25, "YEAR"))

    def test_type_and_unit_mismatch_are_invalid_source_data_not_candidate_mismatch(self):
        definition = self.definition("licensed", PropertyValueType.BOOLEAN)
        requirement = self.requirement(definition, ComparisonOperator.EXACT, (True,))
        with self.assertRaises(ValueError):
            evaluate_typed_property(requirement, self.candidate("true"))
        numeric = self.definition("rate", PropertyValueType.INTEGER, unit_code="MAD")
        numeric_requirement = self.requirement(numeric, ComparisonOperator.MIN, (100,))
        with self.assertRaises(ValueError):
            evaluate_typed_property(numeric_requirement, self.candidate(100, "EUR"))

    def test_enum_domain_is_enforced(self):
        definition = self.definition("level", PropertyValueType.ENUM, enum_values=frozenset({"JUNIOR", "SENIOR"}))
        requirement = self.requirement(definition, ComparisonOperator.ANY, ("JUNIOR", "SENIOR"))
        with self.assertRaises(ValueError):
            evaluate_typed_property(requirement, self.candidate("LEAD"))

    def test_boolean_false_and_numeric_zero_are_declared_values(self):
        boolean = self.definition("remote", PropertyValueType.BOOLEAN)
        bool_requirement = self.requirement(boolean, ComparisonOperator.EXACT, (False,))
        number = self.definition("dependants", PropertyValueType.INTEGER)
        number_requirement = self.requirement(number, ComparisonOperator.EXACT, (0,))
        self.assertEqual(evaluate_typed_property(bool_requirement, self.candidate(False)).status,
                         PropertyMatchStatus.MATCH)
        self.assertEqual(evaluate_typed_property(number_requirement, self.candidate(0)).status,
                         PropertyMatchStatus.MATCH)

    def test_missing_value_remains_unknown(self):
        definition = self.definition("experience", PropertyValueType.INTEGER)
        requirement = self.requirement(definition, ComparisonOperator.MIN, (3,))
        result = evaluate_typed_property(requirement, None)
        self.assertEqual(result.status, PropertyMatchStatus.UNKNOWN)

    def test_attached_and_verified_policy_requires_both_independent_facts(self):
        definition = self.definition("portfolio", PropertyValueType.STRING)
        requirement = self.requirement(
            definition, ComparisonOperator.ANY, ("url-1",),
            evidence_policy=EvidencePolicy.ATTACHED_AND_VERIFIED,
        )
        attached_only = evaluate_typed_property(
            requirement, self.candidate("url-1", evidence_attached=True)
        )
        verified_only = evaluate_typed_property(
            requirement, self.candidate("url-1", verification_result="VERIFIED")
        )
        both = evaluate_typed_property(
            requirement, self.candidate("url-1", evidence_attached=True, verification_result="VERIFIED")
        )
        self.assertEqual(attached_only.status, PropertyMatchStatus.UNVERIFIED)
        self.assertEqual(verified_only.status, PropertyMatchStatus.UNVERIFIED)
        self.assertEqual(both.status, PropertyMatchStatus.MATCH)

    def test_verified_input_policy_does_not_require_an_attachment(self):
        definition = self.definition("experience", PropertyValueType.INTEGER)
        requirement = self.requirement(
            definition, ComparisonOperator.MIN, (5,),
            evidence_policy=EvidencePolicy.VERIFIED_INPUT,
        )
        result = evaluate_typed_property(
            requirement, self.candidate(7, verification_result="VERIFIED")
        )
        self.assertEqual(result.status, PropertyMatchStatus.MATCH)

    def test_operator_cardinality_and_empty_collection_rules_are_validated(self):
        scalar = self.definition("experience", PropertyValueType.INTEGER)
        with self.assertRaises(ValueError):
            self.requirement(scalar, ComparisonOperator.ALL, (1,))
        collection = self.definition("tags", PropertyValueType.STRING, PropertyCardinality.COLLECTION)
        with self.assertRaises(ValueError):
            self.requirement(collection, ComparisonOperator.EXACT, ())
        with self.assertRaises(ValueError):
            evaluate_typed_property(
                self.requirement(collection, ComparisonOperator.ANY, ("a",)),
                self.candidate(("a", "a")),
            )

    def test_only_contractual_requirements_may_be_marked_negotiable(self):
        definition = self.definition("rate", PropertyValueType.INTEGER)
        with self.assertRaises(ValueError):
            self.requirement(definition, ComparisonOperator.MIN, (10,), negotiable=True)
        requirement = self.requirement(
            definition, ComparisonOperator.MIN, (10,),
            level=RequirementLevel.CONTRACTUAL, negotiable=True,
        )
        result = evaluate_typed_property(requirement, self.candidate(8))
        self.assertEqual(result.status, PropertyMatchStatus.NEGOTIABLE)




class ParticipantMatchingSessionSupersessionTests(unittest.TestCase):
    def make_active(self, profile_version=uid(4)):
        return create_matching_session(
            session_id=uid(1), project_id=uid(2), requirements_version_id=uid(3),
            candidate_profile_version_id=profile_version, role_template_version_id=uid(5),
            requirements=(), candidate_properties={},
            candidate_project_participant_id=uid(9),
        )

    def test_active_session_becomes_stale_with_exact_source_reference(self):
        active = self.make_active()
        stale = mark_matching_session_stale(
            active, changed_source_type="EVIDENCE_ATTACHMENT", changed_source_id=uid(10)
        )
        self.assertEqual(active.status, SessionStatus.ACTIVE)
        self.assertEqual(stale.status, SessionStatus.STALE)
        self.assertEqual(stale.stale_source_type, "EVIDENCE_ATTACHMENT")
        self.assertEqual(stale.stale_source_id, uid(10))
        self.assertEqual(stale.candidate_profile_version_id, active.candidate_profile_version_id)

    def test_only_active_sessions_can_be_marked_stale_and_source_id_must_be_valid(self):
        blocked = create_matching_session(
            session_id=uid(1), project_id=uid(2), requirements_version_id=uid(3),
            candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
            requirements=(PropertyRequirement("proof", RequirementLevel.MANDATORY, evidence_required=True),),
            candidate_properties={},
            candidate_project_participant_id=uid(9),
        )
        with self.assertRaises(CommandError):
            mark_matching_session_stale(
                blocked, changed_source_type="VERIFICATION_RECORD", changed_source_id=uid(10)
            )
        active = self.make_active()
        with self.assertRaises(CommandError):
            mark_matching_session_stale(
                active, changed_source_type="VERIFICATION_RECORD", changed_source_id=b"bad"
            )

    def test_evidence_change_successor_can_reuse_candidate_profile_version(self):
        stale = mark_matching_session_stale(
            self.make_active(), changed_source_type="VERIFICATION_RECORD", changed_source_id=uid(10)
        )
        successor = create_successor_matching_session(
            stale, session_id=uid(11), requirements_version_id=uid(3),
            candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
            candidate_project_participant_id=uid(9), requirements=(), candidate_properties={},
        )
        self.assertEqual(successor.supersedes_session_id, stale.session_id)
        self.assertEqual(successor.candidate_profile_version_id, stale.candidate_profile_version_id)
        self.assertEqual(successor.status, SessionStatus.ACTIVE)
        self.assertEqual(stale.status, SessionStatus.STALE)

    def test_input_or_measurement_change_requires_new_candidate_profile_version(self):
        for source_type in ("CONTRIBUTION_INPUT", "CONTRIBUTION_INPUT_VALUE", "MEASUREMENT_RECORD"):
            with self.subTest(source_type=source_type):
                stale = mark_matching_session_stale(
                    self.make_active(), changed_source_type=source_type, changed_source_id=uid(10)
                )
                with self.assertRaises(CommandError):
                    create_successor_matching_session(
                        stale, session_id=uid(11), requirements_version_id=uid(3),
                        candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
                        candidate_project_participant_id=uid(9), requirements=(), candidate_properties={},
                    )
                successor = create_successor_matching_session(
                    stale, session_id=uid(12), requirements_version_id=uid(3),
                    candidate_profile_version_id=uid(13), role_template_version_id=uid(5),
                    candidate_project_participant_id=uid(9), requirements=(), candidate_properties={},
                )
                self.assertEqual(successor.candidate_profile_version_id, uid(13))

    def test_successor_must_keep_candidate_participant_and_cannot_self_supersede(self):
        stale = mark_matching_session_stale(
            self.make_active(), changed_source_type="EVIDENCE_ATTACHMENT", changed_source_id=uid(10)
        )
        with self.assertRaises(CommandError):
            create_successor_matching_session(
                stale, session_id=uid(11), requirements_version_id=uid(3),
                candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
                candidate_project_participant_id=uid(14), requirements=(), candidate_properties={},
            )
        with self.assertRaises(CommandError):
            create_successor_matching_session(
                stale, session_id=stale.session_id, requirements_version_id=uid(3),
                candidate_profile_version_id=uid(4), role_template_version_id=uid(5),
                candidate_project_participant_id=uid(9), requirements=(), candidate_properties={},
            )

    def test_stale_session_cannot_be_refreshed_in_place(self):
        stale = mark_matching_session_stale(
            self.make_active(), changed_source_type="EVIDENCE_ATTACHMENT", changed_source_id=uid(10)
        )
        with self.assertRaises(CommandError):
            refresh_session_evidence(stale, requirements=(), candidate_properties={})




if __name__ == "__main__":
    unittest.main()


class CandidateProfileOwnershipTests(unittest.TestCase):
    NOW = "2026-12-28T08:00:00.000000Z"
    LATER = "2026-12-28T08:01:00.000000Z"

    @staticmethod
    def uid(number):
        raw = bytearray(number.to_bytes(16, "big"))
        raw[6] = (raw[6] & 0x0F) | 0x70
        raw[8] = (raw[8] & 0x3F) | 0x80
        return bytes(raw)

    def setUp(self):
        import sqlite3
        from pathlib import Path
        from tools.command_layer.sqlite_domain_repositories import SQLiteCandidateProfileRepository
        from tools.command_layer.core import ActorContext
        self.sqlite3 = sqlite3
        self.ActorContext = ActorContext
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        schema = Path(__file__).resolve().parents[1] / "db" / "sqlite" / "schema.sql"
        self.db.executescript(schema.read_text(encoding="utf-8"))
        self.project, self.workspace = self.uid(1), self.uid(2)
        self.owner, self.other = self.uid(3), self.uid(4)
        self.participant, self.other_participant = self.uid(5), self.uid(6)
        self.db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            [(self.owner, self.NOW), (self.other, self.NOW)],
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Workspace", "ACTIVE", self.NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Project", "ACTIVE", self.NOW),
        )
        self.db.executemany(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            [(self.participant,self.project,self.owner,self.NOW),
             (self.other_participant,self.project,self.other,self.NOW)],
        )
        self.db.commit()
        class Uow:
            active = True
            def __init__(inner, connection): inner.connection = connection
            def execute(inner, sql, parameters=()): return inner.connection.execute(sql, parameters)
        self.repo = SQLiteCandidateProfileRepository(Uow(self.db))

    def tearDown(self):
        self.db.close()

    def test_owner_creates_pending_profile_then_explicitly_confirms_it(self):
        profile_id = self.uid(10)
        pending = self.repo.create_profile(
            actor=self.ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=profile_id, created_at=self.NOW,
        )
        self.assertEqual(pending.ownership_status.value, "PENDING_CONFIRMATION")
        confirmed = self.repo.confirm_ownership(
            actor=self.ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=profile_id, ownership_confirmation_id=self.uid(11),
            confirmed_at=self.LATER,
        )
        self.assertEqual(confirmed.ownership_status.value, "CONFIRMED")
        self.assertEqual(confirmed.ownership_confirmed_by_user_id, self.owner)
        self.assertEqual(self.repo.get_profile(project_id=self.project,
                                               candidate_profile_id=profile_id), confirmed)
        self.assertEqual(self.db.execute(
            """SELECT owner_user_id,confirmed_by_user_id,confirmation_method
                 FROM candidate_profile_ownership_confirmations WHERE candidate_profile_id=?""",
            (profile_id,),
        ).fetchone(), (self.owner,self.owner,"AUTHENTICATED_ACCOUNT_MATCH"))

    def test_other_user_cannot_create_or_confirm_another_participants_profile(self):
        with self.assertRaises(CommandError) as denied_create:
            self.repo.create_profile(
                actor=self.ActorContext(self.other), project_id=self.project,
                project_participant_id=self.participant,
                candidate_profile_id=self.uid(12), created_at=self.NOW,
            )
        self.assertEqual(denied_create.exception.code, "FORBIDDEN")
        pending = self.repo.create_profile(
            actor=self.ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=self.uid(13), created_at=self.NOW,
        )
        with self.assertRaises(CommandError) as denied_confirm:
            self.repo.confirm_ownership(
                actor=self.ActorContext(self.other), project_id=self.project,
                candidate_profile_id=pending.candidate_profile_id,
                ownership_confirmation_id=self.uid(14), confirmed_at=self.LATER,
            )
        self.assertEqual(denied_confirm.exception.code, "FORBIDDEN")
        self.assertEqual(self.repo.get_profile(project_id=self.project,
            candidate_profile_id=pending.candidate_profile_id).ownership_status.value,
            "PENDING_CONFIRMATION")
        self.assertEqual(self.db.execute(
            "SELECT count(*) FROM candidate_profile_ownership_confirmations"
        ).fetchone()[0], 0)

    def test_inactive_participant_cannot_confirm_ownership(self):
        pending = self.repo.create_profile(
            actor=self.ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=self.uid(15), created_at=self.NOW,
        )
        self.db.execute(
            "UPDATE project_participants SET status='LEFT',left_at=? WHERE project_participant_id=?",
            (self.LATER,self.participant),
        )
        with self.assertRaises(CommandError) as denied:
            self.repo.confirm_ownership(
                actor=self.ActorContext(self.owner), project_id=self.project,
                candidate_profile_id=pending.candidate_profile_id,
                ownership_confirmation_id=self.uid(16), confirmed_at=self.LATER,
            )
        self.assertEqual(denied.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute(
            "SELECT ownership_status FROM candidate_profiles WHERE candidate_profile_id=?",
            (pending.candidate_profile_id,),
        ).fetchone()[0], "PENDING_CONFIRMATION")

    def test_duplicate_profile_per_project_participant_is_rejected(self):
        self.repo.create_profile(
            actor=self.ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=self.uid(17), created_at=self.NOW,
        )
        with self.assertRaises(CommandError) as duplicate:
            self.repo.create_profile(
                actor=self.ActorContext(self.owner), project_id=self.project,
                project_participant_id=self.participant,
                candidate_profile_id=self.uid(18), created_at=self.NOW,
            )
        self.assertEqual(duplicate.exception.code, "STATE_CONFLICT")

    def test_database_rejects_forged_confirmation_and_owner_reassignment(self):
        pending = self.repo.create_profile(
            actor=self.ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=self.uid(19), created_at=self.NOW,
        )
        with self.assertRaises(self.sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO candidate_profile_ownership_confirmations
                   (ownership_confirmation_id,project_id,candidate_profile_id,
                    project_participant_id,owner_user_id,confirmed_by_user_id,
                    confirmation_method,confirmed_at) VALUES(?,?,?,?,?,?,?,?)""",
                (self.uid(20),self.project,pending.candidate_profile_id,self.participant,
                 self.owner,self.other,"AUTHENTICATED_ACCOUNT_MATCH",self.LATER),
            )
        with self.assertRaises(self.sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE candidate_profiles SET owner_user_id=? WHERE candidate_profile_id=?",
                (self.other,pending.candidate_profile_id),
            )

    def test_confirmation_is_one_time_and_append_only(self):
        pending = self.repo.create_profile(
            actor=self.ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=self.uid(21), created_at=self.NOW,
        )
        self.repo.confirm_ownership(
            actor=self.ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=pending.candidate_profile_id,
            ownership_confirmation_id=self.uid(22), confirmed_at=self.LATER,
        )
        with self.assertRaises(CommandError) as repeated:
            self.repo.confirm_ownership(
                actor=self.ActorContext(self.owner), project_id=self.project,
                candidate_profile_id=pending.candidate_profile_id,
                ownership_confirmation_id=self.uid(23), confirmed_at=self.LATER,
            )
        self.assertEqual(repeated.exception.code, "STATE_CONFLICT")
        with self.assertRaises(self.sqlite3.IntegrityError):
            self.db.execute(
                "DELETE FROM candidate_profile_ownership_confirmations WHERE candidate_profile_id=?",
                (pending.candidate_profile_id,),
            )


    def test_only_confirmed_active_owner_passes_profile_ownership_guard(self):
        from tools.command_layer.candidate_profile import require_confirmed_candidate_profile_owner
        pending = self.repo.create_profile(
            actor=self.ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=self.uid(24), created_at=self.NOW,
        )
        with self.assertRaises(CommandError):
            require_confirmed_candidate_profile_owner(
                pending, actor=self.ActorContext(self.owner),
                participant_project_id=self.project, participant_id_fact=self.participant,
                participant_user_id=self.owner, participant_status="ACTIVE",
                participant_left_at=None, user_status="ACTIVE",
            )
        confirmed = self.repo.confirm_ownership(
            actor=self.ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=pending.candidate_profile_id,
            ownership_confirmation_id=self.uid(25), confirmed_at=self.LATER,
        )
        self.assertIs(
            require_confirmed_candidate_profile_owner(
                confirmed, actor=self.ActorContext(self.owner),
                participant_project_id=self.project, participant_id_fact=self.participant,
                participant_user_id=self.owner, participant_status="ACTIVE",
                participant_left_at=None, user_status="ACTIVE",
            ),
            confirmed,
        )
        with self.assertRaises(CommandError):
            require_confirmed_candidate_profile_owner(
                confirmed, actor=self.ActorContext(self.other),
                participant_project_id=self.project, participant_id_fact=self.participant,
                participant_user_id=self.owner, participant_status="ACTIVE",
                participant_left_at=None, user_status="ACTIVE",
            )


class CandidateProfileVersionDomainTests(unittest.TestCase):
    NOW = "2026-12-28T08:00:00.000000Z"
    LATER = "2026-12-28T08:01:00.000000Z"

    @staticmethod
    def uid(number):
        raw = bytearray(number.to_bytes(16, "big"))
        raw[6] = (raw[6] & 0x0F) | 0x70
        raw[8] = (raw[8] & 0x3F) | 0x80
        return bytes(raw)

    def setUp(self):
        from tools.command_layer.candidate_profile import (
            CandidateProfile, CandidateProfileOwnershipStatus,
        )
        from tools.command_layer.core import ActorContext
        self.owner = self.uid(4)
        self.project = self.uid(2)
        self.participant = self.uid(3)
        self.actor = ActorContext(self.owner)
        self.profile = CandidateProfile(
            candidate_profile_id=self.uid(1), project_id=self.project,
            project_participant_id=self.participant, owner_user_id=self.owner,
            ownership_status=CandidateProfileOwnershipStatus.CONFIRMED,
            created_by_user_id=self.owner, created_at=self.NOW,
            ownership_confirmed_by_user_id=self.owner, ownership_confirmed_at=self.LATER,
        )
        from tools.command_layer.candidate_profile_version import (
            CandidateProfileSourceBinding, CandidateProfileSourceRole,
            CandidateProfileValueProvenance, CandidateProfilePropertySnapshot,
            publish_candidate_profile_version,
        )
        from tools.command_layer.participant_matching import (
            PropertyValueType, PropertyCardinality, TypedPropertyDefinition,
        )
        self.Binding = CandidateProfileSourceBinding
        self.Role = CandidateProfileSourceRole
        self.Provenance = CandidateProfileValueProvenance
        self.Snapshot = CandidateProfilePropertySnapshot
        self.publish = publish_candidate_profile_version
        self.ValueType = PropertyValueType
        self.Cardinality = PropertyCardinality
        self.Definition = TypedPropertyDefinition

    def publish_args(self, **overrides):
        args = {
            "profile": self.profile, "actor": self.actor,
            "participant_project_id": self.project,
            "participant_id_fact": self.participant,
            "participant_user_id": self.owner,
            "participant_status": "ACTIVE", "participant_left_at": None,
            "user_status": "ACTIVE",
            "candidate_profile_version_id": self.uid(20),
            "version_no": 1, "created_at": self.LATER,
            "published_at": self.LATER, "properties": (),
        }
        args.update(overrides)
        return args

    def test_owner_publishes_immutable_typed_direct_declaration(self):
        from tools.command_layer.participant_matching import ValueState
        definition = self.Definition("remote", self.ValueType.BOOLEAN)
        prop = self.Snapshot(
            self.uid(21), definition, ValueState.DECLARED, False,
            self.Provenance.DIRECT_DECLARATION,
        )
        version = self.publish(**self.publish_args(properties=(prop,)))
        self.assertEqual(version.version_no, 1)
        self.assertEqual(version.owner_user_id, self.owner)
        self.assertEqual(version.properties[0].value, False)
        with self.assertRaises(Exception):
            version.version_no = 2

    def test_pinned_property_definition_controls_allowed_value_sources(self):
        from tools.command_layer.participant_matching import ValueState
        direct_definition = self.Definition(
            "private_note", self.ValueType.STRING, candidate_declaration_allowed=False
        )
        with self.assertRaises(CommandError):
            self.Snapshot(
                self.uid(22), direct_definition, ValueState.DECLARED, "text",
                self.Provenance.DIRECT_DECLARATION,
            )
        input_definition = self.Definition(
            "input_fact", self.ValueType.INTEGER, input_value_allowed=False
        )
        binding = self.Binding(
            binding_id=self.uid(23), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.uid(24),
            source_role=self.Role.DECLARATION,
            contribution_input_id=self.uid(25),
            contribution_input_value_id=self.uid(26), source_value=5,
        )
        with self.assertRaises(CommandError):
            self.Snapshot(
                self.uid(24), input_definition, ValueState.DECLARED, 5,
                self.Provenance.CONTRIBUTION_INPUT, (binding,),
            )

    def test_version_cannot_predate_confirmed_profile_ownership(self):
        with self.assertRaises(CommandError):
            self.publish(**self.publish_args(created_at="2026-12-28T07:59:00.000000Z"))

    def test_pending_profile_and_non_owner_cannot_publish(self):
        from dataclasses import replace
        from tools.command_layer.candidate_profile import CandidateProfileOwnershipStatus
        from tools.command_layer.core import ActorContext
        pending = replace(
            self.profile, ownership_status=CandidateProfileOwnershipStatus.PENDING_CONFIRMATION,
            ownership_confirmed_by_user_id=None, ownership_confirmed_at=None,
        )
        with self.assertRaises(CommandError):
            self.publish(**self.publish_args(profile=pending))
        with self.assertRaises(CommandError):
            self.publish(**self.publish_args(actor=ActorContext(self.uid(99))))

    def test_declaration_binding_pins_exact_input_value_and_normalized_value(self):
        from tools.command_layer.participant_matching import ValueState
        definition = self.Definition(
            "hourly_rate", self.ValueType.DECIMAL, unit_code="MAD"
        )
        binding = self.Binding(
            binding_id=self.uid(30), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.uid(31),
            source_role=self.Role.DECLARATION,
            contribution_input_id=self.uid(32),
            contribution_input_value_id=self.uid(33),
            source_value="120", unit_code="MAD",
        )
        prop = self.Snapshot(
            self.uid(31), definition, ValueState.DECLARED, "120",
            self.Provenance.CONTRIBUTION_INPUT, (binding,),
        )
        version = self.publish(**self.publish_args(properties=(prop,)))
        self.assertEqual(version.properties[0].source_bindings[0].contribution_input_value_id, self.uid(33))
        with self.assertRaises(CommandError):
            self.Snapshot(
                self.uid(31), definition, ValueState.DECLARED, "121",
                self.Provenance.CONTRIBUTION_INPUT, (binding,),
            )

    def test_measured_fact_requires_exact_current_measurement_and_matching_unit(self):
        from tools.command_layer.participant_matching import ValueState
        definition = self.Definition("hours", self.ValueType.DECIMAL, unit_code="HOUR")
        binding = self.Binding(
            binding_id=self.uid(40), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.uid(41),
            source_role=self.Role.MEASURED_FACT,
            contribution_input_id=self.uid(42), measurement_record_id=self.uid(43),
            method_version_id=self.uid(46), source_value="8", unit_code="HOUR",
            source_status="CURRENT",
        )
        prop = self.Snapshot(
            self.uid(41), definition, ValueState.DECLARED, "8",
            self.Provenance.CONTRIBUTION_INPUT, (binding,),
        )
        self.publish(**self.publish_args(properties=(prop,)))
        with self.assertRaises(CommandError):
            self.Binding(
                binding_id=self.uid(44), project_id=self.project,
                project_participant_id=self.participant,
                property_definition_version_id=self.uid(41),
                source_role=self.Role.MEASURED_FACT,
                contribution_input_id=self.uid(42), measurement_record_id=self.uid(45),
                method_version_id=self.uid(47), source_value="8", unit_code="HOUR",
                source_status="SUPERSEDED",
            )

    def test_measured_fact_requires_exact_method_version_pin(self):
        with self.assertRaises(CommandError):
            self.Binding(
                binding_id=self.uid(48), project_id=self.project,
                project_participant_id=self.participant,
                property_definition_version_id=self.uid(49),
                source_role=self.Role.MEASURED_FACT,
                contribution_input_id=self.uid(50), measurement_record_id=self.uid(51),
                source_value="8", unit_code="HOUR", source_status="CURRENT",
            )

    def test_source_binding_cannot_cross_project_or_participant(self):
        from tools.command_layer.participant_matching import ValueState
        definition = self.Definition("years", self.ValueType.INTEGER)
        binding = self.Binding(
            binding_id=self.uid(50), project_id=self.project,
            project_participant_id=self.uid(51),
            property_definition_version_id=self.uid(52),
            source_role=self.Role.DECLARATION,
            contribution_input_id=self.uid(53),
            contribution_input_value_id=self.uid(54), source_value=10,
        )
        prop = self.Snapshot(
            self.uid(52), definition, ValueState.DECLARED, 10,
            self.Provenance.CONTRIBUTION_INPUT, (binding,),
        )
        with self.assertRaises(CommandError):
            self.publish(**self.publish_args(properties=(prop,)))

    def test_single_property_rejects_multiple_value_sources(self):
        from tools.command_layer.participant_matching import ValueState
        definition = self.Definition("years", self.ValueType.INTEGER)
        bindings = tuple(self.Binding(
            binding_id=self.uid(n), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.uid(60),
            source_role=self.Role.DECLARATION,
            contribution_input_id=self.uid(n + 1),
            contribution_input_value_id=self.uid(n + 2), source_value=10,
        ) for n in (61, 64))
        with self.assertRaises(CommandError):
            self.Snapshot(
                self.uid(60), definition, ValueState.DECLARED, 10,
                self.Provenance.CONTRIBUTION_INPUT, bindings,
            )

    def test_collection_source_values_are_a_set_and_must_match_snapshot(self):
        from tools.command_layer.participant_matching import ValueState
        definition = self.Definition(
            "languages", self.ValueType.ENUM, self.Cardinality.COLLECTION,
            enum_values=frozenset({"FR", "EN", "ES"}),
        )
        bindings = tuple(self.Binding(
            binding_id=self.uid(n), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.uid(70),
            source_role=self.Role.DECLARATION,
            contribution_input_id=self.uid(n + 1),
            contribution_input_value_id=self.uid(n + 2), source_value=value,
        ) for n, value in ((71, "FR"), (74, "EN")))
        prop = self.Snapshot(
            self.uid(70), definition, ValueState.DECLARED, ("EN", "FR"),
            self.Provenance.CONTRIBUTION_INPUT, bindings,
        )
        version = self.publish(**self.publish_args(properties=(prop,)))
        self.assertEqual(version.properties[0].value, ("EN", "FR"))
        duplicate = (bindings[0], self.Binding(
            binding_id=self.uid(77), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.uid(70),
            source_role=self.Role.DECLARATION,
            contribution_input_id=self.uid(78),
            contribution_input_value_id=self.uid(79), source_value="FR",
        ))
        with self.assertRaises(CommandError):
            self.Snapshot(
                self.uid(70), definition, ValueState.DECLARED, ("FR",),
                self.Provenance.CONTRIBUTION_INPUT, duplicate,
            )

    def test_supporting_record_is_provenance_only_and_can_accompany_direct_value(self):
        from tools.command_layer.participant_matching import ValueState
        definition = self.Definition("license_class", self.ValueType.STRING)
        supporting = self.Binding(
            binding_id=self.uid(80), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.uid(81),
            source_role=self.Role.SUPPORTING_RECORD,
            contribution_input_id=self.uid(82),
        )
        prop = self.Snapshot(
            self.uid(81), definition, ValueState.DECLARED, "C",
            self.Provenance.DIRECT_DECLARATION, (supporting,),
        )
        self.publish(**self.publish_args(properties=(prop,)))
        with self.assertRaises(CommandError):
            self.Binding(
                binding_id=self.uid(83), project_id=self.project,
                project_participant_id=self.participant,
                property_definition_version_id=self.uid(81),
                source_role=self.Role.SUPPORTING_RECORD,
                contribution_input_id=self.uid(84), source_value="C",
            )

