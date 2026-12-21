"""Exhaustive ACL manifest -> resolver contract.

Every role/permission matrix cell is exercised against the production-neutral
resolver. Candidate mappings must remain inert; only exact approved manifest
entries may produce authorization facts.
"""
import json
import unittest
from pathlib import Path

from tools.command_layer.core import ActorContext
from tools.command_layer.role_permissions import (
    ApprovedRolePermissionResolver,
    RoleAssignment,
)

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = json.loads(
    (ROOT / "config/acl/acl-manifest.v1.json").read_text(encoding="utf-8")
)
NOW = "2026-12-21T12:00:00.000000Z"
VALID_FROM = "2026-12-01T00:00:00.000000Z"
USER = bytes.fromhex("01890f3e7c047cc398c4dc0c0c07398f")
PARTICIPANT = bytes.fromhex("01890f3e7c057cc398c4dc0c0c07398f")
PROJECT = bytes.fromhex("01890f3e7c067cc398c4dc0c0c07398f")
WORKSPACE = bytes.fromhex("01890f3e7c077cc398c4dc0c0c07398f")


class CompleteApprovedGrantResolutionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.resolver = ApprovedRolePermissionResolver(MANIFEST)
        base_codes = {item["code"] for item in MANIFEST["permissions"]}
        cls.approved = {
            (row["permission_code"], row["role_code"], row["grant_type"])
            for row in MANIFEST["approval_policy"]["approved_grants"]
            if row["permission_code"] in base_codes
        }
        cls.role_codes = (
            MANIFEST["role_codes"]["workspace_roles"]
            + MANIFEST["role_codes"]["project_roles"]
            + MANIFEST["role_codes"]["technical_principals"]
        )

    def resolve(self, role_code, permission_code):
        workspace_role = role_code == "WORKSPACE_ADMINISTRATOR"
        assignment = RoleAssignment(
            role_code,
            "WORKSPACE" if workspace_role else "PROJECT",
            WORKSPACE if workspace_role else PROJECT,
            VALID_FROM,
        )
        return self.resolver.resolve(
            actor=ActorContext(USER),
            project_id=PROJECT,
            workspace_id=WORKSPACE,
            participant_id=PARTICIPANT,
            participant_user_id=USER,
            participant_project_id=PROJECT,
            user_active=True,
            participant_active=True,
            workspace_member_active=True,
            permission_code=permission_code,
            assignments=(assignment,),
            now=NOW,
        )

    def test_every_manifest_role_permission_cell_matches_exact_approval_state(self):
        permissions = MANIFEST["permissions"]
        self.assertEqual(len(permissions), 58)
        checked = 0
        for permission in permissions:
            code = permission["code"]
            grants = permission.get("role_grants", {})
            for role_code in self.role_codes:
                grant = grants.get(role_code)
                if grant is None:
                    continue
                checked += 1
                expected = (
                    grant["grant_type"]
                    if grant["approval_status"] == "approved"
                    and (code, role_code, grant["grant_type"]) in self.approved
                    else None
                )
                with self.subTest(permission=code, role=role_code):
                    result = self.resolve(role_code, code)
                    self.assertEqual(
                        None if result is None else result.grant_type,
                        expected,
                    )
                    if expected == "OWN":
                        self.assertTrue(result.own_only)
                    elif expected is not None:
                        self.assertFalse(result.own_only)
        self.assertEqual(checked, 163)

    def test_approval_register_and_manifest_status_remain_fail_closed(self):
        self.assertEqual(MANIFEST["manifest_status"], "candidate")
        self.assertIs(MANIFEST["effective_seed_generation"], False)
        self.assertEqual(MANIFEST["approval_policy"]["pending_mapping_count"], 152)
        self.assertEqual(
            MANIFEST["approval_policy"]["candidate_base_seed_mapping_count"], 37,
        )
        self.assertEqual(
            MANIFEST["approval_policy"]["candidate_explicit_mapping_count"], 115,
        )
        self.assertEqual(
            self.approved,
            {
                ("agreement.close", "FOUNDER", "EXPLICIT"),
                ("agreement.contribution_rule.add", "FOUNDER", "EXPLICIT"),
                ("agreement.create", "FOUNDER", "AUTO"),
                ("agreement.create", "PROJECT_MANAGER", "EXPLICIT"),
                ("agreement.edit_draft", "FOUNDER", "AUTO"),
                ("agreement.edit_draft", "PROJECT_MANAGER", "EXPLICIT"),
                ("agreement.version.confirm", "CONTRIBUTOR", "EXPLICIT"),
                ("agreement.version.confirm", "FOUNDER", "EXPLICIT"),
                ("agreement.version.publish", "FOUNDER", "EXPLICIT"),
                ("compensation_obligation.create", "FOUNDER", "EXPLICIT"),
                ("contract.repayment_policy.configure", "FOUNDER", "EXPLICIT"),
                ("contract.work.accept", "FOUNDER", "EXPLICIT"),
                ("contract.work.consult", "CONSULTANT", "EXPLICIT"),
                ("contract.work.consultant.assign", "FOUNDER", "EXPLICIT"),
                ("contract.work.consultant.revoke", "FOUNDER", "EXPLICIT"),
                ("contract.work.recognize", "FOUNDER", "EXPLICIT"),
                ("contract.work.reviewer.assign", "FOUNDER", "EXPLICIT"),
                ("contract.work.reviewer.revoke", "FOUNDER", "EXPLICIT"),
                ("contract.work.verify", "FOUNDER", "EXPLICIT"),
                ("contract.work.verify", "REVIEWER", "EXPLICIT"),
                ("evidence.view", "CONTRIBUTOR", "OWN"),
                ("project_income.record", "FOUNDER", "EXPLICIT"),
                ("project.participant.manage", "FOUNDER", "AUTO"),
                ("project.participant.manage", "PROJECT_ADMIN", "AUTO"),
                ("project.role.assign", "FOUNDER", "AUTO"),
                ("project.role.assign", "PROJECT_ADMIN", "AUTO"),
                ("project.view", "FOUNDER", "AUTO"),
                ("project.view", "PROJECT_ADMIN", "AUTO"),
                ("repayment.allocate_and_settle", "FOUNDER", "EXPLICIT"),
                ("settlement.confirm", "CONTRIBUTOR", "EXPLICIT"),
                ("settlement.confirm", "FOUNDER", "EXPLICIT"),
                ("work_item.complete", "FOUNDER", "EXPLICIT"),
                ("work_item.complete", "PROJECT_MANAGER", "EXPLICIT"),
                ("work_item.create", "FOUNDER", "EXPLICIT"),
                ("work_item.create", "PROJECT_MANAGER", "EXPLICIT"),
                ("work_log.record", "CONTRIBUTOR", "EXPLICIT"),
            },
        )

    def test_project_manager_precedence_blocks_contributor_economic_grants(self):
        assignments = (
            RoleAssignment("PROJECT_MANAGER", "PROJECT", PROJECT, VALID_FROM),
            RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT, VALID_FROM),
        )
        def resolve_with_roles(permission_code):
            return self.resolver.resolve(
                actor=ActorContext(USER),
                project_id=PROJECT,
                workspace_id=WORKSPACE,
                participant_id=PARTICIPANT,
                participant_user_id=USER,
                participant_project_id=PROJECT,
                user_active=True,
                participant_active=True,
                workspace_member_active=True,
                permission_code=permission_code,
                assignments=assignments,
                now=NOW,
            )
        self.assertIsNone(resolve_with_roles("work_log.record"))
        self.assertIsNone(resolve_with_roles("settlement.confirm"))
        allowed = resolve_with_roles("agreement.create")
        self.assertIsNotNone(allowed)
        self.assertEqual(allowed.source_role_codes, ("PROJECT_MANAGER",))

    def test_elevated_permissions_are_denied_for_every_normative_role(self):
        elevated = (
            "audit.view",
            "ledger.adjust",
            "delegation.manage",
            "project.restore",
            "project.export",
        )
        for permission_code in elevated:
            for role_code in self.role_codes:
                with self.subTest(permission=permission_code, role=role_code):
                    self.assertIsNone(self.resolve(role_code, permission_code))

    def test_candidate_explicit_grants_are_not_materialized_as_authority(self):
        for permission in MANIFEST["permissions"]:
            for role_code, grant in permission.get("role_grants", {}).items():
                if grant["grant_type"] != "EXPLICIT" or grant["approval_status"] != "candidate":
                    continue
                with self.subTest(permission=permission["code"], role=role_code):
                    self.assertIsNone(self.resolve(role_code, permission["code"]))


if __name__ == "__main__":
    unittest.main()
