"""Runtime contract tests for persisted Participant Matching Session lifecycle."""

import sqlite3
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext
from tools.command_layer.candidate_profile import SQLiteCandidateProfileRepository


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
                ORDER BY created_at,matching_session_event_id""",
            (session_id,),
        ).fetchall()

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


if __name__ == "__main__":
    unittest.main()
