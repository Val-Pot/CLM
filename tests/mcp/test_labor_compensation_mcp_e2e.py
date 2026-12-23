"""Authenticated MCP-to-SQLite E2E for the complete labor-compensation lifecycle.

This exercises the CI-only fixed catalog with test-only grants. It does not
publish production MCP tools or approve the candidate ACL extension.
"""
from contextlib import AsyncExitStack
from types import SimpleNamespace
import unittest
import uuid

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.labor_compensation_application import (
    COMMANDS, SUMMARY_QUERY, build_labor_compensation_application,
)
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.catalog_business_server import create_ci_authenticated_catalog_business_app
from tools.mcp_server.operation_dto_contracts import OPERATION_ENDPOINTS, OPERATION_SURFACES
from tests.contract_lifecycle_application_e2e_test import ContractLifecycleE2ETests, uid


NOW = "2026-12-20T09:00:00.000000Z"


def uuid_text(value):
    return str(uuid.UUID(bytes=value))


class LaborVerifier:
    def verify(self, token):
        if token not in {"founder", "executor", "executor_two"}:
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://labor-ci.example", token),
            frozenset({"clm:mcp"}),
        )


class LaborIdentityResolver:
    def __init__(self, founder_user, executor_user, executor_two_user):
        self.users = {"founder": founder_user, "executor": executor_user, "executor_two": executor_two_user}

    def resolve(self, identity):
        user_id = self.users.get(identity.subject)
        if user_id is None:
            raise CommandError("FORBIDDEN", "unmapped CI identity")
        return ActorContext(user_id)


class EmptyEndpoint:
    def handle(self, request, actor):
        raise AssertionError("unrelated MCP surface must not be invoked")


class Registry:
    def __init__(self, names):
        self.definitions = {name: object() for name in names}

    def get(self, name):
        if name not in self.definitions:
            raise CommandError("INVALID_REQUEST", "unregistered query")
        return self.definitions[name]


