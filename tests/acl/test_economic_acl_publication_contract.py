"""Completeness and fail-closed checks for the economic ACL extension."""
import json
import unittest
from pathlib import Path

from tools.command_layer.acl_manifest import ManifestPermissionCatalog
from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.economic_acl import load_economic_acl_manifest
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver, RoleAssignment
from tools.command_layer.query import QueryAccessFacts, QueryAccessGuard
from tools.mcp_server.contract_business_server import (
    CONTRACT_QUERY_OPERATIONS,
    CONTRACT_TOOL_OPERATIONS,
)


ROOT = Path(__file__).resolve().parents[2]
MATRIX = ROOT / "config/acl/economic-application-candidate.v1.json"
ACL_MANIFEST = ROOT / "config/acl/acl-manifest.v1.json"
ACL_EXTENSION = ROOT / "config/acl/economic-application-acl-extension.v1.json"


def uid(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class EconomicAclPublicationContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.policy = json.loads(MATRIX.read_text(encoding="utf-8"))
        cls.base_manifest = json.loads(ACL_MANIFEST.read_text(encoding="utf-8"))
        cls.extension = json.loads(ACL_EXTENSION.read_text(encoding="utf-8"))
        cls.combined = load_economic_acl_manifest(ACL_MANIFEST, ACL_EXTENSION)
        cls.catalog = ManifestPermissionCatalog({
            item["code"]: item["scope"] for item in cls.combined["permissions"]
        })
        cls.resolver = ApprovedRolePermissionResolver(cls.combined)

    def test_production_allowlists_remain_empty(self):
        publication = self.policy["default_publication"]
        self.assertTrue(publication["deny_by_default"])
        self.assertEqual(publication["command_allowlist"], [])
        self.assertEqual(publication["query_allowlist"], [])
        self.assertEqual(publication["mcp_tool_allowlist"], [])

    def test_every_contract_mcp_operation_has_command_or_query_acl(self):
        commands = set(self.policy["command_permissions"])
        # This policy also carries internal Command Layer queries that are not MCP tools.
        queries = set(self.policy["query_permissions"]).intersection(CONTRACT_QUERY_OPERATIONS)
        mapped = set(CONTRACT_TOOL_OPERATIONS.values())
        mapped_commands = mapped - CONTRACT_QUERY_OPERATIONS
        # Settlement cancellation is a distinct command, but intentionally
        # reuses the approved settlement.confirm ACL permission. Its Core
        # handler still applies the narrower Founder-only domain guard.
        permission_aliases = {"settlement.cancel": "settlement.confirm"}
        required_command_permissions = {
            permission_aliases.get(operation, operation)
            for operation in mapped_commands
        }
        self.assertEqual(
            required_command_permissions,
            required_command_permissions.intersection(commands),
        )
        self.assertEqual(mapped.intersection(CONTRACT_QUERY_OPERATIONS), queries)


    def test_project_repayment_policy_is_project_founder_scoped_not_agreement_party_scoped(self):
        rule = self.policy["command_permissions"]["project.repayment_policy.configure"]
        self.assertEqual(rule["permission_code"], "contract.repayment_policy.configure")
        self.assertEqual(rule["roles"], {"FOUNDER": "EXPLICIT"})
        self.assertIn(
            "does not require AgreementParty membership",
            self.policy["domain_guards"]["project_policy_configuration"],
        )

    def test_onboarding_lifecycle_uses_existing_approved_party_and_project_permissions(self):
        expected = {
            "onboarding.case.create": "agreement.create",
            "onboarding.candidate.link_user": "agreement.edit_draft",
            "onboarding.case.link_agreement": "agreement.edit_draft",
            "onboarding.case.submit_version": "agreement.edit_draft",
            "onboarding.case.activate": "agreement.version.publish",
            "onboarding.case.withdraw": "agreement.version.confirm",
            "onboarding.case.expire": "agreement.edit_draft",
            "onboarding.case.reject": "agreement.edit_draft",
            "onboarding.case.cancel": "agreement.edit_draft",
            "onboarding.case.request_termination": "agreement.version.confirm",
            "onboarding.case.confirm_termination": "agreement.version.confirm",
            "onboarding.case.closeout": "agreement.close",
        }
        for operation, permission_code in expected.items():
            with self.subTest(operation=operation):
                self.assertEqual(
                    self.policy["command_permissions"][operation]["permission_code"],
                    permission_code,
                )
        party_permissions = {
            "onboarding.case.withdraw",
            "onboarding.case.request_termination",
            "onboarding.case.confirm_termination",
        }
        for operation in party_permissions:
            self.assertEqual(
                set(self.policy["command_permissions"][operation]["roles"]),
                {"FOUNDER", "CONTRIBUTOR"},
            )
        self.assertEqual(
            set(self.policy["command_permissions"]["onboarding.case.closeout"]["roles"]),
            {"FOUNDER"},
        )

    def test_all_four_economic_queries_have_party_scoped_visibility(self):
        expected = {
            "contract.agreement.summary",
            "contract.work.list",
            "contract.compensation.summary",
            "contract.settlements.list",
            "contract.work.consult",
            "labor_compensation.summary",
        }
        self.assertEqual(set(self.policy["query_permissions"]), expected)
        for name, rule in self.policy["query_permissions"].items():
            expected_rule = (
                "ACTIVE_CONSULTANT_AND_EXACT_OBJECT_DELEGATION"
                if name == "contract.work.consult"
                else ("ACTIVE_PROJECT_MEMBER_AND_PARTICIPANT_SCOPED" if name == "labor_compensation.summary"
                      else "ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY")
            )
            self.assertEqual(rule["access_rule"], expected_rule)

    def test_role_requirements_are_founder_approved_but_mcp_publication_is_separate(self):
        self.assertEqual(self.policy["status"], "FOUNDER_APPROVED_REQUIREMENTS_RUNTIME_GATED")
        self.assertIn("Only exact approved permission/role/grant-type tuples are effective",
                      self.policy["approval_note"])
        self.assertEqual(self.policy["default_publication"]["command_allowlist"], [])
        self.assertEqual(self.policy["default_publication"]["query_allowlist"], [])
        self.assertEqual(self.policy["default_publication"]["mcp_tool_allowlist"], [])
        for operation, permission in self.policy["command_permissions"].items():
            self.assertTrue(permission["permission_code"], operation)
            self.assertTrue(permission["roles"], operation)
            self.assertTrue(set(permission["roles"]).issubset({
                "FOUNDER", "CONTRIBUTOR", "PROJECT_MANAGER", "REVIEWER", "OBSERVER", "CONSULTANT",
            }))

    def test_party_domain_guards_remain_independent_of_project_role(self):
        guards = self.policy["domain_guards"]
        self.assertIn("persisted AgreementParty", guards["agreement_party_role"])
        self.assertIn("does not itself make", guards["executor_mapping"])
        self.assertIn("independently confirm", guards["settlement_confirmation"])

    def test_all_economic_command_codes_are_in_combined_permission_catalog(self):
        for operation, policy in self.policy["command_permissions"].items():
            with self.subTest(operation=operation):
                self.catalog.require(policy["permission_code"], "PROJECT")

    def test_base_permission_catalog_remains_unchanged(self):
        self.assertEqual(self.base_manifest["manifest_version"], "1.0.0")
        self.assertEqual(len(self.base_manifest["permissions"]), 58)
        approval = self.base_manifest["approval_policy"]
        self.assertEqual(approval["pending_mapping_count"], 144)
        self.assertEqual(len(approval["approved_grants"]), 46)
        self.assertIn({
            "permission_code": "evidence.view",
            "role_code": "CONTRIBUTOR",
            "grant_type": "OWN",
            "decision": "CON-01",
        }, approval["approved_grants"])
        self.assertIn({
            "permission_code": "contribution_input.create_own",
            "role_code": "CONTRIBUTOR",
            "grant_type": "OWN",
            "decision": "FOUNDER-ACL-APPROVAL-2026-12-26",
        }, approval["approved_grants"])
        onboarding_codes = {"project.view", "project.participant.manage", "project.role.assign"}
        self.assertTrue(all(
            row["decision"] == (
                "FOUNDER-ACL-APPROVAL-2026-12-29"
                if row["permission_code"] == "shared_result_allocation.manage"
                else (
                    "FOUNDER-ONBOARDING-ACL-APPROVAL-2026-12-21"
                    if row["permission_code"] in onboarding_codes
                    else ("FOUNDER-ACL-APPROVAL-2026-12-22" if row["permission_code"].startswith("project.process_profile.") else "FOUNDER-ACL-APPROVAL-2026-12-21")
                )
            )
            for row in approval["approved_grants"]
            if row["permission_code"] not in {"evidence.view", "contribution_input.create_own"}
        ))

    def test_extension_contains_only_candidate_rows_and_no_effective_grants(self):
        self.assertEqual(self.extension["status"], "CANDIDATE_NOT_APPROVED")
        self.assertIs(self.extension["effective_authorization"], False)
        self.assertEqual(self.extension["parent_manifest_version"], "1.0.0")
        self.assertEqual(len(self.extension["permissions"]), 37)
        candidate_count = 0
        for item in self.extension["permissions"]:
            self.assertEqual(item["scope"], "PROJECT")
            for grant in item["role_grants"].values():
                self.assertEqual(grant["approval_status"], "candidate")
                candidate_count += 1
        self.assertEqual(candidate_count, 44)

    def test_only_exact_approved_role_grants_authorize_economic_commands(self):
        actor_id = uid(1)
        project_id = uid(2)
        workspace_id = uid(3)
        participant_id = uid(4)
        actor = ActorContext(actor_id)
        approved = {
            (row["permission_code"], row["role_code"], row["grant_type"])
            for row in self.base_manifest["approval_policy"]["approved_grants"]
        }
        for operation, policy in self.policy["command_permissions"].items():
            for role in policy["roles"]:
                result = self.resolver.resolve(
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
                expected = (policy["permission_code"], role, policy["roles"][role]) in approved
                if expected:
                    self.assertIsNotNone(result, operation + ":" + role)
                else:
                    self.assertIsNone(result, operation + ":" + role)

    def test_shared_result_allocation_management_is_approved_for_founder_only(self):
        permission = next(
            item for item in self.combined["permissions"]
            if item["code"] == "shared_result_allocation.manage"
        )
        self.assertEqual(permission["scope"], "PROJECT")
        self.assertEqual(set(permission["role_grants"]), {"FOUNDER"})
        self.assertEqual(permission["role_grants"]["FOUNDER"]["grant_type"], "EXPLICIT")
        self.assertEqual(permission["role_grants"]["FOUNDER"]["approval_status"], "approved")
        # The source extension remains candidate-only; effective approval is
        # supplied by the exact canonical register tuple, not by editing it.
        source_permission = next(
            item for item in self.extension["permissions"]
            if item["code"] == "shared_result_allocation.manage"
        )
        self.assertEqual(source_permission["role_grants"]["FOUNDER"]["approval_status"], "candidate")

        actor_id, project_id = uid(610), uid(611)
        def resolve(role):
            return self.resolver.resolve(
                actor=ActorContext(actor_id),
                project_id=project_id,
                workspace_id=uid(612),
                participant_id=uid(613),
                participant_user_id=actor_id,
                participant_project_id=project_id,
                user_active=True,
                participant_active=True,
                workspace_member_active=True,
                permission_code="shared_result_allocation.manage",
                assignments=[RoleAssignment(
                    role_code=role,
                    scope_type="PROJECT",
                    scope_id=project_id,
                    valid_from="2026-01-01T00:00:00Z",
                )],
                now="2026-12-29T00:00:00Z",
            )
        self.assertIsNotNone(resolve("FOUNDER"))
        self.assertIsNone(resolve("CONTRIBUTOR"))
        self.assertIsNone(resolve("REVIEWER"))

    def test_query_access_guard_rejects_inactive_or_cross_project_membership(self):
        actor_id = uid(1)
        project_id = uid(2)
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
            QueryAccessFacts(True, True, uid(3), project_id, True),
            QueryAccessFacts(True, True, actor_id, uid(4), True),
            QueryAccessFacts(True, True, actor_id, project_id, False),
        ]
        for facts in denied_facts:
            with self.subTest(facts=facts):
                with self.assertRaises(CommandError):
                    guard.require(actor, project_id, facts)

    def test_runtime_role_types_match_approval_register_for_each_command(self):
        registered = {item["code"]: item for item in self.combined["permissions"]}
        approved = {
            (row["permission_code"], row["role_code"], row["grant_type"])
            for row in self.base_manifest["approval_policy"]["approved_grants"]
        }
        for operation, policy in self.policy["command_permissions"].items():
            entry = registered[policy["permission_code"]]
            self.assertEqual(entry["scope"], "PROJECT", operation)
            for role, grant_type in policy["roles"].items():
                grant = entry["role_grants"][role]
                expected_status = "approved" if (policy["permission_code"], role, grant_type) in approved else "candidate"
                self.assertEqual(grant["approval_status"], expected_status, operation)
                self.assertEqual(grant["grant_type"], grant_type, operation)


if __name__ == "__main__":
    unittest.main()
