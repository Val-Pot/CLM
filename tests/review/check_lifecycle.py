"""Run from CLM with Python 3.12. All writes are in temporary SQLite fixtures."""
from decimal import Decimal
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path.cwd()))
from tests.pilot_guard_e2e_test import PilotPathE2ETest as Pilot, NOW, uid
from tests.contract_lifecycle_application_e2e_test import ContractLifecycleE2ETests as Core, QueryRequest, ActorContext
from tools.command_layer import contract_lifecycle_application as api
from tools.command_layer.core import CommandError
from tools.command_layer.pilot_guard import PILOT_COMMANDS


def start(c):
    c.founder(api.AGREEMENT_CREATE, dict(agreement_id=c.agreement, agreement_type='SERVICE'))
    for i, role, participant in [(40, 'FOUNDER', c.founder_pp), (41, 'EXECUTOR', c.executor_pp)]:
        c.founder('agreement.party.add', dict(agreement_id=c.agreement, agreement_party_id=uid(i),
                   project_participant_id=participant, party_role=role))


def draft(c, version, principal):
    ref = dict(agreement_id=c.agreement, agreement_version_id=version)
    c.founder('agreement.version.create_draft', dict(**ref, valid_from='2026-12-20', valid_to=None,
              raw_agreed_text=f'Total compensation of {principal} TST',
              parameterized_agreed_text=f'Principal={principal} TST', change_reason='New terms'))
    return ref


def rule(c, ref, index, *, acceptance_required=True, shared_allocation=False, contribution_type_id=None,
         allocation_unit='DELIVERABLE', allocation_role='QUANTITY', full_allocation_required=False):
    c.founder(api.AGREEMENT_RULE_CREATE, dict(**ref, agreement_contribution_rule_id=uid(index),
        contribution_type_id=contribution_type_id or c.contribution_type, method_version_id=None, measurement_required=False,
        acceptance_required=acceptance_required, valuation_required=False,
        shared_result_allocation_required=shared_allocation,
        allocation_unit_or_currency=allocation_unit if shared_allocation else None,
        allocation_value_role=allocation_role if shared_allocation else None,
        full_allocation_required=full_allocation_required, rule_parameters={}))


def terms(c, ref, amount, currency='TST'):
    c.founder(api.REPAYMENT_POLICY_CONFIGURE, dict(**ref, currency=currency, principal=amount))


def confirm(c, ref):
    summary = c.app.query_endpoint.handle(
        QueryRequest("contract.agreement.summary", c.project, {"agreement_id": c.agreement}),
        ActorContext(c.founder_user),
    )
    # An amendment on an already active Agreement must be formally proposed
    # and frozen before either party can accept its exact snapshot.
    if summary.data["status"] == "ACTIVE":
        c.founder(api.AGREEMENT_PROPOSE, dict(ref))
        summary = c.app.query_endpoint.handle(
            QueryRequest("contract.agreement.summary", c.project, {"agreement_id": c.agreement}),
            ActorContext(c.founder_user),
        )
    accepted = dict(ref, snapshot_hash=summary.data["snapshot_hash"])
    c.founder(api.AGREEMENT_CONFIRM, accepted)
    c.executor(api.AGREEMENT_CONFIRM, accepted)


def create_task(c, ref):
    c.founder(api.WORK_ITEM_CREATE, dict(**ref, work_item_id=c.work_item, title='Delivery', description=None))


def log_task(c):
    c.executor(api.WORK_LOG_RECORD, dict(agreement_id=c.agreement, work_item_id=c.work_item,
        work_log_id=uid(61), contribution_input_id=c.inputs[0], started_at=NOW, ended_at=NOW,
        quantity='1.00', unit='DELIVERABLE', description='Ready'))


def accept_task(c, ref):
    create_task(c, ref)
    log_task(c)
    for command in [api.WORK_VERIFY, api.WORK_ACCEPT]:
        c.founder(command, dict(agreement_id=c.agreement, contribution_input_id=c.inputs[0], comment='Done'))
    c.founder(api.WORK_RECOGNIZE, dict(agreement_id=c.agreement,
              sources=[dict(contribution_input_id=c.inputs[0], source_role='DELIVERABLE')]))


def obligation(c, ref, amount):
    c.founder(api.OBLIGATION_CREATE, dict(**ref, obligation_id=c.obligation, executor_participant_id=c.executor_pp,
              principal=amount, source_contribution_input_ids=[c.inputs[0]]))


def pay(c, i, gross):
    c.founder(api.INCOME_RECORD, dict(income_event_id=uid(70+i), currency='TST', income_amount=gross,
              eligible_expenses='0.00', occurred_at=NOW, source_reference=f'Income-{i}'))
    c.founder(api.REPAYMENT_ALLOCATE, dict(agreement_id=c.agreement, obligation_id=c.obligation,
              income_event_id=uid(70+i), allocation_id=uid(80+i), settlement_id=uid(90+i)))
    for who in [c.founder, c.executor]:
        who(api.SETTLEMENT_CONFIRM, dict(agreement_id=c.agreement, settlement_id=uid(90+i)))


