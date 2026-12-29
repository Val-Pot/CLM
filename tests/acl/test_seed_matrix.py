import copy
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/acl"))

from validate_seed_matrix import parse_matrix, parse_catalog, read_inputs, read_manifest, read_manifest_schema, read_acl_extension, validate, validate_manifest


class ACLSeedMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix, cls.catalog, cls.test_spec = read_inputs(ROOT)
        cls.rows = parse_matrix(cls.matrix)
        cls.catalog_codes = parse_catalog(cls.catalog)
        cls.by_code = {row["code"]: row for row in cls.rows}
        cls.manifest = read_manifest(ROOT)
        cls.manifest_schema = read_manifest_schema(ROOT)
        cls.extension = read_acl_extension(ROOT)

    def test_complete_design_validation(self):
        errors, report = validate(ROOT)
        self.assertEqual(errors, [], report)

    def test_exact_catalog_coverage(self):
        self.assertEqual(len(self.catalog_codes), 58)
        self.assertEqual(len(set(self.catalog_codes)), 58)
        self.assertEqual(set(self.catalog_codes), set(self.by_code))

    def test_pm_has_only_project_view_as_base_grant(self):
        grants = {
            row["code"] for row in self.rows
            if row["role_2"] in {"AUTO", "OWN"}
        }
        self.assertEqual(grants, {"project.view"})

    def test_consultant_has_no_base_grants(self):
        self.assertFalse(any(row["role_7"] in {"AUTO", "OWN"} for row in self.rows))

    def test_platform_operator_has_no_business_grants(self):
        self.assertTrue(all(row["role_8"] == "—" for row in self.rows))

    def test_workspace_and_project_scope_are_not_crossed(self):
        for row in self.rows:
            if row["scope"] == "PROJECT":
                self.assertEqual(row["role_0"], "—", row["code"])
            if row["scope"] == "WORKSPACE":
                for i in range(1, 8):
                    self.assertEqual(row[f"role_{i}"], "—", row["code"])

    def test_only_audit_view_uses_both_scope(self):
        both = {row["code"] for row in self.rows if row["scope"] == "BOTH"}
        self.assertEqual(both, {"audit.view"})

    def test_elevated_permissions_are_explicit_only(self):
        elevated = {"audit.view", "ledger.adjust", "delegation.manage", "project.restore", "project.export"}
        for code in elevated:
            row = self.by_code[code]
            for i in range(8):
                self.assertNotIn(row[f"role_{i}"], {"AUTO", "OWN"}, code)

    def test_founder_does_not_inherit_contributor_own_grants(self):
        self.assertFalse(any(row["role_1"] == "OWN" for row in self.rows))

    def test_contributor_evidence_view_is_own(self):
        self.assertEqual(self.by_code["evidence.view"]["role_4"], "OWN")

    def test_observer_work_log_project_read_is_explicit(self):
        self.assertEqual(self.by_code["work_log.view_project"]["role_6"], "EXPLICIT")

    def test_conditional_project_wide_reads_are_explicit(self):
        expected = {
            "contribution_input.view_project": (5, 6),
            "measurement.view": (5, 6),
            "ledger.view_project": (5, 6),
            "project.decision.view": (4, 5, 6),
            "governance.decision.view": (4, 5, 6),
        }
        for code, role_indices in expected.items():
            for role_index in role_indices:
                self.assertEqual(self.by_code[code][f"role_{role_index}"], "EXPLICIT", code)

    def test_authorization_test_spec_has_93_cases(self):
        import re
        ids = set(re.findall(r"ACL-SEED-(\d{3})", self.test_spec))
        self.assertEqual(ids, {f"{i:03d}" for i in range(1, 94)})

    def test_manifest_covers_exact_permission_catalog(self):
        manifest_codes = [item["code"] for item in self.manifest["permissions"]]
        self.assertEqual(len(manifest_codes), 58)
        self.assertEqual(len(set(manifest_codes)), 58)
        self.assertEqual(set(manifest_codes), set(self.catalog_codes))

    def test_manifest_does_not_enable_seed_generation(self):
        self.assertEqual(self.manifest["manifest_status"], "candidate")
        self.assertIs(self.manifest["effective_seed_generation"], False)

    def test_manifest_preserves_exact_founder_approved_grant_register(self):
        approved = self.manifest["approval_policy"]["approved_grants"]
        self.assertEqual(len(approved), 46)
        self.assertIn({
            "permission_code": "evidence.view",
            "role_code": "CONTRIBUTOR",
            "grant_type": "OWN",
            "decision": "CON-01",
        }, approved)
        self.assertIn({
            "permission_code": "contribution_input.create_own",
            "role_code": "CONTRIBUTOR",
            "grant_type": "OWN",
            "decision": "FOUNDER-ACL-APPROVAL-2026-12-26",
        }, approved)
        self.assertIn({
            "permission_code": "shared_result_allocation.manage",
            "role_code": "FOUNDER",
            "grant_type": "EXPLICIT",
            "decision": "FOUNDER-ACL-APPROVAL-2026-12-29",
        }, approved)
        onboarding_codes = {"project.view", "project.participant.manage", "project.role.assign"}
        self.assertTrue(all(
            row["decision"] == (
                "FOUNDER-ONBOARDING-ACL-APPROVAL-2026-12-21"
                if row["permission_code"] in onboarding_codes
                else ("FOUNDER-ACL-APPROVAL-2026-12-22" if row["permission_code"].startswith("project.process_profile.") else "FOUNDER-ACL-APPROVAL-2026-12-21")
            )
            for row in approved
            if row["permission_code"] not in {"evidence.view", "contribution_input.create_own", "shared_result_allocation.manage"}
        ))

    def test_project_onboarding_grants_are_approved_for_founder_and_project_admin(self):
        expected = {
            (permission, role, "AUTO")
            for permission in ("project.view", "project.participant.manage", "project.role.assign")
            for role in ("FOUNDER", "PROJECT_ADMIN")
        }
        actual = {
            (row["permission_code"], row["role_code"], row["grant_type"])
            for row in self.manifest["approval_policy"]["approved_grants"]
        }
        self.assertTrue(expected.issubset(actual))

    def test_manifest_role_assignment_allowlists(self):
        self.assertEqual(self.manifest["role_assignment_allowlists"]["FOUNDER"], [
            "PROJECT_MANAGER", "PROJECT_ADMIN", "CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT"
        ])
        self.assertEqual(self.manifest["role_assignment_allowlists"]["PROJECT_MANAGER"], [
            "CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT"
        ])
        self.assertEqual(self.manifest["role_assignment_allowlists"]["PROJECT_ADMIN"], [
            "PROJECT_MANAGER", "CONTRIBUTOR", "REVIEWER", "OBSERVER", "CONSULTANT"
        ])
        self.assertNotIn("FOUNDER", self.manifest["role_assignment_allowlists"]["FOUNDER"])
        self.assertNotIn("PROJECT_ADMIN", self.manifest["role_assignment_allowlists"]["PROJECT_ADMIN"])

    def test_manifest_delegation_is_single_permission_allowlist(self):
        self.assertEqual(self.manifest["delegation"]["transferable_permission_codes"], [
            "contribution_input.create_for_other"
        ])

    def test_manifest_matches_matrix_and_approved_constraints(self):
        self.assertEqual(validate_manifest(self.manifest, self.rows, self.catalog_codes, self.extension), [])
        reviewer = self.manifest["reviewer_assignment"]
        self.assertTrue(reviewer["same_project_required"])
        self.assertTrue(reviewer["active_reviewer_role_required"])
        self.assertTrue(reviewer["close_assignment_on_role_or_membership_loss"])
        self.assertFalse(reviewer["not_applicable_review_allowed"])
        self.assertTrue(reviewer["audit_event_required"])
        self.assertEqual(reviewer["lock_order"], ["PROJECT","CONTRIBUTION_INPUT","CONTRIBUTION_INPUT_VALUE","WORK_LOG","MEASUREMENT_RECORD","VERIFICATION_RECORD","ACCEPTANCE","CONTRIBUTION","CONTRIBUTION_VALUATION","LEDGER_ENTRY","WORK_LOG_CORRECTION","WORK_LOG_CORRECTION_REVIEWER_ASSIGNMENT","WORK_LOG_CORRECTION_REVIEW_ITEM","REVIEW_LOCK_REGISTRY","PROJECT_PARTICIPANT","PROJECT_ROLE_ASSIGNMENT"])
        self.assertTrue(reviewer["role_loss_closes_assignment_atomically"])
        self.assertTrue(reviewer["assignment_record_immutable_except_revocation"])
        self.assertTrue(reviewer["previous_item_decisions_preserved_on_reassignment"])
        self.assertTrue(reviewer["review_action_actor_must_match_assignment"])

    def test_manifest_references_local_json_schema(self):
        self.assertEqual(self.manifest["$schema"], "./acl-manifest.schema.json")
        self.assertEqual(self.manifest_schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertTrue(self.manifest_schema["properties"]["permissions"]["uniqueItems"])

    def test_manifest_pending_mapping_counts_are_separated(self):
        policy = self.manifest["approval_policy"]
        self.assertEqual(policy["pending_mapping_count"], 144)
        self.assertEqual(policy["candidate_base_seed_mapping_count"], 34)
        self.assertEqual(policy["candidate_explicit_mapping_count"], 110)

    def test_validator_rejects_seed_generation_enablement(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["effective_seed_generation"] = True
        errors = validate_manifest(manifest, self.rows, self.catalog_codes, self.extension)
        self.assertIn("Seed generation must remain disabled while grants are candidate", errors)

    def test_validator_rejects_manifest_promotion_without_approval(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["manifest_status"] = "approved"
        errors = validate_manifest(manifest, self.rows, self.catalog_codes, self.extension)
        self.assertIn("Manifest must remain candidate until all role grants are approved", errors)

    def test_validator_rejects_permission_scope_drift(self):
        manifest = copy.deepcopy(self.manifest)
        permission = next(x for x in manifest["permissions"] if x["code"] == "project.view")
        permission["scope"] = "WORKSPACE"
        errors = validate_manifest(manifest, self.rows, self.catalog_codes, self.extension)
        self.assertIn("project.view: manifest scope differs from role matrix", errors)

    def test_validator_rejects_delegation_allowlist_expansion(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["delegation"]["transferable_permission_codes"].append("ledger.adjust")
        errors = validate_manifest(manifest, self.rows, self.catalog_codes, self.extension)
        self.assertTrue(any("Delegation constraints differ" in error for error in errors))

    def test_validator_rejects_role_assignment_allowlist_expansion(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["role_assignment_allowlists"]["FOUNDER"].append("FOUNDER")
        errors = validate_manifest(manifest, self.rows, self.catalog_codes, self.extension)
        self.assertIn("Role assignment allowlists differ from approved FND-01 decision", errors)


if __name__ == "__main__":
    unittest.main()
