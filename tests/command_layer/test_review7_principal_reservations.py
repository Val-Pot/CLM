"""Review 7 regression tests for cumulative Agreement principal reservations."""
import sqlite3
import unittest
from decimal import Decimal

from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork
from tools.command_layer.sqlite_domain_repositories import SQLiteCompensationRepository


def uid(number):
    return number.to_bytes(16, "big")


class AgreementPrincipalReservationTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""
            CREATE TABLE agreement_versions (
                agreement_version_id BLOB PRIMARY KEY,
                agreement_id BLOB NOT NULL
            );
            CREATE TABLE compensation_obligations (
                obligation_id BLOB PRIMARY KEY,
                project_id BLOB NOT NULL,
                agreement_version_id BLOB NOT NULL,
                currency TEXT NOT NULL,
                principal TEXT NOT NULL
            );
            CREATE TABLE shared_result_allocations (
                shared_result_allocation_id BLOB PRIMARY KEY,
                project_id BLOB NOT NULL,
                agreement_version_id BLOB NOT NULL,
                status TEXT NOT NULL
            );
            CREATE TABLE shared_result_allocation_lines (
                shared_result_allocation_line_id BLOB PRIMARY KEY,
                project_id BLOB NOT NULL,
                shared_result_allocation_id BLOB NOT NULL,
                contribution_input_id BLOB NOT NULL,
                allocated_value TEXT NOT NULL
            );
            CREATE TABLE repayment_policies (
                agreement_version_id BLOB PRIMARY KEY,
                currency TEXT NOT NULL
            );
            CREATE TABLE obligation_sources (
                obligation_id BLOB NOT NULL,
                contribution_input_id BLOB NOT NULL
            );
        """)
        self.project, self.agreement, self.version = uid(1), uid(2), uid(3)
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)", (self.version, self.agreement))

    def tearDown(self):
        self.db.close()

    def reserve(self):
        # Fixture writes are setup, not part of the UnitOfWork under test.
        self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            repo = SQLiteCompensationRepository(uow)
            return repo.sum_agreement_reserved_principal(
                self.project, self.agreement, "TST",
            )

    def test_obligation_and_its_covered_allocation_lines_are_counted_once(self):
        self.db.execute(
            "INSERT INTO compensation_obligations VALUES(?,?,?,?,?)",
            (uid(10), self.project, self.version, "TST", "60.00"),
        )
        self.db.execute(
            "INSERT INTO shared_result_allocations VALUES(?,?,?,?)",
            (uid(20), self.project, self.version, "CONFIRMED"),
        )
        self.db.execute("INSERT INTO repayment_policies VALUES(?,?)", (self.version, "TST"))
        self.db.executemany(
            "INSERT INTO shared_result_allocation_lines VALUES(?,?,?,?,?)",
            [(uid(30), self.project, uid(20), uid(40), "60.00"),
             (uid(31), self.project, uid(20), uid(41), "20.00")],
        )
        self.db.execute("INSERT INTO obligation_sources VALUES(?,?)", (uid(10), uid(40)))
        self.assertEqual(self.reserve(), Decimal("80.00"))

    def test_uncovered_confirmed_allocation_reserves_principal_before_obligation(self):
        self.db.execute(
            "INSERT INTO shared_result_allocations VALUES(?,?,?,?)",
            (uid(20), self.project, self.version, "CONFIRMED"),
        )
        self.db.execute("INSERT INTO repayment_policies VALUES(?,?)", (self.version, "TST"))
        self.db.execute(
            "INSERT INTO shared_result_allocation_lines VALUES(?,?,?,?,?)",
            (uid(30), self.project, uid(20), uid(40), "80.00"),
        )
        self.assertEqual(self.reserve(), Decimal("80.00"))

    def test_replacement_excludes_only_the_superseded_allocation(self):
        self.db.execute("INSERT INTO repayment_policies VALUES(?,?)", (self.version, "TST"))
        for allocation_id, line_id, value in ((uid(20), uid(30), "80.00"),
                                               (uid(21), uid(31), "70.00")):
            self.db.execute(
                "INSERT INTO shared_result_allocations VALUES(?,?,?,?)",
                (allocation_id, self.project, self.version, "CONFIRMED"),
            )
            self.db.execute(
                "INSERT INTO shared_result_allocation_lines VALUES(?,?,?,?,?)",
                (line_id, self.project, allocation_id, uid(40), value),
            )
        self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            repo = SQLiteCompensationRepository(uow)
            amount = repo.sum_agreement_reserved_principal(
                self.project, self.agreement, "TST",
                excluding_allocation_id=uid(20),
            )
        self.assertEqual(amount, Decimal("70.00"))


if __name__ == "__main__":
    unittest.main()
