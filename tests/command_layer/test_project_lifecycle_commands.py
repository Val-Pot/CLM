from __future__ import annotations

import unittest

from tools.command_layer import ActorContext, CommandError, CommandHandler
from tools.command_layer.project_lifecycle import (
    ArchiveProjectCommand, RestoreProjectCommand,
)


class FakeUnitOfWork:
    def __init__(self, events):
        self.events = events

    def __enter__(self):
        self.events.append("tx.begin")
        return self

    def __exit__(self, exc_type, exc, tb):
        self.events.append("tx.commit" if exc_type is None else "tx.rollback")
        return False


class FakeRepository:
    def __init__(self, status, events):
        self.status = status
        self.events = events

    def get_status(self, tx, project_id):
        self.events.append("project.read")
        return self.status

    def append_transition(self, tx, **kwargs):
        self.events.append(("transition", kwargs["from_status"], kwargs["to_status"]))
        self.status = kwargs["to_status"]
        return "transition-1"


class FakeLocks:
    def __init__(self, events):
        self.events = events

    def acquire_project_anchor(self, tx, project_id):
        self.events.append("lock.project")


class FakeCatalog:
    def __init__(self, events):
        self.events = events

    def require(self, permission, scope):
        self.events.append(("catalog", permission, scope))


class FakeAuthorization:
    def __init__(self, events, deny=False):
        self.events, self.deny = events, deny

    def authorize(self, tx, actor, permission, project_id):
        self.events.append(("acl", permission))
        if self.deny:
            raise CommandError("FORBIDDEN", "denied")


class FakeAudit:
    def __init__(self, events):
        self.events = events

    def append(self, tx, **kwargs):
        self.events.append(("audit", kwargs["command_name"]))


class ProjectLifecycleCommandTests(unittest.TestCase):
    def build_handler(self, events, deny=False):
        return CommandHandler(
            lambda: FakeUnitOfWork(events), FakeLocks(events), FakeCatalog(events),
            FakeAuthorization(events, deny), FakeAudit(events),
        )

    def actor(self):
        return ActorContext(b"user-1", "corr-1")

    def test_archive_requires_project_archive_permission_and_commits_transition(self):
        events = []
        repo = FakeRepository("COMPLETED", events)
        command = ArchiveProjectCommand(
            b"project-1", "COMPLETED", "2026-12-19T00:00:00Z", "retention date reached",
            repo, lambda tx, project_id, actor_id: True,
        )
        result = self.build_handler(events).handle(command, self.actor())
        self.assertEqual(result.value, "transition-1")
        self.assertEqual(repo.status, "ARCHIVED")
        self.assertIn(("catalog", "project.archive", "PROJECT"), events)
        self.assertLess(events.index("lock.project"), events.index("project.read"))
        self.assertLess(events.index(("transition", "COMPLETED", "ARCHIVED")),
                        events.index(("audit", "project.archive")))

    def test_archive_rejects_non_terminal_source(self):
        events = []
        command = ArchiveProjectCommand(
            b"project-1", "ACTIVE", "now", "reason",
            FakeRepository("ACTIVE", events), lambda *args: True,
        )
        with self.assertRaises(CommandError) as caught:
            self.build_handler(events).handle(command, self.actor())
        self.assertEqual(caught.exception.code, "STATE_CONFLICT")
        self.assertNotIn("project.read", events)

    def test_archive_guard_failure_rolls_back_without_transition_or_audit(self):
        events = []
        command = ArchiveProjectCommand(
            b"project-1", "COMPLETED", "now", "reason",
            FakeRepository("COMPLETED", events), lambda *args: False,
        )
        with self.assertRaises(CommandError) as caught:
            self.build_handler(events).handle(command, self.actor())
        self.assertEqual(caught.exception.code, "DOMAIN_INVARIANT")
        self.assertIn("tx.rollback", events)
        self.assertFalse(any(isinstance(e, tuple) and e[0] in {"transition", "audit"}
                             for e in events))

    def test_archive_rejects_stale_expected_status(self):
        events = []
        command = ArchiveProjectCommand(
            b"project-1", "CANCELLED", "now", "reason",
            FakeRepository("COMPLETED", events), lambda *args: True,
        )
        with self.assertRaises(CommandError) as caught:
            self.build_handler(events).handle(command, self.actor())
        self.assertEqual(caught.exception.code, "STATE_CONFLICT")

    def test_restore_requires_archived_state_and_explicit_terminal_target(self):
        events = []
        repo = FakeRepository("ARCHIVED", events)
        command = RestoreProjectCommand(
            b"project-1", "CANCELLED", "now", "restore after review",
            repo, lambda *args: True,
        )
        self.build_handler(events).handle(command, self.actor())
        self.assertEqual(repo.status, "CANCELLED")
        self.assertIn(("catalog", "project.restore", "PROJECT"), events)

    def test_restore_cannot_reactivate_archived_project(self):
        events = []
        command = RestoreProjectCommand(
            b"project-1", "ACTIVE", "now", "reason",
            FakeRepository("ARCHIVED", events), lambda *args: True,
        )
        with self.assertRaises(CommandError) as caught:
            self.build_handler(events).handle(command, self.actor())
        self.assertEqual(caught.exception.code, "STATE_CONFLICT")

    def test_restore_integrity_failure_rolls_back(self):
        events = []
        command = RestoreProjectCommand(
            b"project-1", "COMPLETED", "now", "reason",
            FakeRepository("ARCHIVED", events), lambda *args: False,
        )
        with self.assertRaises(CommandError) as caught:
            self.build_handler(events).handle(command, self.actor())
        self.assertEqual(caught.exception.code, "DOMAIN_INVARIANT")
        self.assertIn("tx.rollback", events)
        self.assertFalse(any(isinstance(e, tuple) and e[0] == "transition"
                             for e in events))

    def test_acl_denial_prevents_lifecycle_execution(self):
        events = []
        command = ArchiveProjectCommand(
            b"project-1", "COMPLETED", "now", "reason",
            FakeRepository("COMPLETED", events), lambda *args: True,
        )
        with self.assertRaises(CommandError) as caught:
            self.build_handler(events, deny=True).handle(command, self.actor())
        self.assertEqual(caught.exception.code, "FORBIDDEN")
        self.assertNotIn("project.read", events)
        self.assertFalse(any(isinstance(e, tuple) and e[0] == "audit" for e in events))


if __name__ == "__main__":
    unittest.main()
