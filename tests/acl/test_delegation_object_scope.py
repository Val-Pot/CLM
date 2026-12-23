"""Project-boundary contracts for object-scoped Delegation creation."""
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.command_layer.core import CommandError
from tools.command_layer.delegation_lifecycle_application import CreateDelegation
from tools.command_layer.delegation_policy import DelegationPolicy
from tools.command_layer.economic_acl import load_economic_acl_manifest

ROOT = Path(__file__).resolve().parents[2]
NOW = "2026-12-21T12:00:00.000000Z"
LATER = "2027-01-01T00:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 15) | 112
    raw[8] = (raw[8] & 63) | 128
    return bytes(raw)


class DelegationObjectScopeTests(unittest.TestCase):
    def setUp(self):
        acl = ROOT / "config" / "acl"
        manifest = load_economic_acl_manifest(
            acl / "acl-manifest.v1.json",
            acl / "economic-application-acl-extension.v1.json",
        )
        self.policy = DelegationPolicy(manifest)
        self.project, self.user, self.delegate = uid(1), uid(2), uid(3)
        self.participant, self.work_item = uid(4), uid(5)
        self.created = []
        self.target = (self.work_item, self.project, "Work", None, "OPEN")
        self.repositories = SimpleNamespace(
            delegations=SimpleNamespace(
                get_delegation_creation_facts=lambda project, participant, delegate:
                    (self.project, self.user, "ACTIVE", None, "ACTIVE"),
                create_delegation=lambda record: self.created.append(record),
            ),
            work=SimpleNamespace(
                get_work_item_in_project=lambda project, work_item:
                    self.target if project == self.project and work_item == self.work_item else None,
            ),
            authorization=SimpleNamespace(
                resolve_command_facts=lambda *args, **kwargs: object(),
            ),
        )
        self.context = SimpleNamespace(
            project_id=self.project,
            actor=SimpleNamespace(actor_user_id=self.user),
            repositories=self.repositories,
            delegation_id=None,
        )
        self.handler = CreateDelegation(
            id_factory=lambda: uid(6), clock=lambda: NOW, policy=self.policy,
        )

    def payload(self, object_id):
        return {
            "delegator_participant_id": self.participant,
            "delegate_user_id": self.delegate,
            "permission_code": "contract.work.consult",
            "object_type": "WORK_ITEM",
            "object_id": object_id,
            "valid_from": NOW,
            "valid_to": LATER,
            "reason": "Scoped consultant access",
        }

    def test_create_accepts_work_item_in_same_project(self):
        result = self.handler(self.context, self.payload(self.work_item))
        self.assertEqual(result["action"], "delegation.create")
        self.assertEqual(len(self.created), 1)
        self.assertEqual(self.created[0]["object_id"], self.work_item)

    def test_create_rejects_foreign_or_missing_work_item_before_insert(self):
        with self.assertRaises(CommandError) as failure:
            self.handler(self.context, self.payload(uid(99)))
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.created, [])


if __name__ == "__main__":
    unittest.main()
