import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONTRACT = ROOT / "docs/MCP_SERVER_TRANSPORT_AND_APPLICATION_BOUNDARY_CONTRACT_2026-12-19.md"
ADAPTERS = ROOT / "tools/command_layer/adapters.py"


class MCPServerContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contract = CONTRACT.read_text(encoding="utf-8")
        cls.adapters = ADAPTERS.read_text(encoding="utf-8")

    def test_contract_selects_streamable_http_and_current_protocol_baseline(self):
        self.assertIn("Streamable HTTP over HTTPS", self.contract)
        self.assertIn("2026-07-28", self.contract)
        self.assertIn("legacy HTTP+SSE", self.contract)

    def test_transport_identity_is_not_clm_authorization(self):
        self.assertIn("The token's OAuth scopes authorize access to the MCP resource/protocol surface only", self.contract)
        self.assertIn("They do not replace CLM's command/query ACL", self.contract)
        self.assertIn("per-request", self.contract)

    def test_tools_are_fixed_named_operations_not_generic_dispatch(self):
        self.assertIn("one named MCP tool per registered application operation", self.contract)
        self.assertIn("Do not expose generic tools", self.contract)
        self.assertIn("At contract approval, the production MCP allow-list is **empty**", self.contract)

    def test_commands_and_queries_keep_separate_application_boundaries(self):
        self.assertIn("CommandEndpoint", self.contract)
        self.assertIn("QueryEndpoint", self.contract)
        self.assertIn("Query access is checked independently", self.contract)
        self.assertIn("one application command and one transaction", self.contract)

    def test_ci_adapter_fixture_is_not_claimed_as_production_mcp(self):
        self.assertIn("not an MCP protocol implementation", self.contract)
        self.assertIn("MCPAdapterFixture", self.adapters)
        self.assertIn("without MCP protocol implementation", self.adapters)

    def test_sensitive_grants_are_not_implicitly_approved(self):
        self.assertIn("delegation.manage", self.contract)
        self.assertIn("contribution_input.create_for_other", self.contract)
        self.assertIn("remain unapproved", self.contract)

    def test_security_and_production_gates_are_explicit(self):
        for required in (
            "401", "403", "issuer", "audience", "rate limit",
            "MySQL 8.4", "AuditEvent", "No tool invocation may receive a database connection",
        ):
            self.assertIn(required, self.contract)


if __name__ == "__main__":
    unittest.main()
