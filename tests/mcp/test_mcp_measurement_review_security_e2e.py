"""Real MCP/SQLite cross-Project security checks for Measurement and Review."""

import unittest
from unittest import mock

from tests.mcp.test_mcp_catalog_real_sqlite_core_e2e import (
    ACTOR_ID,
    PROJECT_ID,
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
        self.foreign_party = uid(413)
        self.foreign_rule = uid(405)
        self.foreign_input = uid(406)
        self.foreign_evidence = uid(414)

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
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,?)""",
            (self.foreign_party, f.contribution_other_project,
             self.foreign_agreement, self.foreign_participant, "CONTRIBUTOR"),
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
        f.contribution_db.execute(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,filename,mime_type,size_bytes,created_at,checksum)
               VALUES(?,?,?,'DOCUMENT','CI_PRIVATE',?,'foreign.pdf',
                      'application/pdf','64',?,?)""",
            (self.foreign_evidence, f.contribution_other_project,
             self.foreign_user, "evidence/" + "f" * 32, NOW, b"f" * 32),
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



    async def test_evidence_queries_reject_foreign_project_parent_identifiers(self):
        f = self.fixture
        f.contribution_grants.add("evidence.view")
        foreign_measurement = uid(430)
        f.contribution_db.execute(
            """INSERT INTO measurement_records
               (measurement_record_id,project_id,contribution_input_id,method_version_id,
                measured_value,unit,measured_at,recorded_at,status,created_by_user_id)
               VALUES(?,?,?,?,?,'UNIT',?,?,'RECORDED',?)""",
            (foreign_measurement, f.contribution_other_project, self.foreign_input,
             f.measurement_method_version, "6.0000", NOW, NOW, self.foreign_user),
        )
        f.contribution_db.commit()
        before_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]

        async with f.client() as client:
            calls = (
                ("evidence.list_for_input", {"contribution_input_id": uuid_text(self.foreign_input)}),
                ("evidence.list_for_measurement", {"measurement_record_id": uuid_text(foreign_measurement)}),
            )
            for operation, filters in calls:
                result = await f.call(client, operation, filters, query=True)
                self.assertTrue(result.is_error, operation)

        after_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        self.assertEqual(after_audit, before_audit)

    async def test_project_review_query_rejects_foreign_reviewer_participant_reference(self):
        f = self.fixture
        f.contribution_grants.add("contribution.review.view")
        foreign_verification = uid(421)
        f.contribution_db.execute(
            """INSERT INTO verification_records
               (verification_record_id,contribution_input_id,result,record_status,
                verified_by_participant_id,verified_by_user_id,verified_at,comment,
                supersedes_verification_id)
               VALUES(?,?,'VERIFIED','CURRENT',?,?,?,NULL,NULL)""",
            (foreign_verification, f.process_input, self.foreign_participant,
             self.foreign_user, NOW),
        )
        f.contribution_db.commit()
        before_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]

        async with f.client() as client:
            result = await f.call(client, "review.list_project", query=True)
            process = await f.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(f.process_input),
            }, query=True)

        self.assertTrue(result.is_error, result.content)
        self.assertTrue(process.is_error, process.content)
        self.assertEqual(
            f.contribution_db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],
            before_audit,
        )

    async def test_foreign_project_agreement_rule_cannot_drive_project_a_operations_or_queries(self):
        f = self.fixture
        f.contribution_grants.update({
            "measurement.create", "contribution_input.verify",
            "acceptance.decide", "contribution.review.view",
        })
        # A Project-A Input is deliberately pointed at a real Project-B rule.
        # SQLite's single-column FK permits the reference; Core must revalidate
        # the rule's Project and ContributionType at each consuming boundary.
        f.contribution_db.execute(
            "UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
            (self.foreign_rule, f.process_input),
        )
        foreign_verification = uid(419)
        f.contribution_db.execute(
            """INSERT INTO verification_records
               (verification_record_id,contribution_input_id,result,record_status,
                verified_by_participant_id,verified_by_user_id,verified_at,comment,
                supersedes_verification_id)
               VALUES(?,?,'VERIFIED','CURRENT',?,?,?,NULL,NULL)""",
            (foreign_verification, f.process_input, f.contribution_actor_pp, ACTOR_ID, NOW),
        )
        f.contribution_db.commit()

        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("measurement_records", "verification_records", "acceptances", "audit_events")
        }
        async with f.client() as client:
            measurement = await f.call(client, "measurement.record", {
                "contribution_input_id": uuid_text(f.process_input),
                "method_version_id": uuid_text(f.measurement_method_version),
                "measured_value": "5.0000", "unit": "UNIT", "measured_at": NOW,
            })
            self.assertTrue(measurement.is_error, measurement.content)
            verification = await f.call(client, "contribution_input.verify", {
                "contribution_input_id": uuid_text(f.process_input),
                "result": "VERIFIED", "comment": "Foreign rule must be rejected",
            })
            self.assertTrue(verification.is_error, verification.content)
            acceptance = await f.call(client, "acceptance.decide", {
                "contribution_input_id": uuid_text(f.process_input),
                "decision": "ACCEPTED", "comment": "Foreign rule must be rejected",
            })
            self.assertTrue(acceptance.is_error, acceptance.content)
            process = await f.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(f.process_input),
            }, query=True)
            self.assertTrue(process.is_error, process.content)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)

    async def test_foreign_agreement_and_measurement_objects_are_rejected_over_authenticated_mcp(self):
        f = self.fixture
        f.contribution_grants.update({
            "agreement.edit_draft",
            "measurement.evidence.attach",
        })
        foreign_measurement = uid(407)
        f.contribution_db.execute(
            """INSERT INTO measurement_records
               (measurement_record_id,project_id,contribution_input_id,method_version_id,
                measured_value,unit,measured_at,recorded_at,status,created_by_user_id)
               VALUES(?,?,?,?,?,'UNIT',?,?,'RECORDED',?)""",
            (foreign_measurement, f.contribution_other_project, self.foreign_input,
             f.measurement_method_version, "5.0000", NOW, NOW, self.foreign_user),
        )
        local_draft_agreement = uid(431)
        f.contribution_db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,'COLLABORATION','DRAFT',?,?)""",
            (local_draft_agreement, PROJECT_ID, NOW, ACTOR_ID),
        )
        f.contribution_db.commit()

        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("agreement_parties", "agreement_versions",
                          "measurement_evidence", "audit_events")
        }
        async with f.client() as client:
            calls = (
                ("agreement.party.add", {
                    "agreement_id": uuid_text(self.foreign_agreement),
                    "agreement_party_id": uuid_text(uid(408)),
                    "project_participant_id": uuid_text(self.foreign_participant),
                    "party_role": "EXECUTOR",
                }),
                ("agreement.party.add", {
                    "agreement_id": uuid_text(local_draft_agreement),
                    "agreement_party_id": uuid_text(uid(432)),
                    "project_participant_id": uuid_text(self.foreign_participant),
                    "party_role": "CONTRIBUTOR",
                }),
                ("agreement.version.create_draft", {
                    "agreement_id": uuid_text(self.foreign_agreement),
                    "agreement_version_id": uuid_text(uid(409)),
                    "valid_from": "2026-12-21", "valid_to": None,
                    "raw_agreed_text": "Must not be visible from Project A",
                    "parameterized_agreed_text": "{}", "change_reason": None,
                }),
                ("measurement.evidence.attach", {
                    "measurement_record_id": uuid_text(foreign_measurement),
                    "evidence_id": uuid_text(f.measurement_evidence),
                    "relation_description": "Foreign measurement must be rejected",
                }),
                ("measurement.evidence.attach", {
                    "measurement_record_id": uuid_text(f.measurement_record),
                    "evidence_id": uuid_text(self.foreign_evidence),
                    "relation_description": "Project A measurement must not accept Project B evidence",
                }),
                ("agreement.party.remove", {
                    "agreement_id": uuid_text(local_draft_agreement),
                    "agreement_party_id": uuid_text(self.foreign_party),
                }),
            )
            for operation, payload in calls:
                result = await f.call(client, operation, payload)
                self.assertTrue(result.is_error, operation)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)




    async def test_foreign_contribution_evidence_valuation_and_ledger_objects_are_rejected_over_authenticated_mcp(self):
        f = self.fixture
        f.contribution_grants.update({
            "evidence.attach_own",
            "contribution.recognize",
            "valuation.create",
            "ledger.adjust",
            "agreement.edit_draft",
        })
        foreign_contribution = uid(410)
        foreign_ledger_entry = uid(411)
        f.contribution_db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (foreign_contribution, f.contribution_other_project,
             self.foreign_participant, f.contribution_type, NOW, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO contribution_ledger_entries
               (ledger_entry_id,project_id,project_participant_id,contribution_id,
                entry_type,balance_type_id,quantity,unit,amount,currency,
                occurred_at,recorded_at,source_reference,reason,created_by_user_id)
               VALUES(?,?,?,?,?,?,? ,?,NULL,NULL,?,?,?,NULL,?)""",
            (foreign_ledger_entry, f.contribution_other_project,
             self.foreign_participant, foreign_contribution, "EARNED",
             f.balance_type, "1.0000", "UNIT", NOW, NOW,
             "foreign-project-entry", self.foreign_user),
        )
        f.contribution_db.commit()
        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "contribution_input_evidence", "contributions",
                "contribution_valuations", "contribution_ledger_entries",
                "contribution_ledger_corrections", "agreement_parties", "audit_events",
            )
        }
        async with f.client() as client:
            calls = (
                ("evidence.attach_own", {
                    "contribution_input_id": uuid_text(self.foreign_input),
                    "evidence_id": uuid_text(f.own_evidence),
                    "relation_description": "Foreign input must not accept this evidence",
                }),
                ("evidence.attach_own", {
                    "contribution_input_id": uuid_text(f.owner_input),
                    "evidence_id": uuid_text(self.foreign_evidence),
                    "relation_description": "Project A input must not accept Project B evidence",
                }),
                ("contribution.recognize", {
                    "sources": [{
                        "contribution_input_id": uuid_text(self.foreign_input),
                        "source_role": "PRIMARY",
                    }],
                }),
                ("valuation.create", {
                    "contribution_id": uuid_text(foreign_contribution),
                    "amount": "125.50",
                    "currency_or_unit": "EUR",
                    "valuation_basis": "Foreign contribution must not be visible",
                }),
                ("ledger.adjust", {
                    "source_entry_id": uuid_text(foreign_ledger_entry),
                    "reason": "Foreign ledger entry must not be addressable",
                }),
                ("agreement.party.remove", {
                    "agreement_id": uuid_text(self.foreign_agreement),
                    "agreement_party_id": uuid_text(self.foreign_party),
                }),
            )
            for operation, payload in calls:
                result = await f.call(client, operation, payload)
                self.assertTrue(result.is_error, operation)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)


    async def test_foreign_supersession_targets_are_rejected_over_authenticated_mcp(self):
        f = self.fixture
        f.contribution_grants.update({
            "measurement.create", "contribution_input.verify",
            "acceptance.decide", "contribution.recognize", "valuation.create",
        })

        foreign_verification = uid(420)
        foreign_acceptance = uid(421)
        foreign_measurement = uid(422)
        foreign_contribution = uid(423)
        foreign_valuation = uid(424)
        own_contribution = uid(425)
        own_verification = uid(426)
        foreign_input_value = uid(427)

        # Seed a valid Project-A verification so the recognition attempt reaches
        # the superseded-contribution boundary rather than failing an earlier gate.
        f.contribution_db.execute(
            """INSERT INTO verification_records
               (verification_record_id,contribution_input_id,result,record_status,
                verified_by_participant_id,verified_by_user_id,verified_at,comment,
                supersedes_verification_id)
               VALUES(?,?,'VERIFIED','CURRENT',?,?,?,NULL,NULL)""",
            (own_verification, f.owner_input, f.contribution_actor_pp, ACTOR_ID, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO verification_records
               (verification_record_id,contribution_input_id,result,record_status,
                verified_by_participant_id,verified_by_user_id,verified_at,comment,
                supersedes_verification_id)
               VALUES(?,?,'VERIFIED','CURRENT',?,?,?,NULL,NULL)""",
            (foreign_verification, self.foreign_input, self.foreign_participant,
             self.foreign_user, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO acceptances
               (acceptance_id,contribution_input_id,decision,record_status,
                decided_by_participant_id,decided_by_user_id,decided_at,comment,
                supersedes_acceptance_id,parameters_json)
               VALUES(?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')""",
            (foreign_acceptance, self.foreign_input, self.foreign_participant,
             self.foreign_user, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO measurement_records
               (measurement_record_id,project_id,contribution_input_id,method_version_id,
                measured_value,unit,measured_at,recorded_at,status,created_by_user_id)
               VALUES(?,?,?,?,?,'UNIT',?,?,'RECORDED',?)""",
            (foreign_measurement, f.contribution_other_project, self.foreign_input,
             f.measurement_method_version, "4.0000", NOW, NOW, self.foreign_user),
        )
        f.contribution_db.execute(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
               VALUES(?,?,?,'UNIT','QUANTITY',NULL)""",
            (foreign_input_value, self.foreign_input, "3.0000"),
        )
        f.contribution_db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (foreign_contribution, f.contribution_other_project,
             self.foreign_participant, f.contribution_type, NOW, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (own_contribution, PROJECT_ID, f.owner_pp,
             f.contribution_type, NOW, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO contribution_valuations
               (contribution_valuation_id,contribution_id,amount,currency_or_unit,
                valuation_basis,valued_at,agreement_version_id,created_by_user_id,
                status,supersedes_valuation_id)
               VALUES(?,?,?,'EUR','Foreign valuation',?,NULL,?,'ACTIVE',NULL)""",
            (foreign_valuation, foreign_contribution, "50.00", NOW, self.foreign_user),
        )
        f.contribution_db.commit()

        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "verification_records", "acceptances", "measurement_records",
                "contribution_input_values", "contributions", "contribution_valuations",
                "contribution_ledger_entries", "audit_events",
            )
        }
        async with f.client() as client:
            calls = (
                ("contribution_input.verify", {
                    "contribution_input_id": uuid_text(f.owner_input),
                    "result": "VERIFIED",
                    "supersedes_record_id": uuid_text(foreign_verification),
                }),
                ("acceptance.decide", {
                    "contribution_input_id": uuid_text(f.owner_input),
                    "decision": "ACCEPTED",
                    "supersedes_record_id": uuid_text(foreign_acceptance),
                }),
                ("measurement.record", {
                    "contribution_input_id": uuid_text(f.process_input),
                    "method_version_id": uuid_text(f.measurement_method_version),
                    "measured_value": "8.0000", "unit": "UNIT", "measured_at": NOW,
                    "supersedes_measurement_record_id": uuid_text(foreign_measurement),
                }),
                ("contribution.recognize", {
                    "sources": [{
                        "contribution_input_id": uuid_text(f.owner_input),
                        "contribution_input_value_id": uuid_text(f.owner_input_value),
                        "allocated_value": "2.0000", "unit": "UNIT",
                        "source_role": "PRIMARY",
                    }],
                    "supersedes_contribution_id": uuid_text(foreign_contribution),
                }),
                ("contribution.recognize", {
                    "sources": [{
                        "contribution_input_id": uuid_text(f.owner_input),
                        "contribution_input_value_id": uuid_text(foreign_input_value),
                        "allocated_value": "1.0000", "unit": "UNIT",
                        "source_role": "PRIMARY",
                    }],
                }),
                ("valuation.create", {
                    "contribution_id": uuid_text(own_contribution),
                    "amount": "75.00", "currency_or_unit": "EUR",
                    "valuation_basis": "Must not supersede foreign valuation",
                    "supersedes_valuation_id": uuid_text(foreign_valuation),
                }),
            )
            for operation, payload in calls:
                result = await f.call(client, operation, payload)
                self.assertTrue(result.is_error, operation)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)

    async def test_contribution_recognition_rejects_foreign_nested_agreement_version(self):
        f = self.fixture
        f.contribution_grants.add("contribution.recognize")

        # owner_input is governed by a Project-A rule that requires valuation.
        # The nested AgreementVersion identifier below is a persisted Project-B
        # object, so the request must fail before Contribution/Valuation/Ledger
        # or audit rows can be written.
        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "contributions", "contribution_sources", "contribution_valuations",
                "contribution_ledger_entries", "audit_events",
            )
        }
        async with f.client() as client:
            result = await f.call(client, "contribution.recognize", {
                "sources": [{
                    "contribution_input_id": uuid_text(f.owner_input),
                    "contribution_input_value_id": uuid_text(f.owner_input_value),
                    "allocated_value": "2.0000",
                    "unit": "UNIT",
                    "source_role": "PRIMARY",
                }],
                "initial_valuation": {
                    "amount": "75.00",
                    "currency_or_unit": "EUR",
                    "valuation_basis": "Foreign AgreementVersion isolation test",
                    "agreement_version_id": uuid_text(self.foreign_version),
                },
            })
            self.assertTrue(result.is_error, result.content)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)

    async def test_contribution_recognition_rejects_foreign_shared_result_allocation_line(self):
        f = self.fixture
        f.contribution_grants.add("contribution.recognize")

        # Configure a valid Project-A source rule and a fully persisted,
        # confirmed Project-B allocation line. The only foreign identifier in
        # the MCP request is the nested shared_result_allocation_line_id.
        f.contribution_db.execute(
            """UPDATE agreement_contribution_rules
               SET shared_result_allocation_required=1,
                   allocation_unit_or_currency='UNIT',
                   allocation_value_role='QUANTITY'
               WHERE agreement_contribution_rule_id=?""",
            (f.owner_rule,),
        )
        f.contribution_db.execute(
            """UPDATE agreement_contribution_rules
               SET shared_result_allocation_required=1,
                   allocation_unit_or_currency='UNIT',
                   allocation_value_role='QUANTITY'
               WHERE agreement_contribution_rule_id=?""",
            (self.foreign_rule,),
        )
        foreign_value = uid(430)
        foreign_work_item = uid(431)
        foreign_allocation = uid(432)
        foreign_line = uid(433)
        f.contribution_db.execute(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
               VALUES(?,?,?,'UNIT','QUANTITY',NULL)""",
            (foreign_value, self.foreign_input, "4.0000"),
        )
        f.contribution_db.execute(
            """INSERT INTO work_items
               (work_item_id,project_id,title,description,status,created_at,created_by_user_id)
               VALUES(?,?,? ,NULL,'ACTIVE',?,?)""",
            (foreign_work_item, f.contribution_other_project,
             "Foreign allocation work item", NOW, self.foreign_user),
        )
        f.contribution_db.execute(
            """INSERT INTO shared_result_allocations
               (shared_result_allocation_id,project_id,work_item_id,agreement_version_id,
                agreement_contribution_rule_id,allocation_version_no,total_value,
                unit_or_currency,status,created_by_user_id,created_at,confirmed_at,
                reason,supersedes_allocation_id)
               VALUES(?,?,?,?,?,1,'4.0000','UNIT','DRAFT',?,?,NULL,?,NULL)""",
            (foreign_allocation, f.contribution_other_project, foreign_work_item,
             self.foreign_version, self.foreign_rule, self.foreign_user, NOW,
             "Foreign project allocation fixture"),
        )
        f.contribution_db.execute(
            """INSERT INTO shared_result_allocation_lines
               (shared_result_allocation_line_id,project_id,shared_result_allocation_id,
                project_participant_id,contribution_input_id,contribution_input_value_id,
                allocated_value,unit_or_currency,rationale)
               VALUES(?,?,?,?,?,?,?,'UNIT',?)""",
            (foreign_line, f.contribution_other_project, foreign_allocation,
             self.foreign_participant, self.foreign_input, foreign_value,
             "4.0000", "Foreign project allocation line fixture"),
        )
        f.contribution_db.execute(
            """UPDATE shared_result_allocations
               SET status='CONFIRMED',confirmed_at=? WHERE shared_result_allocation_id=?""",
            (NOW, foreign_allocation),
        )
        f.contribution_db.commit()

        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in (
                "contributions", "contribution_sources", "contribution_ledger_entries",
                "audit_events",
            )
        }
        async with f.client() as client:
            result = await f.call(client, "contribution.recognize", {
                "sources": [{
                    "contribution_input_id": uuid_text(f.owner_input),
                    "contribution_input_value_id": uuid_text(f.owner_input_value),
                    "allocated_value": "2.0000",
                    "unit": "UNIT",
                    "source_role": "PRIMARY",
                    "shared_result_allocation_line_id": uuid_text(foreign_line),
                }],
            })
            self.assertTrue(result.is_error, result.content)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)

    async def test_valuation_create_rejects_foreign_agreement_version(self):
        f = self.fixture
        f.contribution_grants.add("valuation.create")
        contribution_id = uid(440)
        source_id = uid(441)
        f.contribution_db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (contribution_id, PROJECT_ID, f.owner_pp, f.contribution_type, NOW, NOW),
        )
        f.contribution_db.execute(
            """INSERT INTO contribution_sources
               (contribution_source_id,contribution_id,contribution_input_id,
                contribution_input_value_id,allocated_value,unit,source_role,
                shared_result_allocation_line_id)
               VALUES(?,?,?,?,?,'UNIT','PRIMARY',NULL)""",
            (source_id, contribution_id, f.owner_input, f.owner_input_value, "2.0000"),
        )
        f.contribution_db.commit()

        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("contribution_valuations", "audit_events")
        }
        async with f.client() as client:
            result = await f.call(client, "valuation.create", {
                "contribution_id": uuid_text(contribution_id),
                "amount": "75.00",
                "currency_or_unit": "UNIT",
                "valuation_basis": "Foreign AgreementVersion isolation test",
                "agreement_version_id": uuid_text(self.foreign_version),
            })
            self.assertTrue(result.is_error, result.content)

        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)

    async def test_project_decision_rejects_foreign_participant_over_authenticated_mcp(self):
        f = self.fixture
        f.contribution_grants.add("project.decision.create")
        decision_id = uid(415)
        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("project_decisions", "project_decision_participants", "audit_events")
        }
        definition = f.project_decision_app.command_registry.get("project.decision.create")
        handler_spy = mock.Mock(wraps=definition.handler)
        object.__setattr__(definition, "handler", handler_spy)

        async with f.client() as client:
            result = await f.call(client, "project.decision.create", {
                "decision_id": uuid_text(decision_id),
                "title": "Cross-project participant must be rejected",
                "decision_text": "Project A cannot include a Project B participant",
                "rationale": None,
                "participants": [
                    uuid_text(f.contribution_actor_pp),
                    uuid_text(self.foreign_participant),
                ],
            })
            self.assertTrue(result.is_error)

        handler_spy.assert_called_once()
        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in before
        }
        self.assertEqual(after, before)
        self.assertEqual(
            f.contribution_db.execute(
                "SELECT COUNT(*) FROM project_decisions WHERE project_decision_id=?",
                (decision_id,),
            ).fetchone()[0],
            0,
        )

    async def test_all_14_client_callable_mcp_commands_deny_before_handlers_without_grants(self):
        f = self.fixture
        f.contribution_grants.clear()
        contribution_payloads = {
            "contribution_input.create_own": {
                "contribution_type_id": uuid_text(f.contribution_type),
                "input_kind": "WORK_RESULT", "description": "Denied command fixture",
            },
            "contribution_input.verify": {
                "contribution_input_id": uuid_text(f.process_input),
                "result": "VERIFIED", "comment": "Denied command fixture",
            },
            "acceptance.decide": {
                "contribution_input_id": uuid_text(f.process_input),
                "decision": "ACCEPTED", "comment": "Denied command fixture",
            },
            "contribution.recognize": {
                "sources": [{
                    "contribution_input_id": uuid_text(f.owner_input),
                    "contribution_input_value_id": uuid_text(f.owner_input_value),
                    "allocated_value": "1.0000", "unit": "UNIT",
                    "source_role": "PRIMARY",
                }],
            },
            "valuation.create": {
                "contribution_id": uuid_text(uid(450)),
                "amount": "1.00", "currency_or_unit": "EUR",
                "valuation_basis": "Denied command fixture",
            },
            "evidence.attach_own": {
                "contribution_input_id": uuid_text(f.owner_input),
                "evidence_id": uuid_text(f.own_evidence),
                "relation_description": "Denied command fixture",
            },
            "measurement.evidence.attach": {
                "measurement_record_id": uuid_text(f.measurement_record),
                "evidence_id": uuid_text(f.measurement_evidence),
                "relation_description": "Denied command fixture",
            },
            "ledger.adjust": {
                "source_entry_id": uuid_text(uid(451)),
                "reason": "Denied command fixture",
            },
            "measurement.record": {
                "contribution_input_id": uuid_text(f.process_input),
                "method_version_id": uuid_text(f.measurement_method_version),
                "measured_value": "1.00", "unit": "UNIT", "measured_at": NOW,
            },
        }
        agreement_payloads = {
            "agreement.create": {
                "agreement_id": uuid_text(uid(452)),
                "agreement_type": "COLLABORATION",
            },
            "agreement.party.add": {
                "agreement_id": uuid_text(f.owner_agreement),
                "agreement_party_id": uuid_text(uid(453)),
                "project_participant_id": uuid_text(f.owner_pp),
                "party_role": "EXECUTOR",
            },
            "agreement.party.remove": {
                "agreement_id": uuid_text(f.owner_agreement),
                "agreement_party_id": uuid_text(uid(454)),
            },
            "agreement.version.create_draft": {
                "agreement_id": uuid_text(f.owner_agreement),
                "agreement_version_id": uuid_text(uid(455)),
                "valid_from": "2026-12-21", "valid_to": None,
                "raw_agreed_text": "Denied command fixture",
                "parameterized_agreed_text": "{}", "change_reason": None,
            },
        }
        decision_payloads = {
            "project.decision.create": {
                "decision_id": uuid_text(uid(456)),
                "title": "Denied command fixture",
                "decision_text": "This command must be rejected before its handler",
                "rationale": None,
                "participants": [uuid_text(f.contribution_actor_pp)],
            },
        }
        payloads = {**contribution_payloads, **agreement_payloads, **decision_payloads}
        self.assertEqual(len(payloads), 14)

        command_apps = {
            **{name: f.contribution_app for name in contribution_payloads},
            **{name: f.agreement_app for name in agreement_payloads},
            **{name: f.project_decision_app for name in decision_payloads},
        }
        spies = {}
        for operation, app in command_apps.items():
            definition = app.command_registry.get(operation)
            spy = mock.Mock(wraps=definition.handler)
            object.__setattr__(definition, "handler", spy)
            spies[operation] = spy

        before_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        async with f.client() as client:
            for operation, payload in payloads.items():
                result = await f.call(client, operation, payload)
                self.assertTrue(result.is_error, operation)

        for operation, spy in spies.items():
            spy.assert_not_called()
        after_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        self.assertEqual(after_audit, before_audit)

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
