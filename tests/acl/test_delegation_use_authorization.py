import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/command_layer"))

from tools.command_layer.core import CommandError
from tools.command_layer.delegation_policy import DelegationUseRequest, authorize_delegated_use

NOW = "2026-12-19T12:00:00.000000Z"
START = "2026-12-19T11:00:00.000000Z"
END = "2026-12-20T12:00:00.000000Z"
PROJECT = bytes.fromhex("018f0000000070008000000000000001")
OTHER_PROJECT = bytes.fromhex("018f0000000070008000000000000002")
DELEGATOR_USER = bytes.fromhex("018f0000000070008000000000000003")
DELEGATE_USER = bytes.fromhex("018f0000000070008000000000000004")
OTHER_USER = bytes.fromhex("018f0000000070008000000000000005")
OWNER_PARTICIPANT = bytes.fromhex("018f0000000070008000000000000006")
OTHER_PARTICIPANT = bytes.fromhex("018f0000000070008000000000000007")
DELEGATION = bytes.fromhex("018f0000000070008000000000000008")
INPUT = bytes.fromhex("018f0000000070008000000000000009")
OTHER_INPUT = bytes.fromhex("018f000000007000800000000000000a")


class DelegationUseAuthorizationTests(unittest.TestCase):
    def request(self, **changes):
        values = dict(
            delegation_id=DELEGATION,
            project_id=PROJECT,
            delegator_participant_id=OWNER_PARTICIPANT,
            delegator_project_id=PROJECT,
            delegator_user_id=DELEGATOR_USER,
            delegate_user_id=DELEGATE_USER,
            actor_user_id=DELEGATE_USER,
            permission_code="contribution_input.create_for_other",
            object_type=None,
            object_id=None,
            requested_project_id=PROJECT,
            requested_subject_participant_id=OWNER_PARTICIPANT,
            requested_object_type="CONTRIBUTION_INPUT",
            requested_object_id=INPUT,
            status="ACTIVE",
            revoked_at=None,
            valid_from=START,
            valid_to=END,
            delegator_participant_active=True,
            delegate_user_active=True,
            delegator_has_current_direct_permission=True,
        )
        values.update(changes)
        return DelegationUseRequest(**values)

    def assert_denied(self, request):
        with self.assertRaises(CommandError) as caught:
            authorize_delegated_use(request, now=NOW)
        self.assertEqual(caught.exception.code, "FORBIDDEN")

    def test_active_project_scoped_delegation_authorizes_only_designated_actor(self):
        decision = authorize_delegated_use(self.request(), now=NOW)
        self.assertEqual(decision.delegation_id, DELEGATION)
        self.assertEqual(decision.actor_user_id, DELEGATE_USER)
        self.assertEqual(decision.delegator_participant_id, OWNER_PARTICIPANT)
        self.assertEqual(decision.permission_code, "contribution_input.create_for_other")

    def test_exact_object_scoped_delegation_allows_matching_object(self):
        decision = authorize_delegated_use(self.request(
            object_type="CONTRIBUTION_INPUT", object_id=INPUT
        ), now=NOW)
        self.assertEqual(decision.object_id, INPUT)

    def test_object_scoped_delegation_denies_other_or_unspecified_object(self):
        self.assert_denied(self.request(
            object_type="CONTRIBUTION_INPUT", object_id=INPUT,
            requested_object_id=OTHER_INPUT,
        ))
        self.assert_denied(self.request(
            object_type="CONTRIBUTION_INPUT", object_id=INPUT,
            requested_object_type=None, requested_object_id=None,
        ))

    def test_wrong_actor_is_denied(self):
        self.assert_denied(self.request(actor_user_id=OTHER_USER))

    def test_wrong_permission_is_denied(self):
        self.assert_denied(self.request(permission_code="acceptance.decide"))

    def test_wrong_project_is_denied(self):
        self.assert_denied(self.request(requested_project_id=OTHER_PROJECT))

    def test_wrong_subject_participant_is_denied(self):
        self.assert_denied(self.request(
            requested_subject_participant_id=OTHER_PARTICIPANT
        ))

    def test_revoked_or_non_active_delegation_is_denied(self):
        self.assert_denied(self.request(status="REVOKED"))
        self.assert_denied(self.request(
            revoked_at="2026-12-19T11:30:00.000000Z"
        ))

    def test_inactive_delegator_participant_or_delegate_is_denied(self):
        self.assert_denied(self.request(delegator_participant_active=False))
        self.assert_denied(self.request(delegate_user_active=False))

    def test_delegator_must_still_hold_permission_directly(self):
        self.assert_denied(self.request(
            delegator_has_current_direct_permission=False
        ))

    def test_expired_or_not_yet_valid_delegation_is_denied(self):
        self.assert_denied(self.request(
            valid_from="2026-12-20T00:00:00.000000Z"
        ))
        self.assert_denied(self.request(
            valid_to="2026-12-19T11:59:59.000000Z"
        ))

    def test_delegation_is_not_self_delegation(self):
        self.assert_denied(self.request(delegate_user_id=DELEGATOR_USER,
                                        actor_user_id=DELEGATOR_USER))

    def test_malformed_object_scope_is_rejected(self):
        with self.assertRaises(CommandError) as caught:
            authorize_delegated_use(self.request(
                object_type="CONTRIBUTION_INPUT", object_id=None
            ), now=NOW)
        self.assertEqual(caught.exception.code, "INVALID_REQUEST")


if __name__ == "__main__":
    unittest.main()
