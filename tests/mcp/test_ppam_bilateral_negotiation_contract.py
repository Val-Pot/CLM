from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
ADAPTER = ROOT / "tools" / "mcp_server" / "ppam_ci_server.py"
CONTRACT = ROOT / "docs" / "MCP_PROTOCOL_CONTRACT.md"


class PPAMBilateralNegotiationContractTests(unittest.TestCase):
    def test_counterproposal_is_exposed_only_by_the_ci_adapter(self):
        source = ADAPTER.read_text(encoding="utf-8")
        self.assertIn('name="ppam.negotiation.counterpropose"', source)
        self.assertIn('"negotiations/counterpropose"', source)
        self.assertIn('"ppam.negotiation.counterpropose"', source)

    def test_bridge_e2e_runs_counterproposal_path(self):
        source = (ROOT / "tests" / "review" / "check_bridge.py").read_text(encoding="utf-8")
        self.assertIn("client.run(include_counterproposal=True)", source)

    def test_contract_keeps_counterproposal_out_of_production_allowlist(self):
        source = CONTRACT.read_text(encoding="utf-8")
        self.assertIn("PPAM bilateral negotiation E2E (CI-only)", source)
        normalized = " ".join(source.split())
        self.assertIn("not part of the production tool catalogue or production allow-list", normalized)
        self.assertIn("superseded proposal revision cannot be accepted", source)


if __name__ == "__main__":
    unittest.main()
