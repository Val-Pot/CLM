"""Contract tests for the concrete SQLite domain repository adapters."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteReadOnlySession
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.domain_ports import (
    ContributionInputReadRepository, ContributionInputRepository,
    EvidenceReadRepository, EvidenceRepository, AgreementRepository, AgreementReadRepository,
    AuthorizationRepository, LockRepository, MeasurementRepository,
    MeasurementReadRepository, WorkRepository, WorkReadRepository,
    ProjectDecisionRepository, ProjectDecisionReadRepository,
    ProjectIncomeRepository, ProjectIncomeReadRepository,
    CompensationRepository, CompensationReadRepository, LaborCompensationRepository, LaborCompensationReadRepository,
    SettlementRepository, SettlementReadRepository,
)
from tools.command_layer.core import CommandError

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class SQLiteDomainRepositoryAdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "domain.sqlite"
        self.db = sqlite3.connect(self.path)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.user, self.participant = uid(3), uid(4)
        self.type_id, self.input_id, self.value_id = uid(5), uid(6), uid(7)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "Adapter test", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "Adapter test", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,?,?)""",
            (self.participant, self.project, self.user, "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
            (self.type_id, "ADAPTER_TEST", "Adapter test", "ACTIVE"),
        )
        self.db.commit()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def test_labor_compensation_read_bundle_is_read_only_and_project_scoped(self):
        factory=SQLiteDomainRepositoryBundleFactory()
        with SQLiteReadOnlySession.open(self.path) as session:
            bundle=factory.for_read(session)
            self.assertIsInstance(bundle.labor_compensation,LaborCompensationReadRepository)
            self.assertEqual(bundle.labor_compensation.summary(self.project),())
            self.assertFalse(hasattr(bundle.labor_compensation,"apply"))

    def test_labor_compensation_cash_base_refunds_return_to_original_scope_slice(self):
        agreement_id,version_id,scope_id=uid(80),uid(81),uid(82)
        cash_id,allocation_id,refund_id=uid(83),uid(84),uid(85)
        with SQLiteUnitOfWork(self.db) as uow:
            repo=SQLiteDomainRepositoryBundleFactory().for_write(uow).labor_compensation
            uow.execute(
                """INSERT INTO agreements(agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
                   VALUES(?,?,'GENERAL','ACTIVE',?,?)""",
                (agreement_id,self.project,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO agreement_versions(agreement_version_id,agreement_id,version_no,status,valid_from,
                   raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
                   VALUES(?,?,1,'PUBLISHED','2026-01-01','agreed','{}',?,?)""",
                (version_id,agreement_id,NOW,self.user),
            )
            terms=repo.apply("labor_compensation.terms.configure",self.project,self.user,{
                "compensation_scope_id":scope_id,"agreement_version_id":version_id,
                "scope_type":"PARTICIPANT","scope_key":"participant:"+self.participant.hex(),
                "project_participant_id":self.participant,"currency":"USD",
                "hourly_rate":"10.00","risk_coefficient":"1.25","cash_base_percent":"50",
            },lambda:uid(86),NOW)
            self.assertEqual(terms["object_id"],scope_id)
            repo.apply("labor_compensation.cash.record",self.project,self.user,{
                "cash_contribution_id":cash_id,"project_participant_id":self.participant,
                "currency":"USD","amount":"100.00","received_at":NOW,
                "source_reference":"cash-source-001",
            },lambda:uid(87),NOW)
            repo.apply("labor_compensation.cash.allocate",self.project,self.user,{
                "cash_base_allocation_id":allocation_id,"cash_contribution_id":cash_id,
                "compensation_scope_id":scope_id,"amount":"80.00","allocated_at":NOW,
            },lambda:uid(88),NOW)
            repo.apply("labor_compensation.cash.refund",self.project,self.user,{
                "cash_base_refund_id":refund_id,"cash_contribution_id":cash_id,
                "currency":"USD","amount":"10.00","refunded_at":NOW,
                "source_reference":"cash-refund-001",
                "allocations":[{"cash_base_allocation_id":allocation_id,"amount":"10.00"}],
            },lambda:uid(89),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.cash.refund",self.project,self.user,{
                    "cash_base_refund_id":uid(90),"cash_contribution_id":cash_id,
                    "currency":"USD","amount":"71.00","refunded_at":NOW,
                    "source_reference":"cash-refund-002",
                    "allocations":[{"cash_base_allocation_id":allocation_id,"amount":"71.00"}],
                },lambda:uid(91),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.cash.allocate",self.project,self.user,{
                    "cash_base_allocation_id":uid(94),"cash_contribution_id":cash_id,
                    "compensation_scope_id":scope_id,"amount":"25.00","allocated_at":NOW,
                },lambda:uid(95),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.cash.allocate",self.project,self.user,{
                    "cash_base_allocation_id":uid(92),"cash_contribution_id":cash_id,
                    "compensation_scope_id":scope_id,"amount":"31.00","allocated_at":NOW,
                },lambda:uid(93),NOW)
            with self.assertRaises(sqlite3.IntegrityError):
                uow.execute("UPDATE compensation_scope_terms SET hourly_rate='99.00' WHERE compensation_scope_id=?",(scope_id,))
            uow._commit()

    def test_labor_compensation_rejects_inexact_money_and_float_inputs(self):
        from tools.command_layer.sqlite_domain_repositories import SQLiteLaborCompensationRepository
        for value in (1.25, True, float("nan"), float("inf")):
            with self.subTest(value=value):
                with self.assertRaises(CommandError):
                    SQLiteLaborCompensationRepository._amount(value)
        self.assertEqual(str(SQLiteLaborCompensationRepository._amount("1.25")),"1.25")

    def test_project_group_scope_requires_membership_at_cash_receipt_time(self):
        agreement_id,version_id,group_id,scope_id=uid(150),uid(151),uid(152),uid(153)
        with SQLiteUnitOfWork(self.db) as uow:
            repo=SQLiteDomainRepositoryBundleFactory().for_write(uow).labor_compensation
            uow.execute("INSERT INTO agreements(agreement_id,project_id,agreement_type,status,created_at,created_by_user_id) VALUES(?,?,'GENERAL','ACTIVE',?,?)",(agreement_id,self.project,NOW,self.user))
            uow.execute("INSERT INTO agreement_versions(agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id) VALUES(?,?,1,'PUBLISHED','2026-01-01','agreed','{}',?,?)",(version_id,agreement_id,NOW,self.user))
            repo.apply("labor_compensation.work_group.create",self.project,self.user,{"work_group_id":group_id,"group_key":"engineering","display_name":"Engineering"},lambda:uid(154),NOW)
            joined="2026-12-20T09:01:00.000000Z"
            repo.apply("labor_compensation.work_group.member.join",self.project,self.user,{"membership_event_id":uid(160),"work_group_id":group_id,"project_participant_id":self.participant,"occurred_at":joined},lambda:uid(161),NOW)
            repo.apply("labor_compensation.terms.configure",self.project,self.user,{"compensation_scope_id":scope_id,"agreement_version_id":version_id,"scope_type":"WORK_GROUP","scope_key":"engineering","project_participant_id":None,"currency":"USD","hourly_rate":"10.00","risk_coefficient":"1","cash_base_percent":"100","participant_shares":[{"project_participant_id":self.participant,"share_percent":"100"}]},lambda:uid(155),"2026-12-20T09:02:00.000000Z")
            repo.apply("labor_compensation.cash.record",self.project,self.user,{"cash_contribution_id":uid(156),"project_participant_id":self.participant,"currency":"USD","amount":"10.00","received_at":"2026-12-20T09:00:00.000000Z","source_reference":"group-cash-before-membership"},lambda:uid(157),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.cash.allocate",self.project,self.user,{"cash_base_allocation_id":uid(158),"cash_contribution_id":uid(156),"compensation_scope_id":scope_id,"amount":"10.00","allocated_at":NOW},lambda:uid(159),NOW)
            repo.apply("labor_compensation.cash.record",self.project,self.user,{"cash_contribution_id":uid(162),"project_participant_id":self.participant,"currency":"USD","amount":"10.00","received_at":"2026-12-20T09:02:00.000000Z","source_reference":"group-cash-after-membership"},lambda:uid(163),NOW)
            repo.apply("labor_compensation.cash.allocate",self.project,self.user,{"cash_base_allocation_id":uid(164),"cash_contribution_id":uid(162),"compensation_scope_id":scope_id,"amount":"10.00","allocated_at":"2026-12-20T09:03:00.000000Z"},lambda:uid(165),NOW)
            repo.apply("labor_compensation.work_group.member.leave",self.project,self.user,{"membership_event_id":uid(166),"work_group_id":group_id,"project_participant_id":self.participant,"occurred_at":"2026-12-20T09:04:00.000000Z"},lambda:uid(167),NOW)
            repo.apply("labor_compensation.cash.record",self.project,self.user,{"cash_contribution_id":uid(168),"project_participant_id":self.participant,"currency":"USD","amount":"10.00","received_at":"2026-12-20T09:05:00.000000Z","source_reference":"group-cash-after-leave"},lambda:uid(169),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.cash.allocate",self.project,self.user,{"cash_base_allocation_id":uid(170),"cash_contribution_id":uid(168),"compensation_scope_id":scope_id,"amount":"10.00","allocated_at":"2026-12-20T09:06:00.000000Z"},lambda:uid(171),NOW)
            type_id, type_scope_id = uid(172), uid(173)
            repo.apply("labor_compensation.participation_type.create",self.project,self.user,{"participation_type_id":type_id,"type_key":"founding","display_name":"Founding participant"},lambda:uid(174),NOW)
            repo.apply("labor_compensation.participation_type.member.join",self.project,self.user,{"membership_event_id":uid(175),"participation_type_id":type_id,"project_participant_id":self.participant,"occurred_at":"2026-12-20T09:07:00.000000Z"},lambda:uid(176),NOW)
            repo.apply("labor_compensation.terms.configure",self.project,self.user,{"compensation_scope_id":type_scope_id,"agreement_version_id":version_id,"scope_type":"PARTICIPATION_TYPE","scope_key":"founding","project_participant_id":None,"currency":"USD","hourly_rate":"10.00","risk_coefficient":"1","cash_base_percent":"100","participant_shares":[{"project_participant_id":self.participant,"share_percent":"100"}]},lambda:uid(177),NOW)
            repo.apply("labor_compensation.cash.record",self.project,self.user,{"cash_contribution_id":uid(178),"project_participant_id":self.participant,"currency":"USD","amount":"10.00","received_at":"2026-12-20T09:08:00.000000Z","source_reference":"type-cash-after-membership"},lambda:uid(179),NOW)
            repo.apply("labor_compensation.cash.allocate",self.project,self.user,{"cash_base_allocation_id":uid(180),"cash_contribution_id":uid(178),"compensation_scope_id":type_scope_id,"amount":"10.00","allocated_at":"2026-12-20T09:09:00.000000Z"},lambda:uid(181),NOW)
            uow._commit()

    def test_labor_compensation_accrual_fifo_payout_cancellation_and_reinvestment(self):
        agreement_id,version_id,rule_id=uid(100),uid(101),uid(102)
        method_id,method_version_id=uid(103),uid(104)
        input_id,contribution_id,source_id=uid(105),uid(106),uid(107)
        measurement_id,acceptance_id=uid(108),uid(109)
        input_id_b,source_id_b,measurement_id_b,acceptance_id_b=uid(139),uid(140),uid(141),uid(142)
        source_row_ids=iter((uid(143),uid(144)))
        scope_id,cash_id,allocation_id=uid(110),uid(111),uid(112)
        accrual_id,request_a,request_b=uid(113),uid(114),uid(115)
        with SQLiteUnitOfWork(self.db) as uow:
            repo=SQLiteDomainRepositoryBundleFactory().for_write(uow).labor_compensation
            uow.execute(
                """INSERT INTO agreements(agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
                   VALUES(?,?,'GENERAL','ACTIVE',?,?)""",
                (agreement_id,self.project,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO agreement_versions(agreement_version_id,agreement_id,version_no,status,valid_from,
                   raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
                   VALUES(?,?,1,'PUBLISHED','2026-01-01','agreed','{}',?,?)""",
                (version_id,agreement_id,NOW,self.user),
            )
            uow.execute(
                "INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
                (method_id,"LABOR_COMP_TEST","Labor compensation test"),
            )
            uow.execute(
                """INSERT INTO method_versions(method_version_id,measurement_method_id,version_no,status,definition,
                   valid_from,created_at,created_by_user_id) VALUES(?,?,1,'ACTIVE','{}','2026-01-01',?,?)""",
                (method_version_id,method_id,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO agreement_contribution_rules(agreement_contribution_rule_id,agreement_version_id,
                   contribution_type_id,method_version_id,measurement_required,acceptance_required,valuation_required)
                   VALUES(?,?,?,?,1,1,0)""",
                (rule_id,version_id,self.type_id,method_version_id),
            )
            uow.execute(
                """INSERT INTO contribution_inputs(contribution_input_id,project_id,project_participant_id,
                   agreement_contribution_rule_id,contribution_type_id,input_kind,description,occurred_at,submitted_at,
                   submitted_by_user_id,status,parameters_json)
                   VALUES(?,?,?,?,?,'WORK_RESULT','accepted work',NULL,?,?,'SUBMITTED','{}')""",
                (input_id,self.project,self.participant,rule_id,self.type_id,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO contribution_inputs(contribution_input_id,project_id,project_participant_id,
                   agreement_contribution_rule_id,contribution_type_id,input_kind,description,occurred_at,submitted_at,
                   submitted_by_user_id,status,parameters_json)
                   VALUES(?,?,?,?,?,'WORK_RESULT','second accepted work',NULL,?,?,'SUBMITTED','{}')""",
                (input_id_b,self.project,self.participant,rule_id,self.type_id,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO contributions(contribution_id,project_id,project_participant_id,contribution_type_id,
                   recognized_at,status,created_at,supersedes_contribution_id)
                   VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
                (contribution_id,self.project,self.participant,self.type_id,NOW,NOW),
            )
            uow.execute(
                """INSERT INTO contribution_sources(contribution_source_id,contribution_id,contribution_input_id,
                   contribution_input_value_id,allocated_value,unit,source_role,shared_result_allocation_line_id)
                   VALUES(?,?,?,NULL,NULL,NULL,'PRIMARY',NULL)""",
                (source_id,contribution_id,input_id),
            )
            uow.execute(
                """INSERT INTO contribution_sources(contribution_source_id,contribution_id,contribution_input_id,
                   contribution_input_value_id,allocated_value,unit,source_role,shared_result_allocation_line_id)
                   VALUES(?,?,?,NULL,NULL,NULL,'SECONDARY',NULL)""",
                (source_id_b,contribution_id,input_id_b),
            )
            uow.execute(
                """INSERT INTO measurement_records(measurement_record_id,project_id,contribution_input_id,
                   method_version_id,measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
                   supersedes_measurement_record_id)
                   VALUES(?,?,?,?,?,'NORM_HOUR',?,?,'CURRENT',?,NULL)""",
                (measurement_id,self.project,input_id,method_version_id,"10.0",NOW,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO measurement_records(measurement_record_id,project_id,contribution_input_id,
                   method_version_id,measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
                   supersedes_measurement_record_id)
                   VALUES(?,?,?,?,?,'NORM_HOUR',?,?,'CURRENT',?,NULL)""",
                (measurement_id_b,self.project,input_id_b,method_version_id,"5.0",NOW,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO acceptances(acceptance_id,contribution_input_id,decision,record_status,
                   decided_by_participant_id,decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
                   VALUES(?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')""",
                (acceptance_id,input_id,self.participant,self.user,NOW),
            )
            uow.execute(
                """INSERT INTO acceptances(acceptance_id,contribution_input_id,decision,record_status,
                   decided_by_participant_id,decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
                   VALUES(?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')""",
                (acceptance_id_b,input_id_b,self.participant,self.user,NOW),
            )
            repo.apply("labor_compensation.terms.configure",self.project,self.user,{
                "compensation_scope_id":scope_id,"agreement_version_id":version_id,
                "scope_type":"PARTICIPANT","scope_key":"participant:"+self.participant.hex(),
                "project_participant_id":self.participant,"currency":"USD",
                "hourly_rate":"20.00","risk_coefficient":"1","cash_base_percent":"100",
            },lambda:uid(116),NOW)
            repo.apply("labor_compensation.cash.record",self.project,self.user,{
                "cash_contribution_id":cash_id,"project_participant_id":self.participant,
                "currency":"USD","amount":"300.00","received_at":NOW,"source_reference":"cash-e2e-001",
            },lambda:uid(117),NOW)
            repo.apply("labor_compensation.cash.allocate",self.project,self.user,{
                "cash_base_allocation_id":allocation_id,"cash_contribution_id":cash_id,
                "compensation_scope_id":scope_id,"amount":"300.00","allocated_at":NOW,
            },lambda:uid(118),NOW)
            accrued=repo.apply("labor_compensation.labor.accrue",self.project,self.user,{
                "labor_accrual_id":accrual_id,"contribution_id":contribution_id,
                "compensation_scope_id":scope_id,
            },lambda:next(source_row_ids),NOW)
            self.assertEqual(accrued["object_id"],accrual_id)
            row=uow.execute("SELECT accepted_norm_hours,amount FROM labor_accruals WHERE labor_accrual_id=?",(accrual_id,)).fetchone()
            self.assertEqual(row,("15.0","300.00"))
            source_evidence=uow.execute("SELECT contribution_input_id,accepted_norm_hours FROM labor_accrual_sources WHERE labor_accrual_id=? ORDER BY contribution_input_id",(accrual_id,)).fetchall()
            self.assertEqual(source_evidence,[(input_id,"10.0"),(input_id_b,"5.0")])
            # A recognized Contribution can feed only one accrual across all scopes.
            group_id, second_scope_id = uid(145), uid(146)
            repo.apply("labor_compensation.work_group.create",self.project,self.user,{
                "work_group_id":group_id,"group_key":"secondary","display_name":"Secondary",
            },lambda:uid(147),NOW)
            repo.apply("labor_compensation.work_group.member.join",self.project,self.user,{
                "membership_event_id":uid(148),"work_group_id":group_id,
                "project_participant_id":self.participant,"occurred_at":NOW,
            },lambda:uid(149),NOW)
            repo.apply("labor_compensation.terms.configure",self.project,self.user,{
                "compensation_scope_id":second_scope_id,"agreement_version_id":version_id,
                "scope_type":"WORK_GROUP","scope_key":"secondary","project_participant_id":None,
                "currency":"USD","hourly_rate":"20.00","risk_coefficient":"1","cash_base_percent":"100",
                "participant_shares":[{"project_participant_id":self.participant,"share_percent":"100"}],
            },lambda:uid(150),NOW)
            with self.assertRaises(CommandError) as duplicate_accrual:
                repo.apply("labor_compensation.labor.accrue",self.project,self.user,{
                    "labor_accrual_id":uid(149),"contribution_id":contribution_id,
                    "compensation_scope_id":second_scope_id,
                },lambda:uid(150),NOW)
            self.assertEqual(duplicate_accrual.exception.code,"STATE_CONFLICT")
            self.assertEqual(uow.execute(
                "SELECT COUNT(*) FROM labor_accruals WHERE project_id=? AND contribution_id=?",
                (self.project,contribution_id),
            ).fetchone()[0],1)
            repo.apply("labor_compensation.payout.request",self.project,self.user,{
                "payout_request_id":request_a,"labor_accrual_id":accrual_id,"amount":"100.00",
            },lambda:uid(120),NOW)
            repo.apply("labor_compensation.payout.request",self.project,self.user,{
                "payout_request_id":request_b,"labor_accrual_id":accrual_id,"amount":"100.00",
            },lambda:uid(121),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.payout.execute",self.project,self.user,{
                    "payout_execution_id":uid(122),"payout_request_id":request_b,"amount":"10.00",
                    "currency":"USD","executed_at":NOW,"evidence_reference":"transfer-b",
                },lambda:uid(123),NOW)
            repo.apply("labor_compensation.payout.execute",self.project,self.user,{
                "payout_execution_id":uid(124),"payout_request_id":request_a,"amount":"60.00",
                "currency":"USD","executed_at":NOW,"evidence_reference":"transfer-a-1",
            },lambda:uid(125),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.payout.execute",self.project,self.user,{
                    "payout_execution_id":uid(126),"payout_request_id":request_a,"amount":"50.00",
                    "currency":"USD","executed_at":NOW,"evidence_reference":"transfer-a-2",
                },lambda:uid(127),NOW)
            repo.apply("labor_compensation.payout.cancel",self.project,self.user,{
                "payout_cancellation_id":uid(128),"payout_request_id":request_a,
                "amount":"40.00","cancelled_at":NOW,"reason":"remaining amount not payable",
            },lambda:uid(129),NOW)
            repo.apply("labor_compensation.payout.execute",self.project,self.user,{
                "payout_execution_id":uid(130),"payout_request_id":request_b,"amount":"100.00",
                "currency":"USD","executed_at":NOW,"evidence_reference":"transfer-b",
            },lambda:uid(131),NOW)
            repo.apply("labor_compensation.reinvestment.record",self.project,self.user,{
                "reinvestment_id":uid(132),"labor_accrual_id":accrual_id,
                "amount":"40.00","decision_reference":"decision-reinvest-001",
            },lambda:uid(133),NOW)
            with self.assertRaises(CommandError):
                repo.apply("labor_compensation.reinvestment.record",self.project,self.user,{
                    "reinvestment_id":uid(134),"labor_accrual_id":accrual_id,
                    "amount":"100.01","decision_reference":"decision-reinvest-002",
                },lambda:uid(135),NOW)
            summary=repo.summary(self.project,self.participant,"USD")
            self.assertEqual(summary,((self.participant,"USD","300.00","160.00","0.00","40.00","300.00","100.00"),))
            uow._commit()

    def test_labor_compensation_schema_enforces_append_only_facts(self):
        expected={
            "trg_compensation_scope_terms_immutable_update",
            "trg_cash_contributions_immutable_update",
            "trg_cash_base_allocations_immutable_update",
            "trg_cash_base_refunds_immutable_update",
            "trg_cash_base_refund_allocations_immutable_update",
            "trg_labor_accruals_immutable_update",
            "trg_compensation_payout_requests_immutable_update",
            "trg_compensation_payout_executions_immutable_update",
            "trg_compensation_payout_cancellations_immutable_update",
            "trg_compensation_reinvestments_immutable_update",
            "trg_project_work_group_membership_events_no_update",
            "trg_project_work_group_membership_events_no_delete",
            "trg_project_participation_type_membership_events_no_update",
            "trg_project_participation_type_membership_events_no_delete",
            "trg_labor_accrual_sources_no_update",
            "trg_labor_accrual_sources_no_delete",
        }
        found={row[0] for row in self.db.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        )}
        self.assertTrue(expected.issubset(found))

    def test_write_bundle_uses_shared_uow_and_persists_input_and_values(self):
        factory = SQLiteDomainRepositoryBundleFactory()
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            bundle = factory.for_write(uow)
            self.assertIsInstance(bundle.contribution_inputs, ContributionInputRepository)
            self.assertIsInstance(bundle.evidence, EvidenceRepository)
            self.assertIsInstance(bundle.measurements, MeasurementRepository)
            self.assertIsInstance(bundle.project_decisions, ProjectDecisionRepository)
            self.assertIsInstance(bundle.work, WorkRepository)
            self.assertIsInstance(bundle.project_income, ProjectIncomeRepository)
            self.assertIsInstance(bundle.compensation, CompensationRepository)
            self.assertIsInstance(bundle.labor_compensation, LaborCompensationRepository)
            self.assertIsInstance(bundle.settlements, SettlementRepository)
            self.assertEqual(bundle.projects.get_workspace_id(self.project), self.workspace)
            participant = bundle.memberships.get_active_participant(self.project, self.user)
            self.assertEqual(participant[0], self.participant)
            bundle.contribution_inputs.create_input({
                "id": self.input_id, "project_id": self.project,
                "participant_id": self.participant, "type_id": self.type_id,
                "input_kind": "WORK_RESULT", "description": "adapter write",
                "occurred_at": None, "submitted_at": NOW,
                "submitted_by_user_id": self.user, "parameters_json": "{}",
            })
            bundle.contribution_inputs.add_input_values(self.input_id, ({
                "id": self.value_id, "value": "2.5000", "unit": "HOUR",
                "value_role": "EFFORT", "currency_code": None,
            },))
            self.assertEqual(
                bundle.contribution_inputs.get_own_input_owner(self.project, self.input_id),
                (self.user, "ACTIVE", None),
            )
            self.assertEqual(
                bundle.contribution_inputs.list_input_values((self.input_id,)),
                ((self.value_id, self.input_id, "2.5000", "HOUR", "EFFORT", None),),
            )
            uow._commit()
        row = self.db.execute(
            "SELECT description,status FROM contribution_inputs WHERE contribution_input_id=?",
            (self.input_id,),
        ).fetchone()
        self.assertEqual(row, ("adapter write", "SUBMITTED"))
        value = self.db.execute(
            "SELECT value,unit,value_role FROM contribution_input_values WHERE contribution_input_id=?",
            (self.input_id,),
        ).fetchone()
        self.assertEqual(value, ("2.5000", "HOUR", "EFFORT"))


    def test_evidence_port_scopes_storage_and_attachment_operations(self):
        input_id, evidence_id, link_id = uid(60), uid(61), uid(62)
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,
                agreement_contribution_rule_id,contribution_type_id,input_kind,
                description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,NULL,?,?,?,?,?,?,'SUBMITTED','{}')""",
            (input_id,self.project,self.participant,self.type_id,"WORK_RESULT","Evidence parent",None,NOW,self.user),
        )
        self.db.execute(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,created_at)
               VALUES(?,?,?,'DOCUMENT','CI_PRIVATE',?,?)""",
            (evidence_id,self.project,self.user,"evidence/"+("a"*32),NOW),
        )
        self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            self.assertIsNone(bundle.evidence.find_registered_storage_object(
                self.project,"CI_PRIVATE","missing",
            ))
            self.assertIsNotNone(bundle.evidence.get_evidence_in_project(self.project,evidence_id))
            self.assertFalse(bundle.evidence.has_input_attachment(input_id,evidence_id))
            bundle.evidence.attach_to_contribution_input({
                "id":link_id,"project_id":self.project,"input_id":input_id,
                "evidence_id":evidence_id,"relation_description":"supports",
            })
            self.assertTrue(bundle.evidence.has_input_attachment(input_id,evidence_id))
            self.assertEqual(
                bundle.evidence.get_attached_storage_locator(
                    self.project,"CONTRIBUTION_INPUT",input_id,evidence_id,
                ),
                ("CI_PRIVATE","evidence/"+("a"*32)),
            )
            with self.assertRaises(CommandError):
                bundle.evidence.get_attached_storage_locator(
                    self.project,"UNSUPPORTED",input_id,evidence_id,
                )
            uow._commit()

    def test_contribution_input_rule_assignment_port_reads_and_appends_history(self):
        input_id, profile_id, profile_assignment_id = uid(70), uid(71), uid(72)
        agreement_id, version_id, rule_id, assignment_id = uid(73), uid(74), uid(75), uid(76)
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            repo = bundle.contribution_inputs
            repo.create_input({
                "id":input_id,"project_id":self.project,"participant_id":self.participant,
                "type_id":self.type_id,"input_kind":"WORK_RESULT","description":"rule port",
                "occurred_at":None,"submitted_at":NOW,"submitted_by_user_id":self.user,
                "parameters_json":"{}",
            })
            uow.execute(
                """INSERT INTO project_process_profile_versions
                   (project_process_profile_version_id,project_id,version_no,profile_code,
                    specification_revision,valid_from,created_by_user_id,created_at,reason)
                   VALUES(?,?,1,'BASIC','CI-1',?,?,?,?)""",
                (profile_id,self.project,NOW,self.user,NOW,"profile fixture"),
            )
            uow.execute(
                """INSERT INTO contribution_input_profile_assignments
                   (contribution_input_profile_assignment_id,project_id,contribution_input_id,
                    project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason)
                   VALUES(?,?,?,?,?,NULL,?,?)""",
                (profile_assignment_id,self.project,input_id,profile_id,NOW,self.user,"initial profile"),
            )
            uow.execute(
                """INSERT INTO agreements
                   (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
                   VALUES(?,?, 'CI','ACTIVE',?,?)""",
                (agreement_id,self.project,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO agreement_versions
                   (agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,
                    parameterized_agreed_text,created_at,created_by_user_id)
                   VALUES(?,?,1,'ACTIVE','2026-01-01','fixture','{}',?,?)""",
                (version_id,agreement_id,NOW,self.user),
            )
            uow.execute(
                """INSERT INTO agreement_contribution_rules
                   (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                    method_version_id,measurement_required,acceptance_required,valuation_required)
                   VALUES(?,?,?,NULL,0,1,0)""",
                (rule_id,version_id,self.type_id),
            )
            self.assertEqual(repo.list_current_rule_assignments(self.project,input_id),())
            context = repo.get_rule_assignment_context(self.project,input_id,rule_id)
            self.assertEqual(context[:4],(self.project,self.type_id,NOW,"SUBMITTED"))
            self.assertEqual(repo.get_profile_code_at_submission(self.project,input_id,NOW),("BASIC",))
            self.assertEqual(repo.get_rule_assignment_flags(rule_id),(0,0))
            self.assertFalse(repo.has_rule_assignment_downstream(input_id))
            repo.create_rule_assignment({
                "id":assignment_id,"project_id":self.project,"input_id":input_id,
                "rule_id":rule_id,"supersedes_id":None,"assigned_by_user_id":self.user,
                "assigned_at":NOW,"reason":"fixture assignment",
            })
            self.assertEqual(repo.list_current_rule_assignments(self.project,input_id),((assignment_id,),))
            self.assertIsNone(repo.get_rule_assignment_context(uid(99),input_id,rule_id))
            uow._commit()

    def test_agreement_write_port_persists_draft_aggregate_on_shared_uow(self):
        factory = SQLiteDomainRepositoryBundleFactory()
        agreement_id, party_id, version_id = uid(30), uid(31), uid(32)
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            bundle = factory.for_write(uow)
            repo = bundle.agreements
            self.assertIsInstance(repo, AgreementRepository)
            repo.create_agreement({
                "id": agreement_id, "project_id": self.project,
                "agreement_type": "COLLABORATION", "created_at": NOW,
                "created_by_user_id": self.user,
            })
            repo.add_party({
                "id": party_id, "project_id": self.project,
                "agreement_id": agreement_id,
                "project_participant_id": self.participant,
                "party_role": "CONTRIBUTOR",
            })
            self.assertEqual(repo.get_agreement_in_project(self.project, agreement_id)[2], "DRAFT")
            self.assertTrue(repo.party_exists(self.project, agreement_id, party_id))
            self.assertEqual(repo.count_parties(agreement_id), 1)
            self.assertFalse(repo.has_non_draft_version(agreement_id))
            self.assertEqual(repo.next_version_number(agreement_id), 1)
            repo.create_draft_version({
                "id": version_id, "agreement_id": agreement_id, "version_no": 1,
                "valid_from": "2027-01-01", "valid_to": None,
                "raw_agreed_text": "Raw", "parameterized_agreed_text": "Final",
                "raw_text_hash": b"r" * 32, "parameterized_text_hash": b"p" * 32,
                "created_at": NOW, "created_by_user_id": self.user,
                "change_reason": None,
            })
            self.assertEqual(repo.next_version_number(agreement_id), 2)
            uow._commit()
        self.assertEqual(
            self.db.execute("SELECT status,version_no FROM agreement_versions WHERE agreement_version_id=?",
                            (version_id,)).fetchone(),
            ("DRAFT", 1),
        )

    def test_agreement_read_port_has_no_mutation_capabilities(self):
        agreement_id = uid(33)
        self.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,?,'DRAFT',?,?)""",
            (agreement_id, self.project, "COLLABORATION", NOW, self.user),
        )
        self.db.commit()
        with SQLiteReadOnlySession.open(self.path) as session:
            repo = SQLiteDomainRepositoryBundleFactory().for_read(session).agreements
            self.assertIsInstance(repo, AgreementReadRepository)
            self.assertEqual(repo.get_agreement_in_project(self.project, agreement_id)[2], "DRAFT")
            self.assertFalse(hasattr(repo, "create_agreement"))
            self.assertFalse(hasattr(repo, "add_party"))
            self.assertFalse(hasattr(repo, "remove_party"))
            self.assertFalse(hasattr(repo, "create_draft_version"))

    def test_authorization_adapter_resolves_only_manifest_approved_grants(self):
        role_id, assignment_id = uid(40), uid(41)
        self.db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            (role_id, "CONTRIBUTOR", "Contributor"),
        )
        self.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,assigned_by_user_id)
               VALUES(?,?,?,?,?)""",
            (assignment_id, self.participant, role_id, "2026-12-01T00:00:00.000000Z", self.user),
        )
        self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            self.assertIsInstance(bundle.authorization, AuthorizationRepository)
            facts = bundle.authorization.resolve_command_facts(
                self.user, self.project, "evidence.view", now=NOW
            )
            self.assertTrue(facts.direct_grant_valid)
            self.assertEqual(facts.grant_permission_code, "evidence.view")
            denied = bundle.authorization.resolve_command_facts(
                self.user, self.project, "project.view", now=NOW
            )
            self.assertIsNone(denied)
            uow._commit()

    def test_lock_adapter_is_transaction_bound_and_validates_targets(self):
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            self.assertIsInstance(bundle.locks, LockRepository)
            bundle.locks.lock_project_anchor(self.project)
            with self.assertRaises(CommandError) as missing:
                bundle.locks.lock_resource("ContributionInput", self.input_id)
            self.assertEqual(missing.exception.code, "NOT_FOUND")
            with self.assertRaises(CommandError) as unsupported:
                bundle.locks.lock_resource("UnknownResource", self.input_id)
            self.assertEqual(unsupported.exception.code, "INVALID_REQUEST")
            uow._commit()

    def test_read_bundle_exposes_read_only_authorization_repository(self):
        with SQLiteReadOnlySession.open(self.path) as session:
            bundle = SQLiteDomainRepositoryBundleFactory().for_read(session)
            self.assertIsInstance(bundle.authorization, AuthorizationRepository)
            self.assertFalse(hasattr(bundle.authorization, "lock_project_anchor"))
            self.assertFalse(hasattr(bundle.authorization, "create_role_assignment"))

    def test_bundle_rejects_inactive_transaction(self):
        factory = SQLiteDomainRepositoryBundleFactory()
        uow = SQLiteUnitOfWork(self.db)
        with self.assertRaises(CommandError):
            factory.for_write(uow)

    def test_read_bundle_is_read_only_and_lists_project_inputs(self):
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,
                agreement_contribution_rule_id,contribution_type_id,input_kind,
                description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,NULL,?,?,?,?,?,?,'SUBMITTED','{}')""",
            (self.input_id, self.project, self.participant, self.type_id,
             "WORK_RESULT", "read adapter", None, NOW, self.user),
        )
        self.db.commit()
        with SQLiteReadOnlySession.open(self.path) as session:
            bundle = SQLiteDomainRepositoryBundleFactory().for_read(session)
            self.assertIsInstance(bundle.contribution_inputs, ContributionInputReadRepository)
            self.assertIsInstance(bundle.evidence, EvidenceReadRepository)
            self.assertIsInstance(bundle.measurements, MeasurementReadRepository)
            self.assertIsInstance(bundle.project_decisions, ProjectDecisionReadRepository)
            self.assertFalse(hasattr(bundle.project_decisions, "create_decision"))
            self.assertEqual(bundle.measurements.list_project_measurements(self.project, {}), ())
            self.assertIsInstance(bundle.work, WorkReadRepository)
            self.assertIsInstance(bundle.project_income, ProjectIncomeReadRepository)
            self.assertIsInstance(bundle.compensation, CompensationReadRepository)
            self.assertIsInstance(bundle.settlements, SettlementReadRepository)
            self.assertFalse(hasattr(bundle.project_income, "record_income_event"))
            self.assertFalse(hasattr(bundle.compensation, "create_obligation"))
            self.assertFalse(hasattr(bundle.settlements, "create_settlement"))
            self.assertFalse(hasattr(bundle.work, "create_work_item"))
            self.assertFalse(hasattr(bundle.measurements, "create_measurement"))
            self.assertFalse(hasattr(bundle.contribution_inputs, "create_input"))
            self.assertFalse(hasattr(bundle.evidence, "register_evidence"))
            rows = bundle.contribution_inputs.list_project_inputs(self.project, {})
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0][0], self.input_id)
            values = bundle.contribution_inputs.list_input_values((self.input_id,))
            self.assertEqual(values, ())
            self.assertEqual(bundle.contribution_inputs.list_input_values(()), ())
            with self.assertRaises(CommandError):
                session._execute("DELETE FROM contribution_inputs")

    def test_read_bundle_rejects_closed_session(self):
        session = SQLiteReadOnlySession.open(self.path)
        session.close()
        with self.assertRaises(CommandError):
            SQLiteDomainRepositoryBundleFactory().for_read(session)


    def test_sqlite_lock_port_validates_project_and_typed_resource_targets(self):
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            self.assertIsInstance(bundle.locks, LockRepository)
            bundle.locks.lock_project_anchor(self.project)
            bundle.contribution_inputs.create_input({
                "id": self.input_id, "project_id": self.project,
                "participant_id": self.participant, "type_id": self.type_id,
                "input_kind": "WORK_RESULT", "description": "lock target",
                "occurred_at": None, "submitted_at": NOW,
                "submitted_by_user_id": self.user, "parameters_json": "{}",
            })
            bundle.locks.lock_resource("ContributionInput", self.input_id)
            with self.assertRaises(CommandError) as missing:
                bundle.locks.lock_project_anchor(uid(90))
            self.assertEqual(missing.exception.code, "NOT_FOUND")
            with self.assertRaises(CommandError) as unknown:
                bundle.locks.lock_resource("UnknownResource", self.input_id)
            self.assertEqual(unknown.exception.code, "INVALID_REQUEST")
            with self.assertRaises(CommandError) as absent:
                bundle.locks.lock_resource("ContributionInput", uid(91))
            self.assertEqual(absent.exception.code, "NOT_FOUND")
            uow._commit()


    def test_nested_contract_references_fail_closed_when_version_belongs_to_another_project(self):
        foreign_project, foreign_agreement, foreign_version = uid(80), uid(81), uid(82)
        foreign_rule, work_item, input_id, work_log = uid(83), uid(84), uid(85), uid(86)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (foreign_project,self.workspace,"Foreign project","ACTIVE",NOW),
        )
        self.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?, 'CI','ACTIVE',?,?)""",
            (foreign_agreement,foreign_project,NOW,self.user),
        )
        self.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'PUBLISHED','2026-01-01','foreign','{}',?,?)""",
            (foreign_version,foreign_agreement,NOW,self.user),
        )
        self.db.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required)
               VALUES(?,?,?,NULL,0,1,0)""",
            (foreign_rule,foreign_version,self.type_id),
        )
        self.db.execute(
            """INSERT INTO work_items
               (work_item_id,project_id,title,description,status,created_at,created_by_user_id)
               VALUES(?,?,?,'fixture','OPEN',?,?)""",
            (work_item,self.project,"Local work item",NOW,self.user),
        )
        # Simulate a corrupted persisted relation beyond the normal schema trigger.
        self.db.execute("DROP TRIGGER trg_work_item_agreement_project")
        self.db.execute(
            "INSERT INTO work_item_agreements(work_item_id,agreement_version_id) VALUES(?,?)",
            (work_item,foreign_version),
        )
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,
                agreement_contribution_rule_id,contribution_type_id,input_kind,
                description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,'WORK_RESULT','cross-project rule',NULL,?,?,'ACCEPTED','{}')""",
            (input_id,self.project,self.participant,foreign_rule,self.type_id,NOW,self.user),
        )
        self.db.execute(
            """INSERT INTO work_logs
               (work_log_id,project_id,work_item_id,project_participant_id,
                contribution_input_id,created_by_user_id,started_at,ended_at,
                quantity,unit,description,created_at,status)
               VALUES(?,?,?,?,?,?,?,NULL,NULL,NULL,'fixture',?,'ACTIVE')""",
            (work_log,self.project,work_item,self.participant,input_id,self.user,NOW,NOW),
        )
        self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            bundle = SQLiteDomainRepositoryBundleFactory().for_write(uow)
            self.assertIsNone(bundle.agreements.get_recognition_source_context(self.project,input_id))
            self.assertIsNone(bundle.reviews.get_contract_work_review_subject(
                self.project,foreign_agreement,input_id,
            ))
            uow._rollback()


if __name__ == "__main__":
    unittest.main()
