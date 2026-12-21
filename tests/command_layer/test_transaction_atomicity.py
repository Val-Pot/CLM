from __future__ import annotations

import copy
import unittest
from dataclasses import dataclass

from tools.command_layer import ActorContext, CommandError, CommandHandler


class Transaction:
    def __init__(self, state):
        self.state = state


class TransactionalStore:
    """In-memory transaction double: commit swaps state; rollback discards the copy."""

    def __init__(self):
        self.state = {"business": [], "audit": []}

    def begin(self):
        return Transaction(copy.deepcopy(self.state))

    def commit(self, tx):
        self.state = tx.state


class StoreUnitOfWork:
    def __init__(self, store):
        self.store = store
        self.tx = None

    def __enter__(self):
        self.tx = self.store.begin()
        return self.tx

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.store.commit(self.tx)
        # On exception, the private transaction copy is discarded.
        return False


@dataclass
class MutatingCommand:
    fail_after_write: bool = False
    name: str = "test.business.write"
    permission: str = "project.role.assign"
    permission_scope: str = "PROJECT"
    project_id: bytes = b"project-1"

    def execute(self, tx, actor):
        tx.state["business"].append({"actor": actor.user_id})
        if self.fail_after_write:
            raise CommandError("DOMAIN_INVARIANT", "simulated domain failure")
        return "written"


class AllowCatalog:
    def require(self, permission, scope):
        if permission != "project.role.assign" or scope != "PROJECT":
            raise CommandError("FORBIDDEN", "not registered")


class AllowAuthorization:
    def authorize(self, tx, actor, permission, project_id):
        return None


class DenyAuthorization:
    def authorize(self, tx, actor, permission, project_id):
        raise CommandError("FORBIDDEN", "simulated ACL denial")


class NoopLocks:
    def acquire_project_anchor(self, tx, project_id):
        return None


class StoreAudit:
    def __init__(self, fail_after_append=False):
        self.fail_after_append = fail_after_append

    def append(self, tx, **kwargs):
        tx.state["audit"].append({
            "actor": kwargs["actor"].user_id,
            "command": kwargs["command_name"],
            "outcome": kwargs["outcome"],
        })
        if self.fail_after_append:
            raise CommandError("INTERNAL_ERROR", "simulated audit failure")


class TransactionAtomicityTests(unittest.TestCase):
    def build(self, store, *, authorization=None, audit=None):
        return CommandHandler(
            lambda: StoreUnitOfWork(store),
            NoopLocks(),
            AllowCatalog(),
            authorization or AllowAuthorization(),
            audit or StoreAudit(),
        )

    def actor(self):
        return ActorContext(b"user-1", "atomicity-test")

    def test_success_commits_business_write_and_audit_together(self):
        store = TransactionalStore()
        handler = self.build(store)

        result = handler.handle(MutatingCommand(), self.actor())

        self.assertEqual(result.value, "written")
        self.assertEqual(len(store.state["business"]), 1)
        self.assertEqual(len(store.state["audit"]), 1)
        self.assertEqual(store.state["audit"][0]["outcome"], "SUCCEEDED")

    def test_domain_failure_rolls_back_business_write_and_audit(self):
        store = TransactionalStore()
        handler = self.build(store)

        with self.assertRaises(CommandError) as caught:
            handler.handle(MutatingCommand(fail_after_write=True), self.actor())

        self.assertEqual(caught.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(store.state, {"business": [], "audit": []})

    def test_audit_failure_rolls_back_prior_business_write(self):
        store = TransactionalStore()
        handler = self.build(store, audit=StoreAudit(fail_after_append=True))

        with self.assertRaises(CommandError) as caught:
            handler.handle(MutatingCommand(), self.actor())

        self.assertEqual(caught.exception.code, "INTERNAL_ERROR")
        self.assertEqual(store.state, {"business": [], "audit": []})

    def test_acl_denial_has_no_business_or_audit_side_effects(self):
        store = TransactionalStore()
        handler = self.build(store, authorization=DenyAuthorization())

        with self.assertRaises(CommandError) as caught:
            handler.handle(MutatingCommand(), self.actor())

        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(store.state, {"business": [], "audit": []})


if __name__ == "__main__":
    unittest.main()
