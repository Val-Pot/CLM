"""SQLite persistence tests for source-bound immutable CandidateProfile versions."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.sqlite_domain_repositories import SQLiteCandidateProfileRepository
from tools.command_layer.candidate_profile_version import (
    CandidateProfilePropertySnapshot, CandidateProfileSourceBinding,
    CandidateProfileSourceRole, CandidateProfileValueProvenance, ValueState,
)
from tools.command_layer.candidate_profile_version_repository import (
    SQLiteCandidateProfileVersionRepository,
)
from tools.command_layer.participant_matching import (
    PropertyCardinality, PropertyValueType, TypedPropertyDefinition,
)
from tools.command_layer.matching_session_application import (
    SQLiteMatchingSessionApplicationService,
)

ROOT = Path(__file__).resolve().parents[1]
NOW = "2026-12-28T08:00:00.000000Z"
CREATED = "2026-12-28T08:01:00.000000Z"
PUBLISHED = "2026-12-28T08:02:00.000000Z"


def uid(number):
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


class CandidateProfileVersionPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / "matching.sqlite")
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        self.db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))

        self.project, self.workspace = uid(1), uid(2)
        self.owner, self.participant, self.catalog_publisher = uid(3), uid(4), uid(13)
        self.profile_id, self.input_id, self.input_value_id = uid(5), uid(6), uid(7)
        self.property_id, self.property_version_id = uid(8), uid(9)
        self.version_id = uid(10)
        self.db.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            [(self.owner, NOW), (self.catalog_publisher, NOW)],
        )
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Profile test", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Profile test", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (self.participant, self.project, self.owner, NOW),
        )
        self.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
            (uid(11), "PROFILE_TEST_CONTRIBUTION", "Profile test contribution"),
        )
        self.db.execute(
            "INSERT OR IGNORE INTO value_roles(value_role,dimension_kind,description) VALUES('EFFORT','TIME','Effort')"
        )
        self.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('HOUR','TIME',0,'Hour')"
        )
        self.db.execute(
            """INSERT INTO property_definitions
               (property_definition_id,scope,owner_project_id,property_code,lifecycle_status,
                created_by_user_id,created_at)
               VALUES(?,'GLOBAL',NULL,'experience_years','ACTIVE',?,?)""",
            (self.property_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO property_definition_versions
               (property_definition_version_id,property_definition_id,version_no,status,
                display_name,description,semantic_meaning,value_type,cardinality,unit_code,
                enum_values_json,allow_empty_collection,candidate_declaration_allowed,
                input_value_allowed,created_by_user_id,created_at)
               VALUES(?,?,NULL,'DRAFT','Experience','Years of experience','Completed years',
                      'INTEGER','SINGLE','HOUR','[]',0,1,1,?,?)""",
            (self.property_version_id, self.property_id, self.owner, NOW),
        )
        self.db.execute(
            """UPDATE property_definition_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Candidate profile test'
                WHERE property_definition_version_id=?""",
            (self.catalog_publisher, NOW, self.property_version_id),
        )
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,contribution_type_id,
                input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,?,NULL,?,?,?,?)""",
            (self.input_id, self.project, self.participant, uid(11), "DECLARATION",
             "Declared experience", NOW, self.owner, "SUBMITTED", "{}"),
        )
        self.db.execute(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
               VALUES(?,?,?,'HOUR','EFFORT',NULL)""",
            (self.input_value_id, self.input_id, "10"),
        )
        profiles = SQLiteCandidateProfileRepository(Uow(self.db))
        profiles.create_profile(
            actor=ActorContext(self.owner), project_id=self.project,
            project_participant_id=self.participant, candidate_profile_id=self.profile_id,
            created_at=NOW,
        )
        profiles.confirm_ownership(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, ownership_confirmation_id=uid(12),
            confirmed_at=NOW,
        )
        self.db.commit()
        self.definition = TypedPropertyDefinition(
            property_code="experience_years", value_type=PropertyValueType.INTEGER,
            cardinality=PropertyCardinality.SINGLE, unit_code="HOUR",
            display_name="Experience", description="Years of experience",
            semantic_meaning="Completed years",
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def repository(self, connection=None, authorize=None):
        return SQLiteCandidateProfileVersionRepository(
            Uow(connection or self.db), authorize=authorize or (lambda **kwargs: True)
        )

    def snapshot(self, *, source_value=10, binding_id=None):
        binding = CandidateProfileSourceBinding(
            binding_id=binding_id or uid(20), project_id=self.project,
            project_participant_id=self.participant,
            property_definition_version_id=self.property_version_id,
            source_role=CandidateProfileSourceRole.DECLARATION,
            contribution_input_id=self.input_id,
            contribution_input_value_id=self.input_value_id,
            source_value=source_value, unit_code="HOUR",
        )
        return CandidateProfilePropertySnapshot(
            property_definition_version_id=self.property_version_id,
            definition=self.definition, value_state=ValueState.DECLARED,
            value=source_value, provenance=CandidateProfileValueProvenance.CONTRIBUTION_INPUT,
            source_bindings=(binding,),
        )

    def create_draft(self, repository=None, version_id=None):
        return (repository or self.repository()).create_draft(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id,
            candidate_profile_version_id=version_id or self.version_id,
            created_at=CREATED,
        )

    def test_publish_round_trip_preserves_typed_value_and_exact_source_after_reopen(self):
        repo = self.repository()
        self.create_draft(repo)
        repo.add_property(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
            snapshot=self.snapshot(), created_at=CREATED,
        )
        self.db.execute(
            "UPDATE contribution_inputs SET status='CANCELLED' WHERE contribution_input_id=?",
            (self.input_id,),
        )
        with self.assertRaises(CommandError):
            repo.publish(
                actor=ActorContext(self.owner), project_id=self.project,
                candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
                published_at=PUBLISHED, publication_reason="Source changed before publication",
            )
        self.db.execute(
            "UPDATE contribution_inputs SET status='SUBMITTED' WHERE contribution_input_id=?",
            (self.input_id,),
        )
        published = repo.publish(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
            published_at=PUBLISHED, publication_reason="Initial candidate profile",
        )
        self.assertEqual(published.version_no, 1)
        self.assertEqual(published.properties[0].value, 10)
        self.assertEqual(published.properties[0].source_bindings[0].contribution_input_value_id,
                         self.input_value_id)
        self.db.execute(
            "UPDATE contribution_inputs SET status='CANCELLED' WHERE contribution_input_id=?",
            (self.input_id,),
        )
        historical = repo.get_published_version(
            project_id=self.project, candidate_profile_version_id=self.version_id,
        )
        self.assertEqual(historical, published)
        self.db.execute(
            "UPDATE contribution_inputs SET status='SUBMITTED' WHERE contribution_input_id=?",
            (self.input_id,),
        )
        self.db.commit()
        self.db.close()
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        reopened = self.repository().get_published_version(
            project_id=self.project, candidate_profile_version_id=self.version_id,
        )
        self.assertEqual(reopened, published)

    def test_repository_rejects_client_value_that_differs_from_source_record(self):
        repo = self.repository()
        self.create_draft(repo)
        with self.assertRaises(CommandError):
            repo.add_property(
                actor=ActorContext(self.owner), project_id=self.project,
                candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
                snapshot=self.snapshot(source_value=11), created_at=CREATED,
            )
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM candidate_profile_values WHERE candidate_profile_version_id=?",
            (self.version_id,),
        ).fetchone()[0], 0)

    def test_inactive_owner_cannot_create_or_publish_and_published_rows_are_immutable(self):
        repo = self.repository()
        self.create_draft(repo)
        repo.add_property(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
            snapshot=self.snapshot(), created_at=CREATED,
        )
        self.db.execute("UPDATE users SET status='DISABLED' WHERE user_id=?", (self.owner,))
        with self.assertRaises(CommandError):
            repo.publish(
                actor=ActorContext(self.owner), project_id=self.project,
                candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
                published_at=PUBLISHED, publication_reason="Must fail",
            )
        self.db.execute("UPDATE users SET status='ACTIVE' WHERE user_id=?", (self.owner,))
        repo.publish(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
            published_at=PUBLISHED, publication_reason="Published",
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE candidate_profile_values SET value_json='11' WHERE candidate_profile_version_id=?",
                (self.version_id,),
            )

    def test_authorization_fails_closed(self):
        repo = self.repository(authorize=lambda **kwargs: False)
        with self.assertRaises(CommandError):
            self.create_draft(repo)


    def test_matching_session_pins_exact_published_versions_and_survives_reopen(self):
        role_template_id, role_version_id = uid(30), uid(31)
        requirement_set_id, requirement_version_id = uid(32), uid(33)
        requirement_item_id, session_id = uid(34), uid(35)
        self.db.execute(
            """INSERT INTO role_templates
               (role_template_id,role_template_code,display_name,lifecycle_status,created_by_user_id,created_at)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (role_template_id, "PROFILE_SESSION_TEST", "Profile session test", self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO role_template_versions
               (role_template_version_id,role_template_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,NULL,'DRAFT',?,?)""",
            (role_version_id, role_template_id, self.owner, NOW),
        )
        self.db.execute(
            """UPDATE role_template_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Session integration test'
                WHERE role_template_version_id=?""",
            (self.catalog_publisher, NOW, role_version_id),
        )
        self.db.execute(
            """INSERT INTO project_requirement_sets
               (project_requirement_set_id,project_id,role_template_id,lifecycle_status,created_by_user_id,created_at)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (requirement_set_id, self.project, role_template_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO requirement_versions
               (requirement_version_id,project_id,project_requirement_set_id,role_template_id,
                role_template_version_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
            (requirement_version_id, self.project, requirement_set_id, role_template_id,
             role_version_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO requirement_items
               (requirement_item_id,project_id,requirement_version_id,property_definition_version_id,
                requirement_level,comparison_operator,accepted_value_json,evidence_policy,
                negotiable,applicability_state,source_marker)
               VALUES(?,?,?,?,'MANDATORY','EXACT','[10]','NONE',0,'APPLICABLE','PROJECT_ADDITION')""",
            (requirement_item_id, self.project, requirement_version_id, self.property_version_id),
        )
        self.db.execute(
            """UPDATE requirement_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Session integration test'
                WHERE requirement_version_id=?""",
            (self.catalog_publisher, NOW, requirement_version_id),
        )

        repo = self.repository()
        self.create_draft(repo)
        repo.add_property(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
            snapshot=self.snapshot(), created_at=CREATED,
        )
        repo.publish(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=self.version_id,
            published_at=PUBLISHED, publication_reason="Candidate snapshot for session",
        )
        service = SQLiteMatchingSessionApplicationService(
            Uow(self.db), authorize=lambda **kwargs: True,
        )
        session = service.create_session(
            actor=ActorContext(self.owner), project_id=self.project,
            requirement_version_id=requirement_version_id,
            candidate_profile_version_id=self.version_id, session_id=session_id,
            created_at="2026-12-28T08:03:00.000000Z",
        )
        self.assertEqual(session.status.value, "ACTIVE")
        self.assertEqual(
            self.db.execute(
                """SELECT requirements_version_id,candidate_profile_version_id,role_template_version_id
                     FROM matching_sessions WHERE matching_session_id=?""",
                (session_id,),
            ).fetchone(),
            (requirement_version_id, self.version_id, role_version_id),
        )

        requirement_version_id_2, requirement_item_id_2, session_id_2 = uid(36), uid(37), uid(38)
        self.db.execute(
            """INSERT INTO requirement_versions
               (requirement_version_id,project_id,project_requirement_set_id,role_template_id,
                role_template_version_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
            (requirement_version_id_2, self.project, requirement_set_id, role_template_id,
             role_version_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO requirement_items
               (requirement_item_id,project_id,requirement_version_id,property_definition_version_id,
                requirement_level,comparison_operator,accepted_value_json,evidence_policy,
                negotiable,applicability_state,source_marker)
               VALUES(?,?,?,?,'MANDATORY','EXACT','[10]','ATTACHED',0,'APPLICABLE','PROJECT_ADDITION')""",
            (requirement_item_id_2, self.project, requirement_version_id_2, self.property_version_id),
        )
        self.db.execute(
            """UPDATE requirement_versions
                  SET version_no=2,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Evidence policy test'
                WHERE requirement_version_id=?""",
            (self.catalog_publisher, NOW, requirement_version_id_2),
        )
        blocked_session = service.create_session(
            actor=ActorContext(self.owner), project_id=self.project,
            requirement_version_id=requirement_version_id_2,
            candidate_profile_version_id=self.version_id, session_id=session_id_2,
            created_at="2026-12-28T08:04:00.000000Z",
        )
        self.assertEqual(blocked_session.status.value, "BLOCKED_EVIDENCE")
        self.assertEqual(blocked_session.blocked_evidence_properties, ("experience_years",))

        self.db.execute("UPDATE users SET status='DISABLED' WHERE user_id=?", (self.owner,))
        with self.assertRaises(CommandError):
            service.create_session(
                actor=ActorContext(self.catalog_publisher), project_id=self.project,
                requirement_version_id=requirement_version_id,
                candidate_profile_version_id=self.version_id, session_id=uid(39),
                created_at="2026-12-28T08:05:00.000000Z",
            )
        self.db.execute("UPDATE users SET status='ACTIVE' WHERE user_id=?", (self.owner,))
        self.db.execute(
            "UPDATE contribution_inputs SET status='CANCELLED' WHERE contribution_input_id=?",
            (self.input_id,),
        )
        with self.assertRaises(CommandError):
            service.create_session(
                actor=ActorContext(self.owner), project_id=self.project,
                requirement_version_id=requirement_version_id,
                candidate_profile_version_id=self.version_id, session_id=uid(40),
                created_at="2026-12-28T08:06:00.000000Z",
            )
        self.db.execute(
            "UPDATE contribution_inputs SET status='SUBMITTED' WHERE contribution_input_id=?",
            (self.input_id,),
        )

        observed_selection = []
        def deny_source_visibility(**kwargs):
            if kwargs["action"] == "matching.candidate_profile.view_selection":
                observed_selection.append(self.db.execute(
                    "SELECT status FROM matching_sessions WHERE matching_session_id=?",
                    (kwargs["matching_session_id"],),
                ).fetchone())
            return kwargs["action"] != "matching.candidate_source.view"

        denied_service = SQLiteMatchingSessionApplicationService(
            Uow(self.db), authorize=deny_source_visibility,
        )
        with self.assertRaises(CommandError):
            denied_service.create_session(
                actor=ActorContext(self.owner), project_id=self.project,
                requirement_version_id=requirement_version_id,
                candidate_profile_version_id=self.version_id, session_id=uid(41),
                created_at="2026-12-28T08:07:00.000000Z",
            )
        self.assertEqual(observed_selection, [("BLOCKED_EVIDENCE",)])
        self.assertIsNone(self.db.execute(
            "SELECT 1 FROM matching_sessions WHERE matching_session_id=?", (uid(41),)
        ).fetchone())
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM matching_session_events WHERE matching_session_id=?", (uid(41),)
        ).fetchone()[0], 0)
        self.db.commit()
        self.db.close()
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.execute("PRAGMA recursive_triggers=ON")
        self.assertEqual(
            self.db.execute(
                """SELECT requirements_version_id,candidate_profile_version_id,role_template_version_id
                     FROM matching_sessions WHERE matching_session_id=?""",
                (session_id,),
            ).fetchone(),
            (requirement_version_id, self.version_id, role_version_id),
        )


    def _prepare_matching_race_fixture(self):
        role_template_id, role_version_id = uid(80), uid(81)
        requirement_set_id, requirement_version_id = uid(82), uid(83)
        requirement_item_id = uid(84)
        self.db.execute(
            """INSERT INTO role_templates
               (role_template_id,role_template_code,display_name,lifecycle_status,created_by_user_id,created_at)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (role_template_id, "MATCHING_RACE_TEST", "Matching race test", self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO role_template_versions
               (role_template_version_id,role_template_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,NULL,'DRAFT',?,?)""",
            (role_version_id, role_template_id, self.owner, NOW),
        )
        self.db.execute(
            """UPDATE role_template_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Concurrency fixture'
                WHERE role_template_version_id=?""",
            (self.catalog_publisher, PUBLISHED, role_version_id),
        )
        self.db.execute(
            """INSERT INTO project_requirement_sets
               (project_requirement_set_id,project_id,role_template_id,lifecycle_status,created_by_user_id,created_at)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (requirement_set_id, self.project, role_template_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO requirement_versions
               (requirement_version_id,project_id,project_requirement_set_id,role_template_id,
                role_template_version_id,version_no,status,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,NULL,'DRAFT',?,?)""",
            (requirement_version_id, self.project, requirement_set_id, role_template_id,
             role_version_id, self.owner, NOW),
        )
        self.db.execute(
            """INSERT INTO requirement_items
               (requirement_item_id,project_id,requirement_version_id,property_definition_version_id,
                requirement_level,comparison_operator,accepted_value_json,evidence_policy,
                negotiable,applicability_state,source_marker)
               VALUES(?,?,?,?,'MANDATORY','EXACT','[10]','NONE',0,'APPLICABLE','PROJECT_ADDITION')""",
            (requirement_item_id, self.project, requirement_version_id, self.property_version_id),
        )
        self.db.execute(
            """UPDATE requirement_versions
                  SET version_no=1,status='PUBLISHED',published_by_user_id=?,
                      published_at=?,publication_reason='Concurrency fixture'
                WHERE requirement_version_id=?""",
            (self.catalog_publisher, PUBLISHED, requirement_version_id),
        )
        profile_version_id = uid(85)
        repository = self.repository()
        self.create_draft(repository, profile_version_id)
        repository.add_property(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=profile_version_id,
            snapshot=self.snapshot(), created_at=CREATED,
        )
        repository.publish(
            actor=ActorContext(self.owner), project_id=self.project,
            candidate_profile_id=self.profile_id, candidate_profile_version_id=profile_version_id,
            published_at=PUBLISHED, publication_reason="Concurrency fixture",
        )
        self.db.commit()
        return requirement_version_id, profile_version_id

    def _independent_connection(self):
        connection = sqlite3.connect(self.path, timeout=15, check_same_thread=False)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA recursive_triggers=ON")
        return connection

    def test_two_connections_serialize_candidate_profile_publication_sequence(self):
        version_ids = (uid(90), uid(91))
        for index, version_id in enumerate(version_ids):
            repository = self.repository()
            self.create_draft(repository, version_id)
            repository.add_property(
                actor=ActorContext(self.owner), project_id=self.project,
                candidate_profile_id=self.profile_id, candidate_profile_version_id=version_id,
                snapshot=self.snapshot(binding_id=uid(92 + index)), created_at=CREATED,
            )
        self.db.commit()

        import threading
        barrier = threading.Barrier(2)
        outcomes = []
        errors = []

        def publish(version_id):
            connection = self._independent_connection()
            try:
                barrier.wait(timeout=10)
                connection.execute("BEGIN IMMEDIATE")
                result = self.repository(connection).publish(
                    actor=ActorContext(self.owner), project_id=self.project,
                    candidate_profile_id=self.profile_id, candidate_profile_version_id=version_id,
                    published_at=PUBLISHED, publication_reason="Concurrent publication",
                )
                connection.commit()
                outcomes.append((version_id, result.version_no))
            except Exception as exc:
                if connection.in_transaction:
                    connection.rollback()
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=publish, args=(version_id,)) for version_id in version_ids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertTrue(all(not thread.is_alive() for thread in threads), "publication workers did not finish")
        self.assertEqual(errors, [])
        self.assertEqual(sorted(number for _, number in outcomes), [1, 2])
        rows = self.db.execute(
            "SELECT version_no FROM candidate_profile_versions WHERE candidate_profile_id=? AND status='PUBLISHED' ORDER BY version_no",
            (self.profile_id,),
        ).fetchall()
        self.assertEqual(rows, [(1,), (2,)])

    def test_concurrent_session_create_and_source_change_never_leave_stale_session_active(self):
        requirement_version_id, profile_version_id = self._prepare_matching_race_fixture()
        import threading
        barrier = threading.Barrier(2)
        errors = []
        outcomes = []
        session_id = uid(86)

        def create_session():
            connection = self._independent_connection()
            try:
                barrier.wait(timeout=10)
                connection.execute("BEGIN IMMEDIATE")
                service = SQLiteMatchingSessionApplicationService(
                    Uow(connection), authorize=lambda **kwargs: True,
                )
                service.create_session(
                    actor=ActorContext(self.owner), project_id=self.project,
                    requirement_version_id=requirement_version_id,
                    candidate_profile_version_id=profile_version_id,
                    session_id=session_id, created_at="2026-12-28T08:03:00.000000Z",
                )
                connection.commit()
                outcomes.append("created")
            except CommandError as exc:
                if connection.in_transaction:
                    connection.rollback()
                outcomes.append(exc.code)
            except Exception as exc:
                if connection.in_transaction:
                    connection.rollback()
                errors.append(exc)
            finally:
                connection.close()

        def mutate_source():
            connection = self._independent_connection()
            try:
                barrier.wait(timeout=10)
                connection.execute("BEGIN IMMEDIATE")
                connection.execute(
                    "UPDATE contribution_input_values SET value='11' WHERE contribution_input_value_id=?",
                    (self.input_value_id,),
                )
                connection.commit()
                outcomes.append("source_changed")
            except Exception as exc:
                if connection.in_transaction:
                    connection.rollback()
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=create_session), threading.Thread(target=mutate_source)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertTrue(all(not thread.is_alive() for thread in threads), "race workers did not finish")
        self.assertEqual(errors, [])
        self.assertIn("source_changed", outcomes)
        row = self.db.execute(
            "SELECT status FROM matching_sessions WHERE matching_session_id=?", (session_id,)
        ).fetchone()
        # If the source writer wins, the snapshot is rejected before insertion.
        # If session creation wins, the source trigger must invalidate it atomically.
        self.assertIn(row, [None, ("STALE",)])
        if row is not None:
            events = self.db.execute(
                "SELECT event_type FROM matching_session_events WHERE matching_session_id=? ORDER BY sequence_no",
                (session_id,),
            ).fetchall()
            self.assertTrue(any(event[0] in ("CREATED", "SOURCE_INVALIDATED", "STATUS_CHANGED") for event in events))

    def test_two_connections_racing_same_matching_session_id_create_only_one_history(self):
        requirement_version_id, profile_version_id = self._prepare_matching_race_fixture()
        import threading
        barrier = threading.Barrier(2)
        outcomes = []
        errors = []
        session_id = uid(87)

        def create():
            connection = self._independent_connection()
            try:
                barrier.wait(timeout=10)
                connection.execute("BEGIN IMMEDIATE")
                service = SQLiteMatchingSessionApplicationService(
                    Uow(connection), authorize=lambda **kwargs: True,
                )
                service.create_session(
                    actor=ActorContext(self.owner), project_id=self.project,
                    requirement_version_id=requirement_version_id,
                    candidate_profile_version_id=profile_version_id,
                    session_id=session_id, created_at="2026-12-28T08:03:00.000000Z",
                )
                connection.commit()
                outcomes.append("created")
            except CommandError as exc:
                if connection.in_transaction:
                    connection.rollback()
                outcomes.append(exc.code)
            except Exception as exc:
                if connection.in_transaction:
                    connection.rollback()
                errors.append(exc)
            finally:
                connection.close()

        threads = [threading.Thread(target=create), threading.Thread(target=create)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertTrue(all(not thread.is_alive() for thread in threads), "session workers did not finish")
        self.assertEqual(errors, [])
        self.assertEqual(outcomes.count("created"), 1)
        self.assertEqual(outcomes.count("STATE_CONFLICT"), 1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM matching_sessions WHERE matching_session_id=?", (session_id,)
        ).fetchone()[0], 1)
        event_types = self.db.execute(
            "SELECT event_type FROM matching_session_events WHERE matching_session_id=? ORDER BY sequence_no",
            (session_id,),
        ).fetchall()
        self.assertEqual([row[0] for row in event_types], ["CREATED", "STATUS_CHANGED"])


if __name__ == "__main__":
    unittest.main()
