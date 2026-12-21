"""Completeness and fail-closed checks for the candidate economic ACL matrix."""
import json
import unittest
from pathlib import Path

from tools.command_layer.acl_manifest import ManifestPermissionCatalog
from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver, RoleAssignment
from tools.command_layer.query import QueryAccessFacts, QueryAccessGuard
from tools.mcp_server.contract_business_server import (
    CONTRACT_QUERY_OPERATIONS,
    CONTRACT_TOOL_OPERATIONS,
)


ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "config/acl/economic-application-candidate.v1.json"
ACL_MANIFEST = ROOT / "config/acl/acl-manifest.v1.json"


class EconomicAclPublicationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads(MATRIX.read_text(encoding="utf-8"))
        cls.manifest = json.loads(ACL_MANIFEST.read_text(encoding="utf-8"))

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

    def test_every_command_permission_is_registered_in_authoritative_catalog(self):
        registered = {row["code"]: row for row in self.manifest["permissions"]}
        for operation, policy in self.policy["command_permissions"].items():
            code = policy["permission_code"]
            self.assertIn(code, registered, operation)
            self.assertEqual(registered[code]["scope"], "PROJECT")
            for role in policy["roles"]:
                self.assertEqual(
                    registered[code]["role_grants"][role]["approval_status"],
                    "candidate",
                )
                self.assertEqual(
                    registered[code]["role_grants"][role]["grant_type"],
                    permission["roles"][role],
                )

    def test_new_candidate_grants_do_not_authorize_any_economic_command(self):
        resolver = ApprovedRolePermissionResolver(self.manifest)
        actor_id = bytes.fromhex("01" * 16)
        project_id = bytes.fromhex("02" * 16)
        workspace_id = bytes.fromhex("03" * 16)
        participant_id = bytes.fromhex("04" * 16)
        actor = ActorContext(actor_id)
        for operation, policy in self.policy["command_permissions"].items():
            for role in policy["roles"]:
                result = resolver.resolve(
                    actor=actor,
                    project_id=project_id,
                    workspace_id=workspace_id,
                    participant_id=participant_id,
                    participant_user_id=actor_id,
                    participant_project_id=project_id,
                    user_active=True,
                    participant_active=True,
                    workspace_member_active=True,
                    permission_code=policy["permission_code"],
                    assignments=[RoleAssignment(
                        role_code=role,
                        scope_type="PROJECT",
                        scope_id=project_id,
                        valid_from="2026-01-01T00:00:00Z",
                    )],
                    now="2026-12-21T00:00:00Z",
                )
                self.assertIsNone(result, operation + ":" + role)

    def test_approved_grant_inventory_is_unchanged_and_candidate_count_is_explicit(self):
        approval = self.manifest["approval_policy"]
        self.assertEqual(approval["approved_grants"], [{
            "permission_code": "evidence.view",
            "role_code": "CONTRIBUTOR",
            "grant_type": "OWN",
            "decision": "CON-01",
        }])
        self.assertEqual(approval["candidate_economic_mapping_count"], 17)
        self.assertEqual(approval["pending_mapping_count"], 176)

    def test_query_access_guard_rejects_inactive_or_cross_project_membership(self):
        actor_id = bytes.fromhex("01" * 16)
        project_id = bytes.fromhex("02" * 16)
        actor = ActorContext(actor_id)
        guard = QueryAccessGuard()
        valid = QueryAccessFacts(
            user_active=True,
            participant_active=True,
            participant_user_id=actor_id,
            participant_project_id=project_id,
            query_allowed=True,
        )
        guard.require(actor, project_id, valid)
        denied_facts = [
            QueryAccessFacts(False, True, actor_id, project_id, True),
            QueryAccessFacts(True, False, actor_id, project_id, True),
            QueryAccessFacts(True, True, bytes.fromhex("03" * 16), project_id, True),
            QueryAccessFacts(True, True, actor_id, bytes.fromhex("04" * 16), True),
            QueryAccessFacts(True, True, actor_id, project_id, False),
        ]
        for facts in denied_facts:
            with self.subTest(facts=facts):
                with self.assertRaises(CommandError):
                    guard.require(actor, project_id, facts)

    def test_manifest_permission_catalog_accepts_every_economic_command_code(self):
        catalog = ManifestPermissionCatalog.from_path(ACL_MANIFEST)
        for operation, policy in self.policy["command_permissions"].items():
            with self.subTest(operation=operation):
                catalog.require(policy["permission_code"], "PROJECT")


if __name__ == "__main__":
    unittest.main()
