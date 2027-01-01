"""Review 7 regression tests for the bounded PPAM HTTP response budget."""
import unittest

from tools.mcp_server.ppam_internal_client import PPAMClientConfig


class PPAMClientResponseBudgetTests(unittest.TestCase):
    def test_default_response_budget_supports_large_rankings(self):
        config = PPAMClientConfig(
            "http://127.0.0.1:8765",
            "s" * 32,
            b"h" * 32,
        )
        self.assertEqual(config.max_response_bytes, 4_194_304)

    def test_explicit_stricter_response_budget_is_preserved(self):
        config = PPAMClientConfig(
            "http://127.0.0.1:8765",
            "s" * 32,
            b"h" * 32,
            max_response_bytes=1_048_576,
        )
        self.assertEqual(config.max_response_bytes, 1_048_576)


if __name__ == "__main__":
    unittest.main(verbosity=2)
