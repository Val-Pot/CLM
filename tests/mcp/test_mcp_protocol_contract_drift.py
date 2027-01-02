import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs/MCP_PROTOCOL_CONTRACT.md"
DRIFT_CHECKER = ROOT / "scripts/check_mcp_contract_drift.py"


def exact_mcp_pin(path: Path) -> str:
    pins = [
        line.strip().split("==", 1)[1]
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("mcp==")
    ]
    if len(pins) != 1:
        raise AssertionError(f"{path.name} must contain exactly one exact mcp pin")
    return pins[0]


class MCPProtocolContractDriftTests(unittest.TestCase):
    def test_server_and_client_manifests_share_exact_sdk_pin(self):
        server_pin = exact_mcp_pin(ROOT / "requirements-server-pilot.txt")
        client_pin = exact_mcp_pin(ROOT / "requirements-mcp-pilot.txt")
        self.assertEqual(server_pin, "2.4.1")
        self.assertEqual(client_pin, server_pin)

    def test_normative_contract_records_verified_sdk_pin_and_evidence(self):
        contract = CONTRACT.read_text(encoding="utf-8")
        self.assertIn("`mcp==2.4.1`", contract)
        self.assertIn("52983443808", contract)
        self.assertIn("initialize", contract)
        self.assertIn("tools/list", contract)

    def test_ppam_matching_and_ranking_are_exercised_only_by_fixed_ci_tools(self):
        contract = CONTRACT.read_text(encoding="utf-8")
        adapter = (ROOT / "tools/mcp_server/ppam_ci_server.py").read_text(encoding="utf-8")
        catalogue = __import__("json").loads(
            (ROOT / "docs/mcp_tool_catalog.v1.json").read_text(encoding="utf-8")
        )
        self.assertIn("`ppam.matching.run`", contract)
        self.assertIn("`ppam.ranking.run`", contract)
        self.assertIn("CI-only", contract)
        self.assertIn('name="ppam.matching.run"', adapter)
        self.assertIn('name="ppam.ranking.run"', adapter)
        self.assertIn('"matching/run"', adapter)
        self.assertIn('"ranking/run"', adapter)
        self.assertEqual(catalogue.get("policy", {}).get("production_mcp_allowlist"), [])

    def test_drift_checker_requires_contract_and_tests_for_runtime_changes(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("check_mcp_contract_drift", DRIFT_CHECKER)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        self.assertTrue(module.check({"tools/mcp_server/auth.py"}))
        self.assertTrue(module.check({
            "tools/mcp_server/auth.py",
            "docs/MCP_PROTOCOL_CONTRACT.md",
        }))
        self.assertEqual(module.check({
            "tools/mcp_server/auth.py",
            "docs/MCP_PROTOCOL_CONTRACT.md",
            "tests/mcp/test_mcp_protocol_contract_drift.py",
        }), [])
        self.assertEqual(module.check({"README.md"}), [])


if __name__ == "__main__":
    unittest.main()
