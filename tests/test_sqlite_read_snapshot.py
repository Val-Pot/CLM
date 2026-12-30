from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.sqlite_adapters import SQLiteReadOnlySession


class SQLiteReadOnlySnapshotTests(unittest.TestCase):
    def test_multiple_reads_share_one_wal_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "snapshot.sqlite"
            writer = sqlite3.connect(database)
            writer.execute("PRAGMA journal_mode=WAL")
            writer.execute("CREATE TABLE contract_terms (id INTEGER PRIMARY KEY, rule_count INTEGER NOT NULL)")
            writer.execute("INSERT INTO contract_terms(id, rule_count) VALUES (1, 0)")
            writer.commit()

            reader = SQLiteReadOnlySession.open(database)
            try:
                first = reader.fetch_one("SELECT rule_count FROM contract_terms WHERE id=1")
                self.assertEqual(first[0], 0)

                writer.execute("UPDATE contract_terms SET rule_count=1 WHERE id=1")
                writer.commit()

                # A later SELECT in the same logical read must not observe a
                # different state from the first SELECT used for the summary.
                second = reader.fetch_one("SELECT rule_count FROM contract_terms WHERE id=1")
                self.assertEqual(second[0], 0)
            finally:
                reader.close()

            fresh_reader = SQLiteReadOnlySession.open(database)
            try:
                current = fresh_reader.fetch_one("SELECT rule_count FROM contract_terms WHERE id=1")
                self.assertEqual(current[0], 1)
            finally:
                fresh_reader.close()
                writer.close()


if __name__ == "__main__":
    unittest.main()
