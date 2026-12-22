"""Real MCP/SQLite cross-Project security checks for Measurement and Review."""

import unittest

from tests.mcp.test_mcp_catalog_real_sqlite_core_e2e import (
    CatalogRealSQLiteMCPTests,
    NOW,
    uid,
    uuid_text,
)


class MeasurementReviewSecurityMCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = CatalogRealSQLiteMCPTests(
            "test_measurement_verification_acceptance_process_runs_entirely_through_mcp"
        )
        await self.fixture.asyncSetUp()

        f = self.fixture
        self.foreign_user = uid(401)
        self.foreign_participant = uid(402)
        self.foreign_agreement = uid(403)
        self.foreign_version = uid(404)
        self.foreign_rule = uid(405)
        self.foreign_input = uid(406)

        f.contribution_db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.foreign_user, "ACTIVE", NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            (self.foreign_participant, f.contribution_other_project, self.foreign_user, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,'COLLABORATION','ACTIVE',?,?)""",
            (self.foreign_agreement, f.contribution_other_project, NOW, self.foreign_user),
        )
        f.contribution_db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'ACTIVE','2026-01-01','Foreign project fixture','{}',?,?)""",
            (self.foreign_version, self.foreign_agreement, NOW, self.foreign_user),
        )
        f.contribution_db.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required)
               VALUES(?,?,?,?,1,1,0)""",
            (self.foreign_rule, self.foreign_version, f.process_type,
             f.measurement_method_version),
        )
        f.contribution_db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,
                agreement_contribution_rule_id,contribution_type_id,input_kind,
                description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,'WORK','Foreign project input',NULL,?,?,'SUBMITTED','{}')""",
            (self.foreign_input, f.contribution_other_project, self.foreign_participant,
             self.foreign_rule, f.process_type, NOW, self.foreign_user),
        )
        f.contribution_db.commit()

    async def asyncTearDown(self):
        await self.fixture.asyncTearDown()

    async def test_authorized_project_actor_cannot_address_foreign_project_lifecycle_objects(self):
        f = self.fixture
        f.contribution_grants.update({
            "measurement.create",
            "contribution_input.verify",
            "acceptance.decide",
            "contribution.review.view",
        })
        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("measurement_records", "verification_records", "acceptances", "audit_events")
        }

        async with f.client() as client:
            calls = (
                ("measurement.record", {
                    "contribution_input_id": uuid_text(self.foreign_input),
                    "method_version_id": uuid_text(f.measurement_method_version),
                    "measured_value": "5.00", "unit": "UNIT", "measured_at": NOW,
                }, False),
                ("contribution_input.verify", {
                    "contribution_input_id": uuid_text(self.foreign_input),
                    "result": "VERIFIED", "comment": "Foreign-project denial",
                }, False),
                ("acceptance.decide", {
                    "contribution_input_id": uuid_text(self.foreign_input),
                    "decision": "ACCEPTED", "comment": "Foreign-project denial",
                }, False),
                ("contribution_input.review_process", {
                    "contribution_input_id": uuid_text(self.foreign_input),
                }, True),
            )
            for operation, payload, query in calls:
                result = await f.call(client, operation, payload, query=query)
                self.assertTrue(result.is_error, operation)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)


    async def test_all_mcp_query_routes_deny_foreign_project_and_inactive_membership_before_handlers(self):
        f = self.fixture
        f.contribution_grants.update({
            "contribution_input.view_own",
            "contribution_input.view_project",
            "contribution.review.view",
            "measurement.view",
            "ledger.view_own",
            "ledger.view_project",
            "project.decision.view",
        })
        contribution_queries = (
            "contribution_input.list_own",
            "contribution_input.list_project",
            "review.list_project",
            "measurement.list_project",
            "contribution.list_project",
            "ledger.list_own",
            "ledger.list_project",
            "ledger.balance_own",
            "ledger.balance_project",
            "contribution_input.review_process",
        )
        query_spies = {}
        for operation in contribution_queries:
            definition = f.contribution_app.query_registry.get(operation)
            spy = mock.Mock(wraps=definition.handler)
            object.__setattr__(definition, "handler", spy)
            query_spies[operation] = spy
        decision_query = f.project_decision_app.query_registry.get("project.decision.list")
        decision_spy = unittest.mock.Mock(wraps=decision_query.handler)
        object.__setattr__(decision_query, "handler", decision_spy)
        query_spies["project.decision.list"] = decision_spy

        before_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        async with f.client() as client:
            for operation in query_spies:
                result = await f.call(
                    client, operation, query=True,
                    project=f.contribution_other_project,
                )
                self.assertTrue(result.is_error, operation)

        for operation, spy in query_spies.items():
            spy.assert_not_called()

        f.contribution_db.execute(
            "UPDATE project_participants SET status='INACTIVE',left_at=? "
            "WHERE project_participant_id=?",
            (NOW, f.contribution_actor_pp),
        )
        f.contribution_db.commit()
        async with f.client() as client:
            for operation in query_spies:
                result = await f.call(client, operation, query=True)
                self.assertTrue(result.is_error, operation)

        for operation, spy in query_spies.items():
            spy.assert_not_called()
        after_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        self.assertEqual(after_audit, before_audit)

    async def test_review_process_output_is_bounded_and_has_no_internal_storage_or_actor_fields(self):
        f = self.fixture
        f.contribution_grants.add("contribution.review.view")
        async with f.client() as client:
            result = await f.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(f.process_input),
            }, query=True)

        self.assertFalse(result.is_error, result.content)
        visible = str(result.structured_content)
        for private_field in (
            "actor_user_id", "recorded_by_user_id", "reviewer_user_id",
            "storage_key", "uri_or_storage_key", "checksum", "parameters_json",
            "audit_event_id", "permission_code",
        ):
            self.assertNotIn(private_field, visible)
        self.assertEqual(
            result.structured_content["process_state"],
            "MEASUREMENT_REQUIRED",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
