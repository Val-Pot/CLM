from __future__ import annotations

import unittest

from tools.command_layer.labor_compensation_application import (
    COMMANDS, SUMMARY_QUERY, _LaborCommand, _lock, build_labor_compensation_application,
)
from tools.command_layer.core import CommandError
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory


def uid(n):
    raw=bytearray(n.to_bytes(16,"big"))
    raw[6]=(raw[6]&15)|112
    raw[8]=(raw[8]&63)|128
    return bytes(raw)


class LaborCompensationApplicationContractTests(unittest.TestCase):
    def test_application_composes_complete_command_and_query_surface(self):
        app=build_labor_compensation_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: None),
            read_only_session_factory=SQLiteReadOnlySessionFactory(":memory:"),
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
            authorization_resolver=lambda *args: None,
            query_access_resolver=lambda *args: None,
            lock_backend_factory=lambda *args: None,
            id_factory=lambda: uid(1),
            audit_event_id_factory=lambda: uid(2),
            clock=lambda: "2026-12-23T00:00:00.000000Z",
        )
        self.assertEqual(set(app.command_registry.definitions),set(COMMANDS))
        self.assertIn(SUMMARY_QUERY,app.query_registry.definitions)
        for name in COMMANDS:
            self.assertEqual(app.command_registry.get(name).permission_code,name)

    def test_lock_plan_always_contains_project_and_named_resource_anchors(self):
        project=uid(10); scope=uid(11); accrual=uid(12)
        plan=_lock({
            "compensation_scope_id":scope,"labor_accrual_id":accrual,
        },None,project)
        self.assertEqual(plan.project_ids,(project,))
        self.assertTrue(all(not values for values in plan.resources.values()))

    def test_lock_plan_rejects_malformed_resource_identity(self):
        with self.assertRaises(CommandError):
            _lock({"payout_request_id":"not-a-uuid"},None,uid(20))

    def test_command_requires_dedicated_repository(self):
        class Context:
            project_id=uid(30)
            class Actor:
                actor_user_id=uid(31)
            actor=Actor()
            class Repositories:
                pass
            repositories=Repositories()
        with self.assertRaises(CommandError) as caught:
            _LaborCommand(COMMANDS[0],lambda:uid(32),lambda:"2026-12-23T00:00:00.000000Z")(Context(),{})
        self.assertEqual(caught.exception.code,"INTERNAL_ERROR")


if __name__=="__main__":
    unittest.main()
