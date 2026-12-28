"""Persistence-neutral economic rules for the narrow CLM contract E2E slice.

This module deliberately contains domain calculations and state transitions only.
It does not persist records, authenticate actors, or claim that a bank transfer
occurred. Application handlers must derive party roles from trusted ActorContext
and persist every transition through one Command Layer Unit of Work.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal


CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def minor_units(value: Decimal | str | int) -> int:
    """Convert exact money to integer cents; never use SQLite REAL arithmetic."""
    amount = money(value)
    return int(amount * 100)


def from_minor_units(value: int) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int):
        raise EconomicRuleError("minor-unit amount must be an integer")
    return (Decimal(value) / 100).quantize(CENT)


_CONFIRMATION_ROLES = frozenset({"FOUNDER", "EXECUTOR"})


class EconomicRuleError(ValueError):
    """Stable domain-rule rejection, safe to map at the application boundary."""


def money(value: Decimal | str | int) -> Decimal:
    """Parse a finite decimal amount without accepting binary floats."""
    if isinstance(value, bool) or isinstance(value, float):
        raise EconomicRuleError("amount must be supplied as decimal text or integer")
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise EconomicRuleError("amount must be a valid decimal") from exc
    if not result.is_finite():
        raise EconomicRuleError("amount must be finite")
    quantized = result.quantize(CENT, rounding=ROUND_HALF_UP)
    if quantized != result:
        raise EconomicRuleError("amount supports at most two decimal places")
    # SQLite INTEGER stores cents in a signed 64-bit value. Reject the first
    # unrepresentable cent at the domain boundary instead of failing in SQL.
    if abs(int(quantized * 100)) > (1 << 63) - 1:
        raise EconomicRuleError("amount exceeds the supported signed 64-bit minor-unit range")
    return quantized


def _nonempty(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise EconomicRuleError(f"{field} is required")
    return value


@dataclass(frozen=True)
class RepaymentPolicy:
    """Income-based repayment policy bound to one immutable AgreementVersion."""

    agreement_version_id: str
    currency: str
    allocation_rate: Decimal

    def __post_init__(self):
        _nonempty(self.agreement_version_id, "agreement_version_id")
        if not isinstance(self.currency, str) or len(self.currency) != 3 or not self.currency.isascii() or not self.currency.isupper():
            raise EconomicRuleError("currency must be a three-letter uppercase code")
        rate = self.allocation_rate
        if isinstance(rate, float):
            raise EconomicRuleError("allocation_rate must be Decimal")
        try:
            rate = Decimal(rate)
        except (InvalidOperation, TypeError, ValueError) as exc:
            raise EconomicRuleError("allocation_rate must be Decimal") from exc
        if not rate.is_finite() or rate < 0 or rate > 1:
            raise EconomicRuleError("allocation_rate must be between zero and one")
        object.__setattr__(self, "allocation_rate", rate)


@dataclass(frozen=True)
class ProjectIncomeEvent:
    """Immutable income and eligible project-expense facts for one event."""

    income_event_id: str
    project_id: str
    currency: str
    income_amount: Decimal
    eligible_expenses: Decimal

    def __post_init__(self):
        _nonempty(self.income_event_id, "income_event_id")
        _nonempty(self.project_id, "project_id")
        if not isinstance(self.currency, str) or len(self.currency) != 3 or not self.currency.isascii() or not self.currency.isupper():
            raise EconomicRuleError("currency must be a three-letter uppercase code")
        income = money(self.income_amount)
        expenses = money(self.eligible_expenses)
        if income < ZERO or expenses < ZERO:
            raise EconomicRuleError("income and eligible expenses cannot be negative")
        object.__setattr__(self, "income_amount", income)
        object.__setattr__(self, "eligible_expenses", expenses)

    @property
    def net_operating_income(self) -> Decimal:
        return self.income_amount - self.eligible_expenses

    @property
    def positive_operating_income(self) -> Decimal:
        return max(ZERO, self.net_operating_income)


@dataclass(frozen=True)
class RepaymentAllocation:
    """A bounded reservation of one income event for one obligation."""

    allocation_id: str
    income_event_id: str
    obligation_id: str
    currency: str
    amount: Decimal

    def __post_init__(self):
        for name in ("allocation_id", "income_event_id", "obligation_id"):
            _nonempty(getattr(self, name), name)
        object.__setattr__(self, "amount", money(self.amount))
        if self.amount <= ZERO:
            raise EconomicRuleError("allocation amount must be positive")


@dataclass(frozen=True)
class CompensationObligation:
    """Recognized fixed-price obligation; not a cash payment."""

    obligation_id: str
    agreement_version_id: str
    project_id: str
    executor_participant_id: str
    currency: str
    principal: Decimal
    paid: Decimal = ZERO

    def __post_init__(self):
        for name in ("obligation_id", "agreement_version_id", "project_id", "executor_participant_id"):
            _nonempty(getattr(self, name), name)
        object.__setattr__(self, "principal", money(self.principal))
        object.__setattr__(self, "paid", money(self.paid))
        if self.principal <= ZERO or self.paid < ZERO or self.paid > self.principal:
            raise EconomicRuleError("obligation principal/paid amount is outside valid bounds")
        if not isinstance(self.currency, str) or len(self.currency) != 3 or not self.currency.isascii() or not self.currency.isupper():
            raise EconomicRuleError("currency must be a three-letter uppercase code")

    @property
    def outstanding(self) -> Decimal:
        return from_minor_units(minor_units(self.principal) - minor_units(self.paid))

    @property
    def closed(self) -> bool:
        return self.outstanding == ZERO


@dataclass(frozen=True)
class Settlement:
    """One payout record with independent Founder and Executor confirmations."""

    settlement_id: str
    obligation_id: str
    allocation_id: str
    currency: str
    amount: Decimal
    founder_confirmed: bool = False
    executor_confirmed: bool = False

    def __post_init__(self):
        for name in ("settlement_id", "obligation_id", "allocation_id"):
            _nonempty(getattr(self, name), name)
        object.__setattr__(self, "amount", money(self.amount))
        if self.amount <= ZERO:
            raise EconomicRuleError("settlement amount must be positive")
        if not isinstance(self.currency, str) or len(self.currency) != 3 or not self.currency.isascii() or not self.currency.isupper():
            raise EconomicRuleError("currency must be a three-letter uppercase code")

    @property
    def confirmed(self) -> bool:
        return self.founder_confirmed and self.executor_confirmed


def calculate_repayment_allocation(
    policy: RepaymentPolicy,
    income_event: ProjectIncomeEvent,
    *,
    already_allocated: Decimal | str | int = ZERO,
) -> Decimal:
    """Calculate unreserved share of positive net income, using exact Decimal."""
    if policy.currency != income_event.currency:
        raise EconomicRuleError("policy and income event currency mismatch")
    reserved = money(already_allocated)
    if reserved < ZERO:
        raise EconomicRuleError("already_allocated cannot be negative")
    cap = (income_event.positive_operating_income * policy.allocation_rate).quantize(
        CENT, rounding=ROUND_HALF_UP
    )
    if reserved > cap:
        raise EconomicRuleError("existing allocations exceed the policy cap for this income event")
    return cap - reserved


def create_settlement(
    *,
    settlement_id: str,
    obligation: CompensationObligation,
    allocation: RepaymentAllocation,
    amount: Decimal | str | int,
) -> Settlement:
    """Create an unconfirmed settlement bounded by allocation and obligation."""
    value = money(amount)
    if allocation.obligation_id != obligation.obligation_id:
        raise EconomicRuleError("allocation belongs to another obligation")
    if allocation.currency != obligation.currency:
        raise EconomicRuleError("allocation and obligation currency mismatch")
    if value <= ZERO:
        raise EconomicRuleError("settlement amount must be positive")
    if value > allocation.amount:
        raise EconomicRuleError("settlement exceeds available allocation")
    if minor_units(value) > minor_units(obligation.outstanding):
        raise EconomicRuleError("settlement exceeds outstanding principal")
    return Settlement(
        settlement_id=settlement_id,
        obligation_id=obligation.obligation_id,
        allocation_id=allocation.allocation_id,
        currency=obligation.currency,
        amount=value,
    )


def confirm_settlement(
    settlement: Settlement,
    *,
    party_role: Literal["FOUNDER", "EXECUTOR"],
) -> Settlement:
    """Record one party's confirmation; same-party retry is idempotent."""
    if party_role not in _CONFIRMATION_ROLES:
        raise EconomicRuleError("only an Agreement party may confirm settlement")
    if party_role == "FOUNDER":
        return replace(settlement, founder_confirmed=True)
    return replace(settlement, executor_confirmed=True)


