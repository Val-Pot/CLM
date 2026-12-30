"""Guard the architecture inventory against repository evidence and scope drift."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "docs" / "clm_application_architecture_inventory.json"


class ApplicationArchitectureInventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))

    def test_inventory_is_explicitly_blocked_for_production_integration(self):
        self.assertEqual(
            self.inventory["overall_status"],
            "BLOCKED_FOR_PRODUCTION_INTEGRATION",
        )
        self.assertEqual(self.inventory["production_mcp_allowlist"], [])

    def test_all_evidence_paths_exist_and_all_gaps_are_explicit(self):
        self.assertTrue(self.inventory["components"])
        ids = set()
        for component in self.inventory["components"]:
            self.assertNotIn(component["id"], ids)
            ids.add(component["id"])
            self.assertTrue(component["status"], component["id"])
            self.assertTrue(component["gaps"], component["id"])
            for relative_path in component["evidence"]:
                self.assertTrue(
                    (ROOT / relative_path).is_file(),
                    (component["id"], relative_path),
                )

    def test_ci_operation_counts_match_authoritative_inventory(self):
        operation_inventory = json.loads(
            (ROOT / self.inventory["ci_application_operations"]["inventory"]).read_text(
                encoding="utf-8"
            )
        )
        commands = sum(
            len(surface["commands"])
            for surface in operation_inventory["application_surfaces"]
        )
        queries = sum(
            len(surface["queries"])
            for surface in operation_inventory["application_surfaces"]
        )
        self.assertEqual(commands, self.inventory["ci_application_operations"]["commands"])
        self.assertEqual(queries, self.inventory["ci_application_operations"]["queries"])
        self.assertEqual(commands + queries, self.inventory["ci_application_operations"]["total"])
        self.assertEqual(operation_inventory["production_mcp"]["allowlist"], [])

    def test_required_order_keeps_frontends_and_channels_downstream_of_core(self):
        order = self.inventory["required_order"]
        self.assertLess(order.index("complete_sqlite_domain_repository_bundle"), order.index("migrate_remaining_vertical_slices_to_domain_ports"))
        self.assertLess(order.index("migrate_remaining_vertical_slices_to_domain_ports"), order.index("web_and_mcp_and_messaging_adapters"))
        self.assertLess(order.index("web_and_mcp_and_messaging_adapters"), order.index("frontends"))

    def test_repository_ports_and_runtime_contract_record_partial_adoption(self):
        components = {item["id"]: item for item in self.inventory["components"]}
        ports = components["domain_repository_ports"]
        runtime = components["runtime_composition_contract"]
        self.assertEqual(ports["status"], "SQLITE_DOMAIN_BUNDLE_EXTENDED_WITH_PPAM_AND_PROJECT_ACCESS_PORTS_REMAINING_HANDLER_MIGRATION")
        self.assertEqual(runtime["status"], "EXPLICIT_NEUTRAL_CONTRACT_WITH_DOMAIN_BUNDLE_WIRING_CI_TESTED")
        self.assertIn("migrate remaining SQL-backed", " ".join(ports["gaps"]))
        self.assertNotIn("AuthorizationRepository", " ".join(ports["gaps"]))
        self.assertIn("Authorization", ports["note"])
        self.assertIn("fail closed", ports["note"])
        self.assertTrue((ROOT / "tools/command_layer/sqlite_domain_repositories.py").is_file())
        self.assertTrue((ROOT / "tests/sqlite_domain_repository_adapter_contract_test.py").is_file())
        self.assertTrue((ROOT / "tests/sqlite_lifecycle_repository_adapter_contract_test.py").is_file())
        for module in ("contribution_review.py", "contribution_recognition.py", "ledger_posting.py"):
            source = (ROOT / "tools/command_layer" / module).read_text(encoding="utf-8")
            self.assertNotIn(".execute(", source, module)
        self.assertTrue((ROOT / "tools/command_layer/domain_ports.py").is_file())
        self.assertTrue((ROOT / "tools/command_layer/runtime.py").is_file())
        self.assertTrue((ROOT / "docs/CLM_DOMAIN_REPOSITORY_PORTS_AND_RUNTIME_COMPOSITION_2026-12-20.md").is_file())

    def test_missing_channel_and_frontend_implementations_are_not_misreported_as_present(self):
        components = {item["id"]: item for item in self.inventory["components"]}
        self.assertEqual(components["whatsapp_telegram_sms"]["status"], "NOT_IMPLEMENTED")
        self.assertEqual(
            components["frontend"]["status"],
            "NOT_IMPLEMENTED_IN_CURRENT_SOURCE_TREE",
        )
        self.assertEqual(components["notification_outbox"]["status"], "NOT_IMPLEMENTED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
