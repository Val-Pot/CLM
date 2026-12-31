"""Contract checks for the remote same-Project onboarding/ACL smoke scenario."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "mcp_same_project_acl_e2e.py"


class SameProjectAclSmokeContractTests(unittest.TestCase):
    def test_scenario_is_valid_python_and_uses_the_public_onboarding_boundaries(self):
        source = SCRIPT.read_text(encoding="utf-8")
        ast.parse(source)
        required = (
            '"/registration/project"',
            '"/onboarding/claim"',
            '/invitations',
            '/join-requests?status=PENDING',
            '/join-requests/{request_id}/decision',
            '/contribution-types',
            'expected={403}',
            'expected={409}',
            '"target_role_code": "CONTRIBUTOR"',
        )
        for fragment in required:
            with self.subTest(fragment=fragment):
                self.assertIn(fragment, source)

    def test_scenario_does_not_use_database_or_shell_access(self):
        source = SCRIPT.read_text(encoding="utf-8").lower()
        for forbidden in ("sqlite3", "subprocess", "ssh ", "docker exec", "clm_database_path"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
