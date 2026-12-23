"""Pure domain contracts for the approved labor-compensation rules."""
import unittest
from decimal import Decimal

from tools.command_layer.labor_compensation import (
    CashContribution, CashBaseAllocation, CashRefund, CashRefundAllocation,
    CompensationTerms, LaborCompensationError, PayoutRequest, CompensationDisposition,
    calculate_labor_accrual, cash_limit, validate_cash_base, payout_queue,
    available_payout_capacity, validate_dispositions,
)


class LaborCompensationDomainTests(unittest.TestCase):
    def setUp(self):
        self.cash = CashContribution("cash-1", "project-1", "participant-1", "TST", "1000.00")
        self.slices = (
            CashBaseAllocation("slice-a", "cash-1", "scope-a", "TST", "600.00"),
            CashBaseAllocation("slice-b", "cash-1", "scope-b", "TST", "400.00"),
        )

    def test_one_cash_contribution_can_be_split_but_not_overallocated(self):
        self.assertEqual(validate_cash_base(self.cash, self.slices), {
            "scope-a": Decimal("600.00"), "scope-b": Decimal("400.00")
        })
        excessive = self.slices + (
            CashBaseAllocation("slice-c", "cash-1", "scope-c", "TST", "0.01"),
        )
        with self.assertRaises(LaborCompensationError):
            validate_cash_base(self.cash, excessive)

    def test_refund_reduces_only_the_explicitly_referenced_scope(self):
        refund = CashRefund("refund-1", "cash-1", "TST", "100.00")
        split = (CashRefundAllocation("ra-1", "refund-1", "slice-a", "100.00"),)
        self.assertEqual(validate_cash_base(self.cash, self.slices, (refund,), split), {
            "scope-a": Decimal("500.00"), "scope-b": Decimal("400.00")
        })

    def test_refund_cannot_be_unallocated_or_exceed_scope_slice(self):
        refund = CashRefund("refund-1", "cash-1", "TST", "100.00")
        with self.assertRaises(LaborCompensationError):
            validate_cash_base(self.cash, self.slices, (refund,), ())
        split = (CashRefundAllocation("ra-1", "refund-1", "slice-a", "600.01"),)
        with self.assertRaises(LaborCompensationError):
            validate_cash_base(self.cash, self.slices, (refund,), split)

    def test_cash_limit_uses_net_allocated_base_and_contract_percent(self):
        self.assertEqual(cash_limit("900.00", "25"), Decimal("225.00"))

    def test_accrual_uses_accepted_norm_hours_and_snapshots_terms(self):
        terms = CompensationTerms("version-1", "scope-a", "TST", "20.00", "1.5", "25")
        accrual = calculate_labor_accrual(
            accrual_id="accrual-1", project_id="project-1",
            participant_id="participant-1", contribution_id="contribution-1",
            terms=terms, accepted_norm_hours="4.0",
            acceptance_is_current=True, measurement_is_current=True,
            measurement_unit="NORM_HOUR",
        )
        self.assertEqual(accrual.amount, Decimal("120.00"))
        self.assertEqual(accrual.hourly_rate_snapshot, Decimal("20.00"))
        with self.assertRaises(LaborCompensationError):
            calculate_labor_accrual(
                accrual_id="bad", project_id="project-1", participant_id="participant-1",
                contribution_id="contribution-1", terms=terms, accepted_norm_hours="4",
                acceptance_is_current=False, measurement_is_current=True,
                measurement_unit="NORM_HOUR",
            )
        with self.assertRaises(LaborCompensationError):
            calculate_labor_accrual(
                accrual_id="bad", project_id="project-1", participant_id="participant-1",
                contribution_id="contribution-1", terms=terms, accepted_norm_hours="4",
                acceptance_is_current=True, measurement_is_current=True,
                measurement_unit="HOUR",
            )

    def test_payout_fifo_uses_confirmed_time_then_stable_id(self):
        requests = (
            PayoutRequest("b", "a1", "p", "TST", "10", "2026-12-23T10:00:00Z"),
            PayoutRequest("a", "a2", "p", "TST", "10", "2026-12-23T10:00:00Z"),
            PayoutRequest("c", "a3", "p", "TST", "10", "2026-12-23T09:00:00Z"),
        )
        self.assertEqual([r.request_id for r in payout_queue(requests)], ["c", "a", "b"])

    def test_pending_reservations_reduce_capacity(self):
        self.assertEqual(
            available_payout_capacity(scope_limit="300", already_paid="50", pending_reservations="100"),
            Decimal("150.00"),
        )
        with self.assertRaises(LaborCompensationError):
            available_payout_capacity(scope_limit="100", already_paid="50", pending_reservations="51")

    def test_reinvestment_is_not_a_payout_and_dispositions_cannot_double_spend(self):
        terms = CompensationTerms("version-1", "scope-a", "TST", "10", "1", "25")
        accrual = calculate_labor_accrual(
            accrual_id="accrual-1", project_id="project-1", participant_id="participant-1",
            contribution_id="contribution-1", terms=terms, accepted_norm_hours="10",
            acceptance_is_current=True, measurement_is_current=True, measurement_unit="NORM_HOUR",
        )
        dispositions = (
            CompensationDisposition("d1", "accrual-1", "participant-1", "TST", "40", "PAYOUT"),
            CompensationDisposition("d2", "accrual-1", "participant-1", "TST", "30", "REINVESTMENT"),
        )
        self.assertEqual(validate_dispositions(accrual, dispositions), Decimal("30.00"))
        excessive = dispositions + (
            CompensationDisposition("d3", "accrual-1", "participant-1", "TST", "31", "PAYOUT"),
        )
        with self.assertRaises(LaborCompensationError):
            validate_dispositions(accrual, excessive)


if __name__ == "__main__":
    unittest.main()