class LifecycleChecks(unittest.TestCase):
    def fixture(self, cls, prepared=False):
        c = cls()
        c.prepare_agreement = prepared
        c.setUp()
        self.addCleanup(c.tearDown)
        if cls is Core:
            for user in (c.founder_user, c.executor_user):
                c.grants[user].update(c.app.command_registry.definitions[key].permission_code for key in PILOT_COMMANDS)
        return c

    def test_c1_confirmation_rejects_conditions_changed_after_summary_read(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        rule(c, ref, 42)
        terms(c, ref, '1200.00')
        old = c.app.query_endpoint.handle(
            QueryRequest("contract.agreement.summary", c.project, {"agreement_id": c.agreement}),
            ActorContext(c.executor_user),
        ).data["snapshot_hash"]
        other_type = uid(44)
        c.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
            (other_type, 'OTHER_WORK', 'Other work'),
        )
        c.db.commit()
        rule(c, ref, 43, contribution_type_id=other_type)
        with self.assertRaises(CommandError) as stale:
            c.executor(api.AGREEMENT_CONFIRM, dict(ref, snapshot_hash=old))
        self.assertEqual(stale.exception.code, 'STATE_CONFLICT')
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)

    def test_c6_optional_acceptance_has_a_complete_work_path(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        rule(c, ref, 42, acceptance_required=False)
        terms(c, ref, '1200.00')
        c.founder(api.PROJECT_REPAYMENT_POLICY_CONFIGURE, dict(currency='TST', allocation_rate='0.50'))
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)
        create_task(c, ref)
        # Optional acceptance does not waive the evidence lifecycle: an
        # obligation cannot be created before work is logged, verified and
        # recognized, even though no ACCEPTED record is required.
        with self.assertRaises(CommandError) as no_log:
            obligation(c, ref, '1.00')
        self.assertEqual(no_log.exception.code, 'DOMAIN_INVARIANT')
        log_task(c)
        with self.assertRaises(CommandError) as not_verified:
            obligation(c, ref, '1.00')
        self.assertEqual(not_verified.exception.code, 'DOMAIN_INVARIANT')
        c.founder(api.WORK_VERIFY, dict(agreement_id=c.agreement,
            contribution_input_id=c.inputs[0], comment='Verified'))
        with self.assertRaises(CommandError) as not_recognized:
            obligation(c, ref, '1.00')
        self.assertEqual(not_recognized.exception.code, 'DOMAIN_INVARIANT')
        c.founder(api.WORK_RECOGNIZE, dict(agreement_id=c.agreement,
            sources=[dict(contribution_input_id=c.inputs[0], source_role='DELIVERABLE')]))
        c.founder(api.WORK_ITEM_COMPLETE, dict(agreement_id=c.agreement, work_item_id=c.work_item))
        status = c.db.execute('SELECT status FROM work_items WHERE work_item_id=?', (c.work_item,)).fetchone()[0]
        self.assertEqual(status, 'COMPLETED')
        # A rule that explicitly disables acceptance must not require a
        # nonexistent ACCEPTED record before the recognized work can become
        # an economic obligation.
        obligation(c, ref, '1.00')
        self.assertEqual(
            c.db.execute('SELECT COUNT(*) FROM compensation_obligations').fetchone()[0],
            1,
        )
        # A recognized source is consumed by this obligation and cannot be
        # attached to another obligation, even for the same Executor.
        with self.assertRaises(CommandError) as reused_source:
            c.founder(api.OBLIGATION_CREATE, dict(
                agreement_id=c.agreement, agreement_version_id=ref['agreement_version_id'],
                obligation_id=uid(460), executor_participant_id=c.executor_pp,
                principal='1.00', source_contribution_input_ids=[c.inputs[0]],
            ))
        self.assertEqual(reused_source.exception.code, 'DOMAIN_INVARIANT')
        self.assertEqual(
            c.db.execute('SELECT COUNT(*) FROM compensation_obligations').fetchone()[0],
            1,
        )
        # Optional acceptance still follows the complete economic lifecycle.
        pay(c, 1, '2.00')
        c.founder(api.AGREEMENT_CLOSE, dict(agreement_id=c.agreement))
        paid = c.db.execute(
            'SELECT principal,paid FROM compensation_obligations WHERE obligation_id=?',
            (c.obligation,),
        ).fetchone()
        agreement_status = c.db.execute(
            'SELECT status FROM agreements WHERE agreement_id=?', (c.agreement,),
        ).fetchone()[0]
        self.assertEqual((agreement_status, paid), ('CLOSED', ('1.00', '1.00')))

    def test_c8_withdrawn_rejected_amendment_does_not_block_next_version(self):
        c = self.fixture(Core)
        c.grants[c.founder_user].add(api.AGREEMENT_EDIT_DRAFT)
        start(c)
        v1 = draft(c, c.version, '1200.00')
        rule(c, v1, 42)
        terms(c, v1, '1200.00', 'TST')
        confirm(c, v1)
        c.founder(api.AGREEMENT_PUBLISH, v1)

        v2_id = uid(520)
        v2 = draft(c, v2_id, '1300.00')
        rule(c, v2, 43)
        terms(c, v2, '1300.00', 'TST')
        with self.assertRaises(CommandError) as rejected:
            terms(c, v2, '1300.00', 'USD')
        self.assertEqual(rejected.exception.code, 'DOMAIN_INVARIANT')
        confirm(c, v2)
        self.assertEqual(c.db.execute(
            'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
            (v2_id,),
        ).fetchone()[0], 'PROPOSED')

        c.founder('agreement.version.withdraw_draft', {
            'agreement_id': c.agreement, 'agreement_version_id': v2_id,
            'reason': 'Currency change is not permitted while prior obligations may remain outstanding.',
        })
        self.assertEqual(c.db.execute(
            'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
            (v2_id,),
        ).fetchone()[0], 'WITHDRAWN')
        self.assertEqual(c.db.execute(
            'SELECT COUNT(*) FROM agreement_version_confirmations WHERE agreement_version_id=?',
            (v2_id,),
        ).fetchone()[0], 2)

        v3_id = uid(521)
        v3 = draft(c, v3_id, '1250.00')
        rule(c, v3, 44)
        terms(c, v3, '1250.00', 'TST')
        confirm(c, v3)
        c.founder(api.AGREEMENT_PUBLISH, v3)
        self.assertEqual(c.db.execute(
            'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
            (v3_id,),
        ).fetchone()[0], 'PUBLISHED')


    def test_c6_shared_allocation_rule_can_be_pinned_in_a_draft(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('DELIVERABLE','QUANTITY',0,'Deliverable unit')"
        )
        c.db.commit()
        with self.assertRaises(CommandError):
            rule(c, ref, 43, shared_allocation=True, allocation_unit='TST',
                 allocation_role='QUANTITY')
        rule(c, ref, 42, shared_allocation=True)
        row = c.db.execute(
            "SELECT shared_result_allocation_required,allocation_unit_or_currency,allocation_value_role FROM agreement_contribution_rules WHERE agreement_contribution_rule_id=?",
            (uid(42),),
        ).fetchone()
        self.assertEqual(row, (1, 'DELIVERABLE', 'QUANTITY'))

    def test_c6_multiple_shared_result_rules_allow_work_item_creation(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        other_type = uid(44)
        c.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
            (other_type, 'OTHER_WORK', 'Other work'),
        )
        c.db.commit()
        rule(c, ref, 42, shared_allocation=True, allocation_unit='TST',
             allocation_role='CONTRACTUAL_VALUE')
        rule(c, ref, 43, contribution_type_id=other_type, shared_allocation=True,
             allocation_unit='TST', allocation_role='CONTRACTUAL_VALUE')
        terms(c, ref, '1200.00')
        c.founder(api.PROJECT_REPAYMENT_POLICY_CONFIGURE, dict(currency='TST', allocation_rate='0.50'))
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)
        create_task(c, ref)
        row = c.db.execute(
            'SELECT status FROM work_items WHERE work_item_id=?',
            (c.work_item,),
        ).fetchone()
        self.assertEqual(row, ('OPEN',))

        # Allocation chains are independent per pinned ContributionRule:
        # one WorkItem may carry multiple shared-result rules concurrently.
        first_allocation = uid(450)
        second_allocation = uid(451)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': first_allocation, 'agreement_contribution_rule_id': uid(42),
            'total_value': '10.00', 'unit_or_currency': 'TST',
            'reason': 'First rule allocation', 'supersedes_allocation_id': None,
        })
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': second_allocation, 'agreement_contribution_rule_id': uid(43),
            'total_value': '20.00', 'unit_or_currency': 'TST',
            'reason': 'Second rule allocation', 'supersedes_allocation_id': None,
        })
        with self.assertRaises(CommandError) as duplicate_rule_draft:
            c.founder(api.ALLOCATION_CREATE, {
                'agreement_id': c.agreement, 'work_item_id': c.work_item,
                'allocation_id': uid(452), 'agreement_contribution_rule_id': uid(42),
                'total_value': '11.00', 'unit_or_currency': 'TST',
                'reason': 'Duplicate draft for first rule', 'supersedes_allocation_id': None,
            })
        self.assertEqual(duplicate_rule_draft.exception.code, 'STATE_CONFLICT')
        self.assertEqual(
            c.db.execute(
                'SELECT agreement_contribution_rule_id,status FROM shared_result_allocations '
                'WHERE work_item_id=? ORDER BY agreement_contribution_rule_id',
                (c.work_item,),
            ).fetchall(),
            [(uid(42), 'DRAFT'), (uid(43), 'DRAFT')],
        )

    def test_c6b_shared_result_allocation_runs_through_recognition_and_obligation(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '100.00')
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        c.db.commit()
        rule(c, ref, 42, shared_allocation=True, allocation_unit='TST',
             allocation_role='CONTRACTUAL_VALUE', full_allocation_required=True)
        terms(c, ref, '100.00')
        c.founder(api.PROJECT_REPAYMENT_POLICY_CONFIGURE, {
            'currency': 'TST', 'allocation_rate': '0.50',
        })
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)
        value_id = uid(420)
        c.db.execute(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,currency_code,value_role)
               VALUES(?,?,? ,NULL,'TST','CONTRACTUAL_VALUE')""",
            (value_id, c.inputs[0], '100.00'),
        )
        c.db.commit()
        create_task(c, ref)
        log_task(c)
        allocation_id, line_id = uid(421), uid(422)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': allocation_id, 'agreement_contribution_rule_id': uid(42),
            'total_value': '80.00', 'unit_or_currency': 'TST',
            'reason': 'Allocate the contractual result between executors',
            'supersedes_allocation_id': None,
        })
        c.founder(api.ALLOCATION_LINE_ADD, {
            'agreement_id': c.agreement, 'allocation_id': allocation_id,
            'allocation_line_id': line_id, 'project_participant_id': c.executor_pp,
            'contribution_input_id': c.inputs[0], 'contribution_input_value_id': value_id,
            'allocated_value': '80.00', 'unit_or_currency': 'TST',
            'rationale': 'Executor contribution share',
        })
        c.founder(api.ALLOCATION_CONFIRM, {'agreement_id': c.agreement, 'allocation_id': allocation_id})
        abandoned_id = uid(427)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': abandoned_id, 'agreement_contribution_rule_id': uid(42),
            'total_value': '80.00', 'unit_or_currency': 'TST',
            'reason': 'Abandoned draft replacement',
            'supersedes_allocation_id': allocation_id,
        })
        c.founder(api.ALLOCATION_WITHDRAW, {
            'agreement_id': c.agreement, 'allocation_id': abandoned_id,
        })
        self.assertEqual(c.db.execute(
            'SELECT status,supersedes_allocation_id FROM shared_result_allocations WHERE shared_result_allocation_id=?',
            (abandoned_id,),
        ).fetchone(), ('WITHDRAWN', None))
        replacement_id, replacement_line_id = uid(423), uid(424)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': replacement_id, 'agreement_contribution_rule_id': uid(42),
            'total_value': '80.00', 'unit_or_currency': 'TST',
            'reason': 'Corrected allocation split before recognition',
            'supersedes_allocation_id': allocation_id,
        })
        c.founder(api.ALLOCATION_LINE_ADD, {
            'agreement_id': c.agreement, 'allocation_id': replacement_id,
            'allocation_line_id': replacement_line_id, 'project_participant_id': c.executor_pp,
            'contribution_input_id': c.inputs[0], 'contribution_input_value_id': value_id,
            'allocated_value': '80.00', 'unit_or_currency': 'TST',
            'rationale': 'Corrected executor share',
        })
        c.founder(api.ALLOCATION_CONFIRM, {'agreement_id': c.agreement, 'allocation_id': replacement_id})
        for command in (api.WORK_VERIFY, api.WORK_ACCEPT):
            c.founder(command, {'agreement_id': c.agreement, 'contribution_input_id': c.inputs[0], 'comment': 'Verified and accepted'})
        c.founder(api.WORK_RECOGNIZE, {
            'agreement_id': c.agreement,
            'sources': [{
                'contribution_input_id': c.inputs[0],
                'contribution_input_value_id': value_id,
                'allocated_value': '80.00', 'unit': 'TST',
                'source_role': 'CONTRACTUAL_VALUE',
                'shared_result_allocation_line_id': replacement_line_id,
            }],
        })
        with self.assertRaises(CommandError):
            c.founder(api.ALLOCATION_WITHDRAW, {
                'agreement_id': c.agreement, 'allocation_id': replacement_id,
            })
        blocked_id, blocked_line_id = uid(425), uid(426)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': blocked_id, 'agreement_contribution_rule_id': uid(42),
            'total_value': '80.00', 'unit_or_currency': 'TST',
            'reason': 'Attempt to replace an allocation already consumed by recognition',
            'supersedes_allocation_id': replacement_id,
        })
        c.founder(api.ALLOCATION_LINE_ADD, {
            'agreement_id': c.agreement, 'allocation_id': blocked_id,
            'allocation_line_id': blocked_line_id, 'project_participant_id': c.executor_pp,
            'contribution_input_id': c.inputs[0], 'contribution_input_value_id': value_id,
            'allocated_value': '80.00', 'unit_or_currency': 'TST',
            'rationale': 'Must not replace a recognized allocation',
        })
        with self.assertRaises(CommandError):
            c.founder(api.ALLOCATION_CONFIRM, {'agreement_id': c.agreement, 'allocation_id': blocked_id})
        c.db.execute("DELETE FROM shared_result_allocation_lines WHERE shared_result_allocation_id=?", (blocked_id,))
        c.db.execute("DELETE FROM shared_result_allocations WHERE shared_result_allocation_id=?", (blocked_id,))
        c.db.commit()
        c.founder(api.WORK_ITEM_COMPLETE, {'agreement_id': c.agreement, 'work_item_id': c.work_item})
        with self.assertRaises(CommandError) as undisposed:
            c.founder(api.AGREEMENT_CLOSE, {'agreement_id': c.agreement})
        self.assertEqual(undisposed.exception.code, 'DOMAIN_INVARIANT')
        c.founder(api.OBLIGATION_CREATE, {
            **ref, 'obligation_id': c.obligation,
            'executor_participant_id': c.executor_pp, 'principal': '80.00',
            'source_contribution_input_ids': [c.inputs[0]],
        })
        row = c.db.execute(
            'SELECT principal,currency FROM compensation_obligations WHERE obligation_id=?',
            (c.obligation,),
        ).fetchone()
        self.assertEqual(row, ('80.00', 'TST'))
        self.assertEqual(c.db.execute(
            "SELECT COUNT(*) FROM shared_result_allocation_lines l JOIN shared_result_allocations a USING(shared_result_allocation_id) JOIN contribution_sources cs ON cs.shared_result_allocation_line_id=l.shared_result_allocation_line_id JOIN contributions c ON c.contribution_id=cs.contribution_id AND c.status='ACTIVE' JOIN obligation_sources os ON os.contribution_input_id=l.contribution_input_id JOIN compensation_obligations o ON o.obligation_id=os.obligation_id AND o.agreement_version_id=a.agreement_version_id AND o.executor_participant_id=l.project_participant_id WHERE a.shared_result_allocation_id=?",
            (replacement_id,),
        ).fetchone()[0], 1)
        self.assertEqual(c.db.execute(
            "SELECT status FROM shared_result_allocations WHERE shared_result_allocation_id=?",
            (allocation_id,),
        ).fetchone()[0], 'SUPERSEDED')
        self.assertEqual(c.db.execute(
            "SELECT status FROM shared_result_allocations WHERE shared_result_allocation_id=?",
            (replacement_id,),
        ).fetchone()[0], 'CONFIRMED')
        pay(c, 1, '160.00')
        c.founder(api.AGREEMENT_CLOSE, {'agreement_id': c.agreement})
        self.assertEqual(
            c.db.execute('SELECT status FROM agreements WHERE agreement_id=?', (c.agreement,)).fetchone()[0],
            'CLOSED',
        )

    def test_c6b_shared_allocation_rejects_invalid_lines_and_full_allocation_gap(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '100.00')
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        c.db.commit()
        rule(c, ref, 42, shared_allocation=True, allocation_unit='TST',
             allocation_role='CONTRACTUAL_VALUE', full_allocation_required=True)
        terms(c, ref, '100.00')
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)
        value_id = uid(430)
        c.db.execute(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,currency_code,value_role)
               VALUES(?,?,?,NULL,'TST','CONTRACTUAL_VALUE')""",
            (value_id, c.inputs[0], '100.00'),
        )
        c.db.commit()
        create_task(c, ref)
        log_task(c)
        allocation_id = uid(431)
        with self.assertRaises(CommandError):
            c.founder(api.ALLOCATION_CREATE, {
                'agreement_id': c.agreement, 'work_item_id': c.work_item,
                'allocation_id': uid(437), 'agreement_contribution_rule_id': uid(999),
                'total_value': '100.00', 'unit_or_currency': 'TST',
                'reason': 'Rule outside the WorkItem version',
                'supersedes_allocation_id': None,
            })
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': allocation_id, 'agreement_contribution_rule_id': uid(42),
            'total_value': '100.00', 'unit_or_currency': 'TST',
            'reason': 'Allocate result', 'supersedes_allocation_id': None,
        })
        with self.assertRaises(CommandError):
            c.founder(api.ALLOCATION_LINE_ADD, {
                'agreement_id': c.agreement, 'allocation_id': allocation_id,
                'allocation_line_id': uid(432), 'project_participant_id': c.executor_two_pp,
                'contribution_input_id': c.inputs[0], 'contribution_input_value_id': value_id,
                'allocated_value': '100.00', 'unit_or_currency': 'TST',
                'rationale': 'Wrong participant',
            })
        with self.assertRaises(CommandError):
            c.founder(api.ALLOCATION_LINE_ADD, {
                'agreement_id': c.agreement, 'allocation_id': allocation_id,
                'allocation_line_id': uid(434), 'project_participant_id': c.executor_pp,
                'contribution_input_id': c.inputs[0], 'contribution_input_value_id': value_id,
                'allocated_value': '101.00', 'unit_or_currency': 'TST',
                'rationale': 'Over the source value',
            })
        with self.assertRaises(CommandError):
            c.founder(api.ALLOCATION_LINE_ADD, {
                'agreement_id': c.agreement, 'allocation_id': allocation_id,
                'allocation_line_id': uid(435), 'project_participant_id': c.executor_pp,
                'contribution_input_id': c.inputs[0], 'contribution_input_value_id': value_id,
                'allocated_value': '80.00', 'unit_or_currency': 'EUR',
                'rationale': 'Wrong allocation dimension',
            })
        self.assertEqual(c.db.execute(
            'SELECT COUNT(*) FROM shared_result_allocation_lines WHERE shared_result_allocation_id=?',
            (allocation_id,),
        ).fetchone()[0], 0)
        c.founder(api.ALLOCATION_LINE_ADD, {
            'agreement_id': c.agreement, 'allocation_id': allocation_id,
            'allocation_line_id': uid(433), 'project_participant_id': c.executor_pp,
            'contribution_input_id': c.inputs[0], 'contribution_input_value_id': value_id,
            'allocated_value': '80.00', 'unit_or_currency': 'TST',
            'rationale': 'Partial allocation should fail the full-allocation rule',
        })
        with self.assertRaises(CommandError):
            c.founder(api.ALLOCATION_CONFIRM, {'agreement_id': c.agreement, 'allocation_id': allocation_id})
        self.assertEqual(c.db.execute(
            'SELECT status FROM shared_result_allocations WHERE shared_result_allocation_id=?',
            (allocation_id,),
        ).fetchone()[0], 'DRAFT')
        c.founder(api.ALLOCATION_WITHDRAW, {
            'agreement_id': c.agreement, 'allocation_id': allocation_id,
        })
        self.assertEqual(c.db.execute(
            'SELECT status FROM shared_result_allocations WHERE shared_result_allocation_id=?',
            (allocation_id,),
        ).fetchone()[0], 'WITHDRAWN')
        next_id = uid(436)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': next_id, 'agreement_contribution_rule_id': uid(42),
            'total_value': '100.00', 'unit_or_currency': 'TST',
            'reason': 'Fresh allocation after withdrawing the rejected draft',
            'supersedes_allocation_id': None,
        })
        self.assertEqual(c.db.execute(
            'SELECT allocation_version_no,supersedes_allocation_id,status FROM shared_result_allocations WHERE shared_result_allocation_id=?',
            (next_id,),
        ).fetchone(), (2, None, 'DRAFT'))

    def test_c6b_allocation_rejects_input_pinned_to_another_agreement_version(self):
        c = self.fixture(Core)
        start(c)
        ref = draft(c, c.version, '100.00')
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        c.db.commit()
        rule(c, ref, 452, shared_allocation=True, allocation_unit='TST',
             allocation_role='CONTRACTUAL_VALUE', full_allocation_required=True)
        terms(c, ref, '100.00')
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)
        create_task(c, ref)
        log_task(c)

        # Create a distinct AgreementVersion and a valid rule in that version.
        # The test fixture then seeds an input governed by that other rule and
        # links its WorkLog to the original WorkItem to exercise the allocation
        # command's exact-version provenance guard directly.
        foreign_version_id = uid(453)
        foreign_ref = draft(c, foreign_version_id, '100.00')
        rule(c, foreign_ref, 455, shared_allocation=True, allocation_unit='TST',
             allocation_role='CONTRACTUAL_VALUE', full_allocation_required=True)
        terms(c, foreign_ref, '100.00')

        allocation_id = uid(456)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': allocation_id, 'agreement_contribution_rule_id': uid(452),
            'total_value': '100.00', 'unit_or_currency': 'TST',
            'reason': 'Allocation pinned to the first AgreementVersion',
            'supersedes_allocation_id': None,
        })
        foreign_input_id, foreign_value_id = uid(457), uid(458)
        c.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                contribution_type_id,input_kind,description,occurred_at,submitted_at,
                submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,'WORK_RESULT','Input governed by another AgreementVersion',NULL,?,?,'SUBMITTED','{}')""",
            (foreign_input_id, c.project, c.executor_pp, uid(455), c.contribution_type,
             NOW, c.executor_user),
        )
        c.db.execute(
            """INSERT INTO work_logs
               (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
                created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'ACTIVE')""",
            (uid(459), c.project, c.work_item, c.executor_pp, foreign_input_id,
             c.executor_user, NOW, NOW, '1.00', 'DELIVERABLE',
             'Foreign-version provenance fixture', NOW),
        )
        c.db.execute(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,currency_code,value_role)
               VALUES(?,?,?,NULL,'TST','CONTRACTUAL_VALUE')""",
            (foreign_value_id, foreign_input_id, '100.00'),
        )
        c.db.commit()

        with self.assertRaises(CommandError) as rejected:
            c.founder(api.ALLOCATION_LINE_ADD, {
                'agreement_id': c.agreement, 'allocation_id': allocation_id,
                'allocation_line_id': uid(460), 'project_participant_id': c.executor_pp,
                'contribution_input_id': foreign_input_id,
                'contribution_input_value_id': foreign_value_id,
                'allocated_value': '100.00', 'unit_or_currency': 'TST',
                'rationale': 'Must reject input governed by another AgreementVersion',
            })
        self.assertEqual(rejected.exception.code, 'DOMAIN_INVARIANT')
        self.assertIn('pinned ContributionRule', str(rejected.exception))
        self.assertEqual(c.db.execute(
            'SELECT COUNT(*) FROM shared_result_allocation_lines WHERE shared_result_allocation_id=?',
            (allocation_id,),
        ).fetchone()[0], 0)

    def test_c6b_shared_allocation_derives_separate_obligations_per_executor(self):
        c = self.fixture(Core)
        c.grants[c.executor_two_user].update({api.WORK_LOG_RECORD})
        start(c)
        c.founder("agreement.party.add", {
            "agreement_id": c.agreement, "agreement_party_id": uid(440),
            "project_participant_id": c.executor_two_pp, "party_role": "EXECUTOR",
        })
        c.grants[c.executor_two_user].add(api.AGREEMENT_CONFIRM)
        ref = draft(c, c.version, '100.00')
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        c.db.execute(
            "INSERT OR IGNORE INTO unit_codes(unit_code,dimension_kind,is_currency,description) VALUES('TST','CURRENCY',1,'Test currency')"
        )
        c.db.commit()
        rule(c, ref, 42, shared_allocation=True, allocation_unit='TST',
             allocation_role='CONTRACTUAL_VALUE', full_allocation_required=True)
        terms(c, ref, '100.00')
        confirm(c, ref)
        summary = c.app.query_endpoint.handle(
            QueryRequest("contract.agreement.summary", c.project, {"agreement_id": c.agreement}),
            ActorContext(c.founder_user),
        )
        c.call_as(c.executor_two_user, api.AGREEMENT_CONFIRM, {
            **ref, "snapshot_hash": summary.data["snapshot_hash"],
        })
        c.founder(api.AGREEMENT_PUBLISH, ref)
        second_input = uid(441)
        c.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                contribution_type_id,input_kind,description,occurred_at,submitted_at,
                submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,'WORK_RESULT','Second Executor deliverable',NULL,?,?,'SUBMITTED','{}')""",
            (second_input, c.project, c.executor_two_pp, uid(42), c.contribution_type,
             NOW, c.executor_two_user),
        )
        first_value, second_value = uid(442), uid(443)
        c.db.executemany(
            """INSERT INTO contribution_input_values
               (contribution_input_value_id,contribution_input_id,value,unit,currency_code,value_role)
               VALUES(?,?,?,NULL,'TST','CONTRACTUAL_VALUE')""",
            ((first_value, c.inputs[0], '60.00'), (second_value, second_input, '40.00')),
        )
        c.db.commit()
        create_task(c, ref)
        log_task(c)
        c.grants[c.executor_two_user].add(api.WORK_LOG_RECORD)
        c.call_as(c.executor_two_user, api.WORK_LOG_RECORD, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'work_log_id': uid(444), 'contribution_input_id': second_input,
            'started_at': NOW, 'ended_at': NOW, 'quantity': '1.00',
            'unit': 'DELIVERABLE', 'description': 'Second Executor work',
        })
        allocation_id, first_line, second_line = uid(445), uid(446), uid(447)
        c.founder(api.ALLOCATION_CREATE, {
            'agreement_id': c.agreement, 'work_item_id': c.work_item,
            'allocation_id': allocation_id, 'agreement_contribution_rule_id': uid(42),
            'total_value': '100.00', 'unit_or_currency': 'TST',
            'reason': 'Split the shared result between two Executors',
            'supersedes_allocation_id': None,
        })
        for line_id, participant_id, input_id, value_id, amount in (
            (first_line, c.executor_pp, c.inputs[0], first_value, '60.00'),
            (second_line, c.executor_two_pp, second_input, second_value, '40.00'),
        ):
            c.founder(api.ALLOCATION_LINE_ADD, {
                'agreement_id': c.agreement, 'allocation_id': allocation_id,
                'allocation_line_id': line_id, 'project_participant_id': participant_id,
                'contribution_input_id': input_id, 'contribution_input_value_id': value_id,
                'allocated_value': amount, 'unit_or_currency': 'TST',
                'rationale': 'Participant-specific allocation',
            })
        c.founder(api.ALLOCATION_CONFIRM, {'agreement_id': c.agreement, 'allocation_id': allocation_id})
        for input_id in (c.inputs[0], second_input):
            for command in (api.WORK_VERIFY, api.WORK_ACCEPT):
                c.founder(command, {
                    'agreement_id': c.agreement, 'contribution_input_id': input_id,
                    'comment': 'Verified and accepted',
                })
        for source in (
            {'contribution_input_id': c.inputs[0], 'contribution_input_value_id': first_value,
             'allocated_value': '60.00', 'unit': 'TST', 'source_role': 'CONTRACTUAL_VALUE',
             'shared_result_allocation_line_id': first_line},
            {'contribution_input_id': second_input, 'contribution_input_value_id': second_value,
             'allocated_value': '40.00', 'unit': 'TST', 'source_role': 'CONTRACTUAL_VALUE',
             'shared_result_allocation_line_id': second_line},
        ):
            c.founder(api.WORK_RECOGNIZE, {'agreement_id': c.agreement, 'sources': [source]})
        c.founder(api.WORK_ITEM_COMPLETE, {'agreement_id': c.agreement, 'work_item_id': c.work_item})
        with self.assertRaises(CommandError):
            c.founder(api.OBLIGATION_CREATE, {
                **ref, 'obligation_id': uid(448), 'executor_participant_id': c.executor_pp,
                'principal': '100.00',
                'source_contribution_input_ids': [c.inputs[0], second_input],
            })
        c.founder(api.OBLIGATION_CREATE, {
            **ref, 'obligation_id': uid(449), 'executor_participant_id': c.executor_pp,
            'principal': '60.00', 'source_contribution_input_ids': [c.inputs[0]],
        })
        c.founder(api.OBLIGATION_CREATE, {
            **ref, 'obligation_id': uid(450), 'executor_participant_id': c.executor_two_pp,
            'principal': '40.00', 'source_contribution_input_ids': [second_input],
        })
        obligations = c.db.execute(
            """SELECT executor_participant_id,principal FROM compensation_obligations
                WHERE agreement_version_id=? ORDER BY executor_participant_id""",
            (c.version,),
        ).fetchall()
        self.assertEqual(set(obligations), {(c.executor_pp, '60.00'), (c.executor_two_pp, '40.00')})

    def test_c7_currency_change_is_rejected_for_active_agreement_amendment(self):
        c = self.fixture(Core)
        start(c)
        original = draft(c, c.version, '1200.00')
        rule(c, original, 42)
        c.db.execute(
            'UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?',
            (uid(42), c.inputs[0]),
        )
        c.db.commit()
        terms(c, original, '1200.00')
        confirm(c, original)
        c.founder(api.AGREEMENT_PUBLISH, original)
        accept_task(c, original)
        c.founder(api.WORK_ITEM_COMPLETE, dict(agreement_id=c.agreement, work_item_id=c.work_item))
        obligation(c, original, '100.00')

        amendment_id = uid(51)
        amendment = draft(c, amendment_id, '1200.00')
        rule(c, amendment, 43)
        with self.assertRaises(CommandError) as rejected:
            terms(c, amendment, '1200.00', currency='USD')
        self.assertEqual(rejected.exception.code, 'DOMAIN_INVARIANT')
        # Rejected currency configuration must leave the draft correctable
        # before either party confirms its immutable terms.
        terms(c, amendment, '1200.00', currency='TST')
        confirm(c, amendment)
        c.founder(api.AGREEMENT_PUBLISH, amendment)
        self.assertEqual(c.db.execute(
            'SELECT status FROM agreement_versions WHERE agreement_version_id=?', (amendment_id,),
        ).fetchone()[0], 'PUBLISHED')

    def test_pilot_terms_fixed_before_both_confirmations(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        rule(c, ref, 42)
        terms(c, ref, '1200.00')
        summary = c.app.query_endpoint.handle(
            QueryRequest("contract.agreement.summary", c.project, {"agreement_id": c.agreement}),
            ActorContext(c.founder_user),
        )
        c.founder(api.AGREEMENT_CONFIRM, dict(ref, snapshot_hash=summary.data["snapshot_hash"]))
        with self.assertRaises(CommandError) as caught:
            terms(c, ref, '10.00')
        self.assertEqual(caught.exception.code, 'DOMAIN_INVARIANT')
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)
        row = c.db.execute('SELECT status,parameterized_agreed_text,principal FROM agreement_versions JOIN repayment_policies USING (agreement_version_id)').fetchone()
        self.assertEqual(row[0], 'PUBLISHED')
        self.assertEqual(row[2], '1200.00')

    def test_pilot_closure_checks_open_items_even_if_no_debt(self):
        c = self.fixture(Pilot)
        c._publish_agreement()
        create_task(c, dict(agreement_id=c.agreement, agreement_version_id=c.version))
        self.assertEqual(c.db.execute('SELECT COUNT(*) FROM compensation_obligations').fetchone()[0], 0)
        with self.assertRaises(CommandError) as caught:
            c.founder(api.AGREEMENT_CLOSE, dict(agreement_id=c.agreement))
        self.assertEqual(caught.exception.code, 'DOMAIN_INVARIANT')
        status = c.db.execute('SELECT status FROM agreements').fetchone()[0]
        self.assertEqual(status, 'ACTIVE')

    def test_pilot_final_cent(self):
        c = self.fixture(Pilot)
        c._create_obligation()
        pay(c, 1, '1999.98')
        row = c.db.execute('SELECT principal, paid, CAST(principal AS NUMERIC)-CAST(paid AS NUMERIC) FROM compensation_obligations').fetchone()
        self.assertEqual(Decimal(row[0])-Decimal(row[1]), Decimal('0.01'))
        print('Pilot balance before last payment (principal, paid, SQLite remainder):', row)
        pay(c, 2, '0.02')
        self.assertEqual(c.db.execute('SELECT paid FROM compensation_obligations').fetchone()[0], '1000.00')

    def test_pilot_two_initial_drafts_do_not_deadlock_publication(self):
        c = self.fixture(Pilot)
        start(c)
        a = draft(c, c.version, '100.00')
        with self.assertRaises(CommandError) as caught:
            draft(c, uid(432), '1200.00')
        self.assertIn(caught.exception.code, ('DOMAIN_INVARIANT', 'STATE_CONFLICT'))
        self.assertEqual(c.db.execute("SELECT COUNT(*) FROM agreement_versions WHERE agreement_id=? AND status='DRAFT'", (c.agreement,)).fetchone()[0], 1)

    def test_core_effective_ceiling_after_out_of_order_publication(self):
        c = self.fixture(Core)
        start(c)
        a = draft(c, c.version, '100.00')
        rule(c, a, 42)
        terms(c, a, '100.00')
        # Simulate the legacy out-of-order state directly: v1 remains DRAFT,
        # while v2 is already PUBLISHED. Normal commands now prevent creating
        # two concurrent initial drafts.
        v2_id = uid(432)
        c.db.execute("UPDATE agreements SET status='ACTIVE' WHERE agreement_id=?", (c.agreement,))
        c.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,raw_text_hash,parameterized_text_hash,
                created_at,created_by_user_id,change_reason)
               VALUES(?,?,2,'PUBLISHED','2026-12-20',NULL,?,?,?,?,
                      '2026-12-20T00:00:00.000000Z',?,'legacy published v2')""",
            (v2_id, c.agreement, 'Published v2', 'Principal=1200.00 TST',
             b'\\0' * 32, b'\\1' * 32, c.founder_user),
        )
        c.db.execute(
            """INSERT INTO repayment_policies
               (agreement_version_id,currency,principal,configured_by_user_id,configured_at)
               VALUES(?, 'TST','1200.00',?,'2026-12-20T00:00:00.000000Z')""",
            (v2_id, c.founder_user),
        )
        c.db.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required,
                shared_result_allocation_required,allocation_unit_or_currency,allocation_value_role,
                full_allocation_required,rule_parameters)
               VALUES(?,?,?,NULL,0,1,0,0,NULL,NULL,0,'{}')""",
            (uid(43), v2_id, c.contribution_type),
        )
        c.db.commit()
        b = {'agreement_id': c.agreement, 'agreement_version_id': v2_id}
        with self.assertRaises(CommandError):
            c.founder(api.AGREEMENT_PUBLISH, a)
        versions = c.db.execute('SELECT version_no,status,principal FROM agreement_versions JOIN repayment_policies USING(agreement_version_id) ORDER BY 1').fetchall()
        self.assertEqual([v[1] for v in versions], ['DRAFT', 'PUBLISHED'])
        accept_task(c, b)
        obligation(c, b, '1100.00')
        committed = Decimal(c.db.execute('SELECT principal FROM compensation_obligations').fetchone()[0])
        self.assertLessEqual(committed, Decimal('1200.00'))

    def test_core_amended_work_can_be_logged(self):
        c = self.fixture(Core)
        start(c)
        previous = draft(c, c.version, '1000.00')
        rule(c, previous, 42)
        terms(c, previous, '1000.00')
        confirm(c, previous)
        c.founder(api.AGREEMENT_PUBLISH, previous)
        self.assertIsNone(c.db.execute('SELECT agreement_contribution_rule_id FROM contribution_inputs WHERE contribution_input_id=?', (c.inputs[0],)).fetchone()[0])
        ref = draft(c, uid(432), '1200.00')
        rule(c, ref, 43)
        terms(c, ref, '1200.00')
        confirm(c, ref)
        c.founder(api.AGREEMENT_PUBLISH, ref)
        create_task(c, ref)
        log_task(c)

    def test_core_prior_accepted_task_can_finish_after_amendment(self):
        c = self.fixture(Core, True)
        first = dict(agreement_id=c.agreement, agreement_version_id=c.version)
        accept_task(c, first)
        obligation(c, first, '1000.00')
        pay(c, 1, '2000.00')
        self.assertEqual(c.db.execute('SELECT paid FROM compensation_obligations').fetchone()[0], '1000.00')
        amended = draft(c, uid(432), '1200.00')
        rule(c, amended, 43)
        terms(c, amended, '1200.00')
        confirm(c, amended)
        c.founder(api.AGREEMENT_PUBLISH, amended)
        c.founder(api.WORK_ITEM_COMPLETE, dict(agreement_id=c.agreement, work_item_id=c.work_item))
        c.founder(api.AGREEMENT_CLOSE, dict(agreement_id=c.agreement))


    def test_c1_agreement_summary_exposes_calculation_terms_before_confirmation(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        rule(c, ref, 42)
        terms(c, ref, '1200.00')
        data = c.app.query_endpoint.handle(
            QueryRequest('contract.agreement.summary', c.project, {'agreement_id': c.agreement}),
            ActorContext(c.founder_user),
        ).data
        self.assertEqual(data['repayment_policy'], {'currency': 'TST', 'principal': '1200.00'})
        self.assertEqual(len(data['contribution_rules']), 1)
        self.assertEqual(data['contribution_rules'][0]['contribution_type_id'], c.contribution_type.hex())

    def test_c1_confirmation_hash_pins_structured_economics(self):
        hashes = []
        summaries = []
        for principal in ('1200.00', '10.00'):
            c = self.fixture(Pilot)
            start(c)
            ref = draft(c, c.version, '1200.00')
            rule(c, ref, 42)
            terms(c, ref, principal)
            confirm(c, ref)
            hashes.append(c.db.execute(
                'SELECT parameterized_text_hash FROM agreement_version_confirmations ORDER BY party_role LIMIT 1'
            ).fetchone()[0])
            summaries.append(c.app.query_endpoint.handle(
                QueryRequest('contract.agreement.summary', c.project, {'agreement_id': c.agreement}),
                ActorContext(c.founder_user),
            ).data['repayment_policy'])
        self.assertNotEqual(hashes[0], hashes[1])
        self.assertEqual(summaries, [
            {'currency': 'TST', 'principal': '1200.00'},
            {'currency': 'TST', 'principal': '10.00'},
        ])

    def test_c2_minor_unit_boundary_is_rejected_before_sqlite_overflow(self):
        from tools.command_layer.contract_economics import money, EconomicRuleError
        self.assertEqual(str(money('92233720368547758.07')), '92233720368547758.07')
        with self.assertRaises(EconomicRuleError):
            money('92233720368547758.08')

    def test_c4_legacy_duplicate_drafts_do_not_block_another_agreement(self):
        c = self.fixture(Pilot)
        start(c)
        draft(c, c.version, '100.00')
        # Recreate the legacy duplicate-draft state directly; the new command
        # guard correctly prevents creating this state through normal commands.
        c.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,raw_text_hash,parameterized_text_hash,
                created_at,created_by_user_id,change_reason)
               VALUES(?,?,2,'DRAFT','2026-12-20',NULL,?,?,?,?,
                      '2026-12-20T00:00:00.000000Z',?,'legacy duplicate')""",
            (uid(432), c.agreement, 'Legacy duplicate draft', 'Legacy duplicate draft',
             b'\\0' * 32, b'\\0' * 32, c.founder_user),
        )
        c.db.commit()
        other = uid(501)
        c.founder(api.AGREEMENT_CREATE, dict(agreement_id=other, agreement_type='SERVICE'))
        self.assertIsNotNone(c.db.execute(
            'SELECT agreement_id FROM agreements WHERE agreement_id=?', (other,)
        ).fetchone())

    def test_c5_stale_draft_does_not_block_v3(self):
        c = self.fixture(Core)
        start(c)
        v1 = draft(c, c.version, '100.00')
        # Recreate a legacy state that normal commands now prevent: v1 is still
        # DRAFT while a later v2 has already been published.
        v2_id = uid(432)
        c.db.execute("UPDATE agreements SET status='ACTIVE' WHERE agreement_id=?", (c.agreement,))
        c.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,raw_text_hash,parameterized_text_hash,
                created_at,created_by_user_id,change_reason)
               VALUES(?,?,2,'PUBLISHED','2026-12-20',NULL,?,?,?,?,
                      '2026-12-20T00:00:00.000000Z',?,'legacy published v2')""",
            (v2_id, c.agreement, 'Published v2', 'Principal=1200.00 TST',
             b'\\0' * 32, b'\\1' * 32, c.founder_user),
        )
        c.db.commit()
        with self.assertRaises(CommandError):
            c.founder(api.AGREEMENT_PUBLISH, v1)
        v3 = draft(c, uid(433), '1500.00')
        rule(c, v3, 434)
        terms(c, v3, '1500.00')
        confirm(c, v3)
        c.founder(api.AGREEMENT_PUBLISH, v3)
        self.assertEqual(
            c.db.execute(
                'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
                (v3['agreement_version_id'],),
            ).fetchone()[0],
            'PUBLISHED',
        )
        # The rejected stale draft remains in the audit history and is not
        # silently rewritten to make the new version publishable.
        self.assertEqual(
            c.db.execute(
                'SELECT status,version_no FROM agreement_versions WHERE agreement_version_id=?',
                (v1['agreement_version_id'],),
            ).fetchone(),
            ('DRAFT', 1),
        )

    def test_c6_incomplete_version_cannot_be_confirmed_or_published_without_rule(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        terms(c, ref, '1200.00')
        with self.assertRaises(CommandError) as confirmation:
            confirm(c, ref)
        self.assertEqual(confirmation.exception.code, 'DOMAIN_INVARIANT')
        with self.assertRaises(CommandError) as publication:
            c.founder(api.AGREEMENT_PUBLISH, ref)
        self.assertEqual(publication.exception.code, 'DOMAIN_INVARIANT')
        self.assertEqual(c.db.execute('SELECT COUNT(*) FROM work_items').fetchone()[0], 0)

    def test_c7_accepted_work_can_be_recognized_after_amendment(self):
        c = self.fixture(Core, True)
        first = dict(agreement_id=c.agreement, agreement_version_id=c.version)
        c.founder(api.WORK_ITEM_CREATE, dict(**first, work_item_id=c.work_item, title='Delivery', description=None))
        log_task(c)
        for command in (api.WORK_VERIFY, api.WORK_ACCEPT):
            c.founder(command, dict(agreement_id=c.agreement, contribution_input_id=c.inputs[0], comment='Done'))
        amended = draft(c, uid(432), '1200.00')
        rule(c, amended, 43)
        terms(c, amended, '1200.00')
        confirm(c, amended)
        c.founder(api.AGREEMENT_PUBLISH, amended)
        c.founder(api.WORK_RECOGNIZE, dict(
            agreement_id=c.agreement,
            sources=[dict(contribution_input_id=c.inputs[0], source_role='DELIVERABLE')],
        ))
        obligation(c, first, '1000.00')
        self.assertEqual(c.db.execute('SELECT COUNT(*) FROM compensation_obligations').fetchone()[0], 1)



    def test_c1_legacy_confirmation_requires_explicit_structured_reconsent(self):
        c = self.fixture(Pilot)
        start(c)
        ref = draft(c, c.version, '1200.00')
        rule(c, ref, 42)
        terms(c, ref, '1200.00')
        version = c.db.execute(
            'SELECT raw_text_hash,parameterized_text_hash FROM agreement_versions WHERE agreement_version_id=?',
            (c.version,),
        ).fetchone()
        founder_party = c.db.execute(
            "SELECT agreement_party_id FROM agreement_parties WHERE agreement_id=? AND party_role='FOUNDER'",
            (c.agreement,),
        ).fetchone()[0]
        # Model a pre-upgrade confirmation: the old parameterized hash covered
        # text only, while the current consent hash also covers economics/rules.
        c.db.execute(
            """INSERT INTO agreement_version_confirmations
               (agreement_version_id,agreement_party_id,party_role,raw_text_hash,
                parameterized_text_hash,confirmed_by_user_id,confirmed_at)
               VALUES(?,?,'FOUNDER',?,?,?,'2026-12-20T00:00:00.000000Z')""",
            (c.version, founder_party, version[0], version[1], c.founder_user),
        )
        c.db.commit()
        confirm(c, ref)
        legacy = c.db.execute(
            'SELECT parameterized_text_hash FROM agreement_version_confirmations WHERE agreement_version_id=? AND agreement_party_id=?',
            (c.version, founder_party),
        ).fetchone()[0]
        renewed = c.db.execute(
            'SELECT parameterized_text_hash FROM agreement_version_reconfirmations WHERE agreement_version_id=? AND agreement_party_id=?',
            (c.version, founder_party),
        ).fetchone()[0]
        self.assertEqual(legacy, version[1])
        self.assertNotEqual(renewed, legacy)
        c.founder(api.AGREEMENT_PUBLISH, ref)


    def test_c3_closed_agreement_rejects_new_work(self):
        c = self.fixture(Pilot)
        c._publish_agreement()
        c.founder(api.AGREEMENT_CLOSE, {'agreement_id': c.agreement})
        with self.assertRaises(CommandError) as caught:
            create_task(c, {'agreement_id': c.agreement, 'agreement_version_id': c.version})
        self.assertIn(caught.exception.code, ('DOMAIN_INVARIANT', 'STATE_CONFLICT'))
        self.assertEqual(
            c.db.execute('SELECT COUNT(*) FROM work_items').fetchone()[0], 0,
        )

    def test_c4_legacy_duplicate_drafts_can_be_disposed_without_losing_history(self):
        c = self.fixture(Core)
        # A live agreement with two legacy DRAFT rows is the upgrade edge case:
        # only the latest draft can be explicitly withdrawn; its predecessor
        # remains immutable history and a fresh successor can be published.
        first_id = uid(610)
        second_id = uid(611)
        start(c)
        # Establish an ACTIVE agreement first: legacy duplicate drafts can
        # only be withdrawn from an agreement that already has a publication.
        initial = draft(c, uid(609), '900.00')
        rule(c, initial, 608)
        terms(c, initial, '900.00')
        confirm(c, initial)
        c.founder(api.AGREEMENT_PUBLISH, initial)

        first = draft(c, first_id, '1000.00')
        rule(c, first, 612)
        terms(c, first, '1000.00')
        duplicate_version_no = c.db.execute(
            'SELECT COALESCE(MAX(version_no),0)+1 FROM agreement_versions WHERE agreement_id=?',
            (c.agreement,),
        ).fetchone()[0]
        c.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,raw_text_hash,parameterized_text_hash,
                created_at,created_by_user_id,change_reason)
               VALUES(?,?,?,'DRAFT','2026-12-20',NULL,?,?,?,?,
                      '2026-12-20T00:00:00.000000Z',?,'legacy duplicate draft')""",
            (second_id, c.agreement, duplicate_version_no, 'Legacy duplicate', 'Legacy duplicate',
             b'\\0' * 32, b'\\1' * 32, c.founder_user),
        )
        c.db.commit()
        c.founder('agreement.version.withdraw_draft', {
            'agreement_id': c.agreement,
            'agreement_version_id': second_id,
            'reason': 'Resolve a duplicate legacy draft while preserving its history.',
        })
        self.assertEqual(
            c.db.execute(
                'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
                (second_id,),
            ).fetchone()[0],
            'WITHDRAWN',
        )
        self.assertEqual(
            c.db.execute(
                'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
                (first_id,),
            ).fetchone()[0],
            'DRAFT',
        )
        # Recovery must preserve the predecessor's complete draft record,
        # including its economic terms and contribution rule. A new successor
        # can then be confirmed and published without deleting that history.
        self.assertEqual(
            c.db.execute(
                'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
                (first_id,),
            ).fetchone()[0],
            'DRAFT',
        )
        self.assertEqual(
            c.db.execute(
                'SELECT principal,currency FROM repayment_policies WHERE agreement_version_id=?',
                (first_id,),
            ).fetchone(),
            ('1000.00', 'TST'),
        )
        self.assertEqual(
            c.db.execute(
                'SELECT COUNT(*) FROM agreement_contribution_rules WHERE agreement_version_id=?',
                (first_id,),
            ).fetchone()[0],
            1,
        )
        # The surviving predecessor must not only remain in history: it must
        # still be confirmable and publishable after the duplicate is removed.
        confirm(c, first)
        c.founder(api.AGREEMENT_PUBLISH, first)
        self.assertEqual(
            c.db.execute(
                'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
                (first_id,),
            ).fetchone()[0],
            'PUBLISHED',
        )
        successor = draft(c, uid(613), '1100.00')
        rule(c, successor, 614)
        terms(c, successor, '1100.00')
        confirm(c, successor)
        c.founder(api.AGREEMENT_PUBLISH, successor)
        self.assertEqual(
            c.db.execute(
                'SELECT status FROM agreement_versions WHERE agreement_version_id=?',
                (successor['agreement_version_id'],),
            ).fetchone()[0],
            'PUBLISHED',
        )

    def test_c7_work_logged_before_amendment_can_finish_after_publication(self):
        c = self.fixture(Core, True)
        original = {'agreement_id': c.agreement, 'agreement_version_id': c.version}
        create_task(c, original)
        log_task(c)
        amendment = draft(c, uid(620), '1200.00')
        rule(c, amendment, 621)
        terms(c, amendment, '1200.00')
        confirm(c, amendment)
        c.founder(api.AGREEMENT_PUBLISH, amendment)
        for command in (api.WORK_VERIFY, api.WORK_ACCEPT):
            c.founder(command, {
                'agreement_id': c.agreement,
                'contribution_input_id': c.inputs[0],
                'comment': 'Complete work under its original pinned version.',
            })
        c.founder(api.WORK_RECOGNIZE, {
            'agreement_id': c.agreement,
            'sources': [{
                'contribution_input_id': c.inputs[0],
                'source_role': 'DELIVERABLE',
            }],
        })
        obligation(c, original, '1000.00')
        self.assertEqual(
            c.db.execute(
                'SELECT agreement_version_id FROM compensation_obligations',
            ).fetchone()[0],
            c.version,
        )


    def test_c3_empty_agreement_can_close_without_manufactured_obligation(self):
        c = self.fixture(Pilot)
        c._publish_agreement()
        c.founder(api.AGREEMENT_CLOSE, {'agreement_id': c.agreement})
        self.assertEqual(
            c.db.execute(
                'SELECT status FROM agreements WHERE agreement_id=?',
                (c.agreement,),
            ).fetchone()[0],
            'CLOSED',
        )
        self.assertEqual(
            c.db.execute(
                '''SELECT COUNT(*) FROM compensation_obligations o
                   JOIN agreement_versions v USING(agreement_version_id)
                   WHERE v.agreement_id=?''',
                (c.agreement,),
            ).fetchone()[0],
            0,
        )

    def test_c7_amendment_preserves_work_at_each_pre_recognition_stage(self):
        # Exercise the amendment boundary after LOGGED, VERIFIED, ACCEPTED,
        # and RECOGNIZED. Remaining lifecycle operations must still complete
        # against the original AgreementVersion and create no stranded work.
        stages = ('LOGGED', 'VERIFIED', 'ACCEPTED', 'RECOGNIZED')
        for index, stage in enumerate(stages):
            with self.subTest(stage=stage):
                c = self.fixture(Core, True)
                original = {'agreement_id': c.agreement, 'agreement_version_id': c.version}
                create_task(c, original)
                log_task(c)
                if stage in ('VERIFIED', 'ACCEPTED', 'RECOGNIZED'):
                    c.founder(api.WORK_VERIFY, {
                        'agreement_id': c.agreement,
                        'contribution_input_id': c.inputs[0],
                        'comment': 'Verify before amendment.',
                    })
                if stage in ('ACCEPTED', 'RECOGNIZED'):
                    c.founder(api.WORK_ACCEPT, {
                        'agreement_id': c.agreement,
                        'contribution_input_id': c.inputs[0],
                        'comment': 'Accept before amendment.',
                    })
                if stage == 'RECOGNIZED':
                    c.founder(api.WORK_RECOGNIZE, {
                        'agreement_id': c.agreement,
                        'sources': [{
                            'contribution_input_id': c.inputs[0],
                            'source_role': 'DELIVERABLE',
                        }],
                    })

                amendment = draft(c, uid(630 + index), '1200.00')
                rule(c, amendment, 640 + index)
                terms(c, amendment, '1200.00')
                confirm(c, amendment)
                c.founder(api.AGREEMENT_PUBLISH, amendment)

                if stage == 'LOGGED':
                    c.founder(api.WORK_VERIFY, {
                        'agreement_id': c.agreement,
                        'contribution_input_id': c.inputs[0],
                        'comment': 'Verify after amendment.',
                    })
                if stage in ('LOGGED', 'VERIFIED'):
                    c.founder(api.WORK_ACCEPT, {
                        'agreement_id': c.agreement,
                        'contribution_input_id': c.inputs[0],
                        'comment': 'Accept after amendment.',
                    })
                if stage != 'RECOGNIZED':
                    c.founder(api.WORK_RECOGNIZE, {
                        'agreement_id': c.agreement,
                        'sources': [{
                            'contribution_input_id': c.inputs[0],
                            'source_role': 'DELIVERABLE',
                        }],
                    })
                c.founder(api.WORK_ITEM_COMPLETE, {
                    'agreement_id': c.agreement,
                    'work_item_id': c.work_item,
                })
                obligation(c, original, '1000.00')
                self.assertEqual(
                    c.db.execute(
                        'SELECT agreement_version_id FROM compensation_obligations WHERE obligation_id=?',
                        (c.obligation,),
                    ).fetchone()[0],
                    c.version,
                )


if __name__ == '__main__':
    unittest.main(defaultTest='LifecycleChecks', verbosity=2)
