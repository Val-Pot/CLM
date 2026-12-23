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

from tests.mcp.test_mcp_catalog_real_sqlite_core_e2e import (
    CatalogRealSQLiteMCPTests,
    uuid_text,
)


ROOT = Path(__file__).resolve().parents[2]
INVENTORY = ROOT / "docs" / "mcp_operation_inventory.json"


class AllOperationProjectAnchorIsolationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.fixture = CatalogRealSQLiteMCPTests(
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
        all_permissions = {
            operation["permission"] for operation in operations.values()
        }
        f.contribution_grants.update(all_permissions)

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
        self.assertEqual(command_names | query_names, set(operations) - {"evidence.upload.register"})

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
            for name in sorted(command_names):
                result = await f.call(
                    client, name, {}, project=f.contribution_other_project,
                )
                self.assertTrue(result.is_error, f"{name} accepted a foreign Project envelope")
            for name in sorted(query_names):
                result = await f.call(
                    client, name, {}, query=True,
                    project=f.contribution_other_project,
                )
                self.assertTrue(result.is_error, f"{name} read through a foreign Project envelope")

        for name, spy in spies.items():
            spy.assert_not_called()

        after_audit = f.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        self.assertEqual(after_audit, before_audit)

    async def test_foreign_project_anchor_does_not_mutate_project_a_rows(self):
        f = self.fixture
        operations = {
            operation["name"]: operation
            for surface in self.inventory["application_surfaces"]
            for operation in surface["commands"]
        }
        f.contribution_grants.update(
            operation["permission"] for operation in operations.values()
        )
        tables = (
            "agreements", "agreement_parties", "agreement_versions",
            "contribution_inputs", "measurement_records", "verification_records",
            "acceptances", "contributions", "contribution_valuations",
            "contribution_ledger_entries", "evidence", "labor_compensation_scopes",
            "cash_contributions", "cash_base_allocations", "cash_base_refunds",
            "labor_accruals", "compensation_payout_requests",
            "compensation_payout_executions", "compensation_payout_cancellations",
            "compensation_reinvestments", "audit_events",
        )
        before = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
        }
        async with f.client() as client:
            for name in sorted(
                operations.keys() - {"evidence.upload.register"}
            ):
                result = await f.call(
                    client, name, {}, project=f.contribution_other_project,
                )
                self.assertTrue(result.is_error, name)
        after = {
            table: f.contribution_db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in tables
        }
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
