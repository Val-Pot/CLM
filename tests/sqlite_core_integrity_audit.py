"""Structural SQLite integrity audit for the canonical CI schema.

This audit intentionally validates schema metadata and empty-database invariants.
Behavioral transaction, ACL and object-isolation evidence remains in the named
domain contract suites and is not inferred from this smoke test.
"""
import sqlite3
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "db" / "sqlite" / "schema.sql"
EXPECTED_TABLE_COUNT = 117  # includes Matching versioned aggregates, candidate snapshots and session events

APPEND_ONLY_TABLES = {
    "compensation_scope_terms",
    "compensation_scope_participant_shares",
    "cash_contributions",
    "cash_base_allocations",
    "cash_base_refunds",
    "cash_base_refund_allocations",
    "labor_accruals",
    "compensation_payout_requests",
    "compensation_payout_executions",
    "compensation_payout_cancellations",
    "compensation_reinvestments",
    "project_work_group_membership_events",
    "project_participation_type_membership_events",
    "labor_accrual_sources",
    "settlement_cancellations",
    "matching_session_events",
    "matching_session_evaluations",
}


class SQLiteCoreIntegrityAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = sqlite3.connect(":memory:")
        cls.db.execute("PRAGMA foreign_keys = ON")
        cls.db.execute("PRAGMA recursive_triggers = ON")
        cls.db.executescript(SCHEMA.read_text(encoding="utf-8"))
        cls.tables = {
            row[0] for row in cls.db.execute(
                "SELECT name FROM sqlite_master "
                "WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_schema_executes_and_table_inventory_is_complete(self):
        self.assertEqual(len(self.tables), EXPECTED_TABLE_COUNT)
        self.assertIn("projects", self.tables)
        self.assertIn("project_participants", self.tables)
        self.assertIn("compensation_scope_participant_shares", self.tables)
        self.assertIn("property_definitions", self.tables)
        self.assertIn("property_definition_versions", self.tables)
        for table in ("role_templates", "role_template_versions", "role_template_version_properties",
                      "project_requirement_sets", "requirement_versions", "requirement_items",
                      "candidate_profile_versions", "candidate_profile_values", "candidate_profile_source_bindings",
                      "matching_session_events", "matching_session_evaluations"):
            self.assertIn(table, self.tables, table)

    def test_sqlite_integrity_and_foreign_key_checks_are_clean(self):
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_every_declared_foreign_key_targets_an_existing_table_and_unique_key(self):
        for table in sorted(self.tables):
            rows = self.db.execute(f'PRAGMA foreign_key_list("{table}")').fetchall()
            grouped = {}
            for row in rows:
                grouped.setdefault(row[0], []).append(row)
            for fk_id, parts in grouped.items():
                parent = parts[0][2]
                self.assertIn(parent, self.tables, (table, fk_id, parent))
                parent_columns = [row[4] for row in sorted(parts, key=lambda item: item[1])]
                primary_key = [
                    row[1] for row in sorted(
                        self.db.execute(f'PRAGMA table_info("{parent}")').fetchall(),
                        key=lambda item: item[5] if item[5] else 999,
                    ) if row[5]
                ]
                unique_keys = []
                for index in self.db.execute(f'PRAGMA index_list("{parent}")').fetchall():
                    if index[2]:
                        unique_keys.append([
                            col[2] for col in sorted(
                                self.db.execute(f'PRAGMA index_info("{index[1]}")').fetchall(),
                                key=lambda item: item[0],
                            )
                        ])
                self.assertTrue(
                    parent_columns == primary_key or parent_columns in unique_keys,
                    (table, parent, parent_columns, primary_key, unique_keys),
                )

    def test_foreign_key_actions_remain_explicitly_non_cascading(self):
        for table in sorted(self.tables):
            for row in self.db.execute(f'PRAGMA foreign_key_list("{table}")').fetchall():
                self.assertEqual(row[5], "NO ACTION", (table, row[2], "ON UPDATE"))
                self.assertEqual(row[6], "NO ACTION", (table, row[2], "ON DELETE"))

    def test_append_only_domain_records_have_update_and_delete_guards(self):
        trigger_rows = self.db.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='trigger'"
        ).fetchall()
        trigger_sql = {name: (sql or "").upper() for name, sql in trigger_rows}
        missing = []
        for table in sorted(APPEND_ONLY_TABLES):
            self.assertIn(table, self.tables, table)
            table_triggers = [
                " ".join(sql.split()) for sql in trigger_sql.values()
                if f" ON {table.upper()} " in " ".join(sql.split())
            ]
            update_guard = any("BEFORE UPDATE" in sql and "RAISE(ABORT" in sql for sql in table_triggers)
            delete_guard = any("BEFORE DELETE" in sql and "RAISE(ABORT" in sql for sql in table_triggers)
            if not update_guard or not delete_guard:
                missing.append((table, update_guard, delete_guard))
        self.assertEqual(missing, [])

    def test_matching_version_pins_and_source_invalidation_are_database_enforced(self):
        sql = {
            name: (statement or "").upper()
            for name, statement in self.db.execute(
                "SELECT name,sql FROM sqlite_master WHERE type='trigger'"
            )
        }
        required = {
            "trg_matching_session_validate_version_pins",
            "trg_matching_session_validate_successor",
            "trg_matching_session_event_created",
            "trg_matching_session_event_status",
            "trg_matching_session_evaluation_event",
            "trg_matching_session_evaluations_insert_guard",
            "trg_matching_session_evaluations_no_update",
            "trg_matching_session_evaluations_no_delete",
            "trg_matching_session_transition_guard",
            "trg_matching_session_successor_link_immutable",
            "trg_matching_session_stale_origin_immutable",
            "trg_matching_session_updated_at_monotonic",
            "trg_matching_stale_on_input_update",
            "trg_matching_stale_on_input_delete",
            "trg_matching_stale_on_input_value_update",
            "trg_matching_stale_on_input_value_delete",
            "trg_matching_stale_on_measurement_update",
            "trg_matching_stale_on_measurement_delete",
            "trg_matching_stale_on_input_evidence_insert",
            "trg_matching_stale_on_input_evidence_delete",
            "trg_matching_stale_on_measurement_evidence_insert",
            "trg_matching_stale_on_measurement_evidence_delete",
            "trg_matching_stale_on_verification_insert",
            "trg_matching_stale_on_verification_update",
            "trg_matching_stale_on_verification_delete",
        }
        self.assertTrue(required <= set(sql), sorted(required - set(sql)))
        self.assertIn("STATUS='PUBLISHED'", sql["trg_matching_session_validate_version_pins"])
        self.assertIn("PROJECT_PARTICIPANT_ID", sql["trg_matching_session_validate_successor"])
        self.assertIn("RECORD_STATUS='CURRENT'", sql["trg_matching_stale_on_verification_insert"])
        self.assertIn("OLD.DESCRIPTION IS NOT NEW.DESCRIPTION", sql["trg_matching_stale_on_input_update"])
        self.assertIn("OLD.VALUE IS NOT NEW.VALUE", sql["trg_matching_stale_on_input_value_update"])
        self.assertIn("OLD.MEASURED_VALUE IS NOT NEW.MEASURED_VALUE", sql["trg_matching_stale_on_measurement_update"])
        self.assertIn("OLD.RESULT IS NOT NEW.RESULT", sql["trg_matching_stale_on_verification_update"])
        session_sql = self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='matching_sessions'"
        ).fetchone()[0].upper()
        self.assertIn("'STALE'", session_sql)
        self.assertIn("UPDATED_AT>=CREATED_AT", session_sql)
        event_sql = self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='matching_session_events'"
        ).fetchone()[0].upper()
        self.assertIn("SEQUENCE_NO", event_sql)
        self.assertIn("UNIQUE(PROJECT_ID,MATCHING_SESSION_ID,SEQUENCE_NO)", event_sql)
        evaluation_sql = self.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='matching_session_evaluations'"
        ).fetchone()[0].upper()
        self.assertIn("UNIQUE(PROJECT_ID,MATCHING_SESSION_ID,EVALUATION_NO)", evaluation_sql)
        self.assertIn("JSON_TYPE(RESULT_JSON,'$.PROPERTIES')='ARRAY'", evaluation_sql)
        self.assertIn("NEW.STATUS IN ('ACTIVE','CANCELLED')", sql["trg_matching_session_transition_guard"])
        self.assertIn("OLD.STATUS='STALE'", sql["trg_matching_session_stale_origin_immutable"])
        successor_index = self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name='ux_matching_session_one_successor'"
        ).fetchone()
        self.assertIsNotNone(successor_index)

    def test_schema_has_no_unexpected_foreign_key_enforcement_mode(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone()[0], 1)
        self.assertEqual(self.db.execute("PRAGMA recursive_triggers").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
