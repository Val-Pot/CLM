"""MCP-to-real-SQLite Core integration for the fixed 23-operation catalogue.

The three application surfaces are composed from their real builders and backed
by file-backed SQLite databases. No fake CommandEndpoint/QueryEndpoint is used.
"""
from contextlib import asynccontextmanager
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock, patch

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from tools.command_layer.agreement_draft_application import AgreementMutation
from tools.command_layer.clm_contribution_lifecycle_application import (
    build_clm_contribution_lifecycle_ci_application,
)
from tools.command_layer.core import ActorContext, AuthorizationFacts, CommandError, LockBackend
from tools.command_layer.ledger_posting import LedgerPostingConfig, LedgerPostingService
from tools.command_layer.project_decision_application import VIEW_PERMISSION
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.catalog_business_server import create_ci_authenticated_catalog_business_app

from tests.agreement_draft_application_contract_test import AgreementDraftApplicationTests
from tests.project_decision_application_contract_test import ProjectDecisionApplicationTests
from tools.command_layer.contribution_input_application import CREATE_OWN


ROOT = Path(__file__).resolve().parents[2]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-21T10:00:00.000000Z"
def uid(seed):
    raw = bytearray(seed.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


ACTOR_ID = uid(4)
PROJECT_ID = uid(2)


def uuid_text(value):
    return str(uuid.UUID(bytes=value))


class NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class CatalogVerifier:
    def verify(self, token):
        if token != "alice":
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://catalog-ci.example", "alice"),
            frozenset({"clm:mcp"}),
        )


class CatalogResolver:
    def resolve(self, identity):
        if (identity.issuer, identity.subject) != ("https://catalog-ci.example", "alice"):
            raise CommandError("FORBIDDEN", "unknown CI identity")
        return ActorContext(ACTOR_ID)


class CatalogRealSQLiteMCPTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        real_connect = sqlite3.connect
        self.agreement = AgreementDraftApplicationTests(
            "test_create_agreement_is_draft_and_audited_atomically"
        )
        self.project_decision = ProjectDecisionApplicationTests(
            "test_composed_create_writes_decision_snapshot_and_audit"
        )
        with patch("sqlite3.connect", side_effect=lambda *a, **kw: real_connect(
            *a, **{**kw, "check_same_thread": False}
        )):
            self.agreement.setUp()
            self.project_decision.setUp()

        self.project_decision.query_grants[ACTOR_ID].add(VIEW_PERMISSION)
        self.contribution_temp = tempfile.TemporaryDirectory()
        self.contribution_path = Path(self.contribution_temp.name) / "contribution.sqlite"
        self.contribution_db = sqlite3.connect(
            self.contribution_path, check_same_thread=False,
        )
        self.contribution_db.execute("PRAGMA foreign_keys=ON")
        self.contribution_db.executescript(DDL)
        self.contribution_actor_pp = uid(6)
        self.contribution_type = uid(40)
        self.contribution_other_project = uid(41)
        self.contribution_db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (ACTOR_ID, "ACTIVE", NOW),
        )
        self.contribution_db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (uid(1), "MCP Core E2E", "ACTIVE", NOW),
        )
        self.contribution_db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (PROJECT_ID, uid(1), "Project A", "ACTIVE", NOW),
        )
        self.contribution_db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.contribution_other_project, uid(1), "Project B", "ACTIVE", NOW),
        )
        self.contribution_db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            (self.contribution_actor_pp, PROJECT_ID, ACTOR_ID, NOW),
        )
        self.contribution_db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
            (self.contribution_type, "MCP_E2E", "MCP E2E"),
        )
        profile_id = uid(42)
        self.contribution_db.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'BASIC','CI-1',?,?,?,?)""",
            (profile_id, PROJECT_ID, NOW, ACTOR_ID, NOW, "MCP E2E fixture"),
        )
        self.contribution_db.commit()
        self.contribution_grants = {CREATE_OWN}
        counter = iter(uid(1000 + i) for i in range(1000))

        def authorize(uow, actor, project_id, permission):
            row = uow.execute(
                """SELECT pp.project_participant_id,pp.project_id,u.status
                   FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                   WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'
                     AND pp.left_at IS NULL""",
                (actor.actor_user_id, project_id),
            ).fetchone()
            if row is None:
                return AuthorizationFacts(
                    False, False, uid(90), actor.actor_user_id, project_id,
                    False, project_id, permission,
                )
            return AuthorizationFacts(
                row[2] == "ACTIVE", True, row[0], actor.actor_user_id, row[1],
                permission in self.contribution_grants, project_id, permission,
            )

        def query_access(actor, project_id, permission):
            user = self.contribution_db.execute(
                "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
            ).fetchone()
            participant = self.contribution_db.execute(
                """SELECT 1 FROM project_participants
                   WHERE user_id=? AND project_id=? AND status='ACTIVE' AND left_at IS NULL""",
                (actor.actor_user_id, project_id),
            ).fetchone()
            return QueryAccessFacts(
                bool(user and user[0] == "ACTIVE"), participant is not None,
                actor.actor_user_id, project_id, True,
            )

        posting = LedgerPostingService(
            config=LedgerPostingConfig(version="mcp-e2e-v1", rules=(), entry_types=()),
            id_factory=counter.__next__, clock=lambda: NOW,
        )
        self.contribution_app = build_clm_contribution_lifecycle_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.contribution_db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(self.contribution_path),
            authorization_resolver=authorize,
            query_access_resolver=query_access,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_event_id_factory=counter.__next__,
            id_factory=counter.__next__,
            clock=lambda: NOW,
            parent_visible=lambda *args: True,
            measurement_attachable=lambda *args: True,
            ledger_posting_service=posting,
            upload_receipt_validator=lambda receipt: False,
        )
        self.applications = {
            "clm_contribution_lifecycle_ci": self.contribution_app,
            "agreement_draft_ci": self.agreement.app,
            "project_decision_ci": self.project_decision.app,
        }

    async def asyncTearDown(self):
        self.contribution_db.close()
        self.contribution_temp.cleanup()
        self.agreement.tearDown()
        self.project_decision.tearDown()

    @asynccontextmanager
    async def client(self):
        app = create_ci_authenticated_catalog_business_app(
            applications=self.applications,
            token_verifier=CatalogVerifier(),
            identity_resolver=CatalogResolver(),
        )
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                async with Client(streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )) as mcp_client:
                    yield mcp_client

    async def call(self, client, operation, payload=None, *, query=False, project=PROJECT_ID):
        args = {"project_id": uuid_text(project)}
        args["filters" if query else "payload"] = {} if query else payload
        return await client.call_tool("clm." + operation, args)

    async def test_real_core_success_paths_cover_all_query_routes_and_mutation_surfaces(self):
        async with self.client() as client:
            listed = await client.list_tools()
            self.assertEqual(len(listed.tools), 23)

            created_input = await self.call(client, "contribution_input.create_own", {
                "contribution_type_id": uuid_text(self.contribution_type),
                "input_kind": "WORK_RESULT",
                "description": "Created through real SQLite Core",
            })
            self.assertFalse(created_input.is_error, created_input.content)

            for operation in (
                "contribution_input.list_own", "contribution_input.list_project",
                "review.list_project", "measurement.list_project",
                "contribution.list_project", "ledger.list_own",
                "ledger.list_project", "ledger.balance_own", "ledger.balance_project",
            ):
                result = await self.call(client, operation, query=True)
                self.assertFalse(result.is_error, f"{operation}: {result.content}")
                visible = str(result.structured_content)
                for private_field in ("actor_user_id", "recorded_by_user_id", "reviewer_user_id",
                                      "storage_key", "uri_or_storage_key", "checksum",
                                      "parameters_json", "audit_event_id", "permission_code"):
                    self.assertNotIn(private_field, visible, operation)

            agreement_id, party_one, party_two, version_id = uid(200), uid(201), uid(202), uid(203)
            result = await self.call(client, "agreement.create", {
                "agreement_id": uuid_text(agreement_id), "agreement_type": "COLLABORATION",
            })
            self.assertFalse(result.is_error, result.content)
            for party_id, participant_id in ((party_one, self.agreement.actor_pp), (party_two, self.agreement.other_pp)):
                result = await self.call(client, "agreement.party.add", {
                    "agreement_id": uuid_text(agreement_id),
                    "agreement_party_id": uuid_text(party_id),
                    "project_participant_id": uuid_text(participant_id),
                    "party_role": "CONTRIBUTOR",
                })
                self.assertFalse(result.is_error, result.content)
            result = await self.call(client, "agreement.party.remove", {
                "agreement_id": uuid_text(agreement_id),
                "agreement_party_id": uuid_text(party_two),
            })
            self.assertFalse(result.is_error, result.content)
            result = await self.call(client, "agreement.version.create_draft", {
                "agreement_id": uuid_text(agreement_id),
                "agreement_version_id": uuid_text(version_id),
                "valid_from": "2026-12-21", "valid_to": None,
                "raw_agreed_text": "CI real-Core agreement",
                "parameterized_agreed_text": "mode=CI",
                "change_reason": None,
            })
            self.assertFalse(result.is_error, result.content)

            decision_id = uid(210)
            result = await self.call(client, "project.decision.create", {
                "decision_id": uuid_text(decision_id),
                "title": "Real Core decision",
                "decision_text": "Recorded through MCP and SQLite Core",
                "rationale": None,
                "participants": [
                    uuid_text(self.project_decision.actor_pp),
                    uuid_text(self.project_decision.other_pp),
                ],
            })
            self.assertFalse(result.is_error, result.content)
            listed_decisions = await self.call(client, "project.decision.list", query=True)
            self.assertFalse(listed_decisions.is_error, listed_decisions.content)
            decision = listed_decisions.structured_content["items"][0]
            self.assertNotIn("recorded_by_user_id", decision)
            self.assertEqual(decision["id"], uuid_text(decision_id))

    async def test_acl_denial_cross_project_and_inactive_membership_are_enforced_by_core(self):
        denied_payloads = {
            "contribution_input.verify": {"contribution_input_id": uuid_text(uid(300)), "result": "VERIFIED"},
            "acceptance.decide": {"contribution_input_id": uuid_text(uid(300)), "decision": "ACCEPTED"},
            "contribution.recognize": {"sources": [{"contribution_input_id": uuid_text(uid(300)), "source_role": "WORK"}]},
            "valuation.create": {"contribution_id": uuid_text(uid(301)), "amount": "1.00", "currency_or_unit": "EUR", "valuation_basis": "AGREED"},
            "evidence.attach_own": {"contribution_input_id": uuid_text(uid(300)), "evidence_id": uuid_text(uid(302))},
            "measurement.evidence.attach": {"measurement_record_id": uuid_text(uid(303)), "evidence_id": uuid_text(uid(302))},
            "ledger.adjust": {"source_entry_id": uuid_text(uid(304)), "reason": "ACL denial test"},
        }
        handler_spies = {}
        for operation in denied_payloads:
            definition = self.contribution_app.command_registry.get(operation)
            spy = Mock(wraps=definition.handler)
            object.__setattr__(definition, "handler", spy)
            handler_spies[operation] = spy
        project_query = self.contribution_app.query_registry.get("contribution_input.list_project")
        project_query_spy = Mock(wraps=project_query.handler)
        object.__setattr__(project_query, "handler", project_query_spy)
        before_audit = self.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        async with self.client() as client:
            for operation, payload in denied_payloads.items():
                result = await self.call(client, operation, payload)
                self.assertTrue(result.is_error, operation)
            cross_project = await self.call(
                client, "contribution_input.list_project", query=True,
                project=self.contribution_other_project,
            )
            self.assertTrue(cross_project.is_error)
        for operation, spy in handler_spies.items():
            spy.assert_not_called()
        project_query_spy.assert_not_called()
        after_audit = self.contribution_db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0]
        self.assertEqual(after_audit, before_audit)

        own_query = self.contribution_app.query_registry.get("contribution_input.list_own")
        own_query_spy = Mock(wraps=own_query.handler)
        object.__setattr__(own_query, "handler", own_query_spy)
        self.contribution_db.execute(
            "UPDATE project_participants SET status='INACTIVE',left_at=? WHERE project_participant_id=?",
            (NOW, self.contribution_actor_pp),
        )
        self.contribution_db.commit()
        async with self.client() as client:
            inactive = await self.call(client, "contribution_input.list_own", query=True)
            self.assertTrue(inactive.is_error)
        own_query_spy.assert_not_called()

    async def test_project_decision_output_allowlist_hides_internal_actor_identity(self):
        async with self.client() as client:
            created = await self.call(client, "project.decision.create", {
                "decision_id": uuid_text(uid(220)), "title": "Visibility",
                "decision_text": "Only approved fields are visible",
                "rationale": None,
                "participants": [uuid_text(self.project_decision.actor_pp)],
            })
            self.assertFalse(created.is_error, created.content)
            result = await self.call(client, "project.decision.list", query=True)
            self.assertFalse(result.is_error, result.content)
            self.assertNotIn("recorded_by_user_id", str(result.structured_content))
            self.assertNotIn("actor_user_id", str(result.structured_content))


if __name__ == "__main__":
    unittest.main(verbosity=2)
