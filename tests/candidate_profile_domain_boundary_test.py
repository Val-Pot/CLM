import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class CandidateProfileArchitectureBoundaryTests(unittest.TestCase):
    def test_domain_module_contains_no_sqlite_persistence(self):
        domain = (ROOT / "tools/command_layer/candidate_profile.py").read_text(encoding="utf-8")
        adapter = (ROOT / "tools/command_layer/sqlite_candidate_profile.py").read_text(encoding="utf-8")
        self.assertNotIn("import sqlite3", domain)
        self.assertNotIn("class SQLiteCandidateProfileRepository", domain)
        self.assertNotIn(".execute(", domain)
        self.assertNotIn("SELECT ", domain)
        self.assertIn("class SQLiteCandidateProfileRepository", adapter)
        self.assertIn(".execute(", adapter)
        self.assertIn("from .sqlite_candidate_profile import SQLiteCandidateProfileRepository", domain)


if __name__ == "__main__":
    unittest.main()
