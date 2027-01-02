"""Full Founder/Executor contract scenario through authenticated production MCP gates."""
from contextlib import AsyncExitStack, asynccontextmanager
import sqlite3
import unittest
import uuid

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.agreement_draft_application import AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT
from tools.command_layer.contract_lifecycle_application import (
    AGREEMENT_CONFIRM, AGREEMENT_PUBLISH, REPAYMENT_POLICY_CONFIGURE, AGREEMENT_RULE_CREATE, AGREEMENT_CLOSE,
    WORK_ITEM_CREATE, WORK_ITEM_COMPLETE, WORK_LOG_RECORD, WORK_VERIFY, WORK_ACCEPT, WORK_RECOGNIZE,
    OBLIGATION_CREATE, INCOME_RECORD, REPAYMENT_ALLOCATE, SETTLEMENT_CONFIRM,
    ONBOARDING_CASE_CREATE, ONBOARDING_CANDIDATE_LINK, ONBOARDING_AGREEMENT_LINK,
    ONBOARDING_VERSION_SUBMIT, ONBOARDING_ACTIVATE,
    ONBOARDING_TERMINATION_REQUEST, ONBOARDING_TERMINATION_CONFIRM, ONBOARDING_CLOSEOUT,
)
from tools.command_layer.core import ActorContext
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.command_layer.economic_application import build_sqlite_economic_application
from tools.mcp_server.contract_business_server import CONTRACT_TOOL_OPERATIONS, CONTRACT_QUERY_OPERATIONS
from tools.mcp_server.production_contract_application import create_authenticated_contract_business_app
from tests.contract_lifecycle_application_e2e_test import ContractLifecycleE2ETests, uid


class ContractVerifier:
    def verify(self, token):
        if token not in {"founder", "executor"}:
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://contract-ci.example", token),
            frozenset({"clm:mcp"}),
        )


class ContractResolver:
    def __init__(self, founder_user, executor_user):
        self.users = {"founder": founder_user, "executor": executor_user}

    def resolve(self, identity):
        user_id = self.users.get(identity.subject)
        if user_id is None:
            from tools.command_layer.core import CommandError
            raise CommandError("FORBIDDEN", "unmapped CI identity")
        return ActorContext(user_id)


class ContractLifecycleMCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = ContractLifecycleE2ETests()
        self.fixture.prepare_agreement = False
        self.fixture.setUp()
        self.economic_application = build_sqlite_economic_application(
            unit_of_work_factory=self.fixture.app.unit_of_work_factory,
            read_only_session_factory=self.fixture.app.read_only_session_factory,
            authorization_resolver=self.fixture.app.authorization_resolver,
            lock_backend_factory=self.fixture.app.lock_backend_factory,
            audit_event_id_factory=iter(uid(3000 + i) for i in range(1000)).__next__,
            id_factory=iter(uid(5000 + i) for i in range(1000)).__next__,
            clock=lambda: "2026-12-21T10:00:00.000000Z",
            command_allowlist=frozenset(
                set(CONTRACT_TOOL_OPERATIONS.values()) - set(CONTRACT_QUERY_OPERATIONS)
            ),
            query_allowlist=CONTRACT_QUERY_OPERATIONS,
        )
        self.fixture.grants[self.fixture.founder_user].update({
            AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, AGREEMENT_CONFIRM, AGREEMENT_PUBLISH,
            REPAYMENT_POLICY_CONFIGURE, AGREEMENT_RULE_CREATE, WORK_ITEM_CREATE, WORK_ITEM_COMPLETE, WORK_VERIFY, WORK_ACCEPT,
            WORK_RECOGNIZE, OBLIGATION_CREATE, INCOME_RECORD, REPAYMENT_ALLOCATE, AGREEMENT_CLOSE,
            SETTLEMENT_CONFIRM,
        })
        self.fixture.grants[self.fixture.executor_user].update({
            AGREEMENT_CONFIRM, WORK_LOG_RECORD, SETTLEMENT_CONFIRM,
        })

    async def asyncTearDown(self):
        self.fixture.tearDown()

    @asynccontextmanager
    async def client(self, token):
        app = create_authenticated_contract_business_app(
            economic_application=self.economic_application,
            token_verifier=ContractVerifier(),
            identity_resolver=ContractResolver(
                self.fixture.founder_user, self.fixture.executor_user,
            ),
            tool_allowlist=frozenset(CONTRACT_TOOL_OPERATIONS),
        )
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": f"Bearer {token}"},
            ) as http_client:
                async with Client(streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )) as mcp_client:
                    yield mcp_client

    async def test_c8_rejected_amendment_withdrawal_and_successor_over_mcp(self):
        project = str(uuid.UUID(bytes=self.fixture.project))
        agreement_id, v1, v2, v3 = (uid(7700), uid(7701), uid(7702), uid(7703))
        self.fixture.agreement = agreement_id
        async with AsyncExitStack() as stack:
            founder = await stack.enter_async_context(self.client("founder"))
            executor = await stack.enter_async_context(self.client("executor"))

            async def call(client, name, payload, *, query=False):
                if name == "clm.agreement.confirm_version" and "snapshot_hash" not in payload:
                    summary = await call(
                        client, "clm.agreement.get_summary",
                        {"agreement_id": str(uuid.UUID(bytes=agreement_id))}, query=True,
                    )
                    payload = {**payload, "snapshot_hash": summary["data"]["snapshot_hash"]}
                args = {"project_id": project, "filters" if query else "payload": payload}
                result = await client.call_tool(name, args)
                self.assertFalse(result.is_error, f"{name}: {result.content}")
                return result.structured_content

            async def create_version(version_id, principal, *, rule_no):
                version = str(uuid.UUID(bytes=version_id))
                await call(founder, "clm.agreement.create_draft_version", {
                    "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                    "agreement_version_id": version, "valid_from": "2026-12-20",
                    "valid_to": None, "raw_agreed_text": f"Principal {principal}.",
                    "parameterized_agreed_text": f"Principal={principal} TST.",
                    "change_reason": "C8 MCP recovery regression.",
                })
                await call(founder, "clm.contract.configure_repayment_policy", {
                    "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                    "agreement_version_id": version, "currency": "TST",
                    "principal": principal,
                })
                await call(founder, "clm.agreement.add_contribution_rule", {
                    "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                    "agreement_version_id": version,
                    "agreement_contribution_rule_id": str(uuid.UUID(bytes=uid(rule_no))),
                    "contribution_type_id": str(uuid.UUID(bytes=self.fixture.contribution_type)),
                    "method_version_id": None, "measurement_required": False,
                    "acceptance_required": True, "valuation_required": False,
                    "shared_result_allocation_required": False,
                    "allocation_unit_or_currency": None, "allocation_value_role": None,
                    "full_allocation_required": False, "rule_parameters": {},
                })

            await call(founder, "clm.agreement.create", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)), "agreement_type": "SERVICE",
            })
            await call(founder, "clm.agreement.add_party", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                "agreement_party_id": str(uuid.UUID(bytes=uid(7704))),
                "project_participant_id": str(uuid.UUID(bytes=self.fixture.founder_pp)),
                "party_role": "FOUNDER",
            })
            await call(founder, "clm.agreement.add_party", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                "agreement_party_id": str(uuid.UUID(bytes=uid(7705))),
                "project_participant_id": str(uuid.UUID(bytes=self.fixture.executor_pp)),
                "party_role": "EXECUTOR",
            })
            await create_version(v1, "1000.00", rule_no=7706)
            for actor in (founder, executor):
                await call(actor, "clm.agreement.confirm_version", {
                    "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                    "agreement_version_id": str(uuid.UUID(bytes=v1)),
                })
            await call(founder, "clm.agreement.publish_version", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                "agreement_version_id": str(uuid.UUID(bytes=v1)),
            })

            await create_version(v2, "1100.00", rule_no=7707)
            await call(founder, "clm.agreement.propose_version", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                "agreement_version_id": str(uuid.UUID(bytes=v2)),
            })
            rejected_policy = await founder.call_tool(
                "clm.contract.configure_repayment_policy",
                {"project_id": project, "payload": {
                    "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                    "agreement_version_id": str(uuid.UUID(bytes=v2)),
                    "currency": "USD", "principal": "1100.00",
                }},
            )
            self.assertTrue(rejected_policy.is_error, rejected_policy.content)
            for actor in (founder, executor):
                await call(actor, "clm.agreement.confirm_version", {
                    "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                    "agreement_version_id": str(uuid.UUID(bytes=v2)),
                })
            withdrawn = await call(founder, "clm.agreement.withdraw_draft_version", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                "agreement_version_id": str(uuid.UUID(bytes=v2)),
                "reason": "Unsupported currency change; retain consent history.",
            })
            self.assertEqual(withdrawn["object_type"], "AGREEMENT_VERSION")
            self.assertEqual(self.fixture.db.execute(
                "SELECT status FROM agreement_versions WHERE agreement_version_id=?", (v2,),
            ).fetchone()[0], "WITHDRAWN")
            confirmation_count = self.fixture.db.execute(
                "SELECT COUNT(*) FROM agreement_version_confirmations WHERE agreement_version_id=?",
                (v2,),
            ).fetchone()[0]
            self.assertEqual(confirmation_count, 2)

            await create_version(v3, "1050.00", rule_no=7708)
            await call(founder, "clm.agreement.propose_version", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                "agreement_version_id": str(uuid.UUID(bytes=v3)),
            })
            for actor in (founder, executor):
                await call(actor, "clm.agreement.confirm_version", {
                    "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                    "agreement_version_id": str(uuid.UUID(bytes=v3)),
                })
            await call(founder, "clm.agreement.publish_version", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
                "agreement_version_id": str(uuid.UUID(bytes=v3)),
            })
            summary = await call(founder, "clm.agreement.get_summary", {
                "agreement_id": str(uuid.UUID(bytes=agreement_id)),
            }, query=True)
            self.assertEqual(summary["data"]["version_status"], "PUBLISHED")
            self.assertEqual(self.fixture.db.execute(
                "SELECT agreement_version_id FROM agreement_versions WHERE agreement_id=? AND status='PUBLISHED' ORDER BY version_no DESC LIMIT 1",
                (agreement_id,),
            ).fetchone()[0], v3)

    async def test_full_contract_two_work_items_four_bilateral_repayments(self):
        project = str(uuid.UUID(bytes=self.fixture.project))
        agreement = str(uuid.UUID(bytes=self.fixture.agreement))
        version = str(uuid.UUID(bytes=self.fixture.version))
        work_item = str(uuid.UUID(bytes=self.fixture.work_item))
        work_item_two = str(uuid.UUID(bytes=self.fixture.work_item_two))
        obligation = str(uuid.UUID(bytes=self.fixture.obligation))
        onboarding_case = str(uuid.UUID(bytes=uid(700)))
        candidate = str(uuid.UUID(bytes=uid(701)))
        async with AsyncExitStack() as stack:
            founder = await stack.enter_async_context(self.client("founder"))
            executor = await stack.enter_async_context(self.client("executor"))

            # The production MCP adapter must use the allow-listed economic
            # application, not the CI endpoint directly. This traverses MCP ->
            # authenticated identity -> publication gate -> Core -> SQLite.
            self.assertIsNot(self.economic_application.command_endpoint,
                             self.fixture.app.command_endpoint)
            self.assertIsNot(self.economic_application.query_endpoint,
                             self.fixture.app.query_endpoint)
            self.assertIs(self.economic_application.core_application.unit_of_work_factory,
                          self.fixture.app.unit_of_work_factory)
            self.assertIn(AGREEMENT_CONFIRM,
                          self.economic_application.core_application.command_registry.definitions)
            self.assertIn(REPAYMENT_ALLOCATE,
                          self.economic_application.core_application.command_registry.definitions)
            self.assertEqual(
                set(self.economic_application.core_application.query_registry.definitions),
                {"contract.agreement.summary", "contract.work.list", "contract.work.consult",
                 "contract.compensation.summary", "contract.settlements.list"},
            )

            async def call(client, name, payload, *, query=False):
                if name == "clm.agreement.confirm_version" and "snapshot_hash" not in payload:
                    summary = await call(
                        client,
                        "clm.agreement.get_summary",
                        {"agreement_id": payload["agreement_id"]},
                        query=True,
                    )
                    payload = {**payload, "snapshot_hash": summary["data"]["snapshot_hash"]}
                args = {"project_id": project, "filters" if query else "payload": payload}
                result = await client.call_tool(name, args)
                self.assertFalse(result.is_error, f"{name}: {result.content}")
                return result.structured_content

            await call(founder, "clm.onboarding.case.create", {
                "onboarding_case_id": onboarding_case,
                "candidate_id": candidate,
                "display_label": "Executor Candidate",
                "contact_reference": "candidate-ref-001",
                "expires_at": None,
            })
            await call(founder, "clm.onboarding.candidate.link_user", {
                "candidate_id": candidate,
                "user_id": str(uuid.UUID(bytes=self.fixture.executor_user)),
            })
            await call(founder, "clm.agreement.create", {
                "agreement_id": agreement, "agreement_type": "SERVICE",
            })
            await call(founder, "clm.agreement.add_party", {
                "agreement_id": agreement, "agreement_party_id": str(uuid.UUID(bytes=uid(40))),
                "project_participant_id": str(uuid.UUID(bytes=self.fixture.founder_pp)),
                "party_role": "FOUNDER",
            })
            await call(founder, "clm.agreement.add_party", {
                "agreement_id": agreement, "agreement_party_id": str(uuid.UUID(bytes=uid(41))),
                "project_participant_id": str(uuid.UUID(bytes=self.fixture.executor_pp)),
                "party_role": "EXECUTOR",
            })
            await call(founder, "clm.agreement.create_draft_version", {
                "agreement_id": agreement, "agreement_version_id": version,
                "valid_from": "2026-12-20", "valid_to": None,
                "raw_agreed_text": "Two accepted work products for 1000 TST, repaid from project income.",
                "parameterized_agreed_text": "Principal=1000 TST; allocation=50% of positive net operating income.",
                "change_reason": None,
            })
            await call(founder, "clm.contract.configure_repayment_policy", {
                "agreement_id": agreement, "agreement_version_id": version,
                "currency": "TST", "principal": "1000.00",
            })
            await call(founder, "clm.project.configure_repayment_policy", {
                "currency": "TST", "allocation_rate": "0.50",
            })
            await call(founder, "clm.agreement.add_contribution_rule", {
                "agreement_id": agreement, "agreement_version_id": version,
                "agreement_contribution_rule_id": str(uuid.UUID(bytes=uid(42))),
                "contribution_type_id": str(uuid.UUID(bytes=self.fixture.contribution_type)),
                "method_version_id": None, "measurement_required": False,
                "acceptance_required": True, "valuation_required": False,
                "shared_result_allocation_required": False,
                "allocation_unit_or_currency": None, "allocation_value_role": None,
                "full_allocation_required": False, "rule_parameters": {},
            })
            await call(founder, "clm.onboarding.case.link_agreement", {
                "onboarding_case_id": onboarding_case, "agreement_id": agreement,
            })
            await call(founder, "clm.onboarding.case.submit_version", {
                "onboarding_case_id": onboarding_case, "agreement_version_id": version,
            })
            proposed = await call(
                founder, "clm.agreement.get_summary",
                {"agreement_id": agreement}, query=True,
            )
            self.assertEqual(proposed["data"]["version_status"], "PROPOSED")
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    self.fixture.db.execute(
                        "UPDATE agreement_versions SET raw_agreed_text=? WHERE agreement_version_id=?",
                        ("mutated after proposal", uuid.UUID(version).bytes),
                    )
            finally:
                # SQLite RAISE(ABORT) aborts the statement, not the surrounding
                # implicit transaction. Release it before the next Command Layer
                # Unit of Work uses this shared test connection.
                self.fixture.db.rollback()
            blocked_edit = await founder.call_tool(
                "clm.contract.configure_repayment_policy",
                {"project_id": project, "payload": {
                    "agreement_id": agreement, "agreement_version_id": version,
                    "currency": "TST", "principal": "1200.00",
                }},
            )
            self.assertTrue(blocked_edit.is_error)
            await call(founder, "clm.agreement.confirm_version", {
                "agreement_id": agreement, "agreement_version_id": version,
            })
            await call(executor, "clm.agreement.confirm_version", {
                "agreement_id": agreement, "agreement_version_id": version,
            })
            self.fixture.db.execute(
                """CREATE TRIGGER fail_formal_handoff
                   BEFORE INSERT ON execution_handoffs
                   BEGIN SELECT RAISE(ABORT, 'forced handoff failure'); END"""
            )
            self.fixture.db.commit()
            failed_activation = await founder.call_tool(
                "clm.onboarding.case.activate",
                {"project_id": project, "payload": {"onboarding_case_id": onboarding_case}},
            )
            self.assertTrue(failed_activation.is_error)
            self.fixture.db.execute("DROP TRIGGER fail_formal_handoff")
            self.fixture.db.commit()
            rolled_back = await call(
                founder, "clm.agreement.get_summary",
                {"agreement_id": agreement}, query=True,
            )
            self.assertEqual(rolled_back["data"]["status"], "DRAFT")
            self.assertEqual(rolled_back["data"]["version_status"], "PROPOSED")
            self.assertEqual(
                self.fixture.db.execute(
                    "SELECT COUNT(*) FROM execution_handoffs WHERE agreement_id=?",
                    (uuid.UUID(agreement).bytes,),
                ).fetchone()[0],
                0,
            )
            handoff = await call(founder, "clm.onboarding.case.activate", {
                "onboarding_case_id": onboarding_case,
            })
            self.assertEqual(handoff["object_type"], "EXECUTION_HANDOFF")
            summary = await call(founder, "clm.agreement.get_summary", {"agreement_id": agreement}, query=True)
            self.assertEqual(summary["data"]["status"], "ACTIVE")
            self.assertEqual(summary["data"]["version_status"], "PUBLISHED")
            self.assertEqual(summary["data"]["repayment_policy"], {"currency": "TST", "principal": "1000.00"})
            self.assertEqual(len(summary["data"]["contribution_rules"]), 1)
            self.assertEqual(
                summary["data"]["contribution_rules"][0]["contribution_type_id"],
                str(uuid.UUID(bytes=self.fixture.contribution_type)),
            )

            work_item_ids = (work_item, work_item_two)
            for index, work_item_id in enumerate(work_item_ids):
                await call(founder, "clm.work_item.create", {
                    "agreement_id": agreement, "agreement_version_id": version,
                    "work_item_id": work_item_id, "title": f"Work item {index + 1}",
                    "description": f"Separate accepted deliverable {index + 1}",
                })
            for index, input_id in enumerate(self.fixture.inputs):
                await call(executor, "clm.work_log.record", {
                    "agreement_id": agreement, "work_item_id": work_item_ids[index],
                    "work_log_id": str(uuid.UUID(bytes=uid(50 + index))),
                    "contribution_input_id": str(uuid.UUID(bytes=input_id)),
                    "started_at": "2026-12-20T10:00:00.000000Z",
                    "ended_at": "2026-12-20T11:00:00.000000Z",
                    "quantity": "1.00", "unit": "DELIVERABLE",
                    "description": f"Work product {index + 1}",
                })
                await call(founder, "clm.work.verify", {
                    "agreement_id": agreement,
                    "contribution_input_id": str(uuid.UUID(bytes=input_id)),
                    "comment": "Verified against the agreed deliverable",
                })
                await call(founder, "clm.work.accept", {
                    "agreement_id": agreement,
                    "contribution_input_id": str(uuid.UUID(bytes=input_id)),
                    "comment": "Accepted",
                })
            await call(founder, "clm.work.recognize", {
                "agreement_id": agreement,
                "sources": [
                    {"contribution_input_id": str(uuid.UUID(bytes=input_id)),
                     "source_role": "DELIVERABLE"}
                    for input_id in self.fixture.inputs
                ],
            })
            for work_item_id in work_item_ids:
                await call(founder, "clm.work_item.complete", {
                    "agreement_id": agreement, "work_item_id": work_item_id,
                })
            work = await call(executor, "clm.work.list", {"agreement_id": agreement}, query=True)
            self.assertEqual(len(work["work_items"]), 2)
            self.assertEqual(
                [item["work_log_count"] for item in work["work_items"]],
                [1, 1],
            )
            self.assertTrue(all(item["status"] == "COMPLETED"
                                for item in work["work_items"]))
            await call(founder, "clm.compensation.create_obligation", {
                "agreement_id": agreement, "agreement_version_id": version,
                "obligation_id": obligation,
                "executor_participant_id": str(uuid.UUID(bytes=self.fixture.executor_pp)),
                "principal": "1000.00",
                "source_contribution_input_ids": [
                    str(uuid.UUID(bytes=input_id)) for input_id in self.fixture.inputs
                ],
            })

            blocked_close = await founder.call_tool("clm.agreement.close", {
                "project_id": project, "payload": {"agreement_id": agreement},
            })
            self.assertTrue(blocked_close.is_error, "Agreement cannot close with unpaid principal")

            for index in range(4):
                event, allocation, settlement = (str(uuid.UUID(bytes=uid(70 + index))),
                                                  str(uuid.UUID(bytes=uid(80 + index))),
                                                  str(uuid.UUID(bytes=uid(90 + index))))
                await call(founder, "clm.project_income.record", {
                    "income_event_id": event, "currency": "TST",
                    "income_amount": "600.00", "eligible_expenses": "100.00",
                    "occurred_at": "2026-12-20T12:00:00.000000Z",
                    "source_reference": f"PROJECT-INCOME-{index + 1}",
                })
                await call(founder, "clm.repayment.allocate_and_settle", {
                    "agreement_id": agreement, "obligation_id": obligation,
                    "income_event_id": event, "allocation_id": allocation,
                    "settlement_id": settlement,
                })
                await call(founder, "clm.settlement.confirm", {
                    "agreement_id": agreement, "settlement_id": settlement,
                })
                pending = await call(founder, "clm.compensation.get_summary", {
                    "agreement_id": agreement,
                }, query=True)
                self.assertEqual(pending["totals"][0]["paid"], f"{index * 250:.2f}")
                await call(executor, "clm.settlement.confirm", {
                    "agreement_id": agreement, "settlement_id": settlement,
                })
                paid = await call(executor, "clm.compensation.get_summary", {
                    "agreement_id": agreement,
                }, query=True)
                self.assertEqual(paid["totals"][0]["paid"], f"{(index + 1) * 250:.2f}")
                self.assertEqual(paid["totals"][0]["outstanding"],
                                 f"{1000 - (index + 1) * 250:.2f}")

            final = await call(executor, "clm.compensation.get_summary", {
                "agreement_id": agreement,
            }, query=True)
            self.assertEqual(final["totals"], [{
                "currency": "TST", "principal": "1000.00",
                "paid": "1000.00", "outstanding": "0.00",
            }])
            settlements = await call(founder, "clm.settlement.list", {
                "agreement_id": agreement,
            }, query=True)
            self.assertEqual(len(settlements["settlements"]), 4)
            self.assertTrue(all(item["status"] == "PAID"
                                and item["founder_confirmed"] and item["executor_confirmed"]
                                for item in settlements["settlements"]))
            await call(founder, "clm.onboarding.case.request_termination", {
                "onboarding_case_id": onboarding_case,
                "reason": "All agreed work and repayment obligations have been completed.",
            })
            await call(executor, "clm.onboarding.case.confirm_termination", {
                "onboarding_case_id": onboarding_case,
                "reason": "I confirm termination after full settlement.",
            })
            await call(founder, "clm.onboarding.case.closeout", {
                "onboarding_case_id": onboarding_case,
            })
            closed = await call(founder, "clm.agreement.get_summary", {"agreement_id": agreement}, query=True)
            self.assertEqual(closed["data"]["status"], "CLOSED")
            candidate_row = self.fixture.db.execute(
                "SELECT status,linked_user_id FROM project_candidates WHERE candidate_id=?",
                (uid(701),),
            ).fetchone()
            self.assertEqual(candidate_row, ("LINKED", self.fixture.executor_user))
            case_row = self.fixture.db.execute(
                "SELECT status,agreement_id,current_version_id FROM onboarding_cases WHERE onboarding_case_id=?",
                (uid(700),),
            ).fetchone()
            self.assertEqual(case_row, ("CLOSED", self.fixture.agreement, self.fixture.version))
            handoff = self.fixture.db.execute(
                """SELECT agreement_version_id,status FROM execution_handoffs
                   WHERE onboarding_case_id=?""",
                (uid(700),),
            ).fetchone()
            self.assertEqual(handoff, (self.fixture.version, "READY"))
            event_types = tuple(row[0] for row in self.fixture.db.execute(
                """SELECT event_type FROM onboarding_case_events
                   WHERE onboarding_case_id=? ORDER BY occurred_at,onboarding_case_event_id""",
                (uid(700),),
            ).fetchall())
            self.assertEqual(event_types, (
                "CASE_CREATED", "CANDIDATE_LINKED_TO_USER", "AGREEMENT_LINKED",
                "VERSION_SUBMITTED", "PARTY_ACCEPTED_VERSION",
                "PARTY_ACCEPTED_VERSION", "ACTIVATED_AND_HANDED_OFF",
                "TERMINATION_REQUESTED", "TERMINATION_CONFIRMED", "CLOSEOUT_COMPLETED",
            ))

            # Independent reconciliation against persisted source records,
            # not only the public compensation read model.
            obligation_row = self.fixture.db.execute(
                "SELECT principal,paid FROM compensation_obligations WHERE obligation_id=?",
                (self.fixture.obligation,),
            ).fetchone()
            self.assertEqual(obligation_row, ("1000.00", "1000.00"))
            income_totals = self.fixture.db.execute(
                """SELECT COUNT(*),SUM(CAST(income_amount AS NUMERIC)),
                          SUM(CAST(eligible_expenses AS NUMERIC))
                   FROM project_income_events WHERE project_id=?""",
                (self.fixture.project,),
            ).fetchone()
            self.assertEqual(income_totals, (4, 2400, 400))
            allocation_totals = self.fixture.db.execute(
                """SELECT COUNT(*),SUM(CAST(amount AS NUMERIC))
                   FROM repayment_allocations WHERE obligation_id=?""",
                (self.fixture.obligation,),
            ).fetchone()
            self.assertEqual(allocation_totals, (4, 1000))
            settlement_totals = self.fixture.db.execute(
                """SELECT COUNT(*),SUM(CAST(amount AS NUMERIC)),
                          SUM(CASE WHEN status='PAID' THEN 1 ELSE 0 END)
                   FROM settlements WHERE obligation_id=?""",
                (self.fixture.obligation,),
            ).fetchone()
            self.assertEqual(settlement_totals, (4, 1000, 4))
            confirmation_count = self.fixture.db.execute(
                """SELECT COUNT(*) FROM settlement_confirmations sc
                   JOIN settlements s ON s.settlement_id=sc.settlement_id
                   WHERE s.obligation_id=?""",
                (self.fixture.obligation,),
            ).fetchone()[0]
            self.assertEqual(confirmation_count, 8)

            # Closed Agreements are terminal: no second close and no new work.
            repeated_close = await founder.call_tool("clm.agreement.close", {
                "project_id": project, "payload": {"agreement_id": agreement},
            })
            self.assertTrue(repeated_close.is_error, "closed Agreement cannot be closed twice")
            new_work = await founder.call_tool("clm.work_item.create", {
                "project_id": project,
                "payload": {
                    "agreement_id": agreement, "agreement_version_id": version,
                    "work_item_id": str(uuid.UUID(bytes=uid(199))),
                    "title": "Post-closure work must be rejected",
                    "description": None,
                },
            })
            self.assertTrue(new_work.is_error, "closed Agreement cannot accept new WorkItems")


if __name__ == "__main__":
    unittest.main(verbosity=2)