class LaborCompensationMCPE2ETests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = ContractLifecycleE2ETests()
        self.fixture.prepare_agreement = False
        self.fixture.setUp()
        self._seed_recognized_contribution()

        from tools.command_layer.core import CommandError
        founder_permissions = {
            "labor_compensation.terms.configure",
            "labor_compensation.work_group.create",
            "labor_compensation.work_group.member.join",
            "labor_compensation.work_group.member.leave",
            "labor_compensation.participation_type.create",
            "labor_compensation.participation_type.member.join",
            "labor_compensation.participation_type.member.leave",
            "labor_compensation.cash.allocate",
            "labor_compensation.cash.refund",
            "labor_compensation.labor.accrue",
            "labor_compensation.payout.execute",
            "labor_compensation.payout.cancel",
        }
        executor_permissions = {
            "labor_compensation.cash.record",
            "labor_compensation.payout.request",
            "labor_compensation.reinvestment.record",
        }
        self.fixture.grants[self.fixture.founder_user].update(founder_permissions)
        self.fixture.grants[self.fixture.executor_user].update(executor_permissions)
        self.fixture.grants[self.fixture.executor_two_user].update(executor_permissions)

        def query_access(actor, project_id, _query_name):
            row = self.fixture.db.execute(
                """SELECT u.status,pp.status,pp.left_at,pp.project_id
                   FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                   WHERE pp.project_id=? AND pp.user_id=?""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            if row is None:
                return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
            return QueryAccessFacts(
                row[0] == "ACTIVE", row[1] == "ACTIVE" and row[2] is None,
                actor.actor_user_id, row[3], True,
            )

        self.labor_app = build_labor_compensation_application(
            unit_of_work_factory=self.fixture.app.unit_of_work_factory,
            read_only_session_factory=self.fixture.app.read_only_session_factory,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
            authorization_resolver=self.fixture.authorize,
            query_access_resolver=query_access,
            lock_backend_factory=self.fixture.app.lock_backend_factory,
            id_factory=iter(uid(12000 + i) for i in range(500)).__next__,
            audit_event_id_factory=iter(uid(13000 + i) for i in range(500)).__next__,
            clock=lambda: NOW,
        )

        applications = {}
        for surface in set(OPERATION_SURFACES.values()):
            commands = {
                name for name, owner in OPERATION_SURFACES.items()
                if owner == surface and OPERATION_ENDPOINTS[name] == "CommandEndpoint"
            }
            queries = {
                name for name, owner in OPERATION_SURFACES.items()
                if owner == surface and OPERATION_ENDPOINTS[name] == "QueryEndpoint"
            }
            if surface == "labor_compensation_ci":
                applications[surface] = self.labor_app
            else:
                applications[surface] = SimpleNamespace(
                    command_endpoint=EmptyEndpoint(),
                    query_endpoint=EmptyEndpoint(),
                    command_registry=Registry(commands),
                    query_registry=Registry(queries),
                )

        self.app = create_ci_authenticated_catalog_business_app(
            applications=applications,
            token_verifier=LaborVerifier(),
            identity_resolver=LaborIdentityResolver(
                self.fixture.founder_user, self.fixture.executor_user, self.fixture.executor_two_user,
            ),
        )

    async def asyncTearDown(self):
        self.fixture.tearDown()

    def _seed_recognized_contribution(self):
        db = self.fixture.db
        agreement_id, version_id = self.fixture.agreement, self.fixture.version
        rule_id, method_id, method_version_id = uid(14000), uid(14001), uid(14002)
        contribution_id = uid(14003)
        contribution_two_id = uid(14004)
        input_a, input_b = uid(14040), uid(14041)
        input_c, input_d = uid(14042), uid(14043)
        db.execute(
            """INSERT INTO agreements(agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,'GENERAL','ACTIVE',?,?)""",
            (agreement_id, self.fixture.project, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO agreement_versions(agreement_version_id,agreement_id,version_no,status,valid_from,
               raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'PUBLISHED','2026-12-01','agreed','{}',?,?)""",
            (version_id, agreement_id, NOW, self.fixture.founder_user),
        )
        db.execute(
            "INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
            (method_id, "LABOR_MCP_E2E", "Labor MCP E2E"),
        )
        db.execute(
            """INSERT INTO method_versions(method_version_id,measurement_method_id,version_no,status,definition,
               valid_from,created_at,created_by_user_id) VALUES(?,?,1,'ACTIVE','{}','2026-12-01',?,?)""",
            (method_version_id, method_id, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO agreement_contribution_rules(agreement_contribution_rule_id,agreement_version_id,
               contribution_type_id,method_version_id,measurement_required,acceptance_required,valuation_required)
               VALUES(?,?,?,?,1,1,0)""",
            (rule_id, version_id, self.fixture.contribution_type, method_version_id),
        )
        db.executemany(
            """INSERT INTO contribution_inputs(contribution_input_id,project_id,project_participant_id,
               agreement_contribution_rule_id,contribution_type_id,input_kind,description,occurred_at,submitted_at,
               submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,'WORK_RESULT',?,NULL,?,?,'SUBMITTED','{}')""",
            ((input_a, self.fixture.project, self.fixture.executor_pp, rule_id,
              self.fixture.contribution_type, "MCP labor source A", NOW, self.fixture.executor_user),
             (input_b, self.fixture.project, self.fixture.executor_pp, rule_id,
              self.fixture.contribution_type, "MCP labor source B", NOW, self.fixture.executor_user),
             (input_c, self.fixture.project, self.fixture.executor_two_pp, rule_id,
              self.fixture.contribution_type, "MCP second participant source A", NOW, self.fixture.executor_two_user),
             (input_d, self.fixture.project, self.fixture.executor_two_pp, rule_id,
              self.fixture.contribution_type, "MCP second participant source B", NOW, self.fixture.executor_two_user)),
        )
        db.executemany(
            """INSERT INTO contributions(contribution_id,project_id,project_participant_id,contribution_type_id,
               recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            ((contribution_id, self.fixture.project, self.fixture.executor_pp, self.fixture.contribution_type, NOW, NOW),
             (contribution_two_id, self.fixture.project, self.fixture.executor_two_pp, self.fixture.contribution_type, NOW, NOW)),
        )
        db.executemany(
            """INSERT INTO contribution_sources(contribution_source_id,contribution_id,contribution_input_id,
               contribution_input_value_id,allocated_value,unit,source_role,shared_result_allocation_line_id)
               VALUES(?,?,?,NULL,NULL,NULL,?,NULL)""",
            ((uid(14010), contribution_id, input_a, "PRIMARY"),
             (uid(14011), contribution_id, input_b, "SECONDARY"),
             (uid(14012), contribution_two_id, input_c, "PRIMARY"),
             (uid(14013), contribution_two_id, input_d, "SECONDARY")),
        )
        db.executemany(
            """INSERT INTO measurement_records(measurement_record_id,project_id,contribution_input_id,
               method_version_id,measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
               supersedes_measurement_record_id)
               VALUES(?,?,?,?,?,'NORM_HOUR',?,?,'CURRENT',?,NULL)""",
            ((uid(14020), self.fixture.project, input_a, method_version_id, "10.0", NOW, NOW, self.fixture.founder_user),
             (uid(14021), self.fixture.project, input_b, method_version_id, "5.0", NOW, NOW, self.fixture.founder_user),
             (uid(14022), self.fixture.project, input_c, method_version_id, "10.0", NOW, NOW, self.fixture.founder_user),
             (uid(14023), self.fixture.project, input_d, method_version_id, "5.0", NOW, NOW, self.fixture.founder_user)),
        )
        db.executemany(
            """INSERT INTO acceptances(acceptance_id,contribution_input_id,decision,record_status,
               decided_by_participant_id,decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
               VALUES(?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')""",
            ((uid(14030), input_a, self.fixture.founder_pp, self.fixture.founder_user, NOW),
             (uid(14031), input_b, self.fixture.founder_pp, self.fixture.founder_user, NOW),
             (uid(14032), input_c, self.fixture.founder_pp, self.fixture.founder_user, NOW),
             (uid(14033), input_d, self.fixture.founder_pp, self.fixture.founder_user, NOW)),
        )
        foreign_project_id, foreign_participant_id, foreign_cash_id = uid(14050), uid(14051), uid(14052)
        db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
                   (foreign_project_id, self.fixture.workspace, "Foreign project", NOW))
        db.execute("""INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,'ACTIVE',?,NULL)""",(foreign_participant_id,foreign_project_id,self.fixture.executor_two_user,NOW))
        db.execute("""INSERT INTO cash_contributions(cash_contribution_id,project_id,project_participant_id,currency,amount,received_at,source_reference,recorded_at,recorded_by_user_id)
                   VALUES(?,?,?,'USD','500.00',?,'foreign-project-cash',?,?)""",
                   (foreign_cash_id,foreign_project_id,foreign_participant_id,NOW,NOW,self.fixture.founder_user))
        db.commit()
        self.contribution_id = contribution_id
        self.contribution_two_id = contribution_two_id
        self.foreign_cash_id = foreign_cash_id

    async def test_full_labor_compensation_cycle_through_authenticated_mcp_and_sqlite(self):
        project = uuid_text(self.fixture.project)
        participant = uuid_text(self.fixture.executor_pp)
        participant_two = uuid_text(self.fixture.executor_two_pp)
        scope_id = uuid_text(uid(15000))
        group_id = uuid_text(uid(15001))
        type_id = uuid_text(uid(15002))
        cash_id = uuid_text(uid(15003))
        allocation_id = uuid_text(uid(15004))
        accrual_id = uuid_text(uid(15005))
        request_a, request_b = uuid_text(uid(15006)), uuid_text(uid(15007))
        refund_id = uuid_text(uid(15008))

        async with self.app.router.lifespan_context(self.app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=self.app),
                base_url="http://127.0.0.1:8765",
            ) as http_client:
                async with AsyncExitStack() as stack:
                    founder_http = httpx2.AsyncClient(
                        transport=httpx2.ASGITransport(app=self.app),
                        base_url="http://127.0.0.1:8765",
                        headers={"Authorization": "Bearer founder"},
                    )
                    executor_http = httpx2.AsyncClient(
                        transport=httpx2.ASGITransport(app=self.app),
                        base_url="http://127.0.0.1:8765",
                        headers={"Authorization": "Bearer executor"},
                    )
                    executor_two_http = httpx2.AsyncClient(
                        transport=httpx2.ASGITransport(app=self.app),
                        base_url="http://127.0.0.1:8765",
                        headers={"Authorization": "Bearer executor_two"},
                    )
                    stack.push_async_callback(founder_http.aclose)
                    stack.push_async_callback(executor_http.aclose)
                    stack.push_async_callback(executor_two_http.aclose)
                    founder = await stack.enter_async_context(Client(
                        streamable_http_client("http://127.0.0.1:8765/mcp", http_client=founder_http)
                    ))
                    executor = await stack.enter_async_context(Client(
                        streamable_http_client("http://127.0.0.1:8765/mcp", http_client=executor_http)
                    ))
                    executor_two = await stack.enter_async_context(Client(
                        streamable_http_client("http://127.0.0.1:8765/mcp", http_client=executor_two_http)
                    ))

                    async def call(client, operation, payload=None, *, query=False):
                        args = {"project_id": project}
                        args["filters" if query else "payload"] = payload or {}
                        result = await client.call_tool("clm." + operation, args)
                        self.assertFalse(result.is_error, f"{operation}: {result.content}")
                        return result.structured_content

                    await call(founder, "labor_compensation.work_group.create", {
                        "work_group_id": group_id, "group_key": "engineering", "display_name": "Engineering",
                    })
                    await call(founder, "labor_compensation.work_group.member.join", {
                        "membership_event_id": uuid_text(uid(15010)), "work_group_id": group_id,
                        "project_participant_id": participant, "occurred_at": "2026-12-20T08:00:00.000000Z",
                    })
                    await call(founder, "labor_compensation.work_group.member.join", {
                        "membership_event_id": uuid_text(uid(15011)), "work_group_id": group_id,
                        "project_participant_id": participant_two, "occurred_at": "2026-12-20T08:01:00.000000Z",
                    })
                    await call(founder, "labor_compensation.participation_type.create", {
                        "participation_type_id": type_id, "type_key": "founder", "display_name": "Founder",
                    })
                    await call(founder, "labor_compensation.participation_type.member.join", {
                        "membership_event_id": uuid_text(uid(15012)), "participation_type_id": type_id,
                        "project_participant_id": participant, "occurred_at": "2026-12-20T09:03:00.000000Z",
                    })
                    await call(founder, "labor_compensation.participation_type.member.leave", {
                        "membership_event_id": uuid_text(uid(15013)), "participation_type_id": type_id,
                        "project_participant_id": participant, "occurred_at": "2026-12-20T09:04:00.000000Z",
                    })
                    invalid_share_sum = await founder.call_tool("clm.labor_compensation.terms.configure", {
                        "project_id": project,
                        "payload": {
                            "compensation_scope_id": uuid_text(uid(15022)),
                            "agreement_version_id": uuid_text(self.fixture.version),
                            "scope_type": "WORK_GROUP", "scope_key": "engineering",
                            "project_participant_id": None, "currency": "USD",
                            "hourly_rate": "20.00", "risk_coefficient": "1", "cash_base_percent": "100",
                            "participant_shares": [
                                {"project_participant_id": participant, "share_percent": "60"},
                                {"project_participant_id": participant_two, "share_percent": "39"},
                            ],
                        },
                    })
                    self.assertTrue(invalid_share_sum.is_error, "collective shares must sum to exactly 100 percent")
                    await call(founder, "labor_compensation.terms.configure", {
                        "compensation_scope_id": scope_id,
                        "agreement_version_id": uuid_text(self.fixture.version),
                        "scope_type": "WORK_GROUP", "scope_key": "engineering",
                        "project_participant_id": None, "currency": "USD",
                        "hourly_rate": "20.00", "risk_coefficient": "1", "cash_base_percent": "100",
                        "participant_shares": [
                            {"project_participant_id": participant, "share_percent": "60"},
                            {"project_participant_id": participant_two, "share_percent": "40"},
                        ],
                    })
                    await call(executor, "labor_compensation.cash.record", {
                        "cash_contribution_id": cash_id, "project_participant_id": participant,
                        "currency": "USD", "amount": "300.00", "received_at": NOW,
                        "source_reference": "cash-contribution-e2e",
                    })
                    foreign_object_attempt = await founder.call_tool("clm.labor_compensation.cash.allocate", {
                        "project_id": project,
                        "payload": {
                            "cash_base_allocation_id": uuid_text(uid(15023)),
                            "cash_contribution_id": uuid_text(self.foreign_cash_id),
                            "compensation_scope_id": scope_id, "amount": "1.00", "allocated_at": NOW,
                        },
                    })
                    self.assertTrue(foreign_object_attempt.is_error, "an object from another Project must not be allocatable")
                    await call(founder, "labor_compensation.cash.allocate", {
                        "cash_base_allocation_id": allocation_id, "cash_contribution_id": cash_id,
                        "compensation_scope_id": scope_id, "amount": "300.00", "allocated_at": NOW,
                    })
                    await call(founder, "labor_compensation.cash.refund", {
                        "cash_base_refund_id": refund_id, "cash_contribution_id": cash_id,
                        "currency": "USD", "amount": "100.00", "refunded_at": NOW,
                        "source_reference": "cash-refund-e2e",
                        "allocations": [{"cash_base_allocation_id": allocation_id, "amount": "100.00"}],
                    })
                    await call(founder, "labor_compensation.labor.accrue", {
                        "labor_accrual_id": accrual_id, "contribution_id": uuid_text(self.contribution_id),
                        "compensation_scope_id": scope_id,
                    })
                    accrual_two_id = uuid_text(uid(15018))
                    await call(founder, "labor_compensation.labor.accrue", {
                        "labor_accrual_id": accrual_two_id, "contribution_id": uuid_text(self.contribution_two_id),
                        "compensation_scope_id": scope_id,
                    })
                    await call(executor, "labor_compensation.payout.request", {
                        "payout_request_id": request_a, "labor_accrual_id": accrual_id, "amount": "100.00",
                    })
                    rejected_over_share = await executor_two.call_tool("clm.labor_compensation.payout.request", {
                        "project_id": project,
                        "payload": {"payout_request_id": uuid_text(uid(15019)), "labor_accrual_id": accrual_two_id, "amount": "81.00"},
                    })
                    self.assertTrue(rejected_over_share.is_error, "second participant must not reserve beyond the 40% share")
                    await call(executor_two, "labor_compensation.payout.request", {
                        "payout_request_id": request_b, "labor_accrual_id": accrual_two_id, "amount": "80.00",
                    })
                    await call(founder, "labor_compensation.payout.execute", {
                        "payout_execution_id": uuid_text(uid(15014)), "payout_request_id": request_a,
                        "amount": "60.00", "currency": "USD", "executed_at": NOW,
                        "evidence_reference": "bank-transfer-001",
                    })
                    await call(founder, "labor_compensation.payout.cancel", {
                        "payout_cancellation_id": uuid_text(uid(15015)), "payout_request_id": request_a,
                        "amount": "40.00", "cancelled_at": NOW, "reason": "unpaid remainder released",
                    })
                    await call(founder, "labor_compensation.payout.execute", {
                        "payout_execution_id": uuid_text(uid(15016)), "payout_request_id": request_b,
                        "amount": "80.00", "currency": "USD", "executed_at": NOW,
                        "evidence_reference": "bank-transfer-002",
                    })
                    await call(executor, "labor_compensation.reinvestment.record", {
                        "reinvestment_id": uuid_text(uid(15017)), "labor_accrual_id": accrual_id,
                        "amount": "40.00", "decision_reference": "project-decision-001",
                    })
                    summary = await call(executor, "labor_compensation.summary", {
                        "participant_id": participant, "currency": "USD",
                    }, query=True)
                    summary_two = await call(executor_two, "labor_compensation.summary", {
                        "participant_id": participant_two, "currency": "USD",
                    }, query=True)
                    rejected_post_payment_refund = await founder.call_tool("clm.labor_compensation.cash.refund", {
                        "project_id": project,
                        "payload": {
                            "cash_base_refund_id": uuid_text(uid(15020)), "cash_contribution_id": cash_id,
                            "currency": "USD", "amount": "1.00", "refunded_at": NOW,
                            "source_reference": "refund-that-would-breach-share",
                            "allocations": [{"cash_base_allocation_id": allocation_id, "amount": "1.00"}],
                        },
                    })
                    self.assertTrue(rejected_post_payment_refund.is_error, "refund must not reduce any participant below already-paid amounts")

        self.assertEqual(len(summary["items"]), 1)
        self.assertEqual(summary["items"][0], {
            "participant_id": participant, "currency": "USD", "accrued": "300.00",
            "paid": "60.00", "reserved": "0.00", "reinvested": "40.00",
            "cash_limit": "120.00", "available": "60.00",
        })
        self.assertEqual(summary_two["items"][0], {
            "participant_id": participant_two, "currency": "USD", "accrued": "300.00",
            "paid": "80.00", "reserved": "0.00", "reinvested": "0.00",
            "cash_limit": "80.00", "available": "0.00",
        })
        self.assertEqual(
            self.fixture.db.execute(
                "SELECT COUNT(*) FROM labor_accrual_sources WHERE labor_accrual_id=?",
                (uid(15005),),
            ).fetchone()[0],
            2,
        )
        self.assertEqual(
            self.fixture.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE project_id=? AND action_code LIKE 'labor_compensation.%' AND result='SUCCESS'",
                (self.fixture.project,),
            ).fetchone()[0],
            18,
        )


    async def test_foreign_project_nested_references_are_rejected_across_labor_compensation(self):
        """Persisted Project-B objects must not be usable through Project-A commands."""
        db = self.fixture.db
        project = uuid_text(self.fixture.project)
        foreign_project = uid(14050)
        foreign_participant = uid(14051)
        foreign_cash = self.foreign_cash_id
        foreign_agreement = uid(16001)
        foreign_version = uid(16002)
        foreign_group = uid(16003)
        foreign_type = uid(16004)
        foreign_scope = uid(16005)
        foreign_contribution = uid(16006)
        foreign_accrual = uid(16007)
        foreign_cash_allocation = uid(16008)
        foreign_payout_request = uid(16009)
        foreign_input = uid(16015)
        foreign_membership_event = uid(16016)
        local_scope = uid(16017)
        local_cash = uid(16010)
        local_allocation = uid(16011)

        db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?, 'GENERAL','ACTIVE',?,?)""",
            (foreign_agreement, foreign_project, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,
                parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'PUBLISHED','2026-12-01','foreign','{}',?,?)""",
            (foreign_version, foreign_agreement, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO project_work_groups
               (work_group_id,project_id,group_key,display_name,status,created_at,created_by_user_id)
               VALUES(?,?,?,'Foreign group','ACTIVE',?,?)""",
            (foreign_group, foreign_project, "foreign-group", NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO project_participation_types
               (participation_type_id,project_id,type_key,display_name,status,created_at,created_by_user_id)
               VALUES(?,?,?,'Foreign type','ACTIVE',?,?)""",
            (foreign_type, foreign_project, "foreign-type", NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO compensation_scope_terms
               (compensation_scope_id,project_id,agreement_version_id,scope_type,scope_key,
                project_participant_id,currency,hourly_rate,risk_coefficient,cash_base_percent,
                created_at,created_by_user_id)
               VALUES(?,?,?,'PARTICIPANT','foreign-participant',?,'USD','20.00','1','100',?,?)""",
            (foreign_scope, foreign_project, foreign_version, foreign_participant, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO cash_base_allocations
               (cash_base_allocation_id,project_id,cash_contribution_id,compensation_scope_id,
                currency,amount,allocated_at,allocated_by_user_id)
               VALUES(?,?,?,?,'USD','10.00',?,?)""",
            (foreign_cash_allocation, foreign_project, foreign_cash, foreign_scope, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO project_work_group_membership_events
               (membership_event_id,project_id,work_group_id,project_participant_id,event_type,
                occurred_at,recorded_at,recorded_by_user_id)
               VALUES(?,?,?,?,'JOIN',?,?,?)""",
            (foreign_membership_event, foreign_project, foreign_group, foreign_participant,
             NOW, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,
                status,parameters_json)
               VALUES(?,?,?,NULL,?,'WORK_RESULT','foreign compensation source',NULL,?,?,'ACCEPTED','{}')""",
            (foreign_input, foreign_project, foreign_participant, self.fixture.contribution_type,
             NOW, self.fixture.executor_two_user),
        )
        db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (foreign_contribution, foreign_project, foreign_participant,
             self.fixture.contribution_type, NOW, NOW),
        )
        db.execute(
            """INSERT INTO contribution_sources
               (contribution_source_id,contribution_id,contribution_input_id,contribution_input_value_id,
                allocated_value,unit,source_role,shared_result_allocation_line_id)
               VALUES(?,?,?,NULL,NULL,NULL,'PRIMARY',NULL)""",
            (uid(16018), foreign_contribution, foreign_input),
        )
        db.execute(
            """INSERT INTO project_work_groups
               (work_group_id,project_id,group_key,display_name,status,created_at,created_by_user_id)
               VALUES(?,?,?,'Local group','ACTIVE',?,?)""",
            (uid(16034), self.fixture.project, "engineering", NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO project_participation_types
               (participation_type_id,project_id,type_key,display_name,status,created_at,created_by_user_id)
               VALUES(?,?,?,'Local type','ACTIVE',?,?)""",
            (uid(16039), self.fixture.project, "local-type", NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO project_work_group_membership_events
               (membership_event_id,project_id,work_group_id,project_participant_id,event_type,
                occurred_at,recorded_at,recorded_by_user_id)
               VALUES(?,?,?,?,'JOIN',?,?,?)""",
            (uid(16035), self.fixture.project, uid(16034), self.fixture.executor_pp,
             NOW, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO compensation_scope_terms
               (compensation_scope_id,project_id,agreement_version_id,scope_type,scope_key,
                project_participant_id,currency,hourly_rate,risk_coefficient,cash_base_percent,
                created_at,created_by_user_id)
               VALUES(?,?,?,'PARTICIPANT','local-participant',?,'USD','20.00','1','100',?,?)""",
            (local_scope, self.fixture.project, self.fixture.version,
             self.fixture.executor_pp, NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO labor_accruals
               (labor_accrual_id,project_id,contribution_id,contribution_input_id,
                project_participant_id,agreement_version_id,compensation_scope_id,
                measurement_record_id,acceptance_id,currency,accepted_norm_hours,
                hourly_rate_snapshot,risk_coefficient_snapshot,amount,accrued_at,accrued_by_user_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (foreign_accrual, foreign_project, foreign_contribution, foreign_input,
             foreign_participant, foreign_version, foreign_scope, uid(14020), uid(14030),
             "USD", "1", "20.00", "1", "20.00", NOW, self.fixture.founder_user),
        )
        db.execute(
            """INSERT INTO compensation_payout_requests
               (payout_request_id,project_id,labor_accrual_id,project_participant_id,
                currency,amount,confirmed_at,recorded_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (foreign_payout_request, foreign_project, foreign_accrual, foreign_participant,
             "USD", "5.00", NOW, NOW),
        )
        db.execute(
            """INSERT INTO cash_contributions
               (cash_contribution_id,project_id,project_participant_id,currency,amount,
                received_at,source_reference,recorded_at,recorded_by_user_id)
               VALUES(?,?,?,'USD','10.00',?,'local-refund-fixture',?,?)""",
            (local_cash, self.fixture.project, self.fixture.executor_pp, NOW, NOW, self.fixture.executor_user),
        )
        db.execute(
            """INSERT INTO cash_base_allocations
               (cash_base_allocation_id,project_id,cash_contribution_id,compensation_scope_id,
                currency,amount,allocated_at,allocated_by_user_id)
               VALUES(?,?,?,?,'USD','10.00',?,?)""",
            (local_allocation, self.fixture.project, local_cash, local_scope, NOW, self.fixture.founder_user),
        )
        db.commit()

        tables = (
            "compensation_scope_terms", "project_work_group_membership_events",
            "project_participation_type_membership_events", "cash_contributions",
            "cash_base_allocations", "cash_base_refunds", "cash_base_refund_allocations",
            "labor_accruals", "labor_accrual_sources", "compensation_payout_requests",
            "compensation_payout_executions", "compensation_payout_cancellations",
            "compensation_reinvestments", "audit_events",
        )
        before = {
            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
        }

        async with self.app.router.lifespan_context(self.app):
            async with AsyncExitStack() as stack:
                founder_http = httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=self.app),
                    base_url="http://127.0.0.1:8765",
                    headers={"Authorization": "Bearer founder"},
                )
                executor_http = httpx2.AsyncClient(
                    transport=httpx2.ASGITransport(app=self.app),
                    base_url="http://127.0.0.1:8765",
                    headers={"Authorization": "Bearer executor"},
                )
                stack.push_async_callback(founder_http.aclose)
                stack.push_async_callback(executor_http.aclose)
                founder = await stack.enter_async_context(Client(
                    streamable_http_client("http://127.0.0.1:8765/mcp", http_client=founder_http)
                ))
                executor = await stack.enter_async_context(Client(
                    streamable_http_client("http://127.0.0.1:8765/mcp", http_client=executor_http)
                ))

                async def rejected(client, operation, payload):
                    result = await client.call_tool("clm." + operation, {
                        "project_id": project, "payload": payload,
                    })
                    self.assertTrue(result.is_error, f"{operation} accepted a Project-B object: {result.structured_content}")

                await rejected(founder, "labor_compensation.terms.configure", {
                    "compensation_scope_id": uuid_text(uid(16020)),
                    "agreement_version_id": uuid_text(foreign_version),
                    "scope_type": "PARTICIPANT", "scope_key": "foreign-participant",
                    "project_participant_id": uuid_text(self.fixture.executor_pp),
                    "currency": "USD", "hourly_rate": "20.00", "risk_coefficient": "1",
                    "cash_base_percent": "100",
                })
                await rejected(founder, "labor_compensation.terms.configure", {
                    "compensation_scope_id": uuid_text(uid(16021)),
                    "agreement_version_id": uuid_text(self.fixture.version),
                    "scope_type": "WORK_GROUP", "scope_key": "engineering",
                    "project_participant_id": None, "currency": "USD", "hourly_rate": "20.00",
                    "risk_coefficient": "1", "cash_base_percent": "100",
                    "participant_shares": [{"project_participant_id": uuid_text(foreign_participant), "share_percent": "100"}],
                })
                await rejected(founder, "labor_compensation.terms.configure", {
                    "compensation_scope_id": uuid_text(uid(16036)),
                    "agreement_version_id": uuid_text(self.fixture.version),
                    "scope_type": "PARTICIPANT", "scope_key": "foreign-participant",
                    "project_participant_id": uuid_text(foreign_participant),
                    "currency": "USD", "hourly_rate": "20.00", "risk_coefficient": "1",
                    "cash_base_percent": "100",
                })
                await rejected(founder, "labor_compensation.work_group.member.join", {
                    "membership_event_id": uuid_text(uid(16022)),
                    "work_group_id": uuid_text(foreign_group),
                    "project_participant_id": uuid_text(self.fixture.executor_pp), "occurred_at": NOW,
                })
                await rejected(founder, "labor_compensation.participation_type.member.join", {
                    "membership_event_id": uuid_text(uid(16023)),
                    "participation_type_id": uuid_text(foreign_type),
                    "project_participant_id": uuid_text(self.fixture.executor_pp), "occurred_at": NOW,
                })
                await rejected(founder, "labor_compensation.work_group.member.leave", {
                    "membership_event_id": uuid_text(uid(16032)),
                    "work_group_id": uuid_text(foreign_group),
                    "project_participant_id": uuid_text(foreign_participant), "occurred_at": "2026-12-20T09:01:00.000000Z",
                })
                await rejected(founder, "labor_compensation.participation_type.member.leave", {
                    "membership_event_id": uuid_text(uid(16033)),
                    "participation_type_id": uuid_text(foreign_type),
                    "project_participant_id": uuid_text(foreign_participant), "occurred_at": "2026-12-20T09:01:00.000000Z",
                })
                await rejected(founder, "labor_compensation.work_group.member.join", {
                    "membership_event_id": uuid_text(uid(16037)),
                    "work_group_id": uuid_text(uid(16034)),
                    "project_participant_id": uuid_text(foreign_participant), "occurred_at": "2026-12-20T09:02:00.000000Z",
                })
                await rejected(founder, "labor_compensation.participation_type.member.join", {
                    "membership_event_id": uuid_text(uid(16038)),
                    "participation_type_id": uuid_text(uid(16039)),
                    "project_participant_id": uuid_text(foreign_participant), "occurred_at": "2026-12-20T09:02:00.000000Z",
                })
                await rejected(executor, "labor_compensation.cash.record", {
                    "cash_contribution_id": uuid_text(uid(16024)),
                    "project_participant_id": uuid_text(foreign_participant),
                    "currency": "USD", "amount": "1.00", "received_at": NOW,
                    "source_reference": "foreign-participant",
                })
                await rejected(founder, "labor_compensation.cash.allocate", {
                    "cash_base_allocation_id": uuid_text(uid(16025)),
                    "cash_contribution_id": uuid_text(foreign_cash),
                    "compensation_scope_id": uuid_text(local_scope),
                    "amount": "1.00", "allocated_at": NOW,
                })
                await rejected(founder, "labor_compensation.cash.allocate", {
                    "cash_base_allocation_id": uuid_text(uid(16040)),
                    "cash_contribution_id": uuid_text(local_cash),
                    "compensation_scope_id": uuid_text(foreign_scope),
                    "amount": "1.00", "allocated_at": NOW,
                })
                await rejected(founder, "labor_compensation.cash.refund", {
                    "cash_base_refund_id": uuid_text(uid(16041)),
                    "cash_contribution_id": uuid_text(foreign_cash), "currency": "USD",
                    "amount": "1.00", "refunded_at": NOW, "source_reference": "foreign-cash",
                    "allocations": [{"cash_base_allocation_id": uuid_text(foreign_cash_allocation), "amount": "1.00"}],
                })
                await rejected(founder, "labor_compensation.cash.refund", {
                    "cash_base_refund_id": uuid_text(uid(16026)),
                    "cash_contribution_id": uuid_text(local_cash), "currency": "USD",
                    "amount": "1.00", "refunded_at": NOW, "source_reference": "foreign-slice",
                    "allocations": [{"cash_base_allocation_id": uuid_text(foreign_cash_allocation), "amount": "1.00"}],
                })
                await rejected(founder, "labor_compensation.labor.accrue", {
                    "labor_accrual_id": uuid_text(uid(16027)),
                    "contribution_id": uuid_text(foreign_contribution),
                    "compensation_scope_id": uuid_text(local_scope),
                })
                await rejected(founder, "labor_compensation.labor.accrue", {
                    "labor_accrual_id": uuid_text(uid(16042)),
                    "contribution_id": uuid_text(self.contribution_id),
                    "compensation_scope_id": uuid_text(foreign_scope),
                })
                await rejected(executor, "labor_compensation.payout.request", {
                    "payout_request_id": uuid_text(uid(16028)),
                    "labor_accrual_id": uuid_text(foreign_accrual), "amount": "1.00",
                })
                await rejected(founder, "labor_compensation.payout.execute", {
                    "payout_execution_id": uuid_text(uid(16029)),
                    "payout_request_id": uuid_text(foreign_payout_request),
                    "amount": "1.00", "currency": "USD", "executed_at": NOW,
                    "evidence_reference": "foreign-request",
                })
                await rejected(founder, "labor_compensation.payout.cancel", {
                    "payout_cancellation_id": uuid_text(uid(16030)),
                    "payout_request_id": uuid_text(foreign_payout_request),
                    "amount": "1.00", "cancelled_at": NOW, "reason": "foreign-request",
                })
                await rejected(executor, "labor_compensation.reinvestment.record", {
                    "reinvestment_id": uuid_text(uid(16031)),
                    "labor_accrual_id": uuid_text(foreign_accrual),
                    "amount": "1.00", "decision_reference": "foreign-accrual",
                })
                summary_result = await executor.call_tool("clm.labor_compensation.summary", {
                    "project_id": project,
                    "filters": {"participant_id": uuid_text(foreign_participant), "currency": "USD"},
                })
                self.assertTrue(summary_result.is_error,
                                "Project-A summary must reject a Project-B participant filter")

        after = {
            table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
        }
        self.assertEqual(after, before, "foreign-object denials must not mutate domain or audit rows")


if __name__ == "__main__":
    unittest.main()
