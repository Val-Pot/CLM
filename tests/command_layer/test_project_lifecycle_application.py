from __future__ import annotations

import sqlite3
import unittest
from contextlib import contextmanager

from tools.command_layer.core import (
    ActorContext, CommandError, CommandExecutionContext, CommandRequest,
    _PIPELINE_CONTEXT_CAPABILITY, LockPlan,
)
from tools.command_layer.project_lifecycle_application import (
    ARCHIVE, RESTORE, ArchiveProject, RestoreProject,
    build_project_lifecycle_ci_application,
)
from tools.command_layer.sqlite_domain_repositories import SQLiteProjectRepository


PROJECT = bytes.fromhex("018f0000000070008000000000000001")
ACTOR = bytes.fromhex("018f0000000070008000000000000002")
TRANSITION = bytes.fromhex("018f0000000070008000000000000003")


class FakeUnitOfWork:
    active = True

    def execute(self, statement, parameters=()):
        raise AssertionError("not used by handler contract tests")

    def executemany(self, statement, parameters):
        raise AssertionError("not used by handler contract tests")


class FakeProjects:
    def __init__(self, status, events):
        self.status = status
        self.events = events

    def get_status(self, project_id):
        self.events.append("status.read")
        return self.status

    def append_status_transition(self, record):
        self.events.append(("transition", record["from_status"], record["to_status"]))
        self.status = record["to_status"]


class FakeRepositories:
    def __init__(self, projects):
        self.projects = projects


def context(projects):
    uow = FakeUnitOfWork()
    return CommandExecutionContext(
        actor=ActorContext(ACTOR),
        project_id=PROJECT,
        permission_code="project.archive",
        delegation_id=None,
        unit_of_work=uow,
        repositories=FakeRepositories(projects),
        _pipeline_capability=_PIPELINE_CONTEXT_CAPABILITY,
    )


