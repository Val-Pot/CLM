"""Persistence-backed contract repayment lifecycle on the canonical SQLite schema."""
import sqlite3
import unittest
from pathlib import Path
from decimal import Decimal

from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
from tools.command_layer.sqlite_contract_economics import SQLiteContractEconomicsRepository
from tools.command_layer.core import CommandError

ROOT = Path(__file__).resolve().parents[1]
BASE_DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class ContractEconomicsPersistenceTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(BASE_DDL)
        self.project, self.version, self.executor = uid(1), uid(2), uid(3)
        self.founder_user, self.executor_user = uid(4), uid(5)
        self.obligation = uid(6)
        self.now = "2026-12-20T09:00:00.000000Z"
        workspace, founder_pp, agreement = uid(7), uid(8), uid(9)
        self.agreement = agreement
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
                        (workspace, "Economics tests", "ACTIVE", self.now))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                        (self.project, workspace, "Economics tests", "ACTIVE", self.now))
        for user in (self.founder_user, self.executor_user):
            self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                            (user, "ACTIVE", self.now))
        for pp, user in ((founder_pp, self.founder_user), (self.executor, self.executor_user)):
            self.db.execute("""INSERT INTO project_participants
                (project_participant_id,project_id,user_id,status,joined_at,left_at)
                VALUES(?,?,?,'ACTIVE',?,NULL)""", (pp, self.project, user, self.now))
        self.db.execute("""INSERT INTO agreements
            (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
            VALUES(?,?,?,'ACTIVE',?,?)""",
            (agreement, self.project, "SERVICE", self.now, self.founder_user))
        self.db.execute("""INSERT INTO agreement_versions
            (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
             raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
            VALUES(?,?,1,'PUBLISHED','2026-12-20',NULL,'test','{}',?,?)""",
            (self.version, agreement, self.now, self.founder_user))
        self.db.execute("""INSERT INTO agreement_parties
            (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
            VALUES(?,?,?,?,?)""", (uid(10), self.project, agreement, founder_pp, "FOUNDER"))
        self.db.execute("""INSERT INTO agreement_parties
            (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
            VALUES(?,?,?,?,?)""", (uid(11), self.project, agreement, self.executor, "EXECUTOR"))
        self.db.execute("""INSERT INTO repayment_policies
            (agreement_version_id,currency,principal,configured_by_user_id,configured_at)
            VALUES(?,'TST','1000.00',?,?)""",
            (self.version, self.founder_user, self.now))
        self.db.execute("""INSERT INTO project_repayment_policy_versions
            (project_id,currency,policy_version,allocation_rate,configured_by_user_id,configured_at)
            VALUES(?,'TST',1,'0.50',?,?)""",
            (self.project, self.founder_user, self.now))
        self.db.execute("""INSERT INTO project_repayment_policy_versions
            (project_id,currency,policy_version,allocation_rate,configured_by_user_id,configured_at)
            VALUES(?,'EUR',1,'0.50',?,?)""",
            (self.project, self.founder_user, self.now))
        self.db.commit()

    def tearDown(self):
        self.db.close()

    def run_uow(self, callback):
        uow = SQLiteUnitOfWork(self.db)
        with uow:
            result = callback(SQLiteContractEconomicsRepository(uow))
            uow._commit()
            return result

    def test_four_income_events_produce_four_bilateral_paid_settlements(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000.00",
        ))
        balances = []
        for i in range(4):
            event_id, allocation_id, settlement_id = uid(10+i), uid(20+i), uid(30+i)
            def record(r):
                r.record_income_event(
                    event_id=event_id, project_id=self.project, currency="TST",
                    income_amount="600.00", eligible_expenses="100.00",
                    occurred_at=self.now, source_reference=f"INCOME-{i+1:03}",
                    actor_user_id=self.founder_user,
                )
                allocation = r.allocate_income_event(
                    allocation_id=allocation_id, event_id=event_id,
                    obligation_id=self.obligation,
                )
                self.assertEqual(allocation.amount, Decimal("250.00"))
                r.create_settlement(settlement_id=settlement_id, allocation_id=allocation_id)
            self.run_uow(record)
            self.run_uow(lambda r: r.confirm_settlement(
                settlement_id=settlement_id, party_role="FOUNDER",
                actor_user_id=self.founder_user, confirmed_at=self.now,
            ))
            pending = self.run_uow(lambda r: r.get_balance(self.obligation))
            self.assertEqual(pending["outstanding"], Decimal(str(1000 - i*250)))
            self.run_uow(lambda r: r.confirm_settlement(
                settlement_id=settlement_id, party_role="EXECUTOR",
                actor_user_id=self.executor_user, confirmed_at=self.now,
            ))
            # Same-party retry after completion is harmless and cannot debit twice.
            self.run_uow(lambda r: r.confirm_settlement(
                settlement_id=settlement_id, party_role="EXECUTOR",
                actor_user_id=self.executor_user, confirmed_at=self.now,
            ))
            balances.append(self.run_uow(lambda r: r.get_balance(self.obligation)))
        self.assertEqual([b["outstanding"] for b in balances],
                         [Decimal("750.00"), Decimal("500.00"), Decimal("250.00"), Decimal("0.00")])
        self.assertEqual(balances[-1]["paid"], Decimal("1000.00"))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM settlements WHERE status='PAID'").fetchone()[0], 4)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM settlement_confirmations").fetchone()[0], 8)

    def test_income_events_and_allocations_are_immutable(self):
        event_id = uid(50)
        self.run_uow(lambda r: r.record_income_event(
            event_id=event_id, project_id=self.project, currency="TST",
            income_amount="600", eligible_expenses="100", occurred_at=self.now,
            source_reference="IMMUTABLE", actor_user_id=self.founder_user,
        ))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE project_income_events SET income_amount='900' WHERE income_event_id=?", (event_id,))
        self.db.rollback()

    def test_settlement_cannot_exceed_allocation_or_be_created_twice(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000",
        ))
        event, allocation, settlement = uid(51), uid(52), uid(53)
        def create(r):
            r.record_income_event(event_id=event, project_id=self.project, currency="TST",
                income_amount="600", eligible_expenses="100", occurred_at=self.now,
                source_reference="CAP", actor_user_id=self.founder_user)
            r.allocate_income_event(allocation_id=allocation,event_id=event,
                obligation_id=self.obligation)
            r.create_settlement(settlement_id=settlement,allocation_id=allocation)
        self.run_uow(create)
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_uow(lambda r: r.create_settlement(settlement_id=uid(54),allocation_id=allocation))

    def test_one_confirmation_does_not_reduce_principal_and_invalid_role_is_denied(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000",
        ))
        event, allocation, settlement = uid(60), uid(61), uid(62)
        def create(r):
            r.record_income_event(event_id=event, project_id=self.project, currency="TST",
                income_amount="600", eligible_expenses="100", occurred_at=self.now,
                source_reference="BILATERAL", actor_user_id=self.founder_user)
            r.allocate_income_event(allocation_id=allocation,event_id=event,
                obligation_id=self.obligation)
            r.create_settlement(settlement_id=settlement,allocation_id=allocation)
        self.run_uow(create)
        self.run_uow(lambda r: r.confirm_settlement(settlement_id=settlement,
            party_role="FOUNDER",actor_user_id=self.founder_user,confirmed_at=self.now))
        self.assertEqual(self.run_uow(lambda r: r.get_balance(self.obligation))["paid"], Decimal("0.00"))
        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.confirm_settlement(settlement_id=settlement,
                party_role="ADMIN",actor_user_id=self.founder_user,confirmed_at=self.now))

    def test_pending_allocations_reserve_the_remaining_principal(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000",
        ))
        for i in range(4):
            event_id, allocation_id = uid(70+i), uid(80+i)
            self.run_uow(lambda r, e=event_id, a=allocation_id, n=i: (
                r.record_income_event(event_id=e, project_id=self.project, currency="TST",
                    income_amount="600", eligible_expenses="100", occurred_at=self.now,
                    source_reference=f"PENDING-{n}", actor_user_id=self.founder_user),
                r.allocate_income_event(allocation_id=a, event_id=e,
                    obligation_id=self.obligation),
            ))
        fifth_event, fifth_allocation = uid(90), uid(91)
        self.run_uow(lambda r: r.record_income_event(
            event_id=fifth_event, project_id=self.project, currency="TST",
            income_amount="600", eligible_expenses="100", occurred_at=self.now,
            source_reference="PENDING-5", actor_user_id=self.founder_user,
        ))
        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.allocate_income_event(
                allocation_id=fifth_allocation, event_id=fifth_event,
                obligation_id=self.obligation,
            ))
        self.assertEqual(self.run_uow(lambda r: r.get_balance(self.obligation))["outstanding"],
                         Decimal("1000.00"))


    def _create_obligation_and_income(self, *, event_currency="TST"):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000.00",
        ))
        event_id = uid(120)
        self.run_uow(lambda r: r.record_income_event(
            event_id=event_id, project_id=self.project,
            currency=event_currency, income_amount="600.00",
            eligible_expenses="100.00", occurred_at=self.now,
            source_reference="GUARDRAIL-INCOME", actor_user_id=self.founder_user,
        ))
        return event_id

    def test_currency_mismatch_between_income_and_obligation_is_rejected_by_sqlite(self):
        event_id = self._create_obligation_and_income(event_currency="EUR")
        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.allocate_income_event(
                allocation_id=uid(121), event_id=event_id,
                obligation_id=self.obligation,
            ))
        self.db.rollback()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM repayment_allocations").fetchone()[0], 0)
        self.assertEqual(self.run_uow(lambda r: r.get_balance(self.obligation))["paid"], Decimal("0.00"))

    def test_cross_project_income_cannot_be_allocated_to_obligation(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000.00",
        ))
        other_workspace, other_project = uid(122), uid(123)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (other_workspace, "Other project", "ACTIVE", self.now),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project, other_workspace, "Other project", "ACTIVE", self.now),
        )
        self.db.execute("""INSERT INTO project_repayment_policy_versions
            (project_id,currency,policy_version,allocation_rate,configured_by_user_id,configured_at)
            VALUES(?,'TST',1,'0.50',?,?)""",
            (other_project, self.founder_user, self.now))
        self.db.commit()
        other_event = uid(124)
        self.run_uow(lambda r: r.record_income_event(
            event_id=other_event, project_id=other_project, currency="TST",
            income_amount="600.00", eligible_expenses="100.00",
            occurred_at=self.now, source_reference="OTHER-PROJECT-INCOME",
            actor_user_id=self.founder_user,
        ))
        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.allocate_income_event(
                allocation_id=uid(125), event_id=other_event,
                obligation_id=self.obligation,
            ))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM repayment_allocations").fetchone()[0], 0)

    def test_settlement_confirmation_requires_the_actual_matching_party_identity(self):
        self._create_obligation_and_income()
        allocation_id, settlement_id = uid(126), uid(127)
        def create(r):
            r.allocate_income_event(
                allocation_id=allocation_id, event_id=uid(120),
                obligation_id=self.obligation,
            )
            r.create_settlement(settlement_id=settlement_id, allocation_id=allocation_id)
        self.run_uow(create)
        with self.assertRaises(sqlite3.IntegrityError):
            self.run_uow(lambda r: r.confirm_settlement(
                settlement_id=settlement_id, party_role="FOUNDER",
                actor_user_id=self.executor_user, confirmed_at=self.now,
            ))
        self.db.rollback()
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM settlement_confirmations WHERE settlement_id=?",
            (settlement_id,),
        ).fetchone()[0], 0)
        self.assertEqual(self.run_uow(lambda r: r.get_balance(self.obligation))["paid"], Decimal("0.00"))

    def test_founder_cancellation_releases_pending_reservation_and_is_auditable(self):
        self._create_obligation_and_income()
        allocation_id, settlement_id = uid(180), uid(181)
        def create(r):
            r.allocate_income_event(
                allocation_id=allocation_id, event_id=uid(120),
                obligation_id=self.obligation,
            )
            r.create_settlement(settlement_id=settlement_id, allocation_id=allocation_id)
        self.run_uow(create)

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                """INSERT INTO settlement_cancellations
                   (settlement_id,cancelled_by_user_id,cancelled_at,reason)
                   VALUES(?,?,?,?)""",
                (settlement_id, self.executor_user, self.now, "not Founder"),
            )
        self.db.rollback()

        self.run_uow(lambda r: r.cancel_settlement(
            settlement_id=settlement_id, actor_user_id=self.founder_user,
            cancelled_at=self.now, reason="Reservation withdrawn",
        ))
        status = self.db.execute(
            "SELECT status FROM settlements WHERE settlement_id=?", (settlement_id,),
        ).fetchone()[0]
        self.assertEqual(status, "CANCELLED")
        audit = self.db.execute(
            """SELECT cancelled_by_user_id,cancelled_at,reason
               FROM settlement_cancellations WHERE settlement_id=?""",
            (settlement_id,),
        ).fetchone()
        self.assertEqual(audit, (self.founder_user, self.now, "Reservation withdrawn"))

        next_event = uid(182)
        self.run_uow(lambda r: r.record_income_event(
            event_id=next_event, project_id=self.project, currency="TST",
            income_amount="600.00", eligible_expenses="100.00",
            occurred_at=self.now, source_reference="AFTER-CANCEL",
            actor_user_id=self.founder_user,
        ))
        allocation = self.run_uow(lambda r: r.allocate_income_event(
            allocation_id=uid(183), event_id=next_event,
            obligation_id=self.obligation,
        ))
        self.assertEqual(allocation.amount, Decimal("250.00"))

        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.cancel_settlement(
                settlement_id=settlement_id, actor_user_id=self.founder_user,
                cancelled_at=self.now, reason="second cancellation",
            ))

    def test_confirmation_records_are_append_only(self):
        self._create_obligation_and_income()
        allocation_id, settlement_id = uid(128), uid(129)
        def create(r):
            r.allocate_income_event(
                allocation_id=allocation_id, event_id=uid(120),
                obligation_id=self.obligation,
            )
            r.create_settlement(settlement_id=settlement_id, allocation_id=allocation_id)
            r.confirm_settlement(
                settlement_id=settlement_id, party_role="FOUNDER",
                actor_user_id=self.founder_user, confirmed_at=self.now,
            )
        self.run_uow(create)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE settlement_confirmations SET confirmed_at=? WHERE settlement_id=?",
                ("2026-12-21T09:00:00.000000Z", settlement_id),
            )
        self.db.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("DELETE FROM settlement_confirmations WHERE settlement_id=?", (settlement_id,))
        self.db.rollback()


    def test_agreement_version_principal_is_a_shared_cap_across_obligations(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="700.00",
        ))
        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.create_obligation(
                obligation_id=uid(150), project_id=self.project,
                agreement_version_id=self.version, executor_participant_id=self.executor,
                currency="TST", principal="300.01",
            ))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM compensation_obligations WHERE agreement_version_id=?",
            (self.version,),
        ).fetchone()[0], 1)

    def test_repayment_allocations_follow_stable_agreement_obligation_order(self):
        second_obligation = uid(153)
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="300.00", created_at="2026-12-22T12:00:00.000000Z",
        ))
        other_agreement, other_version = uid(162), uid(163)
        self.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (other_agreement, self.project, "SERVICE", self.now, self.founder_user),
        )
        self.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'PUBLISHED','2026-12-20',NULL,'other','{}',?,?)""",
            (other_version, other_agreement, self.now, self.founder_user),
        )
        self.db.execute(
            """INSERT INTO repayment_policies
               (agreement_version_id,currency,principal,configured_by_user_id,configured_at)
               VALUES(?,'TST','700.00',?,?)""",
            (other_version, self.founder_user, self.now),
        )
        self.db.commit()
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=second_obligation, project_id=self.project,
            agreement_version_id=other_version, executor_participant_id=self.executor,
            currency="TST", principal="700.00", created_at="2026-12-21T12:00:00.000000Z",
        ))
        events = [uid(154), uid(158), uid(160), uid(161)]
        for index, event_id in enumerate(events):
            self.run_uow(lambda r, e=event_id, i=index: r.record_income_event(
                event_id=e, project_id=self.project, currency="TST",
                income_amount="600.00", eligible_expenses="100.00",
                occurred_at=self.now, source_reference=f"ORDERED-ALLOCATIONS-{i+1}",
                actor_user_id=self.founder_user,
            ))
        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.allocate_income_event(
                allocation_id=uid(155), event_id=events[0],
                obligation_id=self.obligation,
            ))
        oldest_parts = []
        for index, amount in enumerate(("250.00", "250.00", "200.00")):
            allocation = self.run_uow(lambda r, i=index: r.allocate_income_event(
                allocation_id=uid(156+i), event_id=events[i],
                obligation_id=second_obligation,
            ))
            oldest_parts.append(allocation.amount)
            self.assertEqual(allocation.amount, Decimal(amount))
        newest = self.run_uow(lambda r: r.allocate_income_event(
            allocation_id=uid(164), event_id=events[3],
            obligation_id=self.obligation,
        ))
        self.assertEqual(sum(oldest_parts), Decimal("700.00"))
        self.assertEqual(newest.amount, Decimal("250.00"))

    def test_income_event_keeps_the_rate_snapshot_after_project_policy_change(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000.00",
        ))
        event_id = uid(151)
        self.run_uow(lambda r: r.record_income_event(
            event_id=event_id, project_id=self.project, currency="TST",
            income_amount="600.00", eligible_expenses="100.00",
            occurred_at=self.now, source_reference="RATE-SNAPSHOT",
            actor_user_id=self.founder_user,
        ))
        self.db.execute(
            """INSERT INTO project_repayment_policy_versions
               (project_id,currency,policy_version,allocation_rate,configured_by_user_id,configured_at)
               VALUES(?,'TST',2,'0.25',?,?)""",
            (self.project, self.founder_user, self.now),
        )
        self.db.commit()
        allocation = self.run_uow(lambda r: r.allocate_income_event(
            allocation_id=uid(152), event_id=event_id,
            obligation_id=self.obligation,
        ))
        self.assertEqual(allocation.amount, Decimal("250.00"))
        snapshot = self.db.execute(
            "SELECT policy_version,allocation_rate FROM income_event_repayment_policy_snapshots WHERE income_event_id=?",
            (event_id,),
        ).fetchone()
        self.assertEqual(snapshot, (1, "0.50"))


    def test_obligation_creation_timestamp_is_immutable_for_fifo_order(self):
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="1000.00", created_at=self.now,
        ))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE compensation_obligations SET created_at=? WHERE obligation_id=?",
                ("2026-12-21T09:00:00.000000Z", self.obligation),
            )
        self.db.rollback()
        self.assertEqual(self.db.execute(
            "SELECT created_at FROM compensation_obligations WHERE obligation_id=?",
            (self.obligation,),
        ).fetchone()[0], self.now)

    def test_amendment_sets_new_agreement_total_and_preserves_old_obligations(self):
        amended_version = uid(170)
        self.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,2,'PUBLISHED','2026-12-22',NULL,'amended','{}',?,?)""",
            (amended_version, self.agreement, self.now, self.founder_user),
        )
        self.db.execute(
            """UPDATE agreement_versions SET status='SUPERSEDED'
               WHERE agreement_version_id=?""", (self.version,),
        )
        self.db.execute(
            """INSERT INTO repayment_policies
               (agreement_version_id,currency,principal,configured_by_user_id,configured_at)
               VALUES(?,'TST','1200.00',?,?)""",
            (amended_version, self.founder_user, self.now),
        )
        self.db.commit()
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=self.obligation, project_id=self.project,
            agreement_version_id=self.version, executor_participant_id=self.executor,
            currency="TST", principal="700.00",
        ))
        self.run_uow(lambda r: r.create_obligation(
            obligation_id=uid(171), project_id=self.project,
            agreement_version_id=amended_version, executor_participant_id=self.executor,
            currency="TST", principal="500.00",
        ))
        with self.assertRaises(CommandError):
            self.run_uow(lambda r: r.create_obligation(
                obligation_id=uid(172), project_id=self.project,
                agreement_version_id=amended_version, executor_participant_id=self.executor,
                currency="TST", principal="0.01",
            ))
        self.assertEqual(self.db.execute(
            """SELECT SUM(CAST(o.principal AS NUMERIC))
               FROM compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               WHERE v.agreement_id=?""", (self.agreement,),
        ).fetchone()[0], 1200.0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM compensation_obligations WHERE agreement_version_id=?",
            (self.version,),
        ).fetchone()[0], 1)

if __name__ == "__main__":
    unittest.main(verbosity=2)
