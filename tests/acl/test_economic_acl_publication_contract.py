"""Completeness and fail-closed checks for the candidate economic ACL matrix."""
import json
import unittest
from pathlib import Path

from tools.mcp_server.contract_business_server import (
    CONTRACT_QUERY_OPERATIONS,
    CONTRACT_TOOL_OPERATIONS,
)


ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "config/acl/economic-application-candidate.v1.json"


class EconomicAclPublicationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads(MATRIX.read_text(encoding="utf-8"))

    def test_production_allowlists_remain_empty(self):
        publication = self.policy["default_publication"]
        self.assertTrue(publication["deny_by_default"])
        self.assertEqual(publication["command_allowlist"], [])
        self.assertEqual(publication["query_allowlist"], [])
        self.assertEqual(publication["mcp_tool_allowlist"], [])

    def test_every_contract_mcp_operation_has_command_or_query_acl(self):
        commands = set(self.policy["command_permissions"])
        queries = set(self.policy["query_permissions"])
        mapped = set(CONTRACT_TOOL_OPERATIONS.values())
        self.assertEqual(mapped - CONTRACT_QUERY_OPERATIONS, mapped.intersection(commands))
        self.assertEqual(mapped.intersection(CONTRACT_QUERY_OPERATIONS), queries)
        self.assertTrue(mapped.issubset(commands | queries))

    def test_all_four_economic_queries_have_party_scoped_visibility(self):
        expected = {
            "contract.agreement.summary",
            "contract.work.list",
            "contract.compensation.summary",
            "contract.settlements.list",
        }
        self.assertEqual(set(self.policy["query_permissions"]), expected)
        for rule in self.policy["query_permissions"].values():
            self.assertEqual(
                rule["access_rule"],
                "ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY",
            )

    def test_candidate_role_grants_are_not_marked_approved(self):
        self.assertEqual(self.policy["status"], "CANDIDATE_NOT_APPROVED")
        self.assertIn("must not be copied into approved_grants",
                      self.policy["approval_note"])
        for operation, permission in self.policy["command_permissions"].items():
            self.assertTrue(permission["permission_code"], operation)
            self.assertTrue(permission["roles"], operation)
            self.assertTrue(set(permission["roles"]).issubset({
                "FOUNDER", "CONTRIBUTOR",
            }))

    def test_party_domain_guards_remain_independent_of_project_role(self):
        guards = self.policy["domain_guards"]
        self.assertIn("persisted AgreementParty", guards["agreement_party_role"])
        self.assertIn("does not itself make", guards["executor_mapping"])
        self.assertIn("independently confirm", guards["settlement_confirmation"])


if __name__ == "__main__":
    unittest.main()
