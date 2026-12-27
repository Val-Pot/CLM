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
        # The project scope and creator are real references. RequirementVersion,
        # CandidateProfileVersion and RoleTemplateVersion remain opaque pins.
        referenced_tables = {row[2] for row in foreign_keys}
        self.assertEqual(referenced_tables, {"projects", "users"})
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
            completed_at TEXT, cancelled_at TEXT)""")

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


if __name__ == "__main__":
    unittest.main()
