"""Domain rules for the CLM labor-compensation lifecycle.

This module is persistence-neutral. Application handlers must invoke these rules
inside the shared Command Layer Unit of Work and persist immutable events.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class LaborCompensationError(ValueError):
    """Stable rejection for invalid labor-compensation transitions."""


def _decimal(value, field: str) -> Decimal:
    if isinstance(value, (float, bool)):
        raise LaborCompensationError(f"{field} must be exact decimal text or Decimal")
    try:
        result = Decimal(value)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise LaborCompensationError(f"{field} must be a decimal") from exc
    if not result.is_finite():
        raise LaborCompensationError(f"{field} must be finite")
    return result


def money(value, field: str = "amount") -> Decimal:
    result = _decimal(value, field)
    if result < ZERO or result.quantize(CENT) != result:
        raise LaborCompensationError(f"{field} must be non-negative with at most two decimal places")
    return result.quantize(CENT)


def positive_money(value, field: str = "amount") -> Decimal:
    result = money(value, field)
    if result <= ZERO:
        raise LaborCompensationError(f"{field} must be positive")
    return result


def _required(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise LaborCompensationError(f"{field} is required")
    return value


def _currency(value: str) -> str:
    if not isinstance(value, str) or len(value) != 3 or not value.isascii() or not value.isupper():
        raise LaborCompensationError("currency must be a three-letter uppercase code")
    return value


@dataclass(frozen=True)
class CashContribution:
    contribution_id: str
    project_id: str
    participant_id: str
    currency: str
    amount: Decimal

    def __post_init__(self):
        for name in ("contribution_id", "project_id", "participant_id"):
            _required(getattr(self, name), name)
        object.__setattr__(self, "currency", _currency(self.currency))
        object.__setattr__(self, "amount", positive_money(self.amount))


@dataclass(frozen=True)
class CashBaseAllocation:
    allocation_id: str
    contribution_id: str
    compensation_scope_id: str
    currency: str
    amount: Decimal

    def __post_init__(self):
        for name in ("allocation_id", "contribution_id", "compensation_scope_id"):
            _required(getattr(self, name), name)
        object.__setattr__(self, "currency", _currency(self.currency))
        object.__setattr__(self, "amount", positive_money(self.amount))


@dataclass(frozen=True)
class CashRefund:
    refund_id: str
    contribution_id: str
    currency: str
    amount: Decimal

    def __post_init__(self):
        for name in ("refund_id", "contribution_id"):
            _required(getattr(self, name), name)
        object.__setattr__(self, "currency", _currency(self.currency))
        object.__setattr__(self, "amount", positive_money(self.amount))


@dataclass(frozen=True)
class CashRefundAllocation:
    refund_allocation_id: str
    refund_id: str
    base_allocation_id: str
    amount: Decimal

    def __post_init__(self):
        for name in ("refund_allocation_id", "refund_id", "base_allocation_id"):
            _required(getattr(self, name), name)
        object.__setattr__(self, "amount", positive_money(self.amount))


def validate_cash_base(
    contribution: CashContribution,
    allocations: tuple[CashBaseAllocation, ...],
    refunds: tuple[CashRefund, ...] = (),
    refund_allocations: tuple[CashRefundAllocation, ...] = (),
) -> dict[str, Decimal]:
    """Validate split allocations and refunds; return net base by scope.

    Every refund must be allocated exactly to previously allocated base slices.
    A contribution's total allocations cannot exceed its cash amount and a
    refund cannot exceed either the contribution or the affected base slice.
    """
    if any(a.contribution_id != contribution.contribution_id or a.currency != contribution.currency
           for a in allocations):
        raise LaborCompensationError("cash base allocation does not match its contribution")
    if len({a.allocation_id for a in allocations}) != len(allocations):
        raise LaborCompensationError("duplicate cash base allocation identity")
    allocated = sum((a.amount for a in allocations), ZERO)
    if allocated > contribution.amount:
        raise LaborCompensationError("cash base allocations exceed the cash contribution")

    allocation_by_id = {a.allocation_id: a for a in allocations}
    refund_by_id = {r.refund_id: r for r in refunds}
    if len(refund_by_id) != len(refunds):
        raise LaborCompensationError("duplicate cash refund identity")
    if any(r.contribution_id != contribution.contribution_id or r.currency != contribution.currency
           for r in refunds):
        raise LaborCompensationError("cash refund does not match its contribution")

    refunded_by_allocation: dict[str, Decimal] = {}
    refunded_by_event: dict[str, Decimal] = {}
    for item in refund_allocations:
        refund = refund_by_id.get(item.refund_id)
        base = allocation_by_id.get(item.base_allocation_id)
        if refund is None or base is None:
            raise LaborCompensationError("refund allocation references an unknown event or base slice")
        if base.contribution_id != contribution.contribution_id:
            raise LaborCompensationError("refund allocation references another contribution")
        refunded_by_allocation[base.allocation_id] = (
            refunded_by_allocation.get(base.allocation_id, ZERO) + item.amount
        )
        refunded_by_event[refund.refund_id] = refunded_by_event.get(refund.refund_id, ZERO) + item.amount

    for refund in refunds:
        if refunded_by_event.get(refund.refund_id, ZERO) != refund.amount:
            raise LaborCompensationError("refund must be fully allocated to its original compensation scopes")
    if sum((r.amount for r in refunds), ZERO) > contribution.amount:
        raise LaborCompensationError("total refunds exceed the cash contribution")
    net: dict[str, Decimal] = {}
    for allocation in allocations:
        refunded = refunded_by_allocation.get(allocation.allocation_id, ZERO)
        if refunded > allocation.amount:
            raise LaborCompensationError("refund exceeds the allocated cash base slice")
        net[allocation.compensation_scope_id] = (
            net.get(allocation.compensation_scope_id, ZERO) + allocation.amount - refunded
        )
    return net


@dataclass(frozen=True)
class CompensationTerms:
    agreement_version_id: str
    compensation_scope_id: str
    currency: str
    hourly_rate: Decimal
    risk_coefficient: Decimal
    cash_base_percent: Decimal

    def __post_init__(self):
        _required(self.agreement_version_id, "agreement_version_id")
        _required(self.compensation_scope_id, "compensation_scope_id")
        object.__setattr__(self, "currency", _currency(self.currency))
        rate = positive_money(self.hourly_rate, "hourly_rate")
        risk = _decimal(self.risk_coefficient, "risk_coefficient")
        percent = _decimal(self.cash_base_percent, "cash_base_percent")
        if risk <= 0 or percent < 0 or percent > 100:
            raise LaborCompensationError("risk coefficient must be positive and cash-base percent within 0..100")
        object.__setattr__(self, "hourly_rate", rate)
        object.__setattr__(self, "risk_coefficient", risk)
        object.__setattr__(self, "cash_base_percent", percent)


@dataclass(frozen=True)
class LaborAccrual:
    accrual_id: str
    project_id: str
    participant_id: str
    contribution_id: str
    agreement_version_id: str
    compensation_scope_id: str
    currency: str
    accepted_norm_hours: Decimal
    hourly_rate_snapshot: Decimal
    risk_coefficient_snapshot: Decimal
    amount: Decimal

    def __post_init__(self):
        for name in ("accrual_id", "project_id", "participant_id", "contribution_id",
                     "agreement_version_id", "compensation_scope_id"):
            _required(getattr(self, name), name)
        object.__setattr__(self, "currency", _currency(self.currency))
        hours = _decimal(self.accepted_norm_hours, "accepted_norm_hours")
        rate = positive_money(self.hourly_rate_snapshot, "hourly_rate_snapshot")
        risk = _decimal(self.risk_coefficient_snapshot, "risk_coefficient_snapshot")
        amount = money(self.amount)
        if hours <= 0 or risk <= 0:
            raise LaborCompensationError("accepted norm-hours and risk coefficient must be positive")
        expected = (hours * rate * risk).quantize(CENT, rounding=ROUND_HALF_UP)
        if amount != expected:
            raise LaborCompensationError("accrual amount does not match its immutable terms snapshot")
        object.__setattr__(self, "accepted_norm_hours", hours)
        object.__setattr__(self, "hourly_rate_snapshot", rate)
        object.__setattr__(self, "risk_coefficient_snapshot", risk)
        object.__setattr__(self, "amount", amount)


def calculate_labor_accrual(
    *, accrual_id: str, project_id: str, participant_id: str, contribution_id: str,
    terms: CompensationTerms, accepted_norm_hours, acceptance_is_current: bool,
    measurement_is_current: bool, measurement_unit: str,
) -> LaborAccrual:
    """Create an accrual only from a current accepted norm-hour measurement."""
    if not acceptance_is_current or not measurement_is_current:
        raise LaborCompensationError("current accepted work and measurement are required")
    if measurement_unit != "NORM_HOUR":
        raise LaborCompensationError("accepted measurement must use NORM_HOUR")
    hours = _decimal(accepted_norm_hours, "accepted_norm_hours")
    if hours <= 0:
        raise LaborCompensationError("accepted norm-hours must be positive")
    amount = (hours * terms.hourly_rate * terms.risk_coefficient).quantize(CENT, rounding=ROUND_HALF_UP)
    return LaborAccrual(
        accrual_id, project_id, participant_id, contribution_id,
        terms.agreement_version_id, terms.compensation_scope_id, terms.currency,
        hours, terms.hourly_rate, terms.risk_coefficient, amount,
    )


def cash_limit(net_cash_base, percent) -> Decimal:
    base = money(net_cash_base, "net_cash_base")
    rate = _decimal(percent, "cash_base_percent")
    if rate < 0 or rate > 100:
        raise LaborCompensationError("cash-base percent must be within 0..100")
    return (base * rate / Decimal("100")).quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PayoutRequest:
    request_id: str
    accrual_id: str
    participant_id: str
    currency: str
    amount: Decimal
    confirmed_at: str

    def __post_init__(self):
        for name in ("request_id", "accrual_id", "participant_id", "confirmed_at"):
            _required(getattr(self, name), name)
        object.__setattr__(self, "currency", _currency(self.currency))
        object.__setattr__(self, "amount", positive_money(self.amount))


def payout_queue(requests: tuple[PayoutRequest, ...]) -> tuple[PayoutRequest, ...]:
    """Stable FIFO: confirmation timestamp, then request identifier."""
    if len({r.request_id for r in requests}) != len(requests):
        raise LaborCompensationError("duplicate payout request identity")
    return tuple(sorted(requests, key=lambda r: (r.confirmed_at, r.request_id)))


def available_payout_capacity(
    *, scope_limit, already_paid, pending_reservations,
) -> Decimal:
    limit = money(scope_limit, "scope_limit")
    paid = money(already_paid, "already_paid")
    reserved = money(pending_reservations, "pending_reservations")
    if paid + reserved > limit:
        raise LaborCompensationError("paid amount and pending reservations exceed the cash limit")
    return limit - paid - reserved


@dataclass(frozen=True)
class CompensationDisposition:
    disposition_id: str
    accrual_id: str
    participant_id: str
    currency: str
    amount: Decimal
    kind: Literal["PAYOUT", "REINVESTMENT"]

    def __post_init__(self):
        for name in ("disposition_id", "accrual_id", "participant_id"):
            _required(getattr(self, name), name)
        object.__setattr__(self, "currency", _currency(self.currency))
        object.__setattr__(self, "amount", positive_money(self.amount))
        if self.kind not in ("PAYOUT", "REINVESTMENT"):
            raise LaborCompensationError("unsupported compensation disposition")


def validate_dispositions(accrual: LaborAccrual, dispositions: tuple[CompensationDisposition, ...]) -> Decimal:
    """Ensure paid and reinvested amounts are mutually exclusive and bounded."""
    if any(d.accrual_id != accrual.accrual_id or d.participant_id != accrual.participant_id
           or d.currency != accrual.currency for d in dispositions):
        raise LaborCompensationError("disposition does not match its accrual")
    if len({d.disposition_id for d in dispositions}) != len(dispositions):
        raise LaborCompensationError("duplicate disposition identity")
    total = sum((d.amount for d in dispositions), ZERO)
    if total > accrual.amount:
        raise LaborCompensationError("payout and reinvestment exceed the accrual")
    return accrual.amount - total
