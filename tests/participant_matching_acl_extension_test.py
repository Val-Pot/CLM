import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.acl.validate_participant_matching_acl import validate_extension


class ParticipantMatchingAclExtensionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "config/acl/participant-matching-acl-extension.v1.json"
        cls.extension = json.loads(path.read_text(encoding="utf-8"))

    def test_candidate_extension_is_structurally_consistent_and_inert(self):
        self.assertEqual(validate_extension(self.extension), [])

    def test_extension_cannot_enable_authorization_or_seed_generation(self):
        extension = copy.deepcopy(self.extension)
        extension["effective_authorization"] = True
        extension["approval_policy"]["seed_generation_enabled"] = True
        errors = validate_extension(extension)
        self.assertTrue(any("must not authorize" in item for item in errors))
        self.assertTrue(any("seed generation" in item for item in errors))

    def test_platform_operator_cannot_become_matching_catalog_admin(self):
        extension = copy.deepcopy(self.extension)
        extension["role_codes"]["platform_principals"].append("PLATFORM_OPERATOR")
        errors = validate_extension(extension)
        self.assertTrue(any("PLATFORM_OPERATOR" in item for item in errors))

    def test_platform_admin_cannot_be_declared_as_project_role(self):
        extension = copy.deepcopy(self.extension)
        extension["role_codes"]["project_roles"].append("CLM_ADMIN")
        errors = validate_extension(extension)
        self.assertTrue(any("project role inventory" in item for item in errors))

    def test_global_author_and_publisher_are_distinct_principals(self):
        extension = copy.deepcopy(self.extension)
        author = next(x for x in extension["permissions"] if x["code"] == "matching.catalog.author")
        publisher = next(x for x in extension["permissions"] if x["code"] == "matching.catalog.publish")
        author["platform_principal_grants"] = {"CLM_ADMIN": {"grant_type": "EXPLICIT", "approval_status": "candidate"}}
        errors = validate_extension(extension)
        self.assertTrue(any("platform principal grants differ" in item for item in errors))
        self.assertEqual(publisher["platform_principal_grants"].keys(), {"CLM_ADMIN"})

    def test_catalog_permissions_cannot_be_project_scoped(self):
        extension = copy.deepcopy(self.extension)
        row = next(x for x in extension["permissions"] if x["code"] == "matching.catalog.publish")
        row["scope"] = "PROJECT"
        errors = validate_extension(extension)
        self.assertTrue(any("invalid scope" in item for item in errors))

    def test_candidate_profile_delegation_is_object_scoped_and_narrow(self):
        extension = copy.deepcopy(self.extension)
        extension["delegation"]["transferable_permission_codes"].append("matching.session.manage")
        errors = validate_extension(extension)
        self.assertTrue(any("only candidate-profile and project property-definition management" in item for item in errors))

    def test_candidate_profile_delegation_cannot_widen_to_project_scope(self):
        extension = copy.deepcopy(self.extension)
        extension["delegation"]["object_scoped_delegation_permissions"]["matching.candidate_profile.manage"] = "PROJECT"
        errors = validate_extension(extension)
        self.assertTrue(any("scoped to one ProjectParticipant" in item for item in errors))

    def test_unapproved_grant_cannot_be_promoted(self):
        extension = copy.deepcopy(self.extension)
        row = next(x for x in extension["permissions"] if x["code"] == "matching.session.manage")
        row["role_grants"]["FOUNDER"]["approval_status"] = "approved"
        errors = validate_extension(extension)
        self.assertTrue(any("every grant must remain candidate" in item for item in errors))

    def test_platform_identity_cannot_inherit_workspace_or_project_roles(self):
        extension = copy.deepcopy(self.extension)
        extension["platform_identity"]["project_role_inheritance"] = True
        errors = validate_extension(extension)
        self.assertTrue(any("project_role_inheritance" in item for item in errors))


    def test_project_manager_grants_are_explicit_and_allowlisted(self):
        extension = copy.deepcopy(self.extension)
        expected = {
            "matching.candidate_profile.view_selection",
            "matching.candidate_source.view",
            "matching.requirement.manage",
            "matching.session.manage",
            "matching.session.view",
        }
        self.assertEqual(set(extension["project_manager_command_allowlist_additions"]), expected)
        for row in extension["permissions"]:
            if "PROJECT_MANAGER" in row["role_grants"]:
                self.assertEqual(row["role_grants"]["PROJECT_MANAGER"]["grant_type"], "EXPLICIT")

    def test_project_property_catalog_is_founder_or_project_delegate_only(self):
        extension = copy.deepcopy(self.extension)
        row = next(x for x in extension["permissions"] if x["code"] == "matching.property_definition.manage_project")
        self.assertEqual(row["role_grants"], {"FOUNDER": {"grant_type": "AUTO", "approval_status": "candidate"}})
        self.assertTrue(row["delegable"])
        self.assertIsNone(row.get("delegation_object_type"))
        self.assertIn("matching.property_definition.manage_project", extension["delegation"]["transferable_permission_codes"])
        self.assertEqual(extension["delegation"]["project_scoped_delegation_permissions"], ["matching.property_definition.manage_project"])
        self.assertNotIn("matching.property_definition.manage_project", extension["project_manager_command_allowlist_additions"])
        self.assertEqual(validate_extension(extension), [])

    def test_project_manager_does_not_inherit_project_property_catalog_authority(self):
        extension = copy.deepcopy(self.extension)
        row = next(x for x in extension["permissions"] if x["code"] == "matching.property_definition.manage_project")
        row["role_grants"]["PROJECT_MANAGER"] = {"grant_type": "EXPLICIT", "approval_status": "candidate"}
        self.assertTrue(any("project role grants differ" in item for item in validate_extension(extension)))

    def test_all_matching_permissions_are_unique_and_required(self):
        extension = copy.deepcopy(self.extension)
        extension["permissions"].pop()
        errors = validate_extension(extension)
        self.assertTrue(any("exact Matching codes once" in item for item in errors))


if __name__ == "__main__":
    unittest.main()
