"""Runtime contract tests for persisted Participant Matching Session lifecycle."""

import json
import sqlite3
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext
from tools.command_layer.sqlite_domain_repositories import SQLiteCandidateProfileRepository
from tools.command_layer.sqlite_domain_repositories import SQLiteMatchingSessionRepository
from tools.command_layer.sqlite_domain_repositories import SQLiteReadRepositoryBundle


ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-28T08:00:00.000000Z"
LATER = "2026-12-28T08:01:00.000000Z"


def uid(number: int) -> bytes:
    raw = bytearray(number.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class Uow:
    active = True

    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, parameters=()):
        return self.connection.execute(sql, parameters)

    def executemany(self, sql, parameters):
        return self.connection.executemany(sql, parameters)


class ReadSession:
    active = True

    def __init__(self, connection):
        self.connection = connection

    def fetch_one(self, sql, parameters=()):
        return self.connection.execute(sql, parameters).fetchone()

    def fetch_all(self, sql, parameters=()):
        return self.connection.execute(sql, parameters).fetchall()

    def close(self):
        self.active = False


class MatchingSessionPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        self.db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))

        self.project, self.workspace = uid(1), uid(2)
        self.owner, self.publisher = uid(3), uid(4)
        self.participant = uid(5)
        self.profile_id = uid(6)
        self.input_id = uid(7)
        self.value_id = uid(8)
        self.measurement_id = uid(9)
        self.role_template_id = uid(10)
        self.role_version_id = uid(11)
        self.requirement_set_id = uid(12)
        self.requirement_version_id = uid(13)

        self.db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            [(self.owner, NOW), (self.publisher, NOW)],
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Matching test", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Matching test", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (self.participant, self.project, self.owner, NOW),
        )

        profiles = SQLiteCandidateProfileRepository(Uow(self.db))
        profiles.create_profile(
            actor=ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant,
            candidate_profile_id=self.profile_id, created_at=NOW,
        )
        profiles.confirm_ownership(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id,
            ownership_confirmation_id=uid(14), confirmed_at=NOW,
        )
        self.db.commit()

        # This suite isolates Matching invalidation triggers. The referenced
        # property catalogue is outside this suite's subject, so the binding
        # insert guard and FK checks are disabled only for fixture construction.
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute("DROP TRIGGER trg_candidate_profile_source_bindings_insert_guard")

        self.db.execute(
            """INSERT INTO role_templates
               (role_template_id,role_template_code,display_name,lifecycle_status,created_by_user_id,created_at)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (self.role_template_id, "MATCHING_TEST", "Matching test", self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO role_template_versions
               (role_template_version_id,role_template_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,NULL,'DRAFT',?,?)""",
            (self.role_version_id, self.role_template_id, self.owner, NOW),
        )
        self.db.execute(
            """UPDATE role_template_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Matching persistence test'
                WHERE role_template_version_id=?""",
            (self.publisher, NOW, self.role_version_id),
        )
        self.db.execute(
            """INSERT INTO project_requirement_sets
               (project_requirement_set_id,project_id,role_template_id,lifecycle_status,created_by_user_id,created_at)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (self.requirement_set_id, self.project, self.role_template_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO requirement_versions
               (requirement_version_id,project_id,project_requirement_set_id,role_template_id,
                role_template_version_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
            (self.requirement_version_id, self.project, self.requirement_set_id,
             self.role_template_id, self.role_version_id, self.owner, NOW),
        )
        self.db.execute(
            """UPDATE requirement_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Matching persistence test'
                WHERE requirement_version_id=?""",
            (self.publisher, NOW, self.requirement_version_id),
        )
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,contribution_type_id,
                input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,?,NULL,?,?,?,?)""",
            (self.input_id, self.project, self.participant, uid(15), "DECLARATION",
             "Initial source", NOW, self.owner, "SUBMITTED", "{}"),
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def create_profile_version(self, version_id, version_no, source_role=None):
        self.db.execute(
            """INSERT INTO candidate_profile_versions
               (candidate_profile_version_id,project_id,candidate_profile_id,project_participant_id,
                owner_user_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
            (version_id, self.project, self.profile_id, self.participant,
             self.owner, self.owner, NOW),
        )
        if source_role == "SUPPORTING_RECORD":
            self.db.execute(
                """INSERT INTO candidate_profile_source_bindings
                   (candidate_profile_source_binding_id,project_id,candidate_profile_version_id,
                    project_participant_id,property_definition_version_id,source_role,
                    contribution_input_id,created_by_user_id,created_at)
                   VALUES(?,?,?,?,?,'SUPPORTING_RECORD',?,?,?)""",
                (uid(100 + version_no), self.project, version_id, self.participant,
                 uid(200 + version_no), self.input_id, self.owner, NOW),
            )
        elif source_role == "DECLARATION":
            self.db.execute(
                """INSERT INTO candidate_profile_source_bindings
                   (candidate_profile_source_binding_id,project_id,candidate_profile_version_id,
                    project_participant_id,property_definition_version_id,source_role,
                    contribution_input_id,contribution_input_value_id,created_by_user_id,created_at)
                   VALUES(?,?,?,?,?,'DECLARATION',?,?,?,?)""",
                (uid(100 + version_no), self.project, version_id, self.participant,
                 uid(200 + version_no), self.input_id, self.value_id, self.owner, NOW),
            )
        elif source_role == "MEASURED_FACT":
            self.db.execute(
                """INSERT INTO candidate_profile_source_bindings
                   (candidate_profile_source_binding_id,project_id,candidate_profile_version_id,
                    project_participant_id,property_definition_version_id,source_role,
                    contribution_input_id,measurement_record_id,method_version_id,created_by_user_id,created_at)
                   VALUES(?,?,?,?,?,'MEASURED_FACT',?,?,?,?,?)""",
                (uid(100 + version_no), self.project, version_id, self.participant,
                 uid(200 + version_no), self.input_id, self.measurement_id, uid(16), self.owner, NOW),
            )
        self.db.execute(
            """UPDATE candidate_profile_versions
                  SET version_no=?,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Matching persistence test'
                WHERE candidate_profile_version_id=?""",
            (version_no, self.owner, NOW, version_id),
        )
        self.db.commit()

    def create_session(self, session_id, candidate_version_id, supersedes=None):
        self.db.execute(
            """INSERT INTO matching_sessions
               (matching_session_id,project_id,requirements_version_id,candidate_profile_version_id,
                role_template_version_id,status,created_by_user_id,created_at,updated_at,supersedes_session_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,?,?,?)""",
            (session_id, self.project, self.requirement_version_id, candidate_version_id,
             self.role_version_id, self.owner, NOW, NOW, supersedes),
        )
        self.db.commit()

    def session(self, session_id):
        return self.db.execute(
            "SELECT status,stale_source_type,stale_source_id FROM matching_sessions WHERE matching_session_id=?",
            (session_id,),
        ).fetchone()

    def event_rows(self, session_id):
        return self.db.execute(
            """SELECT event_type,source_type,source_id,created_at
                 FROM matching_session_events WHERE matching_session_id=?
                ORDER BY sequence_no""",
            (session_id,),
        ).fetchall()

    def create_evaluation_fixture(
        self, *, value_type="STRING", unit_code=None, candidate_value="A",
        accepted_values=None, evidence_policy="NONE", source_value=None,
        applicability="APPLICABLE", verification_result=None,
        supporting_record=False, attach_evidence=False,
        additional_supporting_input=False, create_session=True,
        measured_source_value=None,
    ):
        property_id, property_version_id = uid(70), uid(71)
        requirement_version_id, requirement_item_id = uid(72), uid(73)
        candidate_version_id, session_id = uid(74), uid(75)
        self.db.execute(
            """INSERT INTO property_definitions
               (property_definition_id,scope,owner_project_id,property_code,lifecycle_status,
                created_by_user_id,created_at)
               VALUES(?,'PROJECT',?,?,'ACTIVE',?,?)""",
            (property_id, self.project, "matching_test_property", self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO property_definition_versions
               (property_definition_version_id,property_definition_id,version_no,status,
                display_name,description,semantic_meaning,value_type,cardinality,unit_code,
                enum_values_json,allow_empty_collection,candidate_declaration_allowed,
                input_value_allowed,created_by_user_id,created_at)
               VALUES(?,?,NULL,'DRAFT','Test property','Test description','Test semantic meaning',
                      ?, 'SINGLE',?,'[]',0,1,1,?,?)""",
            (property_version_id, property_id, value_type, unit_code, self.owner, NOW),
        )
        self.db.execute(
            """UPDATE property_definition_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Matching evaluation test'
                WHERE property_definition_version_id=?""",
            (self.owner, NOW, property_version_id),
        )
        self.db.execute(
            """INSERT INTO requirement_versions
               (requirement_version_id,project_id,project_requirement_set_id,role_template_id,
                role_template_version_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
            (requirement_version_id, self.project, self.requirement_set_id,
             self.role_template_id, self.role_version_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO requirement_items
               (requirement_item_id,project_id,requirement_version_id,property_definition_version_id,
                requirement_level,comparison_operator,accepted_value_json,evidence_policy,
                negotiable,applicability_state,source_marker)
               VALUES(?,?,?,?,'MANDATORY','EXACT',?,?,0,?,'PROJECT_ADDITION')""",
            (requirement_item_id, self.project, requirement_version_id, property_version_id,
             json.dumps(accepted_values if accepted_values is not None else [candidate_value]),
             evidence_policy, applicability),
        )
        self.db.execute(
            """UPDATE requirement_versions
                  SET version_no=2,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Matching evaluation test'
                WHERE requirement_version_id=?""",
            (self.owner, NOW, requirement_version_id),
        )
        self.db.execute(
            """INSERT INTO candidate_profile_versions
               (candidate_profile_version_id,project_id,candidate_profile_id,project_participant_id,
                owner_user_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
            (candidate_version_id, self.project, self.profile_id, self.participant,
             self.owner, self.owner, NOW),
        )
        provenance = "CONTRIBUTION_INPUT" if source_value is not None or measured_source_value is not None else "DIRECT_DECLARATION"
        stored_value = candidate_value if source_value is None else candidate_value
        self.db.execute(
            """INSERT INTO candidate_profile_values
               (project_id,candidate_profile_version_id,property_definition_version_id,
                value_state,value_json,provenance)
               VALUES(?,?,?,'DECLARED',?,?)""",
            (self.project, candidate_version_id, property_version_id,
             json.dumps(stored_value, ensure_ascii=False, separators=(",", ":")), provenance),
        )
        if source_value is not None:
            input_value_id = uid(76)
            self.db.execute(
                """INSERT INTO contribution_input_values
                   (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
                   VALUES(?,?,?,?,'EFFORT',NULL)""",
                (input_value_id, self.input_id, source_value, unit_code),
            )
            self.db.execute(
                """INSERT INTO candidate_profile_source_bindings
                   (candidate_profile_source_binding_id,project_id,candidate_profile_version_id,
                    project_participant_id,property_definition_version_id,source_role,
                    contribution_input_id,contribution_input_value_id,created_by_user_id,created_at)
                   VALUES(?,?,?,?,?,'DECLARATION',?,?,?,?)""",
                (uid(77), self.project, candidate_version_id, self.participant,
                 property_version_id, self.input_id, input_value_id, self.owner, NOW),
            )
        elif measured_source_value is not None:
            method_version_id = uid(16)
            self.db.execute(
                """INSERT INTO measurement_records
                   (measurement_record_id,project_id,contribution_input_id,method_version_id,
                    measured_value,unit,measured_at,recorded_at,status,created_by_user_id)
                   VALUES(?,?,?,?,?,?,?,?,'CURRENT',?)""",
                (self.measurement_id, self.project, self.input_id, method_version_id,
                 measured_source_value, unit_code, NOW, NOW, self.owner),
            )
            self.db.execute(
                """INSERT INTO candidate_profile_source_bindings
                   (candidate_profile_source_binding_id,project_id,candidate_profile_version_id,
                    project_participant_id,property_definition_version_id,source_role,
                    contribution_input_id,measurement_record_id,method_version_id,
                    created_by_user_id,created_at)
                   VALUES(?,?,?,?,?,'MEASURED_FACT',?,?,?,?,?)""",
                (uid(77), self.project, candidate_version_id, self.participant,
                 property_version_id, self.input_id, self.measurement_id,
                 method_version_id, self.owner, NOW),
            )
        if supporting_record:
            supporting_inputs = [self.input_id]
            if additional_supporting_input:
                second_input_id = uid(87)
                self.db.execute(
                    """INSERT INTO contribution_inputs
                       (contribution_input_id,project_id,project_participant_id,contribution_type_id,
                        input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
                       VALUES(?,?,?,?,?,?,NULL,?,?,?,?)""",
                    (second_input_id, self.project, self.participant, uid(90), "DECLARATION",
                     "Second supporting source", NOW, self.owner, "SUBMITTED", "{}"),
                )
                supporting_inputs.append(second_input_id)
            for index, input_id in enumerate(supporting_inputs):
                self.db.execute(
                    """INSERT INTO candidate_profile_source_bindings
                       (candidate_profile_source_binding_id,project_id,candidate_profile_version_id,
                        project_participant_id,property_definition_version_id,source_role,
                        contribution_input_id,created_by_user_id,created_at)
                       VALUES(?,?,?,?,?,'SUPPORTING_RECORD',?,?,?)""",
                    (uid(82 + index), self.project, candidate_version_id, self.participant,
                     property_version_id, input_id, self.owner, NOW),
                )
        if attach_evidence:
            evidence_id = uid(83)
            self.db.execute(
                """INSERT INTO evidence
                   (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                    uri_or_storage_key,created_at)
                   VALUES(?,?,?,'DOCUMENT','TEST','matching-test-evidence',?)""",
                (evidence_id, self.project, self.owner, NOW),
            )
            self.db.execute(
                """INSERT INTO contribution_input_evidence
                   (contribution_input_evidence_id,project_id,contribution_input_id,evidence_id)
                   VALUES(?,?,?,?)""",
                (uid(84), self.project, self.input_id, evidence_id),
            )
        self.db.execute(
            """UPDATE candidate_profile_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Matching evaluation test'
                WHERE candidate_profile_version_id=?""",
            (self.owner, NOW, candidate_version_id),
        )
        if verification_result is not None:
            self.db.execute(
                """INSERT INTO verification_records
                   (verification_record_id,contribution_input_id,result,record_status,
                    verified_by_participant_id,verified_by_user_id,verified_at,comment)
                   VALUES(?,?,?,'CURRENT',?,?,?,'matching evaluation fixture')""",
                (uid(78), self.input_id, verification_result, self.participant, self.owner, NOW),
            )
        if create_session:
            self.db.execute(
                """INSERT INTO matching_sessions
                   (matching_session_id,project_id,requirements_version_id,candidate_profile_version_id,
                    role_template_version_id,status,created_by_user_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,'ACTIVE',?,?,?)""",
                (session_id, self.project, requirement_version_id, candidate_version_id,
                 self.role_version_id, self.owner, NOW, NOW),
            )
        self.db.commit()
        return session_id, property_version_id

    def test_typed_evaluation_uses_pinned_versions_and_appends_snapshot_and_event(self):
        session_id, _ = self.create_evaluation_fixture(candidate_value="B", accepted_values=["A"])
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        result = repository.evaluate_and_append_snapshot(
            project_id=self.project, session_id=session_id, evaluation_id=uid(78),
            evaluated_by_user_id=self.owner, evaluated_at=LATER,
        )
        self.assertEqual(result["evaluation_no"], 1)
        self.assertFalse(result["eligible"])
        self.assertEqual(result["properties"][0]["status"], "MISMATCH")
        snapshots = repository.list_session_evaluations(self.project, session_id)
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(json.loads(snapshots[0][2])["properties"][0]["property_code"],
                         "matching_test_property")
        events = repository.list_session_events(self.project, session_id)
        self.assertEqual([row[1] for row in events], ["CREATED", "EVALUATED"])

        read = SQLiteReadRepositoryBundle(ReadSession(self.db)).matching_sessions
        projected = read.get_session(self.project, session_id)
        self.assertEqual(projected["status"], "ACTIVE")
        self.assertIsNone(projected["supersedes_session_id"])
        self.assertEqual(
            [row[1] for row in read.list_session_events(self.project, session_id)],
            ["CREATED", "EVALUATED"],
        )
        projected_evaluations = read.list_session_evaluations(self.project, session_id)
        self.assertEqual(len(projected_evaluations), 1)
        self.assertEqual(projected_evaluations[0][1], 1)

    def test_typed_evaluation_rejects_candidate_snapshot_that_differs_from_exact_bound_input_value(self):
        session_id, _ = self.create_evaluation_fixture(
            value_type="DECIMAL", unit_code="MIN", candidate_value="45",
            accepted_values=["45"], source_value="30",
        )
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        with self.assertRaisesRegex(Exception, "CandidateProfile value differs from its exact source"):
            repository.evaluate_and_append_snapshot(
                project_id=self.project, session_id=session_id, evaluation_id=uid(79),
                evaluated_by_user_id=self.owner, evaluated_at=LATER,
            )
        self.assertEqual(repository.list_session_evaluations(self.project, session_id), ())
        self.assertEqual([row[1] for row in repository.list_session_events(self.project, session_id)],
                         ["CREATED"])

    def test_typed_evaluation_resolves_exact_input_value_and_current_verification(self):
        session_id, _ = self.create_evaluation_fixture(
            value_type="DECIMAL", unit_code="MIN", candidate_value="30",
            accepted_values=["30"], evidence_policy="VERIFIED_INPUT",
            source_value="30", verification_result="VERIFIED",
        )
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        result = repository.evaluate_and_append_snapshot(
            project_id=self.project, session_id=session_id, evaluation_id=uid(81),
            evaluated_by_user_id=self.owner, evaluated_at=LATER,
        )
        self.assertTrue(result["eligible"])
        self.assertEqual(result["properties"][0]["status"], "MATCH")
        self.assertEqual(result["properties"][0]["evidence_state"], "VERIFIED")

    def test_attached_evidence_policy_requires_a_bound_supporting_record(self):
        session_id, _ = self.create_evaluation_fixture(
            candidate_value="A", accepted_values=["A"], evidence_policy="ATTACHED",
            attach_evidence=True,
        )
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        result = repository.evaluate_and_append_snapshot(
            project_id=self.project, session_id=session_id, evaluation_id=uid(85),
            evaluated_by_user_id=self.owner, evaluated_at=LATER,
        )
        self.assertEqual(result["properties"][0]["status"], "UNVERIFIED")

    def test_attached_evidence_policy_uses_bound_supporting_record_attachment(self):
        session_id, _ = self.create_evaluation_fixture(
            candidate_value="A", accepted_values=["A"], evidence_policy="ATTACHED",
            supporting_record=True, attach_evidence=True,
        )
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        result = repository.evaluate_and_append_snapshot(
            project_id=self.project, session_id=session_id, evaluation_id=uid(86),
            evaluated_by_user_id=self.owner, evaluated_at=LATER,
        )
        self.assertEqual(result["properties"][0]["status"], "MATCH")
        self.assertEqual(result["properties"][0]["evidence_state"], "SUBMITTED")

    def test_attached_evidence_policy_accepts_one_of_multiple_supporting_records(self):
        session_id, _ = self.create_evaluation_fixture(
            candidate_value="A", accepted_values=["A"], evidence_policy="ATTACHED",
            supporting_record=True, attach_evidence=True, additional_supporting_input=True,
        )
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        result = repository.evaluate_and_append_snapshot(
            project_id=self.project, session_id=session_id, evaluation_id=uid(89),
            evaluated_by_user_id=self.owner, evaluated_at=LATER,
        )
        self.assertEqual(result["properties"][0]["status"], "MATCH")
        self.assertEqual(result["properties"][0]["evidence_state"], "SUBMITTED")

    def test_not_applicable_requirement_is_recorded_without_becoming_a_match(self):
        session_id, _ = self.create_evaluation_fixture(
            candidate_value="A", accepted_values=["A"], applicability="NOT_APPLICABLE",
        )
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        result = repository.evaluate_and_append_snapshot(
            project_id=self.project, session_id=session_id, evaluation_id=uid(80),
            evaluated_by_user_id=self.owner, evaluated_at=LATER,
        )
        self.assertEqual(result["properties"][0]["status"], "NOT_APPLICABLE")
        self.assertTrue(result["eligible"])

    def test_input_noop_update_preserves_session_and_real_change_invalidates_atomically(self):
        version = uid(30)
        self.create_profile_version(version, 1, "SUPPORTING_RECORD")
        session = uid(31)
        self.create_session(session, version)

        self.db.execute("UPDATE contribution_inputs SET description=description WHERE contribution_input_id=?",
                        (self.input_id,))
        self.assertEqual(self.session(session)[0], "ACTIVE")
        self.assertEqual(len(self.event_rows(session)), 1)

        self.db.execute("UPDATE contribution_inputs SET description='Changed source' WHERE contribution_input_id=?",
                        (self.input_id,))
        self.assertEqual(self.session(session), ("STALE", "CONTRIBUTION_INPUT", self.input_id))
        events = self.event_rows(session)
        self.assertEqual([row[0] for row in events], ["CREATED", "SOURCE_INVALIDATED"])
        self.assertEqual(events[1][1:3], ("CONTRIBUTION_INPUT", self.input_id))
        self.assertEqual(len(events[1][3]), 27)

    def test_input_value_noop_update_does_not_invalidate_but_value_change_does(self):
        self.db.execute(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
               VALUES(?,?,?,'MIN','EFFORT',NULL)""",
            (self.value_id, self.input_id, "30"),
        )
        version = uid(32)
        self.create_profile_version(version, 1, "DECLARATION")
        session = uid(33)
        self.create_session(session, version)

        self.db.execute("UPDATE contribution_input_values SET value=value WHERE contribution_input_value_id=?",
                        (self.value_id,))
        self.assertEqual(self.session(session)[0], "ACTIVE")
        self.db.execute("UPDATE contribution_input_values SET value='45' WHERE contribution_input_value_id=?",
                        (self.value_id,))
        self.assertEqual(self.session(session), ("STALE", "CONTRIBUTION_INPUT_VALUE", self.value_id))

    def test_measurement_noop_update_does_not_invalidate_but_value_change_does(self):
        self.db.execute(
            """INSERT INTO measurement_records
               (measurement_record_id,project_id,contribution_input_id,method_version_id,measured_value,
                unit,measured_at,recorded_at,status,created_by_user_id)
               VALUES(?,?,?,?,?,'HOUR',?,?,'CURRENT',?)""",
            (self.measurement_id, self.project, self.input_id, uid(16), "8", NOW, NOW, self.owner),
        )
        version = uid(34)
        self.create_profile_version(version, 1, "MEASURED_FACT")
        session = uid(35)
        self.create_session(session, version)

        self.db.execute("UPDATE measurement_records SET measured_value=measured_value WHERE measurement_record_id=?",
                        (self.measurement_id,))
        self.assertEqual(self.session(session)[0], "ACTIVE")
        self.db.execute("UPDATE measurement_records SET measured_value='9' WHERE measurement_record_id=?",
                        (self.measurement_id,))
        self.assertEqual(self.session(session), ("STALE", "MEASUREMENT_RECORD", self.measurement_id))

    def test_failed_source_mutation_rolls_back_session_and_event_changes(self):
        version = uid(36)
        self.create_profile_version(version, 1, "SUPPORTING_RECORD")
        session = uid(37)
        self.create_session(session, version)
        self.db.execute(
            """CREATE TEMP TRIGGER abort_matching_source_update
               AFTER UPDATE ON contribution_inputs
               BEGIN SELECT RAISE(ABORT,'forced source mutation failure'); END"""
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE contribution_inputs SET description='must roll back' WHERE contribution_input_id=?",
                (self.input_id,),
            )
        self.assertEqual(self.session(session)[0], "ACTIVE")
        self.assertEqual(len(self.event_rows(session)), 1)

    def test_successor_requires_new_profile_version_and_events_are_append_only(self):
        old_version, new_version = uid(38), uid(39)
        self.create_profile_version(old_version, 1, "SUPPORTING_RECORD")
        old_session = uid(40)
        self.create_session(old_session, old_version)
        self.db.execute("UPDATE contribution_inputs SET description='Changed' WHERE contribution_input_id=?",
                        (self.input_id,))
        self.assertEqual(self.session(old_session)[0], "STALE")

        self.create_profile_version(new_version, 2)
        successor = uid(41)
        self.create_session(successor, new_version, supersedes=old_session)
        self.assertEqual(self.session(successor)[0], "ACTIVE")
        self.assertEqual([row[0] for row in self.event_rows(successor)], ["CREATED", "SUPERSEDED"])
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE matching_session_events SET details_json='{}' WHERE matching_session_id=?",
                (successor,),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM matching_session_events WHERE matching_session_id=?",
                            (successor,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.create_session(uid(68), new_version, supersedes=old_session)

    def test_one_source_change_invalidates_all_and_only_bound_active_sessions(self):
        bound_one, bound_two, unbound = uid(69), uid(70), uid(71)
        self.create_profile_version(bound_one, 1, "SUPPORTING_RECORD")
        self.create_profile_version(bound_two, 2, "SUPPORTING_RECORD")
        self.create_profile_version(unbound, 3)
        session_one, session_two, session_unbound = uid(72), uid(73), uid(74)
        self.create_session(session_one, bound_one)
        self.create_session(session_two, bound_two)
        self.create_session(session_unbound, unbound)

        self.db.execute(
            "UPDATE contribution_inputs SET description='Fanout change' WHERE contribution_input_id=?",
            (self.input_id,),
        )
        self.assertEqual(self.session(session_one)[0], "STALE")
        self.assertEqual(self.session(session_two)[0], "STALE")
        self.assertEqual(self.session(session_unbound)[0], "ACTIVE")
        self.assertEqual([row[0] for row in self.event_rows(session_one)],
                         ["CREATED", "SOURCE_INVALIDATED"])
        self.assertEqual([row[0] for row in self.event_rows(session_two)],
                         ["CREATED", "SOURCE_INVALIDATED"])
        self.assertEqual([row[0] for row in self.event_rows(session_unbound)], ["CREATED"])

    def test_evaluation_snapshots_are_sequential_immutable_and_bound_to_live_session(self):
        version = uid(80)
        self.create_profile_version(version, 1, "SUPPORTING_RECORD")
        session = uid(81)
        self.create_session(session, version)
        result = '{"properties":[],"eligible":true,"contract_ready":false,"blocking_properties":[],"unresolved_contractual_properties":["rate"],"unresolved_mandatory_properties":[],"contractual_properties":["rate"]}'

        from tools.command_layer.sqlite_domain_repositories import SQLiteMatchingSessionRepository
        repository = SQLiteMatchingSessionRepository(Uow(self.db))
        result_payload = {
            "properties": [], "eligible": True, "contract_ready": False,
            "blocking_properties": [], "unresolved_contractual_properties": ["rate"],
            "unresolved_mandatory_properties": [], "contractual_properties": ["rate"],
        }
        self.assertEqual(
            repository.append_evaluation_snapshot(
                project_id=self.project, session_id=session, evaluation_id=uid(82),
                evaluated_by_user_id=self.owner, evaluated_at=LATER, result=result_payload,
            ),
            1,
        )
        rows = repository.list_session_evaluations(self.project, session)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], 1)
        self.assertEqual(json.loads(rows[0][2]), result_payload)
        self.assertEqual([row[0] for row in self.event_rows(session)], ["CREATED", "EVALUATED"])

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE matching_session_evaluations SET result_json=? WHERE matching_session_id=?",
                (result, session),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "DELETE FROM matching_session_evaluations WHERE matching_session_id=?",
                (session,),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO matching_session_evaluations
                   (matching_session_evaluation_id,project_id,matching_session_id,evaluation_no,
                    result_json,evaluated_by_user_id,evaluated_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (uid(83), self.project, session, 3, result, self.owner, LATER),
            )

        self.db.execute(
            "UPDATE contribution_inputs SET description='Invalidate after evaluation' WHERE contribution_input_id=?",
            (self.input_id,),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO matching_session_evaluations
                   (matching_session_evaluation_id,project_id,matching_session_id,evaluation_no,
                    result_json,evaluated_by_user_id,evaluated_at)
                   VALUES(?,?,?,?,?,?,?)""",
                (uid(84), self.project, session, 2, result, self.owner, LATER),
            )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM matching_session_evaluations WHERE matching_session_id=?",
                            (session,)).fetchone()[0],
            1,
        )

    def test_matching_session_rejects_unpublished_or_cross_project_version_pins(self):
        version = uid(42)
        self.create_profile_version(version, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO matching_sessions
                   (matching_session_id,project_id,requirements_version_id,candidate_profile_version_id,
                    role_template_version_id,status,created_by_user_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,'ACTIVE',?,?,?)""",
                (uid(43), self.project, uid(999), version, self.role_version_id,
                 self.owner, NOW, NOW),
            )


    def insert_evidence(self, evidence_id):
        self.db.execute(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,created_at)
               VALUES(?,?,?,'DOCUMENT','TEST','evidence-key',?)""",
            (evidence_id, self.project, self.owner, NOW),
        )

    def test_input_evidence_attachment_and_removal_invalidate_sessions(self):
        version = uid(44)
        self.create_profile_version(version, 1, "SUPPORTING_RECORD")
        first_session, first_evidence = uid(45), uid(46)
        self.create_session(first_session, version)
        self.insert_evidence(first_evidence)
        attachment = uid(47)
        self.db.execute(
            """INSERT INTO contribution_input_evidence
               (contribution_input_evidence_id,project_id,contribution_input_id,evidence_id)
               VALUES(?,?,?,?)""",
            (attachment, self.project, self.input_id, first_evidence),
        )
        self.assertEqual(self.session(first_session), ("STALE", "EVIDENCE_ATTACHMENT", first_evidence))

        second_session, second_evidence = uid(48), uid(49)
        self.create_session(second_session, version)
        self.insert_evidence(second_evidence)
        second_attachment = uid(50)
        self.db.execute(
            """INSERT INTO contribution_input_evidence
               (contribution_input_evidence_id,project_id,contribution_input_id,evidence_id)
               VALUES(?,?,?,?)""",
            (second_attachment, self.project, self.input_id, second_evidence),
        )
        self.assertEqual(self.session(second_session)[0], "STALE")

    def test_measurement_evidence_attachment_invalidates_measurement_bound_session(self):
        self.db.execute(
            """INSERT INTO measurement_records
               (measurement_record_id,project_id,contribution_input_id,method_version_id,measured_value,
                unit,measured_at,recorded_at,status,created_by_user_id)
               VALUES(?,?,?,?,?,'HOUR',?,?,'CURRENT',?)""",
            (self.measurement_id, self.project, self.input_id, uid(16), "8", NOW, NOW, self.owner),
        )
        version = uid(51)
        self.create_profile_version(version, 1, "MEASURED_FACT")
        session, evidence_id = uid(52), uid(53)
        self.create_session(session, version)
        self.insert_evidence(evidence_id)
        self.db.execute(
            """INSERT INTO measurement_evidence
               (measurement_evidence_id,project_id,measurement_record_id,evidence_id)
               VALUES(?,?,?,?)""",
            (uid(54), self.project, self.measurement_id, evidence_id),
        )
        self.assertEqual(self.session(session), ("STALE", "EVIDENCE_ATTACHMENT", evidence_id))

    def test_input_evidence_attachment_update_invalidates_bound_session(self):
        version = uid(80)
        self.create_profile_version(version, 1, "SUPPORTING_RECORD")
        old_evidence, new_evidence = uid(81), uid(82)
        self.insert_evidence(old_evidence)
        self.insert_evidence(new_evidence)
        attachment_id, session = uid(83), uid(84)
        self.db.execute(
            """INSERT INTO contribution_input_evidence
               (contribution_input_evidence_id,project_id,contribution_input_id,evidence_id)
               VALUES(?,?,?,?)""",
            (attachment_id, self.project, self.input_id, old_evidence),
        )
        self.create_session(session, version)

        self.db.execute(
            "UPDATE contribution_input_evidence SET evidence_id=? WHERE contribution_input_evidence_id=?",
            (new_evidence, attachment_id),
        )

        self.assertEqual(
            self.session(session),
            ("STALE", "EVIDENCE_ATTACHMENT", old_evidence),
        )

    def test_measurement_evidence_attachment_update_invalidates_bound_session(self):
        measurement_id = self.measurement_id
        self.db.execute(
            """INSERT INTO measurement_records
               (measurement_record_id,project_id,contribution_input_id,method_version_id,measured_value,
                unit,measured_at,recorded_at,status,created_by_user_id)
               VALUES(?,?,?,?,?,'HOUR',?,?,'CURRENT',?)""",
            (measurement_id, self.project, self.input_id, uid(16), "8", NOW, NOW, self.owner),
        )
        version = uid(86)
        self.create_profile_version(version, 1, "MEASURED_FACT")
        old_evidence, new_evidence = uid(87), uid(88)
        self.insert_evidence(old_evidence)
        self.insert_evidence(new_evidence)
        attachment_id, session = uid(89), uid(90)
        self.db.execute(
            """INSERT INTO measurement_evidence
               (measurement_evidence_id,project_id,measurement_record_id,evidence_id)
               VALUES(?,?,?,?)""",
            (attachment_id, self.project, measurement_id, old_evidence),
        )
        self.create_session(session, version)

        self.db.execute(
            "UPDATE measurement_evidence SET evidence_id=? WHERE measurement_evidence_id=?",
            (new_evidence, attachment_id),
        )

        self.assertEqual(
            self.session(session),
            ("STALE", "EVIDENCE_ATTACHMENT", old_evidence),
        )

    def test_verification_noop_is_ignored_but_current_fact_change_invalidates(self):
        self.db.execute(
            """INSERT INTO verification_records
               (verification_record_id,contribution_input_id,result,record_status,
                verified_by_participant_id,verified_by_user_id,verified_at,comment)
               VALUES(?,?,'VERIFIED','CURRENT',?,?,?,'initial')""",
            (uid(55), self.input_id, self.participant, self.owner, NOW),
        )
        version = uid(56)
        self.create_profile_version(version, 1, "SUPPORTING_RECORD")
        session = uid(57)
        self.create_session(session, version)
        # Verification history is immutable: a no-op payload UPDATE is rejected.
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE verification_records SET comment=comment WHERE verification_record_id=?",
                            (uid(55),))
        self.assertEqual(self.session(session)[0], "ACTIVE")
        # The only permitted mutation is closing the current fact as SUPERSEDED.
        self.db.execute("UPDATE verification_records SET record_status='SUPERSEDED' WHERE verification_record_id=?",
                        (uid(55),))
        self.assertEqual(self.session(session), ("STALE", "VERIFICATION_RECORD", uid(55)))


    def test_session_lifecycle_graph_rejects_reactivation_and_illegal_status_changes(self):
        version = uid(60)
        self.create_profile_version(version, 1)
        session = uid(61)
        self.create_session(session, version)

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """UPDATE matching_sessions
                      SET status='BLOCKED_EVIDENCE',updated_at=?
                    WHERE matching_session_id=?""",
                (LATER, session),
            )
        self.db.execute(
            """UPDATE matching_sessions
                  SET status='STALE',stale_source_type='CONTRIBUTION_INPUT',
                      stale_source_id=?,updated_at=?
                WHERE matching_session_id=?""",
            (self.input_id, LATER, session),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """UPDATE matching_sessions
                      SET status='ACTIVE',stale_source_type=NULL,stale_source_id=NULL,
                          updated_at='2026-12-28T08:02:00.000000Z'
                    WHERE matching_session_id=?""",
                (session,),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """UPDATE matching_sessions SET stale_source_id=?
                    WHERE matching_session_id=?""",
                (uid(62), session),
            )
        self.assertEqual(self.session(session), ("STALE", "CONTRIBUTION_INPUT", self.input_id))

    def test_successor_link_is_immutable_and_timestamp_is_monotonic(self):
        version = uid(63)
        self.create_profile_version(version, 1)
        prior = uid(64)
        self.create_session(prior, version)
        self.db.execute(
            """UPDATE matching_sessions
                  SET status='COMPLETED',completed_at=?,updated_at=?
                WHERE matching_session_id=?""",
            (LATER, LATER, prior),
        )

        successor = uid(65)
        self.create_session(successor, version, supersedes=prior)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE matching_sessions SET supersedes_session_id=NULL WHERE matching_session_id=?",
                (successor,),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """UPDATE matching_sessions
                      SET updated_at='2026-12-28T07:59:00.000000Z'
                    WHERE matching_session_id=?""",
                (successor,),
            )

    def test_matching_session_rejects_noncanonical_lifecycle_timestamps(self):
        version = uid(66)
        self.create_profile_version(version, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO matching_sessions
                   (matching_session_id,project_id,requirements_version_id,candidate_profile_version_id,
                    role_template_version_id,status,created_by_user_id,created_at,updated_at)
                   VALUES(?,?,?,?,?,'ACTIVE',?,?,?)""",
                (uid(67), self.project, self.requirement_version_id, version,
                 self.role_version_id, self.owner, "not-a-timestamp", NOW),
            )


    def test_application_service_pins_published_versions_and_persists_session_history(self):
        from tools.command_layer.matching_session_application import SQLiteMatchingSessionApplicationService

        self.create_evaluation_fixture(
            candidate_value="A", accepted_values=["A"], create_session=False,
        )
        service = SQLiteMatchingSessionApplicationService(
            Uow(self.db), authorize=lambda **kwargs: True,
        )
        session_id = uid(91)
        session = service.create_session(
            actor=ActorContext(self.owner), project_id=self.project,
            requirement_version_id=uid(72), candidate_profile_version_id=uid(74),
            session_id=session_id, created_at=LATER,
        )
        self.assertEqual(session.status.value, "ACTIVE")
        row = self.db.execute(
            """SELECT requirements_version_id,candidate_profile_version_id,
                      role_template_version_id,status
                 FROM matching_sessions WHERE matching_session_id=?""",
            (session_id,),
        ).fetchone()
        self.assertEqual(row, (uid(72), uid(74), self.role_version_id, "ACTIVE"))
        events = self.db.execute(
            """SELECT event_type FROM matching_session_events
                WHERE matching_session_id=? ORDER BY sequence_no""",
            (session_id,),
        ).fetchall()
        self.assertEqual([item[0] for item in events], ["CREATED", "STATUS_CHANGED"])
        self.db.commit()
        snapshot_bytes = self.db.serialize()
        self.db.close()
        self.db = sqlite3.connect(":memory:")
        self.db.deserialize(snapshot_bytes)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        self.assertEqual(
            self.db.execute(
                """SELECT requirements_version_id,candidate_profile_version_id,
                          role_template_version_id,status
                     FROM matching_sessions WHERE matching_session_id=?""",
                (session_id,),
            ).fetchone(),
            row,
        )
        self.assertEqual(
            [item[0] for item in self.db.execute(
                "SELECT event_type FROM matching_session_events WHERE matching_session_id=? ORDER BY sequence_no",
                (session_id,),
            ).fetchall()],
            ["CREATED", "STATUS_CHANGED"],
        )

    def test_application_service_only_counts_evidence_bound_as_supporting_record(self):
        from tools.command_layer.matching_session_application import SQLiteMatchingSessionApplicationService

        self.create_evaluation_fixture(
            candidate_value="A", accepted_values=["A"], evidence_policy="ATTACHED",
            attach_evidence=True, create_session=False,
        )
        service = SQLiteMatchingSessionApplicationService(
            Uow(self.db), authorize=lambda **kwargs: True,
        )
        session = service.create_session(
            actor=ActorContext(self.owner), project_id=self.project,
            requirement_version_id=uid(72), candidate_profile_version_id=uid(74),
            session_id=uid(92), created_at=LATER,
        )
        self.assertEqual(session.status.value, "BLOCKED_EVIDENCE")
        self.assertEqual(session.blocked_evidence_properties, ("matching_test_property",))

    def test_application_service_rejects_source_value_changed_after_profile_publication(self):
        from tools.command_layer.matching_session_application import SQLiteMatchingSessionApplicationService

        self.create_evaluation_fixture(
            value_type="DECIMAL", unit_code="MIN", candidate_value="30",
            accepted_values=["30"], source_value="30", create_session=False,
        )
        self.db.execute(
            "UPDATE contribution_input_values SET value='31' WHERE contribution_input_value_id=?",
            (uid(76),),
        )
        service = SQLiteMatchingSessionApplicationService(
            Uow(self.db), authorize=lambda **kwargs: True,
        )
        with self.assertRaisesRegex(Exception, "CandidateProfile snapshot must equal its exact bound source value"):
            service.create_session(
                actor=ActorContext(self.owner), project_id=self.project,
                requirement_version_id=uid(72), candidate_profile_version_id=uid(74),
                session_id=uid(93), created_at=LATER,
            )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM matching_sessions WHERE matching_session_id=?",
                            (uid(93),)).fetchone()[0],
            0,
        )

    def test_application_service_rolls_back_provisional_session_when_candidate_acl_denies(self):
        from tools.command_layer.matching_session_application import SQLiteMatchingSessionApplicationService

        self.create_evaluation_fixture(create_session=False)
        def authorize(**kwargs):
            return kwargs.get("action") != "matching.candidate_source.view"
        service = SQLiteMatchingSessionApplicationService(Uow(self.db), authorize=authorize)
        with self.assertRaisesRegex(Exception, "cannot view this candidate profile"):
            service.create_session(
                actor=ActorContext(self.owner), project_id=self.project,
                requirement_version_id=uid(72), candidate_profile_version_id=uid(74),
                session_id=uid(94), created_at=LATER,
            )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM matching_sessions WHERE matching_session_id=?",
                            (uid(94),)).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM matching_session_events WHERE matching_session_id=?",
                            (uid(94),)).fetchone()[0],
            0,
        )



    def test_application_service_revalidates_measured_fact_and_accepts_exact_published_value(self):
        from tools.command_layer.matching_session_application import SQLiteMatchingSessionApplicationService

        self.create_evaluation_fixture(
            value_type="DECIMAL", unit_code="MIN", candidate_value="30",
            accepted_values=["30"], measured_source_value="30", create_session=False,
        )
        service = SQLiteMatchingSessionApplicationService(Uow(self.db), authorize=lambda **kwargs: True)
        session = service.create_session(
            actor=ActorContext(self.owner), project_id=self.project,
            requirement_version_id=uid(72), candidate_profile_version_id=uid(74),
            session_id=uid(95), created_at=LATER,
        )
        self.assertEqual(session.status.value, "ACTIVE")

    def test_application_service_rejects_changed_measured_fact_before_session_creation(self):
        from tools.command_layer.matching_session_application import SQLiteMatchingSessionApplicationService

        self.create_evaluation_fixture(
            value_type="DECIMAL", unit_code="MIN", candidate_value="30",
            accepted_values=["30"], measured_source_value="30", create_session=False,
        )
        self.db.execute(
            "UPDATE measurement_records SET measured_value='31' WHERE measurement_record_id=?",
            (self.measurement_id,),
        )
        service = SQLiteMatchingSessionApplicationService(Uow(self.db), authorize=lambda **kwargs: True)
        with self.assertRaisesRegex(Exception, "CandidateProfile snapshot must equal its exact bound source value"):
            service.create_session(
                actor=ActorContext(self.owner), project_id=self.project,
                requirement_version_id=uid(72), candidate_profile_version_id=uid(74),
                session_id=uid(96), created_at=LATER,
            )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM matching_sessions WHERE matching_session_id=?",
                            (uid(96),)).fetchone()[0],
            0,
        )



if __name__ == "__main__":
    unittest.main()
