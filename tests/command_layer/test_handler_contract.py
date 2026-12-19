from __future__ import annotations

import unittest
from pathlib import Path
from dataclasses import dataclass

from tools.command_layer import ActorContext, CommandError, CommandHandler
from tools.command_layer.acl_manifest import ManifestPermissionCatalog


class FakeUnitOfWork:
    def __init__(self, events: list[str]) -> None:
        self.events = events

    def __enter__(self):
        self.events.append("tx.begin")
        return self

    def __exit__(self, exc_type, exc, tb):
        self.events.append("tx.commit" if exc_type is None else "tx.rollback")
        return False


@dataclass
class FakeCommand:
    name: str = "project.role.assign"
    permission: str = "project.role.assign"
    permission_scope: str = "PROJECT"
    project_id: bytes = b"project-1"

    def execute(self, tx, actor):
        tx.events.append("command.execute")
        return {"actor": actor.user_id}


class FakeLocks:
    def __init__(self, events):
        self.events = events

    def acquire_project_anchor(self, tx, project_id):
        self.events.append("lock.project")


class FakeCatalog:
    def __init__(self, events):
        self.events = events

    def require(self, permission, scope):
        self.events.append(f"catalog:{permission}:{scope}")
        if permission != "project.role.assign" or scope != "PROJECT":
            raise CommandError("FORBIDDEN", "not registered")


class FakeAuthorization:
    def __init__(self, events, deny=False):
        self.events = events
        self.deny = deny

    def authorize(self, tx, actor, permission, project_id):
        self.events.append(f"acl:{permission}")
        if self.deny:
            raise CommandError("FORBIDDEN", "denied")


class FakeAudit:
    def __init__(self, events):
        self.events = events

    def append(self, tx, **kwargs):
        self.events.append("audit.append")


class CommandHandlerContractTests(unittest.TestCase):
    def build(self, *, deny=False):
        events = []
        handler = CommandHandler(
            lambda: FakeUnitOfWork(events),
            FakeLocks(events),
            FakeCatalog(events),
            FakeAuthorization(events, deny=deny),
            FakeAudit(events),
        )
        return handler, events

    def test_success_order_and_audit_are_inside_transaction(self):
        handler, events = self.build()
        result = handler.handle(
            FakeCommand(),
            ActorContext(user_id=b"user-1", correlation_id="corr-1"),
        )
        self.assertEqual(result.command_name, "project.role.assign")
        self.assertEqual(events, [
            "catalog:project.role.assign:PROJECT",
            "tx.begin", "lock.project", "acl:project.role.assign",
            "command.execute", "audit.append", "tx.commit",
        ])

    def test_authorization_denial_rolls_back_and_does_not_audit(self):
        handler, events = self.build(deny=True)
        with self.assertRaises(CommandError) as caught:
            handler.handle(FakeCommand(), ActorContext(b"user-1", "corr-2"))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(events, [
            "catalog:project.role.assign:PROJECT", "tx.begin",
            "lock.project", "acl:project.role.assign", "tx.rollback",
        ])

    def test_missing_trusted_actor_is_rejected_before_catalog_or_transaction(self):
        handler, events = self.build()
        with self.assertRaises(CommandError) as caught:
            handler.handle(FakeCommand(), ActorContext(b"", "corr-3"))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(events, [])

    def test_missing_permission_is_denied_by_default(self):
        handler, events = self.build()
        with self.assertRaises(CommandError) as caught:
            handler.handle(FakeCommand(permission=""), ActorContext(b"user-1", "corr-4"))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(events, [])

    def test_unregistered_permission_is_rejected_before_transaction(self):
        handler, events = self.build()
        with self.assertRaises(CommandError) as caught:
            handler.handle(FakeCommand(permission="project.role.assign.extra"),
                           ActorContext(b"user-1", "corr-5"))
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(events, ["catalog:project.role.assign.extra:PROJECT"])


class ManifestPermissionCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = ManifestPermissionCatalog.from_path(
            Path(__file__).resolve().parents[2]
            / "config/acl/acl-manifest.v1.json"
        )

    def test_exact_registered_project_permission_is_accepted(self):
        self.catalog.require("project.role.assign", "PROJECT")

    def test_unknown_and_case_changed_codes_are_rejected(self):
        for code in ("project.role.assign.extra", "Project.role.assign"):
            with self.subTest(code=code), self.assertRaises(CommandError):
                self.catalog.require(code, "PROJECT")

    def test_workspace_permission_cannot_be_used_for_project_command(self):
        with self.assertRaises(CommandError):
            self.catalog.require("workspace.member.manage", "PROJECT")

    def test_both_scope_permission_is_accepted_in_project_context(self):
        self.catalog.require("audit.view", "PROJECT")

    def test_candidate_role_grants_are_not_exposed_as_authorization(self):
        # The catalog exposes code/scope registration only. It never answers
        # whether a role has an effective grant; AuthorizationGuard remains separate.
        self.catalog.require("evidence.view", "PROJECT")


if __name__ == "__main__":
    unittest.main()
