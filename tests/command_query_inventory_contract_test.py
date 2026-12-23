import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INVENTORY_PATH = ROOT / "config" / "command_query_implementation_inventory.v1.json"


class CommandQueryInventoryContractTests(unittest.TestCase):
    def test_inventory_is_valid_and_ids_are_unique(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertEqual(inventory["schema_version"], "1.0")
        self.assertEqual(inventory["status"], "PARTIAL_RECONCILIATION")
        entries = inventory["entries"]
        ids = [entry["id"] for entry in entries]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertGreaterEqual(len(entries), 20)

    def test_every_inventory_source_exists_and_implemented_symbols_are_present(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        for entry in inventory["entries"]:
            with self.subTest(entry=entry["id"]):
                source = ROOT / entry["source"]
                self.assertTrue(source.is_file(), entry["source"])
                if entry["status"] == "implemented_ci_reference":
                    self.assertIn(entry["symbol"], source.read_text(encoding="utf-8"))

    def test_inventory_does_not_promote_policy_or_test_fixtures_to_production(self):
        inventory = json.loads(INVENTORY_PATH.read_text(encoding="utf-8"))
        self.assertIn("not a production API", inventory["scope"])
        self.assertIn("not a production MCP allow-list", inventory["scope"])
        self.assertTrue(any("no single application composition module" in x
                            for x in inventory["global_findings"]))
        self.assertTrue(any(entry["status"] == "read_policy_gap"
                            for entry in inventory["entries"]))
        self.assertTrue(any(entry["status"] == "not_implemented_policy_gate"
                            for entry in inventory["entries"]))


if __name__ == "__main__":
    unittest.main()
