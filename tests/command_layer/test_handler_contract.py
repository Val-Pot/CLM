from __future__ import annotations

import unittest
from dataclasses import dataclass

from tools.command_layer import ActorContext, CommandError, CommandHandler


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
    name: str = "sample.execute"
    permission: str = "sample.execute"
    project_id: bytes = b"project-1"

    def execute(self, tx, actor):
        tx.events.append("command.execute")
        return {"actor": actor.user_id}


class FakeLocks:
    def __init__(self, events):
        self.events = events

    def acquire_project_anchor(self, tx, project_id):
        self.events.append("lock.project")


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
        self.assertEqual(result.command_name, "sample.execute")
        self.assertEqual(
            events,
            [
                "tx.begin",
                "lock.project",
                "acl:sample.execute",
                "command.execute",
                "audit.append",
                "tx.commit",
            ],
        )

    def test_authorization_denial_rolls_back_and_does_not_audit(self):
        handler, events = self.build(deny=True)
        with self.assertRaises(CommandError) as caught:
            handler.handle(
                FakeCommand(),
                ActorContext(user_id=b"user-1", correlation_id="corr-2"),
            )
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(
            events, ["tx.begin", "lock.project", "acl:sample.execute", "tx.rollback"]
        )

    def test_missing_trusted_actor_is_rejected_before_transaction(self):
        handler, events = self.build()
        with self.assertRaises(CommandError) as caught:
            handler.handle(
                FakeCommand(),
                ActorContext(user_id=b"", correlation_id="corr-3"),
            )
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(events, [])

    def test_missing_permission_is_denied_by_default(self):
        handler, events = self.build()
        command = FakeCommand(permission="")
        with self.assertRaises(CommandError) as caught:
            handler.handle(
                command, ActorContext(user_id=b"user-1", correlation_id="corr-4")
            )
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertEqual(events, [])


if __name__ == "__main__":
    unittest.main()