class ProjectLifecycleApplicationTests(unittest.TestCase):
    def test_archive_runs_guard_and_appends_transition(self):
        events = []
        projects = FakeProjects("COMPLETED", events)
        calls = []
        handler = ArchiveProject(
            id_factory=lambda: TRANSITION,
            clock=lambda: "2026-12-21T10:00:00.000000Z",
            archive_eligibility=lambda ctx, project_id, actor_id: (
                calls.append((project_id, actor_id)) or True
            ),
        )
        result = handler(context(projects), {
            "expected_from_status": "COMPLETED", "reason": "project closed",
        })
        self.assertEqual(result["to_status"], "ARCHIVED")
        self.assertEqual(projects.status, "ARCHIVED")
        self.assertEqual(calls, [(PROJECT, ACTOR)])
        self.assertEqual(events, ["status.read", ("transition", "COMPLETED", "ARCHIVED")])

    def test_archive_rejects_stale_status_before_guard(self):
        events = []
        called = []
        handler = ArchiveProject(
            id_factory=lambda: TRANSITION, clock=lambda: "now",
            archive_eligibility=lambda *args: called.append(True) or True,
        )
        with self.assertRaises(CommandError) as caught:
            handler(context(FakeProjects("CANCELLED", events)), {
                "expected_from_status": "COMPLETED", "reason": "reason",
            })
        self.assertEqual(caught.exception.code, "STATE_CONFLICT")
        self.assertEqual(called, [])
        self.assertEqual(events, ["status.read"])

    def test_archive_guard_failure_does_not_append_transition(self):
        events = []
        handler = ArchiveProject(
            id_factory=lambda: TRANSITION, clock=lambda: "now",
            archive_eligibility=lambda *args: False,
        )
        with self.assertRaises(CommandError) as caught:
            handler(context(FakeProjects("COMPLETED", events)), {
                "expected_from_status": "COMPLETED", "reason": "reason",
            })
        self.assertEqual(caught.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(events, ["status.read"])

    def test_restore_only_returns_to_terminal_status(self):
        events = []
        projects = FakeProjects("ARCHIVED", events)
        handler = RestoreProject(
            id_factory=lambda: TRANSITION,
            clock=lambda: "2026-12-21T10:00:00.000000Z",
            restore_integrity=lambda *args: True,
        )
        result = handler(context(projects), {
            "restore_to_status": "CANCELLED", "reason": "restore review passed",
        })
        self.assertEqual(result["from_status"], "ARCHIVED")
        self.assertEqual(result["to_status"], "CANCELLED")
        self.assertEqual(projects.status, "CANCELLED")

    def test_restore_rejects_active_target_and_integrity_failure(self):
        handler = RestoreProject(
            id_factory=lambda: TRANSITION, clock=lambda: "now",
            restore_integrity=lambda *args: False,
        )
        with self.assertRaises(CommandError) as invalid:
            handler(context(FakeProjects("ARCHIVED", [])), {
                "restore_to_status": "ACTIVE", "reason": "reason",
            })
        self.assertEqual(invalid.exception.code, "STATE_CONFLICT")
        with self.assertRaises(CommandError) as denied:
            handler(context(FakeProjects("ARCHIVED", [])), {
                "restore_to_status": "COMPLETED", "reason": "reason",
            })
        self.assertEqual(denied.exception.code, "DOMAIN_INVARIANT")

    def test_composition_freezes_fixed_commands_and_project_lock_plan(self):
        class UowFactory:
            @contextmanager
            def begin(self):
                yield FakeUnitOfWork()

        class ReadFactory:
            @contextmanager
            def open(self):
                yield object()

        app = build_project_lifecycle_ci_application(
            unit_of_work_factory=UowFactory(),
            read_only_session_factory=ReadFactory(),
            authorization_resolver=lambda *args: None,
            lock_backend_factory=lambda *args: None,
            audit_event_id_factory=lambda: TRANSITION,
            id_factory=lambda: TRANSITION,
            clock=lambda: "2026-12-21T10:00:00.000000Z",
            archive_eligibility=lambda *args: True,
            restore_integrity=lambda *args: True,
        )
        self.assertTrue(app.command_registry.frozen)
        self.assertEqual(set(app.command_registry.definitions), {ARCHIVE, RESTORE})
        self.assertEqual(
            app.command_registry.get(ARCHIVE).permission_code, "project.archive"
        )
        plan = app.command_registry.get(RESTORE).lock_plan_resolver({}, ActorContext(ACTOR), PROJECT)
        self.assertEqual(plan, LockPlan.build([PROJECT]))


class SQLiteProjectLifecycleRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.connection = sqlite3.connect(":memory:")
        self.connection.execute("PRAGMA foreign_keys=ON")
        self.connection.executescript("""
            CREATE TABLE projects (
                project_id BLOB PRIMARY KEY,
                workspace_id BLOB NOT NULL,
                name TEXT NOT NULL,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE users (user_id BLOB PRIMARY KEY);
            CREATE TABLE project_status_transitions (
                project_status_transition_id BLOB PRIMARY KEY,
                project_id BLOB NOT NULL,
                from_status TEXT,
                to_status TEXT NOT NULL,
                changed_by_user_id BLOB NOT NULL,
                changed_at TEXT NOT NULL,
                reason TEXT NOT NULL,
                FOREIGN KEY(project_id) REFERENCES projects(project_id),
                FOREIGN KEY(changed_by_user_id) REFERENCES users(user_id)
            );
        """)
        self.connection.execute(
            "INSERT INTO projects VALUES(?, ?, 'Demo', 'COMPLETED', '2026-01-01T00:00:00.000000Z')",
            (PROJECT, ACTOR),
        )
        self.connection.execute("INSERT INTO users VALUES(?)", (ACTOR,))
        class Uow:
            active = True
            def execute(inner, statement, parameters=()):
                return self.connection.execute(statement, parameters)
            def executemany(inner, statement, parameters):
                return self.connection.executemany(statement, parameters)
        self.repo = SQLiteProjectRepository(Uow())

    def tearDown(self):
        self.connection.close()

    def test_status_transition_updates_project_and_appends_history(self):
        self.assertEqual(self.repo.get_status(PROJECT), "COMPLETED")
        self.repo.append_status_transition({
            "id": TRANSITION, "project_id": PROJECT,
            "from_status": "COMPLETED", "to_status": "ARCHIVED",
            "changed_by_user_id": ACTOR,
            "changed_at": "2026-12-21T10:00:00.000000Z",
            "reason": "retention reached",
        })
        self.assertEqual(self.repo.get_status(PROJECT), "ARCHIVED")
        row = self.connection.execute(
            "SELECT from_status,to_status,reason FROM project_status_transitions"
        ).fetchone()
        self.assertEqual(row, ("COMPLETED", "ARCHIVED", "retention reached"))

    def test_stale_status_rejects_without_history(self):
        with self.assertRaises(CommandError) as caught:
            self.repo.append_status_transition({
                "id": TRANSITION, "project_id": PROJECT,
                "from_status": "CANCELLED", "to_status": "ARCHIVED",
                "changed_by_user_id": ACTOR,
                "changed_at": "2026-12-21T10:00:00.000000Z",
                "reason": "stale request",
            })
        self.assertEqual(caught.exception.code, "STATE_CONFLICT")
        count = self.connection.execute(
            "SELECT COUNT(*) FROM project_status_transitions"
        ).fetchone()[0]
        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
