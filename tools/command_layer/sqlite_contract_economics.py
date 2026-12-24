"""Canonical SQLite persistence adapter for contract repayment records.

The adapter deliberately uses separate * tables from the canonical schema.
It is a test reference only; it is not a production adapter and does not
implement or imply MySQL persistence/concurrency semantics.
"""
from __future__ import annotations

from decimal import Decimal

from .contract_economics import (
    CompensationObligation, ProjectIncomeEvent, RepaymentAllocation,
    RepaymentPolicy, Settlement, calculate_repayment_allocation,
    create_settlement, confirm_settlement, apply_confirmed_settlement,
    money, EconomicRuleError,
)
from .core import CommandError, canonical_uuid_bytes


def _domain_error(exc: Exception) -> CommandError:
    return CommandError("DOMAIN_INVARIANT", str(exc))


class SQLiteContractEconomicsRepository:
    """Transaction-bound CI adapter. Caller owns commit/rollback."""

    def __init__(self, unit_of_work):
        if not getattr(unit_of_work, "active", False):
            raise CommandError("STATE_CONFLICT", "active Unit of Work is required")
        self._uow = unit_of_work

    def _one(self, sql, params=()):
        return self._uow.execute(sql, params).fetchone()

    def record_income_event(self, *, event_id, project_id, currency,
                            income_amount, eligible_expenses, occurred_at,
                            source_reference, actor_user_id):
        event_id = canonical_uuid_bytes(event_id)
        project_id = canonical_uuid_bytes(project_id)
        actor_user_id = canonical_uuid_bytes(actor_user_id)
        policy_row = self._one(
            """SELECT policy_version,allocation_rate
               FROM project_repayment_policy_versions
               WHERE project_id=? AND currency=?
               ORDER BY policy_version DESC LIMIT 1""",
            (project_id, currency),
        )
        if policy_row is None:
            raise CommandError("DOMAIN_INVARIANT", "project repayment policy is not configured for income currency")
        try:
            event = ProjectIncomeEvent(
                event_id.hex(), project_id.hex(), currency,
                money(income_amount), money(eligible_expenses),
            )
        except (EconomicRuleError, ValueError) as exc:
            raise _domain_error(exc) from exc
        self._uow.execute(
            """INSERT INTO project_income_events
               (income_event_id,project_id,currency,income_amount,eligible_expenses,
                occurred_at,source_reference,created_by_user_id)
               VALUES(?,?,?,?,?,?,?,?)""",
            (event_id, project_id, event.currency, str(event.income_amount),
             str(event.eligible_expenses), occurred_at, source_reference, actor_user_id),
        )
        self._uow.execute(
            """INSERT INTO income_event_repayment_policy_snapshots
               (income_event_id,project_id,currency,policy_version,allocation_rate)
               VALUES(?,?,?,?,?)""",
            (event_id, project_id, currency, policy_row[0], policy_row[1]),
        )
        return event

    def create_obligation(self, *, obligation_id, project_id, agreement_version_id,
                          executor_participant_id, currency, principal, created_at=None):
        values = tuple(canonical_uuid_bytes(v) for v in (
            obligation_id, project_id, agreement_version_id, executor_participant_id
        ))
        try:
            obligation = CompensationObligation(
                values[0].hex(), values[2].hex(), values[1].hex(), values[3].hex(),
                currency, money(principal),
            )
        except (EconomicRuleError, ValueError) as exc:
            raise _domain_error(exc) from exc

        policy_row = self._one(
            """SELECT p.currency,p.principal,v.agreement_id
               FROM repayment_policies p
               JOIN agreement_versions v ON v.agreement_version_id=p.agreement_version_id
               JOIN agreements ag ON ag.agreement_id=v.agreement_id
               WHERE p.agreement_version_id=? AND ag.project_id=?""",
            (values[2], values[1]),
        )
        if policy_row is None:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion repayment principal is not configured")
        if policy_row[0] != currency:
            raise CommandError("DOMAIN_INVARIANT", "obligation currency must match AgreementVersion principal currency")
        current_total_row = self._one(
            """SELECT p.principal
               FROM repayment_policies p
               JOIN agreement_versions v ON v.agreement_version_id=p.agreement_version_id
               WHERE v.agreement_id=? AND v.status IN ('PUBLISHED','SUPERSEDED')
                 AND p.currency=?
               ORDER BY v.version_no DESC LIMIT 1""",
            (policy_row[2], currency),
        )
        if current_total_row is None:
            raise CommandError("DOMAIN_INVARIANT", "Agreement has no published principal ceiling")
        existing_rows = self._uow.execute(
            """SELECT o.principal
               FROM compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               WHERE v.agreement_id=? AND o.project_id=? AND o.currency=?""",
            (policy_row[2], values[1], currency),
        ).fetchall()
        allocated_principal = sum((money(row[0]) for row in existing_rows), Decimal("0.00"))
        agreement_principal = money(current_total_row[0])
        if allocated_principal + obligation.principal > agreement_principal:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "aggregate obligation principal cannot exceed the current total Agreement principal",
            )
        created_at = created_at or "1970-01-01T00:00:00.000000Z"
        self._uow.execute(
            """INSERT INTO compensation_obligations
               (obligation_id,project_id,agreement_version_id,executor_participant_id,
                currency,principal,paid,created_at) VALUES(?,?,?,?,?,?,?,?)""",
            (*values, currency, str(obligation.principal), "0.00", created_at),
        )
        return obligation

    def allocate_income_event(self, *, allocation_id, event_id, obligation_id):
        allocation_id = canonical_uuid_bytes(allocation_id)
        event_id = canonical_uuid_bytes(event_id)
        obligation_id = canonical_uuid_bytes(obligation_id)
        event_row = self._one(
            """SELECT e.project_id,e.currency,e.income_amount,e.eligible_expenses,
                      s.allocation_rate
               FROM project_income_events e
               JOIN income_event_repayment_policy_snapshots s
                 ON s.income_event_id=e.income_event_id
               WHERE e.income_event_id=?""", (event_id,)
        )
        obligation_row = self._one(
            """SELECT project_id,currency,principal,paid
               FROM compensation_obligations WHERE obligation_id=?""", (obligation_id,)
        )
        if event_row is None or obligation_row is None:
            raise CommandError("NOT_FOUND", "income event or obligation was not found")
        if event_row[0] != obligation_row[0]:
            raise CommandError("DOMAIN_INVARIANT", "income event and obligation belong to different projects")
        ordered_rows = self._uow.execute(
            """SELECT o.obligation_id,o.principal,o.paid
               FROM compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               JOIN agreements a ON a.agreement_id=v.agreement_id
               WHERE o.project_id=? AND o.currency=?
               ORDER BY o.created_at,o.obligation_id""",
            (event_row[0], event_row[1]),
        ).fetchall()
        current_index = next(
            (index for index, row in enumerate(ordered_rows) if row[0] == obligation_id),
            None,
        )
        if current_index is None:
            raise CommandError("NOT_FOUND", "obligation was not found in the income event project and currency")
        for earlier in ordered_rows[:current_index]:
            reserved_rows = self._uow.execute(
                """SELECT a.amount FROM repayment_allocations a
                   LEFT JOIN settlements s ON s.allocation_id=a.allocation_id
                   WHERE a.obligation_id=? AND (s.settlement_id IS NULL OR s.status='PENDING')""",
                (earlier[0],),
            ).fetchall()
            reserved_earlier = sum((money(row[0]) for row in reserved_rows), Decimal("0.00"))
            available_earlier = money(earlier[1]) - money(earlier[2]) - reserved_earlier
            if available_earlier > 0:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "repayment allocations must follow the deterministic Agreement and obligation order",
                )
        try:
            event = ProjectIncomeEvent(event_id.hex(), event_row[0].hex(), event_row[1],
                                       money(event_row[2]), money(event_row[3]))
            policy = RepaymentPolicy("ci-project-policy-snapshot", event_row[1], Decimal(str(event_row[4])))
            obligation = CompensationObligation(
                obligation_id.hex(), "ci-effective-version", obligation_row[0].hex(),
                "ci-executor", obligation_row[1], money(obligation_row[2]), money(obligation_row[3])
            )
            already_rows = self._uow.execute(
                "SELECT amount FROM repayment_allocations WHERE income_event_id=?",
                (event_id,),
            ).fetchall()
            already = sum((money(row[0]) for row in already_rows), Decimal("0.00"))
            amount = calculate_repayment_allocation(policy, event, already_allocated=already)
            reserved_rows = self._uow.execute(
                """SELECT a.amount FROM repayment_allocations a
                   LEFT JOIN settlements s ON s.allocation_id=a.allocation_id
                   WHERE a.obligation_id=? AND (s.settlement_id IS NULL OR s.status='PENDING')""",
                (obligation_id,),
            ).fetchall()
            reserved = sum((money(row[0]) for row in reserved_rows), Decimal("0.00"))
            available_principal = obligation.outstanding - reserved
            if available_principal <= 0:
                raise EconomicRuleError("outstanding principal is already reserved by pending allocations")
            amount = min(amount, available_principal)
            if amount <= 0:
                raise EconomicRuleError("no positive repayment allocation is available")
            allocation = RepaymentAllocation(
                allocation_id.hex(), event_id.hex(), obligation_id.hex(), event.currency, amount
            )
        except (EconomicRuleError, ValueError) as exc:
            raise _domain_error(exc) from exc
        self._uow.execute(
            """INSERT INTO repayment_allocations
               (allocation_id,income_event_id,obligation_id,project_id,currency,amount)
               VALUES(?,?,?,?,?,?)""",
            (allocation_id, event_id, obligation_id, event_row[0], event.currency, str(amount)),
        )
        return allocation

    def create_settlement(self, *, settlement_id, allocation_id):
        settlement_id = canonical_uuid_bytes(settlement_id)
        allocation_id = canonical_uuid_bytes(allocation_id)
        row = self._one(
            """SELECT a.obligation_id,a.currency,a.amount,o.project_id,o.agreement_version_id,
                      o.executor_participant_id,o.principal,o.paid
               FROM repayment_allocations a JOIN compensation_obligations o
                 ON o.obligation_id=a.obligation_id
               WHERE a.allocation_id=?""", (allocation_id,)
        )
        if row is None:
            raise CommandError("NOT_FOUND", "repayment allocation was not found")
        try:
            obligation = CompensationObligation(
                row[0].hex(), row[4].hex(), row[3].hex(), row[5].hex(),
                row[1], money(row[6]), money(row[7]),
            )
            allocation_row = self._one(
                "SELECT income_event_id,currency,amount FROM repayment_allocations WHERE allocation_id=?",
                (allocation_id,),
            )
            allocation = RepaymentAllocation(
                allocation_id.hex(), allocation_row[0].hex(), row[0].hex(),
                allocation_row[1], money(allocation_row[2]),
            )
            settlement = create_settlement(
                settlement_id=settlement_id.hex(), obligation=obligation,
                allocation=allocation, amount=allocation.amount,
            )
        except (EconomicRuleError, ValueError) as exc:
            raise _domain_error(exc) from exc
        self._uow.execute(
            """INSERT INTO settlements
               (settlement_id,allocation_id,obligation_id,currency,amount,status)
               VALUES(?,?,?,?,?,'PENDING')""",
            (settlement_id, allocation_id, row[0], settlement.currency, str(settlement.amount)),
        )
        return settlement

    def cancel_settlement(self, *, settlement_id, actor_user_id, cancelled_at, reason):
        settlement_id = canonical_uuid_bytes(settlement_id)
        actor_user_id = canonical_uuid_bytes(actor_user_id)
        row = self._one("SELECT status FROM settlements WHERE settlement_id=?", (settlement_id,))
        if row is None:
            raise CommandError("NOT_FOUND", "settlement was not found")
        if row[0] != "PENDING":
            raise CommandError("DOMAIN_INVARIANT", "only a pending settlement may be cancelled")
        self._uow.execute(
            """INSERT INTO settlement_cancellations
               (settlement_id,cancelled_by_user_id,cancelled_at,reason)
               VALUES(?,?,?,?)""",
            (settlement_id, actor_user_id, cancelled_at, reason),
        )
        self._uow.execute(
            "UPDATE settlements SET status='CANCELLED' WHERE settlement_id=?",
            (settlement_id,),
        )
        return {"status": "CANCELLED", "settlement_id": settlement_id}

    def confirm_settlement(self, *, settlement_id, party_role, actor_user_id, confirmed_at):
        settlement_id = canonical_uuid_bytes(settlement_id)
        actor_user_id = canonical_uuid_bytes(actor_user_id)
        if party_role not in ("FOUNDER", "EXECUTOR"):
            raise CommandError("FORBIDDEN", "only Founder or Executor may confirm a settlement")
        row = self._one(
            """SELECT s.obligation_id,s.currency,s.amount,s.status,o.project_id,
                      o.agreement_version_id,o.executor_participant_id,o.principal,o.paid
               FROM settlements s JOIN compensation_obligations o
                 ON o.obligation_id=s.obligation_id WHERE s.settlement_id=?""",
            (settlement_id,),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "settlement was not found")
        if row[3] == "PAID":
            return {"status": "PAID", "settlement_id": settlement_id}
        if row[3] == "CANCELLED":
            raise CommandError("DOMAIN_INVARIANT", "cancelled settlements cannot be confirmed")
        if row[3] != "PENDING":
            raise CommandError("DOMAIN_INVARIANT", "settlement is not in a confirmable state")
        try:
            current = Settlement(
                settlement_id.hex(), row[0].hex(), "ci-allocation",
                row[1], money(row[2]),
                founder_confirmed=self._one(
                    "SELECT 1 FROM settlement_confirmations WHERE settlement_id=? AND party_role='FOUNDER'",
                    (settlement_id,),
                ) is not None,
                executor_confirmed=self._one(
                    "SELECT 1 FROM settlement_confirmations WHERE settlement_id=? AND party_role='EXECUTOR'",
                    (settlement_id,),
                ) is not None,
            )
            updated = confirm_settlement(current, party_role=party_role)
        except (EconomicRuleError, ValueError) as exc:
            raise _domain_error(exc) from exc
        self._uow.execute(
            """INSERT OR IGNORE INTO settlement_confirmations
               (settlement_id,party_role,confirmed_by_user_id,confirmed_at) VALUES(?,?,?,?)""",
            (settlement_id, party_role, actor_user_id, confirmed_at),
        )
        founder = self._one(
            "SELECT 1 FROM settlement_confirmations WHERE settlement_id=? AND party_role='FOUNDER'",
            (settlement_id,),
        ) is not None
        executor = self._one(
            "SELECT 1 FROM settlement_confirmations WHERE settlement_id=? AND party_role='EXECUTOR'",
            (settlement_id,),
        ) is not None
        if founder and executor:
            obligation = CompensationObligation(
                row[0].hex(), row[5].hex(), row[4].hex(), row[6].hex(),
                row[1], money(row[7]), money(row[8]),
            )
            paid = apply_confirmed_settlement(
                obligation,
                Settlement(settlement_id.hex(), row[0].hex(), "ci-allocation",
                           row[1], money(row[2]), True, True),
            )
            self._uow.execute(
                "UPDATE compensation_obligations SET paid=? WHERE obligation_id=?",
                (str(paid.paid), row[0]),
            )
            self._uow.execute(
                "UPDATE settlements SET status='PAID' WHERE settlement_id=?",
                (settlement_id,),
            )
        return {"status": "PAID" if founder and executor else "PENDING",
                "settlement_id": settlement_id}

    def get_balance(self, obligation_id):
        obligation_id = canonical_uuid_bytes(obligation_id)
        row = self._one(
            "SELECT principal,paid FROM compensation_obligations WHERE obligation_id=?",
            (obligation_id,),
        )
        if row is None:
            raise CommandError("NOT_FOUND", "compensation obligation was not found")
        principal, paid = money(row[0]), money(row[1])
        return {"principal": principal, "paid": paid, "outstanding": principal-paid}
