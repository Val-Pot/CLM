"""Pilot path on the real Core: Agreement to closure through build_pilot_application."""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

import contract_lifecycle_application_e2e_test as base
from tools.command_layer import contract_lifecycle_application as contract
from tools.command_layer.contribution_input_application import ASSIGN_RULE, CREATE_OWN
from tools.command_layer.core import CommandError
from tools.command_layer.pilot_guard import (
    PILOT_COMMANDS, build_pilot_application, build_pilot_input_application,
)
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.sqlite_adapters import (
    SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory,
)

uid, NOW = base.uid, base.NOW


class PilotPathE2ETest(unittest.TestCase):
    # Borrow fixture helpers only, so the base tests are not collected twice.
    prepare_agreement = False
    base_set_up = base.ContractLifecycleE2ETests.setUp
    tearDown = base.ContractLifecycleE2ETests.tearDown
    authorize = base.ContractLifecycleE2ETests.authorize
    call_as = base.ContractLifecycleE2ETests.call_as
    founder = base.ContractLifecycleE2ETests.founder
    executor = base.ContractLifecycleE2ETests.executor

    def setUp(self):
        self.base_set_up()
        # Administrator seed required by contribution_input.create_own.
        self.db.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'BASIC','PILOT',?,?,?,'Pilot seed')""",
            (uid(900), self.project, NOW, self.founder_user, NOW))
        self.db.commit()
        adapters = dict(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(self.path),
            authorization_resolver=self.authorize,
            lock_backend_factory=lambda uow: base.NoopLocks(),
            clock=lambda: NOW,
        )
        self.journal = Path(self.temp.name) / "journal.sqlite"
        self.app = build_pilot_application(
            journal_path=self.journal,
            audit_event_id_factory=iter(uid(3000 + i) for i in range(200)).__next__,
            id_factory=iter(uid(4000 + i) for i in range(200)).__next__,
            **adapters,
        )
        self.input_app = build_pilot_input_application(
            journal_path=self.journal,
            query_access_resolver=lambda actor, project, permission: QueryAccessFacts(
                True, True, actor.actor_user_id, project, True),
            audit_event_id_factory=iter(uid(5000 + i) for i in range(20)).__next__,
            id_factory=iter(uid(6000 + i) for i in range(20)).__next__,
            **adapters,
        )
        # The test grants every pilot permission; party and role checks stay real.
        permissions = {
            definition.permission_code
            for name, definition in self.app.core_application.command_registry.definitions.items()
            if name in PILOT_COMMANDS
        }
        self.grants[self.founder_user].update(permissions)
        self.grants[self.executor_user].update(permissions | {CREATE_OWN})

    def _journal_rows(self):
        connection = sqlite3.connect(self.journal)
        try:
            return connection.execute(
                "SELECT command,outcome,detail FROM command_journal ORDER BY id").fetchall()
        finally:
            connection.close()

    def _publish_agreement(self):
        agreement = {"agreement_id": self.agreement}
        version = {**agreement, "agreement_version_id": self.version}
        self.founder("agreement.create", {**agreement, "agreement_type": "SERVICE"})
        for number, participant, role in (
            (40, self.founder_pp, "FOUNDER"), (41, self.executor_pp, "EXECUTOR"),
        ):
            self.founder("agreement.party.add", {
                **agreement, "agreement_party_id": uid(number),
                "project_participant_id": participant, "party_role": role})
        self.founder("agreement.version.create_draft", {
            **version, "valid_from": "2026-12-20", "valid_to": None,
            "raw_agreed_text": "Pilot terms.", "parameterized_agreed_text": "Principal=1000 TST.",
            "change_reason": None})
        self.founder("agreement.contribution_rule.add", {
            **version, "agreement_contribution_rule_id": uid(42),
            "contribution_type_id": self.contribution_type, "method_version_id": None,
            "measurement_required": False, "acceptance_required": True,
            "valuation_required": False, "shared_result_allocation_required": False,
            "allocation_unit_or_currency": None, "allocation_value_role": None,
            "full_allocation_required": False, "rule_parameters": {}})
        self.founder(contract.REPAYMENT_POLICY_CONFIGURE,
                     {**version, "currency": "TST", "principal": "1000.00"})
        self.founder(contract.PROJECT_REPAYMENT_POLICY_CONFIGURE,
                     {"currency": "TST", "allocation_rate": "0.50"})
        self.founder("agreement.version.confirm", version)
        self.executor("agreement.version.confirm", version)
        self.founder("agreement.version.publish", version)

    def _create_obligation(self):
        self._publish_agreement()
        agreement = {"agreement_id": self.agreement}
        created = self.input_app.command_endpoint.handle(
            base.CommandRequest(CREATE_OWN, self.project, {
                "contribution_type_id": self.contribution_type,
                "input_kind": "WORK_RESULT", "description": "Pilot deliverable"}),
            base.ActorContext(self.executor_user))
        source = created.contribution_input_id
        self.founder("work_item.create", {
            **agreement, "agreement_version_id": self.version,
            "work_item_id": self.work_item, "title": "Deliverable", "description": None})
        self.executor("work_log.record", {
            **agreement, "work_item_id": self.work_item, "work_log_id": uid(50),
            "contribution_input_id": source, "started_at": NOW, "ended_at": NOW,
            "quantity": "1.00", "unit": "DELIVERABLE", "description": "Done"})
        for command in ("contract.work.verify", "contract.work.accept"):
            self.founder(command, {**agreement, "contribution_input_id": source, "comment": "OK"})
        self.founder("contract.work.recognize", {
            **agreement,
            "sources": [{"contribution_input_id": source, "source_role": "DELIVERABLE"}]})
        self.founder("work_item.complete", {**agreement, "work_item_id": self.work_item})
        self.founder("compensation_obligation.create", {
            **agreement, "agreement_version_id": self.version, "obligation_id": self.obligation,
            "executor_participant_id": self.executor_pp, "principal": "1000.00",
            "source_contribution_input_ids": [source]})

    def _allocate(self, number):
        self.founder("project_income.record", {
            "income_event_id": uid(70 + number), "currency": "TST",
            "income_amount": "1100.00", "eligible_expenses": "100.00", "occurred_at": NOW,
            "source_reference": f"PILOT-{number}"})
        self.founder("repayment.allocate_and_settle", {
            "agreement_id": self.agreement, "obligation_id": self.obligation,
            "income_event_id": uid(70 + number), "allocation_id": uid(80 + number),
            "settlement_id": uid(90 + number)})

    def _pay(self, number):
        for confirm in (self.founder, self.executor):
            confirm("settlement.confirm", {
                "agreement_id": self.agreement, "settlement_id": uid(90 + number)})

    def test_path_from_agreement_to_closure(self):
        self._create_obligation()
        agreement = {"agreement_id": self.agreement}
        for number in range(2):
            self._allocate(number)
            self._pay(number)
        self.founder("agreement.close", agreement)

        self.assertEqual(self.db.execute(
            "SELECT paid FROM compensation_obligations WHERE obligation_id=?",
            (self.obligation,)).fetchone()[0], "1000.00")
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreements WHERE agreement_id=?",
            (self.agreement,)).fetchone()[0], "CLOSED")
        self.assertEqual({row[1] for row in self._journal_rows()}, {"OK"})

    def test_violation_rolls_back_and_is_journaled(self):
        self._publish_agreement()
        audits = self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0]
        with self.assertRaises(CommandError) as refused:
            self.founder("agreement.version.create_draft", {
                "agreement_id": self.agreement, "agreement_version_id": uid(43),
                "valid_from": "2026-12-21", "valid_to": None,
                "raw_agreed_text": "Amendment.", "parameterized_agreed_text": "Amendment.",
                "change_reason": "Pilot must refuse this."})
        self.assertIn("NO_AMENDMENTS", refused.exception.message)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM agreement_versions").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], audits)
        self.assertEqual(self._journal_rows()[-1][1], "DOMAIN_INVARIANT")

    def test_command_outside_pilot_path_is_refused(self):
        with self.assertRaises(CommandError) as refused:
            self.founder("contract.work.consultant.assign", {})
        self.assertEqual(refused.exception.code, "FORBIDDEN")
        with self.assertRaises(CommandError) as assignment:
            self.input_app.command_endpoint.handle(
                base.CommandRequest(ASSIGN_RULE, self.project, {}),
                base.ActorContext(self.executor_user))
        self.assertEqual(assignment.exception.code, "FORBIDDEN")

    def test_second_executor_is_rejected(self):
        agreement = {"agreement_id": self.agreement}
        self.founder("agreement.create", {**agreement, "agreement_type": "SERVICE"})
        party = {**agreement, "party_role": "EXECUTOR"}
        self.founder("agreement.party.add", {
            **party, "agreement_party_id": uid(41), "project_participant_id": self.executor_pp})
        with self.assertRaises(CommandError) as refused:
            self.founder("agreement.party.add", {
                **party, "agreement_party_id": uid(44),
                "project_participant_id": self.executor_two_pp})
        self.assertIn("ONE_PARTY_PER_ROLE", refused.exception.message)

    def test_both_parties_can_read_compensation(self):
        self._create_obligation()
        for user in (self.founder_user, self.executor_user):
            summary = self.app.query_endpoint.handle(
                base.QueryRequest("contract.compensation.summary", self.project,
                                  {"agreement_id": self.agreement}),
                base.ActorContext(user))
            self.assertEqual(summary.data["totals"][0]["outstanding"], "1000.00")

    def test_cancel_releases_the_reservation(self):
        self._create_obligation()
        self._allocate(0)
        self.founder("settlement.cancel", {
            "agreement_id": self.agreement, "settlement_id": uid(90), "reason": "Not paid"})
        for number in (1, 2):
            self._allocate(number)
            self._pay(number)
        self.assertEqual(self.db.execute(
            "SELECT paid FROM compensation_obligations WHERE obligation_id=?",
            (self.obligation,)).fetchone()[0], "1000.00")

    # Known Core defect: closure counts CANCELLED settlements as unpaid.
    # An unexpected success means Core was fixed: remove the decorator.
    @unittest.expectedFailure
    def test_agreement_closes_after_a_cancelled_settlement(self):
        self.test_cancel_releases_the_reservation()
        self.founder("agreement.close", {"agreement_id": self.agreement})


if __name__ == "__main__":
    unittest.main()
