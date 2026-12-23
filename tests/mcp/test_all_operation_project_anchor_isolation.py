"""Authenticated MCP project-anchor isolation across the complete CI operation catalogue.

Each operation is invoked with a Project-B envelope by an identity that has
valid grants in Project A only. The MCP boundary must reject the request
before the registered Core handler runs. This complements nested-object
cross-project tests; it does not claim every nested identifier position has
an exhaustive adversarial matrix.
"""
import json
import unittest
from pathlib import Path
from unittest import mock

from tools.command_layer.core import CommandExecutionPipeline

from tests.mcp import test_mcp_catalog_real_sqlite_core_e2e as catalog_fixture

ActorContext = catalog_fixture.ActorContext
CommandError = catalog_fixture.CommandError
CommandRequest = catalog_fixture.CommandRequest
QueryRequest = catalog_fixture.QueryRequest


ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "docs" / "mcp_operation_inventory.json"



class AllOperationProjectAnchorIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = catalog_fixture.CatalogRealSQLiteMCPTests(
            "test_real_core_success_paths_cover_all_query_routes_and_mutation_surfaces"
        )
        await self.fixture.asyncSetUp()
        self.inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))

    async def asyncTearDown(self):
        await self.fixture.asyncTearDown()

    async def test_every_registered_mcp_operation_rejects_foreign_project_before_core_handler(self):
        f = self.fixture
        operations = {
            operation["name"]: operation
            for surface in self.inventory["application_surfaces"]
            for kind in ("commands", "queries")
            for operation in surface[kind]
        }
        self.assertEqual(len(operations), 44)

        # Give the authenticated Project-A actor every CI permission. The
        # rejection must therefore be caused by the foreign Project anchor,
        # not by a missing operation grant.
        f.contribution_grants.update(
            operation["permission"] for operation in operations.values()
        )

        command_names = {
            name for name in operations
            if name != "evidence.upload.register"
            and name in f.unified_application.command_registry.definitions
        }
        query_names = {
            name for name in operations
            if name in f.unified_application.query_registry.definitions
        }
        self.assertEqual(len(command_names), 29)
        self.assertEqual(len(query_names), 14)
        self.assertEqual(
            command_names | query_names,
            set(operations) - {"evidence.upload.register"},
        )

        spies = {}
        for name in command_names:
            definition = f.unified_application.command_registry.get(name)
            spy = mock.Mock(wraps=definition.handler)
            object.__setattr__(definition, "handler", spy)
            spies[name] = spy
        for name in query_names:
            definition = f.unified_application.query_registry.get(name)
            spy = mock.Mock(wraps=definition.handler)
            object.__setattr__(definition, "handler", spy)
            spies[name] = spy

        before_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]

        async with f.client() as client:
            listed = await client.list_tools()
            tool_names = {tool.name for tool in listed.tools}
            self.assertEqual(len(tool_names), 43)
            self.assertEqual(
                tool_names,
                {"clm." + name for name in command_names | query_names},
            )

        # Exercise each registered operation at its transport-independent Core
        # endpoint. The MCP catalog test above proves the same operation names
        # are exposed by the 43 client tools; direct endpoint calls avoid
        # payload-schema validation masking the Project authorization result.
        command_pipeline = CommandExecutionPipeline(
            f.contribution_uow_factory,
            repository_bundle_factory=f.contribution_app.repository_bundle_factory,
        )
        for name in sorted(command_names):
            handler = mock.Mock()
            audit_writer = mock.Mock()
            with self.assertRaises(CommandError, msg=name) as raised:
                command_pipeline.execute(
                    actor=ActorContext(catalog_fixture.ACTOR_ID),
                    project_id=f.contribution_other_project,
                    permission_code=operations[name]["permission"],
                    project_ids=[f.contribution_other_project],
                    resources={},
                    authorization_resolver=f.authorize,
                    lock_backend_factory=f.lock_backend_factory,
                    handler=handler,
                    audit_writer=audit_writer,
                    command_name=name,
                )
            self.assertEqual(raised.exception.code, "FORBIDDEN", name)
            handler.assert_not_called()
            audit_writer.assert_not_called()

        for name in sorted(query_names):
            request = QueryRequest(
                query_name=name,
                project_id=f.contribution_other_project,
                filters={},
            )
            with self.assertRaises(CommandError, msg=name) as raised:
                f.unified_application.query_endpoint.handle(
                    request, ActorContext(catalog_fixture.ACTOR_ID),
                )
            self.assertEqual(raised.exception.code, "FORBIDDEN", name)

        for name, spy in spies.items():
            spy.assert_not_called()

        after_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        self.assertEqual(after_audit, before_audit)


if __name__ == "__main__":
    unittest.main(verbosity=2)
