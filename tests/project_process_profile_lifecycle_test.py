from __future__ import annotations
import json
import sqlite3
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class ProjectProcessProfileLifecycleTests(unittest.TestCase):
    def test_acl_approved_grants_match_option_two(self):
        manifest=json.loads((ROOT/"config/acl/acl-manifest.v1.json").read_text(encoding="utf-8"))
        approved={(r["permission_code"],r["role_code"],r["grant_type"]) for r in manifest["approval_policy"]["approved_grants"]}
        view={("project.process_profile.view",r,"AUTO" if r=="FOUNDER" else "EXPLICIT") for r in
              ("FOUNDER","PROJECT_MANAGER","PROJECT_ADMIN","CONTRIBUTOR","REVIEWER","OBSERVER")}
        manage={("project.process_profile.manage","FOUNDER","AUTO"),
                ("project.process_profile.manage","PROJECT_MANAGER","EXPLICIT")}
        self.assertTrue(view | manage <= approved)

    def test_schema_enforces_immutable_versions_and_single_current_assignment(self):
        schema=(ROOT/"db/sqlite/schema.sql").read_text(encoding="utf-8")
        self.assertIn("profile_config_json TEXT NOT NULL DEFAULT '{}'",schema)
        self.assertIn("uq_contribution_input_profile_assignment_current",schema)
        self.assertIn("trg_project_process_profile_version_immutable_update",schema)
        self.assertIn("trg_contribution_input_profile_assignment_no_overlap_insert",schema)

    def test_project_manager_can_resolve_profile_management(self):
        source=(ROOT/"tools/command_layer/role_permissions.py").read_text(encoding="utf-8")
        self.assertIn('"project.process_profile.view"',source)
        self.assertIn('"project.process_profile.manage"',source)

    def test_profile_lifecycle_command_registry_names(self):
        source=(ROOT/"tools/command_layer/project_process_profile.py").read_text(encoding="utf-8")
        for name in ("project.process_profile.list","project.process_profile.create_version","project.process_profile.reassign"):
            self.assertIn(name,source)

if __name__=="__main__": unittest.main()
