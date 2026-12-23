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

from tests.mcp import test_mcp_catalog_real_sqlite_core_e2e as catalog_fixture


ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "docs" / "mcp_operation_inventory.json"


def schema_example(schema):
    """Build the smallest structurally valid value described by a JSON schema."""
    if not isinstance(schema, dict):
        return {}
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    for union_key in ("anyOf", "oneOf"):
        if union_key in schema:
            choices = schema[union_key]
            selected = next((item for item in choices if item.get("type") != "null"), choices[0])
            return schema_example(selected)
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        schema_type = next((item for item in schema_type if item != "null"), schema_type[0])
    if schema_type == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        required = schema.get("required", list(properties))
        return {
            key: schema_example(properties[key])
            for key in required
            if key in properties
        }
    if schema_type == "array":
        minimum = schema.get("minItems", 0)
        return [schema_example(schema.get("items", {})) for _ in range(minimum)]
    if schema_type == "string":
        fmt = schema.get("format")
        if fmt == "uuid":
            return "00000000-0000-7000-8000-000000000001"
        if fmt == "date-time":
            return "2026-12-23T12:00:00.000000Z"
        if fmt == "date":
            return "2026-12-23"
        if fmt == "email":
            return "ci@example.invalid"
        if fmt == "uri":
            return "https://ci.example.invalid/resource"
        return "x" * max(1, schema.get("minLength", 1))
    if schema_type == "integer":
        return schema.get("minimum", 0)
    if schema_type == "number":
        return schema.get("minimum", 0)
    if schema_type == "boolean":
        return False
    if schema_type == "null":
        return None
    return {}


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
            tools_by_name = {tool.name: tool for tool in listed.tools}
            self.assertEqual(len(tools_by_name), 43)
            for name in sorted(command_names):
                tool = tools_by_name["clm." + name]
                arguments = schema_example(tool.input_schema)
                arguments["project_id"] = catalog_fixture.uuid_text(f.contribution_other_project)
                if name == "acceptance.decide":
                    arguments["payload"] = {
                        "contribution_input_id": catalog_fixture.uuid_text(f.process_input),
                        "decision": "ACCEPTED",
                    }
                result = await client.call_tool(tool.name, arguments)
                self.assertTrue(
                    result.is_error,
                    f"{name} accepted a foreign Project envelope",
                )
                self.assertIn(
                    "FORBIDDEN", str(result.content).upper(),
                    f"{name} was rejected for a reason other than Project authorization",
                )
            for name in sorted(query_names):
                tool = tools_by_name["clm." + name]
                arguments = schema_example(tool.input_schema)
                arguments["project_id"] = catalog_fixture.uuid_text(f.contribution_other_project)
                result = await client.call_tool(tool.name, arguments)
                self.assertTrue(
                    result.is_error,
                    f"{name} read through a foreign Project envelope",
                )
                self.assertIn(
                    "FORBIDDEN", str(result.content).upper(),
                    f"{name} was rejected for a reason other than Project authorization",
                )

        for name, spy in spies.items():
            spy.assert_not_called()

        after_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        self.assertEqual(after_audit, before_audit)


if __name__ == "__main__":
    unittest.main(verbosity=2)
