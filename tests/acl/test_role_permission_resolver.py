import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
from tools.command_layer.core import ActorContext, AuthorizationGuard, CommandError
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver, RoleAssignment


NOW = "2026-12-19T12:00:00.000000Z"
USER = bytes.fromhex("01890f3e7c047cc398c4dc0c0c07398f")
PARTICIPANT = bytes.fromhex("01890f3e7c057cc398c4dc0c0c07398f")
PROJECT = bytes.fromhex("01890f3e7c067cc398c4dc0c0c07398f")
WORKSPACE = bytes.fromhex("01890f3e7c077cc398c4dc0c0c07398f")


class ApprovedRolePermissionResolverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((ROOT / "config/acl/acl-manifest.v1.json").read_text())
        cls.resolver = ApprovedRolePermissionResolver(cls.manifest)

    def resolve(self, assignments, permission="evidence.view", **overrides):
        values = dict(
            actor=ActorContext(USER),
            project_id=PROJECT,
            workspace_id=WORKSPACE,
            participant_id=PARTICIPANT,
            participant_user_id=USER,
            participant_project_id=PROJECT,
            user_active=True,
            participant_active=True,
            workspace_member_active=True,
            permission_code=permission,
            assignments=assignments,
            now=NOW,
        )
        values.update(overrides)
        return self.resolver.resolve(**values)

    def test_approved_contributor_own_grant_resolves_to_authorization_facts(self):
        result = self.resolve([
            RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT,
                           "2026-12-01T00:00:00.000000Z")
        ])
        self.assertIsNotNone(result)
        self.assertEqual(result.grant_type, "OWN")
        self.assertTrue(result.own_only)
        self.assertEqual(result.source_role_codes, ("CONTRIBUTOR",))
        self.assertTrue(result.facts.direct_grant_valid)
        self.assertEqual(result.facts.grant_permission_code, "evidence.view")
        self.assertEqual(result.facts.grant_project_id, PROJECT)
        # The generic guard still requires the command's own-subject/object resolver.
        with self.assertRaises(CommandError) as denied:
            AuthorizationGuard().require(
                ActorContext(USER), PROJECT, "evidence.view", result.facts,
                own_subject_only=True,
            )
        self.assertEqual(denied.exception.code, "INVALID_REQUEST")

    def test_candidate_mapping_is_never_activated(self):
        assignment = RoleAssignment("FOUNDER", "PROJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment], "project.decision.create"))

    def test_founder_and_project_admin_receive_only_approved_onboarding_permissions(self):
        for role in ("FOUNDER", "PROJECT_ADMIN"):
            assignment = RoleAssignment(role, "PROJECT", PROJECT,
                                        "2026-12-01T00:00:00.000000Z")
            for permission in ("project.view", "project.participant.manage", "project.role.assign"):
                with self.subTest(role=role, permission=permission):
                    self.assertIsNotNone(self.resolve([assignment], permission))

    def test_project_admin_has_no_economic_or_operational_authority(self):
        assignment = RoleAssignment("PROJECT_ADMIN", "PROJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z")
        for permission in ("agreement.create", "work_item.create", "ledger.adjust",
                           "repayment.allocate_and_settle"):
            with self.subTest(permission=permission):
                self.assertIsNone(self.resolve([assignment], permission))

    def test_workspace_candidate_mapping_is_not_activated(self):
        assignment = RoleAssignment("WORKSPACE_ADMINISTRATOR", "WORKSPACE", WORKSPACE,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment], "workspace.view"))

    def test_wrong_project_assignment_is_ignored(self):
        assignment = RoleAssignment("CONTRIBUTOR", "PROJECT", b"x" * 16,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment]))

    def test_wrong_workspace_assignment_is_ignored(self):
        assignment = RoleAssignment("CONTRIBUTOR", "WORKSPACE", b"x" * 16,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment]))

    def test_assignment_not_yet_valid_is_ignored(self):
        assignment = RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT,
                                    "2026-12-20T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment]))

    def test_assignment_at_valid_to_is_expired(self):
        assignment = RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z",
                                    "2026-12-19T12:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment]))

    def test_inactive_user_or_project_participant_denies(self):
        assignment = RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z")
        for field in ("user_active", "participant_active"):
            with self.subTest(field=field):
                self.assertIsNone(self.resolve([assignment], **{field: False}))

    def test_project_role_does_not_require_workspace_membership(self):
        assignment = RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNotNone(self.resolve([assignment], workspace_member_active=False))

    def test_actor_or_participant_project_mismatch_denies(self):
        assignment = RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment], participant_user_id=b"x" * 16))
        self.assertIsNone(self.resolve([assignment], participant_project_id=b"x" * 16))

    def test_unknown_or_unapproved_permission_denies(self):
        assignment = RoleAssignment("CONTRIBUTOR", "PROJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment], "permission.not.in.catalog"))
        self.assertIsNone(self.resolve([assignment], "project.view"))

    def test_unknown_scope_type_denies(self):
        assignment = RoleAssignment("CONTRIBUTOR", "OBJECT", PROJECT,
                                    "2026-12-01T00:00:00.000000Z")
        self.assertIsNone(self.resolve([assignment]))

    def test_no_assignment_denies(self):
        self.assertIsNone(self.resolve([]))

    def test_project_manager_matching_allowlist_is_exact_and_candidate_grants_stay_inert(self):
        matching_permissions = (
            "matching.candidate_profile.view_selection",
            "matching.candidate_source.view",
            "matching.requirement.manage",
            "matching.session.manage",
            "matching.session.view",
        )
        # Simulate approved grants in an isolated manifest: the extension's
        # actual candidate mappings remain unapproved and are not activated.
        manifest = json.loads(json.dumps(self.manifest))
        for permission in matching_permissions:
            manifest["permissions"].append({
                "code": permission,
                "scope": "PROJECT",
                "role_grants": {
                    "PROJECT_MANAGER": {
                        "grant_type": "EXPLICIT",
                        "approval_status": "approved",
                    }
                },
            })
            manifest["approval_policy"]["approved_grants"].append({
                "permission_code": permission,
                "role_code": "PROJECT_MANAGER",
                "grant_type": "EXPLICIT",
                "decision": "TEST_ONLY",
            })
        resolver = ApprovedRolePermissionResolver(manifest)
        assignments = [
            RoleAssignment("PROJECT_MANAGER", "PROJECT", PROJECT,
                           "2026-12-01T00:00:00.000000Z"),
        ]
        for permission in matching_permissions:
            with self.subTest(permission=permission):
                result = resolver.resolve(
                    actor=ActorContext(USER), project_id=PROJECT,
                    workspace_id=WORKSPACE, participant_id=PARTICIPANT,
                    participant_user_id=USER, participant_project_id=PROJECT,
                    user_active=True, participant_active=True,
                    workspace_member_active=True, permission_code=permission,
                    assignments=assignments, now=NOW,
                )
                self.assertIsNotNone(result)
                self.assertEqual(result.source_role_codes, ("PROJECT_MANAGER",))
        self.assertIsNone(resolver.resolve(
            actor=ActorContext(USER), project_id=PROJECT,
            workspace_id=WORKSPACE, participant_id=PARTICIPANT,
            participant_user_id=USER, participant_project_id=PROJECT,
            user_active=True, participant_active=True,
            workspace_member_active=True,
            permission_code="matching.catalog.publish",
            assignments=assignments, now=NOW,
        ))
        # Even if a stale or over-broad manifest proposes a Project Manager
        # grant, the governance permission is Founder-only at runtime.
        governance_manifest = json.loads(json.dumps(manifest))
        governance_manifest["permissions"].append({
            "code": "matching.property_definition.manage_project",
            "scope": "PROJECT",
            "role_grants": {
                "PROJECT_MANAGER": {
                    "grant_type": "EXPLICIT",
                    "approval_status": "approved",
                }
            },
        })
        governance_manifest["approval_policy"]["approved_grants"].append({
            "permission_code": "matching.property_definition.manage_project",
            "role_code": "PROJECT_MANAGER",
            "grant_type": "EXPLICIT",
            "decision": "TEST_ONLY",
        })
        governance_resolver = ApprovedRolePermissionResolver(governance_manifest)
        self.assertIsNone(governance_resolver.resolve(
            actor=ActorContext(USER), project_id=PROJECT,
            workspace_id=WORKSPACE, participant_id=PARTICIPANT,
            participant_user_id=USER, participant_project_id=PROJECT,
            user_active=True, participant_active=True,
            workspace_member_active=True,
            permission_code="matching.property_definition.manage_project",
            assignments=assignments, now=NOW,
        ))

    def test_project_manager_precedence_still_blocks_unlisted_matching_command(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["permissions"].append({
            "code": "matching.catalog.publish",
            "scope": "PROJECT",
            "role_grants": {
                "FOUNDER": {
                    "grant_type": "EXPLICIT",
                    "approval_status": "approved",
                }
            },
        })
        manifest["approval_policy"]["approved_grants"].append({
            "permission_code": "matching.catalog.publish",
            "role_code": "FOUNDER",
            "grant_type": "EXPLICIT",
            "decision": "TEST_ONLY",
        })
        resolver = ApprovedRolePermissionResolver(manifest)
        result = resolver.resolve(
            actor=ActorContext(USER), project_id=PROJECT,
            workspace_id=WORKSPACE, participant_id=PARTICIPANT,
            participant_user_id=USER, participant_project_id=PROJECT,
            user_active=True, participant_active=True,
            workspace_member_active=True,
            permission_code="matching.catalog.publish",
            assignments=[
                RoleAssignment("PROJECT_MANAGER", "PROJECT", PROJECT,
                               "2026-12-01T00:00:00.000000Z"),
                RoleAssignment("FOUNDER", "PROJECT", PROJECT,
                               "2026-12-01T00:00:00.000000Z"),
            ],
            now=NOW,
        )
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()


class RolePermissionArchitectureBoundaryTests(unittest.TestCase):
    def test_domain_resolver_is_free_of_sqlite_reader(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        domain = (root / "tools/command_layer/role_permissions.py").read_text(encoding="utf-8")
        adapter = (root / "tools/command_layer/sqlite_role_assignment_reader.py").read_text(encoding="utf-8")
        self.assertNotIn("class SQLiteRoleAssignmentReader", domain)
        self.assertNotIn(".execute(", domain)
        self.assertIn("class SQLiteRoleAssignmentReader", adapter)
        self.assertIn(".execute(", adapter)
