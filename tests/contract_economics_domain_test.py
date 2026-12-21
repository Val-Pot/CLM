"""Executable domain-rule contracts for income-triggered agreement repayment."""
import unittest
from decimal import Decimal

from tools.command_layer.contract_economics import (
    CompensationObligation,
    EconomicRuleError,
    ProjectIncomeEvent,
    RepaymentAllocation,
    RepaymentPolicy,
    apply_confirmed_settlement,
    calculate_repayment_allocation,
    confirm_settlement,
    create_settlement,
    require_agreement_closure,
)


class ContractEconomicsTests(unittest.TestCase):
    def setUp(self):
        self.policy = RepaymentPolicy("version-1", "TST", Decimal("0.50"))
        self.obligation = CompensationObligation(
            "obligation-1", "version-1", "project-1", "executor-1",
            "TST", Decimal("1000.00"),
        )
        self.income = ProjectIncomeEvent(
            "income-1", "project-1", "TST",
            Decimal("600.00"), Decimal("100.00"),
        )
        self.allocation = RepaymentAllocation(
            "allocation-1", "income-1", "obligation-1", "TST",
            Decimal("250.00"),
        )

    def test_four_income_events_produce_four_250_settlements(self):
        obligation = self.obligation
        remaining_allocations = []
        for index in range(1, 5):
            income = ProjectIncomeEvent(
                f"income-{index}", "project-1", "TST",
                Decimal("600.00"), Decimal("100.00"),
            )
            available = calculate_repayment_allocation(self.policy, income)
            self.assertEqual(available, Decimal("250.00"))
            allocation = RepaymentAllocation(
                f"allocation-{index}", income.income_event_id,
                obligation.obligation_id, "TST", available,
            )
            settlement = create_settlement(
                settlement_id=f"settlement-{index}",
                obligation=obligation,
                allocation=allocation,
                amount=Decimal("250.00"),
            )
            settlement = confirm_settlement(settlement, party_role="FOUNDER")
            self.assertFalse(settlement.confirmed)
            settlement = confirm_settlement(settlement, party_role="EXECUTOR")
            self.assertTrue(settlement.confirmed)
            obligation = apply_confirmed_settlement(obligation, settlement)
            remaining_allocations.append(available)
            self.assertEqual(obligation.outstanding, Decimal(1000 - 250 * index))
        self.assertTrue(obligation.closed)
        self.assertEqual(sum(remaining_allocations), Decimal("1000.00"))

    def test_expenses_are_subtracted_before_allocation(self):
        income = ProjectIncomeEvent(
            "income-2", "project-1", "TST",
            Decimal("900.00"), Decimal("700.00"),
        )
        self.assertEqual(income.net_operating_income, Decimal("200.00"))
        self.assertEqual(
            calculate_repayment_allocation(self.policy, income),
            Decimal("100.00"),
        )

    def test_negative_operating_income_produces_zero_not_negative_allocation(self):
        income = ProjectIncomeEvent(
            "income-3", "project-1", "TST",
            Decimal("100.00"), Decimal("150.00"),
        )
        self.assertEqual(income.net_operating_income, Decimal("-50.00"))
        self.assertEqual(
            calculate_repayment_allocation(self.policy, income),
            Decimal("0.00"),
        )

    def test_existing_reservation_reduces_available_pool(self):
        self.assertEqual(
            calculate_repayment_allocation(
                self.policy, self.income, already_allocated=Decimal("100.00")
            ),
            Decimal("150.00"),
        )

    def test_reservation_cannot_exceed_policy_cap(self):
        with self.assertRaises(EconomicRuleError):
            calculate_repayment_allocation(
                self.policy, self.income, already_allocated=Decimal("250.01")
            )

    def test_settlement_cannot_exceed_allocation(self):
        with self.assertRaises(EconomicRuleError):
            create_settlement(
                settlement_id="settlement-over",
                obligation=self.obligation,
                allocation=self.allocation,
                amount=Decimal("250.01"),
            )

    def test_settlement_cannot_exceed_outstanding_principal(self):
        nearly_paid = CompensationObligation(
            "obligation-1", "version-1", "project-1", "executor-1",
            "TST", Decimal("1000.00"), Decimal("900.00"),
        )
        with self.assertRaises(EconomicRuleError):
            create_settlement(
                settlement_id="settlement-over",
                obligation=nearly_paid,
                allocation=self.allocation,
                amount=Decimal("250.00"),
            )

    def test_one_confirmation_does_not_apply_payment(self):
        settlement = create_settlement(
            settlement_id="settlement-1",
            obligation=self.obligation,
            allocation=self.allocation,
            amount=Decimal("250.00"),
        )
        settlement = confirm_settlement(settlement, party_role="FOUNDER")
        with self.assertRaises(EconomicRuleError):
            apply_confirmed_settlement(self.obligation, settlement)
        self.assertEqual(self.obligation.outstanding, Decimal("1000.00"))

    def test_confirmation_retry_is_idempotent(self):
        settlement = create_settlement(
            settlement_id="settlement-1",
            obligation=self.obligation,
            allocation=self.allocation,
            amount=Decimal("250.00"),
        )
        once = confirm_settlement(settlement, party_role="FOUNDER")
        twice = confirm_settlement(once, party_role="FOUNDER")
        self.assertEqual(once, twice)

    def test_unknown_party_role_is_rejected(self):
        settlement = create_settlement(
            settlement_id="settlement-1",
            obligation=self.obligation,
            allocation=self.allocation,
            amount=Decimal("250.00"),
        )
        with self.assertRaises(EconomicRuleError):
            confirm_settlement(settlement, party_role="ADMIN")

    def test_policy_currency_mismatch_is_rejected(self):
        income = ProjectIncomeEvent(
            "income-4", "project-1", "EUR",
            Decimal("600.00"), Decimal("100.00"),
        )
        with self.assertRaises(EconomicRuleError):
            calculate_repayment_allocation(self.policy, income)

    def test_binary_float_and_fractional_minor_units_are_rejected(self):
        with self.assertRaises(EconomicRuleError):
            ProjectIncomeEvent("income-5", "project-1", "TST", 1.1, "0")
        with self.assertRaises(EconomicRuleError):
            ProjectIncomeEvent("income-6", "project-1", "TST", "1.001", "0")

    def test_closure_requires_zero_balance_and_no_pending_dependencies(self):
        paid = CompensationObligation(
            "obligation-1", "version-1", "project-1", "executor-1",
            "TST", Decimal("1000.00"), Decimal("1000.00"),
        )
        require_agreement_closure(
            paid, unresolved_work_items=0, pending_settlements=0,
            unresolved_allocations=0,
        )
        with self.assertRaises(EconomicRuleError):
            require_agreement_closure(
                self.obligation, unresolved_work_items=0, pending_settlements=0,
                unresolved_allocations=0,
            )
        with self.assertRaises(EconomicRuleError):
            require_agreement_closure(
                paid, unresolved_work_items=0, pending_settlements=1,
                unresolved_allocations=0,
            )
        with self.assertRaises(EconomicRuleError):
            require_agreement_closure(
                paid, unresolved_work_items=1, pending_settlements=0,
                unresolved_allocations=0,
            )
        with self.assertRaises(EconomicRuleError):
            require_agreement_closure(
                paid, unresolved_work_items=0, pending_settlements=0,
                unresolved_allocations=1,
            )


if __name__ == "__main__":
    unittest.main()
