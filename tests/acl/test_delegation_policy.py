import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/command_layer"))

from tools.command_layer.core import CommandError
from tools.command_layer.delegation_policy import DelegationPolicy, DelegationRequest
from tools.command_layer.economic_acl import load_economic_acl_manifest

NOW = "2026-12-19T12:00:00.000000Z"
START = "2026-12-19T12:00:00.000000Z"
END = "2026-12-20T12:00:00.000000Z"
PROJECT = bytes.fromhex("018f0000000070008000000000000001")
USER_A = bytes.fromhex("018f0000000070008000000000000002")
USER_B = bytes.fromhex("018f0000000070008000000000000003")
OBJECT_A = bytes.fromhex("018f0000000070008000000000000004")
OBJECT_B = bytes.fromhex("018f0000000070008000000000000005")


class DelegationPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        manifest = load_economic_acl_manifest(
            ROOT / "config/acl/acl-manifest.v1.json",
            ROOT / "config/acl/economic-application-acl-extension.v1.json",
        )
        cls.policy = DelegationPolicy(manifest)

    def request(self, **changes):
        values = dict(
            delegator_user_id=USER_A,
            delegate_user_id=USER_B,
            permission_code="contribution_input.create_for_other",
            project_id=PROJECT,
            valid_from=START,
            valid_to=END,
            delegator_project_id=PROJECT,
            delegator_has_direct_permission=True,
        )
        values.update(changes)
        return DelegationRequest(**values)

    def assert_denied(self, request, code="FORBIDDEN"):
        with self.assertRaises(CommandError) as caught:
            self.policy.validate(request, now=NOW)
        self.assertEqual(caught.exception.code, code)

    def test_manifest_allows_only_explicit_narrow_delegation_permissions(self):
        self.assertEqual(
            self.policy._transferable,
            frozenset({"contribution_input.create_for_other"}),
        )

    def test_narrow_project_scoped_delegation_is_policy_eligible(self):
        result = self.policy.validate(self.request(), now=NOW)
        self.assertEqual(result.permission_code, "contribution_input.create_for_other")
        self.assertEqual(result.project_id, PROJECT)
        self.assertIsNone(result.object_id)

    def test_consultant_permission_requires_exact_work_item_scope(self):
        result = self.policy.validate(self.request(
            permission_code="contract.work.consult",
            requested_object_type="WORK_ITEM",
            requested_object_id=OBJECT_A,
        ), now=NOW)
        self.assertEqual(result.permission_code, "contract.work.consult")
        self.assertEqual(result.object_type, "WORK_ITEM")
        self.assertEqual(result.object_id, OBJECT_A)
        self.assert_denied(self.request(
            permission_code="contract.work.consult",
        ))
        self.assert_denied(self.request(
            permission_code="contract.work.consult",
            requested_object_type="CONTRIBUTION_INPUT",
            requested_object_id=OBJECT_A,
        ))

    def test_narrower_object_scope_is_allowed_from_project_scope(self):
        result = self.policy.validate(
            self.request(requested_object_type="CONTRIBUTION_INPUT",
                         requested_object_id=OBJECT_A),
            now=NOW,
        )
        self.assertEqual(result.object_type, "CONTRIBUTION_INPUT")
        self.assertEqual(result.object_id, OBJECT_A)

    def test_delegator_object_scope_cannot_be_widened_to_project(self):
        self.assert_denied(self.request(
            delegator_object_type="CONTRIBUTION_INPUT",
            delegator_object_id=OBJECT_A,
        ))

    def test_delegator_object_scope_cannot_be_changed_to_another_object(self):
        self.assert_denied(self.request(
            delegator_object_type="CONTRIBUTION_INPUT",
            delegator_object_id=OBJECT_A,
            requested_object_type="CONTRIBUTION_INPUT",
            requested_object_id=OBJECT_B,
        ))

    def test_delegator_object_scope_can_be_preserved_exactly(self):
        result = self.policy.validate(self.request(
            delegator_object_type="CONTRIBUTION_INPUT",
            delegator_object_id=OBJECT_A,
            requested_object_type="CONTRIBUTION_INPUT",
            requested_object_id=OBJECT_A,
        ), now=NOW)
        self.assertEqual(result.object_id, OBJECT_A)

    def test_unknown_or_non_transferable_permission_is_denied(self):
        self.assert_denied(self.request(permission_code="acceptance.decide"))
        self.assert_denied(self.request(permission_code="not.a.permission"))

    def test_self_delegation_is_denied(self):
        self.assert_denied(self.request(delegate_user_id=USER_A))

    def test_subdelegation_is_denied(self):
        self.assert_denied(self.request(authority_is_delegated=True))

    def test_delegator_must_hold_permission_directly(self):
        self.assert_denied(self.request(delegator_has_direct_permission=False))

    def test_cross_project_delegation_is_denied(self):
        self.assert_denied(self.request(delegator_project_id=OBJECT_A))

    def test_expired_and_invalid_intervals_are_denied(self):
        self.assert_denied(self.request(
            valid_from="2026-12-17T00:00:00.000000Z",
            valid_to="2026-12-18T00:00:00.000000Z",
        ))
        self.assert_denied(self.request(valid_from=END, valid_to=START), "INVALID_REQUEST")

    def test_validity_is_checked_again_on_each_use(self):
        decision = self.policy.validate(self.request(), now=NOW)
        self.assertTrue(self.policy.is_active_on_use(decision, now=NOW))
        self.assertFalse(self.policy.is_active_on_use(
            decision, now="2026-12-20T12:00:00.000000Z"
        ))

    def test_incomplete_object_scope_is_rejected(self):
        self.assert_denied(self.request(
            requested_object_type="CONTRIBUTION_INPUT"
        ), "INVALID_REQUEST")


if __name__ == "__main__":
    unittest.main()
