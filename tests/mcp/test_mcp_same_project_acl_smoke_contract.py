"""Contract checks for the remote same-Project onboarding/ACL smoke scenario."""
from __future__ import annotations

import ast
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "mcp_same_project_acl_e2e.py"
EMULATED_SCRIPT = ROOT / "scripts" / "mcp_same_project_acl_emulated_e2e.py"
WORKFLOW = ROOT / ".github" / "workflows" / "mcp-same-project-acl-e2e.yml"
CORE_LOGIN = ROOT / "tools" / "mcp_server" / "core_auth_login.py"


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


    def test_ci_uses_core_emulator_and_does_not_require_preissued_token_secrets(self):
        workflow = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("scripts/mcp_same_project_acl_emulated_e2e.py", workflow)
        self.assertNotIn("secrets.CLM_TEST_", workflow)
        source = EMULATED_SCRIPT.read_text(encoding="utf-8")
        ast.parse(source)
        self.assertIn("MockCoreAuthTransport", source)
        self.assertIn("MockCoreAuthAdapter", source)
        self.assertIn('"/auth/core/login"', source)
        self.assertNotIn("CLM_TEST_FOUNDER_TOKEN", source)
        self.assertNotIn("CLM_TEST_CONTRIBUTOR_TOKEN", source)

    def test_onboarding_scope_is_issued_by_clm_after_core_identity_verification(self):
        source = CORE_LOGIN.read_text(encoding="utf-8")
        self.assertIn('"clm:onboarding"', source)
        self.assertIn("self.identity_resolver.resolve(identity)", source)
        self.assertIn("CoreAuthLoginASGI", source)
        self.assertIn("Founder approval remains", source)


if __name__ == "__main__":
    unittest.main()
