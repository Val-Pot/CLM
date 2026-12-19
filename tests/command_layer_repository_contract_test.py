"""Tests for explicit read/write repository access contracts."""
import sqlite3
import unittest

from tools.command_layer.core import (
    ActorContext, CommandError, CommandExecutionContext, SQLiteUnitOfWork,
)
from tools.command_layer.repositories import ReadRepository, WriteRepository


class RepositoryAccessContractTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.execute("CREATE TABLE records (value TEXT NOT NULL)")
        self.actor = ActorContext(bytes.fromhex("01890f3e7c007cc398c4dc0c0c07398f"))
        self.project = bytes.fromhex("01890f3e7c017cc398c4dc0c0c07398f")

    def context(self, uow):
        return CommandExecutionContext(
            actor=self.actor, project_id=self.project,
            permission_code="sample.write", delegation_id=None,
            unit_of_work=uow,
        )

    def test_read_repository_reads_inside_active_uow(self):
        with SQLiteUnitOfWork(self.db) as uow:
            self.db.execute("INSERT INTO records(value) VALUES ('seed')")
            repo = ReadRepository(uow)
            self.assertEqual(repo.fetch_one("SELECT value FROM records")[0], "seed")
            self.assertEqual(repo.fetch_all("SELECT value FROM records"), [("seed",)])
            self.assertFalse(hasattr(repo, "execute_write"))
            self.assertFalse(hasattr(repo, "executemany_write"))

    def test_write_repository_requires_command_context(self):
        with SQLiteUnitOfWork(self.db) as uow:
            with self.assertRaises(CommandError) as failure:
                WriteRepository(uow)
            self.assertEqual(failure.exception.code, "FORBIDDEN")

    def test_write_repository_mutates_and_reads_in_same_transaction(self):
        with SQLiteUnitOfWork(self.db) as uow:
            repo = WriteRepository(self.context(uow))
            repo.execute_write("INSERT INTO records(value) VALUES (?)", ("written",))
            self.assertEqual(repo.fetch_one("SELECT value FROM records")[0], "written")
            self.assertTrue(uow.active)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_write_repository_batch_failure_rolls_back_command(self):
        with self.assertRaises(Exception):
            with SQLiteUnitOfWork(self.db) as uow:
                repo = WriteRepository(self.context(uow))
                repo.executemany_write(
                    "INSERT INTO records(value) VALUES (?)",
                    [("first",), ("second",)],
                )
                raise RuntimeError("abort")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM records").fetchone()[0], 0)

    def test_repositories_have_no_transaction_lifecycle_or_connection_api(self):
        with SQLiteUnitOfWork(self.db) as uow:
            read = ReadRepository(uow)
            write = WriteRepository(self.context(uow))
            for repo in (read, write):
                for name in ("connection", "commit", "rollback", "begin", "retry"):
                    self.assertFalse(hasattr(repo, name), name)

    def test_repositories_reject_inactive_unit_of_work(self):
        uow = SQLiteUnitOfWork(self.db)
        with self.assertRaises(CommandError):
            ReadRepository(uow)
        with self.assertRaises(CommandError):
            WriteRepository(self.context(uow))


if __name__ == "__main__":
    unittest.main()
