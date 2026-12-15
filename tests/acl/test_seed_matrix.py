import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/acl"))

from validate_seed_matrix import parse_matrix, parse_catalog, read_inputs, validate


class ACLSeedMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix, cls.catalog, cls.test_spec = read_inputs(ROOT)
        cls.rows = parse_matrix(cls.matrix)
        cls.catalog_codes = parse_catalog(cls.catalog)
        cls.by_code = {row["code"]: row for row in cls.rows}

    def test_complete_design_validation(self):
        errors, report = validate(ROOT)
        self.assertEqual(errors, [], report)

    def test_exact_catalog_coverage(self):
        self.assertEqual(len(self.catalog_codes), 57)
        self.assertEqual(len(set(self.catalog_codes)), 57)
        self.assertEqual(set(self.catalog_codes), set(self.by_code))

    def test_pm_has_only_project_view_as_base_grant(self):
        grants = {
            row["code"] for row in self.rows
            if row["role_2"] in {"AUTO", "OWN"}
        }
        self.assertEqual(grants, {"project.view"})

    def test_consultant_has_no_base_grants(self):
        self.assertFalse(any(row["role_6"] in {"AUTO", "OWN"} for row in self.rows))

    def test_platform_operator_has_no_business_grants(self):
        self.assertTrue(all(row["role_7"] == "—" for row in self.rows))

    def test_workspace_and_project_scope_are_not_crossed(self):
        for row in self.rows:
            if row["scope"] == "PROJECT":
                self.assertEqual(row["role_0"], "—", row["code"])
            if row["scope"] == "WORKSPACE":
                for i in range(1, 7):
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

    def test_contributor_evidence_view_is_own(self):\n        self.assertEqual(self.by_code["evidence.view"]["role_3"], "OWN")\n\n    def test_observer_work_log_project_read_is_explicit(self):
        self.assertEqual(self.by_code["work_log.view_project"]["role_5"], "EXPLICIT")

    def test_conditional_project_wide_reads_are_explicit(self):
        expected = {
            "contribution_input.view_project": (4, 5),
            "measurement.view": (4, 5),
            "ledger.view_project": (4, 5),
            "project.decision.view": (3, 4, 5),
            "governance.decision.view": (3, 4, 5),
        }
        for code, role_indices in expected.items():
            for role_index in role_indices:
                self.assertEqual(self.by_code[code][f"role_{role_index}"], "EXPLICIT", code)

    def test_authorization_test_spec_has_88_cases(self):
        import re
        ids = set(re.findall(r"ACL-SEED-(\d{3})", self.test_spec))
        self.assertEqual(ids, {f"{i:03d}" for i in range(1, 89)})


if __name__ == "__main__":
    unittest.main()