def apply_confirmed_settlement(
    obligation: CompensationObligation,
    settlement: Settlement,
) -> CompensationObligation:
    """Apply payout to principal only after both parties confirm it."""
    if not settlement.confirmed:
        raise EconomicRuleError("both parties must confirm before payout is applied")
    if settlement.obligation_id != obligation.obligation_id:
        raise EconomicRuleError("settlement belongs to another obligation")
    if settlement.currency != obligation.currency:
        raise EconomicRuleError("settlement currency mismatch")
    if minor_units(settlement.amount) > minor_units(obligation.outstanding):
        raise EconomicRuleError("settlement exceeds outstanding principal")
    return replace(obligation, paid=obligation.paid + settlement.amount)


def require_agreement_closure(
    obligation: CompensationObligation,
    *,
    unresolved_work_items: int,
    pending_settlements: int,
    unresolved_allocations: int,
) -> None:
    """Raise unless every operational and financial dependency is resolved."""
    counts = (unresolved_work_items, pending_settlements, unresolved_allocations)
    if any(isinstance(v, bool) or not isinstance(v, int) or v < 0 for v in counts):
        raise EconomicRuleError("closure counts must be non-negative integers")
    if obligation.outstanding != ZERO:
        raise EconomicRuleError("agreement has outstanding compensation principal")
    if pending_settlements:
        raise EconomicRuleError("agreement has pending settlement confirmations")
    if unresolved_allocations:
        raise EconomicRuleError("agreement has unresolved repayment allocations")
    if unresolved_work_items:
        raise EconomicRuleError("agreement has unresolved work items")
