"""MCP-to-real-SQLite Core integration for the fixed 43-tool catalogue (44 CI operations, excluding the server-created Evidence upload registration capability).

The four catalogued MCP application surfaces are composed from their real builders; the unified Core fixture also includes the Project process-profile component. All are backed
by file-backed SQLite databases. No fake CommandEndpoint/QueryEndpoint is used.
"""
from contextlib import asynccontextmanager
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import Mock

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from types import SimpleNamespace

from tools.command_layer.agreement_draft_application import (
    AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, build_agreement_draft_ci_application,
)
from tools.command_layer.clm_contribution_lifecycle_application import (
    build_clm_contribution_lifecycle_ci_application,
)
from tools.command_layer.core import ActorContext, AuthorizationFacts, CommandError, LockBackend
from tools.command_layer.core import CommandRequest
from tools.command_layer.project_decision_application import (
    CREATE as PROJECT_DECISION_CREATE, VIEW_PERMISSION,
    build_project_decision_ci_application,
)
from tools.command_layer.project_process_profile import (
    PROFILE_CREATE, PROFILE_LIST, PROFILE_REASSIGN,
    build_project_process_profile_ci_application,
)
from tools.command_layer.unified_application import compose_unified_core_application
from tools.command_layer.labor_compensation_application import build_labor_compensation_application
from tools.command_layer.evidence_registration import EvidenceUploadAuthorizer
from tools.command_layer.evidence_upload import EvidenceUploadCoordinator
from tools.mcp_server.evidence_upload_runtime import (
    FilesystemEvidenceStorage,
    create_durable_evidence_upload_runtime,
    mount_durable_evidence_upload_runtime,
)
from tools.command_layer.ledger_posting import EntryTypeDefinition, LedgerPostingConfig, LedgerPostingRule, LedgerPostingService
from tools.command_layer.query import QueryAccessFacts, QueryRequest
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.catalog_business_server import create_ci_authenticated_catalog_business_app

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
        founder_role_id, founder_assignment_id = uid(60), uid(61)
        self.contribution_db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'FOUNDER','Founder')",
            (founder_role_id,),
        )
        self.contribution_db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            (founder_assignment_id,self.contribution_actor_pp,founder_role_id,NOW,ACTOR_ID),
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
               VALUES(?,?,1,'FULL','CI-1',?,?,?,?)""",
            (profile_id, PROJECT_ID, NOW, ACTOR_ID, NOW, "MCP E2E fixture"),
        )
        self.owner_user = uid(43)
        self.owner_pp = uid(44)
        self.owner_input = uid(45)
        self.owner_input_value = uid(46)
        self.owner_acceptance = uid(47)
        self.owner_agreement = uid(48)
        self.owner_agreement_version = uid(49)
        self.owner_rule = uid(50)
        self.owner_profile_assignment = uid(51)
        self.measurement_method = uid(52)
        self.measurement_method_version = uid(53)
        self.measurement_record = uid(54)
        self.own_evidence = uid(55)
        self.measurement_evidence = uid(56)
        self.balance_type = uid(57)
        self.process_type = uid(58)
        self.process_rule = uid(59)
        self.process_input = uid(60)
        self.contribution_db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)", (self.owner_user, "ACTIVE", NOW))
        self.contribution_db.execute("INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at,left_at) VALUES(?,?,?,'ACTIVE',?,NULL)", (self.owner_pp, PROJECT_ID, self.owner_user, NOW))
        # Profile versions are immutable; seed the intended profile at creation.
        self.contribution_db.execute("INSERT INTO agreements(agreement_id,project_id,agreement_type,status,created_at,created_by_user_id) VALUES(?,?,'COLLABORATION','ACTIVE',?,?)", (self.owner_agreement, PROJECT_ID, NOW, ACTOR_ID))
        self.contribution_db.execute("INSERT INTO agreement_versions(agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id) VALUES(?,?,1,'ACTIVE','2026-01-01','MCP E2E','{}',?,?)", (self.owner_agreement_version, self.owner_agreement, NOW, ACTOR_ID))
        self.contribution_db.execute("INSERT INTO agreement_contribution_rules(agreement_contribution_rule_id,agreement_version_id,contribution_type_id,method_version_id,measurement_required,acceptance_required,valuation_required) VALUES(?,?,?,NULL,0,1,1)", (self.owner_rule, self.owner_agreement_version, self.contribution_type))
        self.contribution_db.execute("INSERT INTO contribution_inputs(contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json) VALUES(?,?,?,?,?,'WORK','MCP success fixture',NULL,?,?,'SUBMITTED','{}')", (self.owner_input, PROJECT_ID, self.owner_pp, self.owner_rule, self.contribution_type, NOW, self.owner_user))
        self.contribution_db.execute("INSERT INTO contribution_input_values(contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code) VALUES(?,?,?,'UNIT','QUANTITY',NULL)", (self.owner_input_value, self.owner_input, "10.0000"))
        self.contribution_db.execute("INSERT INTO contribution_input_profile_assignments(contribution_input_profile_assignment_id,project_id,contribution_input_id,project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason) VALUES(?,?,?,?,?,NULL,?,'MCP success fixture')", (self.owner_profile_assignment, PROJECT_ID, self.owner_input, profile_id, NOW, ACTOR_ID))
        self.contribution_db.execute("INSERT INTO acceptances(acceptance_id,contribution_input_id,decision,record_status,decided_by_participant_id,decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json) VALUES(?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')", (self.owner_acceptance, self.owner_input, self.contribution_actor_pp, ACTOR_ID, NOW))
        self.contribution_db.execute("INSERT INTO balance_types(balance_type_id,code,name,description,status) VALUES(?,?,?,?,?)", (self.balance_type, "LABOR", "Labor", "MCP E2E", "ACTIVE"))
        self.contribution_db.execute("INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,'ACTIVE')", (self.measurement_method, "MCP_E2E", "MCP E2E"))
        self.contribution_db.execute("INSERT INTO method_versions(method_version_id,measurement_method_id,version_no,status,definition,valid_from,created_at,created_by_user_id) VALUES(?,?,1,'ACTIVE','{}','2026-01-01',?,?)", (self.measurement_method_version, self.measurement_method, NOW, ACTOR_ID))
        self.contribution_db.execute("UPDATE agreement_contribution_rules SET method_version_id=?,measurement_required=1 WHERE agreement_contribution_rule_id=?", (self.measurement_method_version, self.owner_rule))
        self.contribution_db.execute("INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')", (self.process_type, "MCP_PROCESS", "MCP Process"))
        self.contribution_db.execute("INSERT INTO agreement_contribution_rules(agreement_contribution_rule_id,agreement_version_id,contribution_type_id,method_version_id,measurement_required,acceptance_required,valuation_required) VALUES(?,?,?,?,1,1,0)", (self.process_rule, self.owner_agreement_version, self.process_type, self.measurement_method_version))
        self.contribution_db.execute("INSERT INTO contribution_inputs(contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json) VALUES(?,?,?,?,?,'WORK','MCP staged process fixture',NULL,?,?,'SUBMITTED','{}')", (self.process_input, PROJECT_ID, self.owner_pp, self.process_rule, self.process_type, NOW, self.owner_user))
        self.contribution_db.execute("INSERT INTO measurement_records(measurement_record_id,project_id,contribution_input_id,method_version_id,measured_value,unit,measured_at,recorded_at,status,created_by_user_id) VALUES(?,?,?,?,?,'UNIT',?,?,'CURRENT',?)", (self.measurement_record, PROJECT_ID, self.owner_input, self.measurement_method_version, "10.0000", NOW, NOW, ACTOR_ID))
        for evidence_id, storage_key, filename in (
            (self.own_evidence, "evidence/" + "d" * 32, "own.pdf"),
            (self.measurement_evidence, "evidence/" + "e" * 32, "measurement.pdf"),
        ):
            self.contribution_db.execute("INSERT INTO evidence(evidence_id,project_id,owner_user_id,evidence_type,storage_provider,uri_or_storage_key,filename,mime_type,size_bytes,created_at,checksum) VALUES(?,?,?,'DOCUMENT','CI_PRIVATE',?,?, 'application/pdf','64',?,?)", (evidence_id, PROJECT_ID, ACTOR_ID, storage_key, filename, NOW, b"x" * 32))
        self.contribution_db.commit()
        self.contribution_grants = {
            CREATE_OWN, AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT,
            PROJECT_DECISION_CREATE, VIEW_PERMISSION,
        }
        counter = iter(uid(1000 + i) for i in range(1000))
        self.evidence_storage_root = Path(self.contribution_temp.name) / "evidence-objects"
        self.upload_coordinator = EvidenceUploadCoordinator(
            FilesystemEvidenceStorage(self.evidence_storage_root)
        )
        self.contribution_uow_factory = SQLiteUnitOfWorkFactory(lambda: self.contribution_db)
        self.read_only_factory = SQLiteReadOnlySessionFactory(self.contribution_path)
        self.lock_backend_factory = lambda uow: NoopLocks()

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
            query_granted = (
                permission != "contribution.review.view"
                or permission in self.contribution_grants
            )
            return QueryAccessFacts(
                bool(user and user[0] == "ACTIVE"), participant is not None,
                actor.actor_user_id, project_id, query_granted,
            )

        posting = LedgerPostingService(
            config=LedgerPostingConfig(
                version="mcp-e2e-v2",
                rules=[LedgerPostingRule(
                    self.owner_rule, "SOURCE", "LABOR", "EARNED",
                    "QUANTITY", "QUANTITY", "UNIT", value_scale=4,
                )],
                entry_types=[
                    EntryTypeDefinition("EARNED", 1, "REVERSED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
                    EntryTypeDefinition("REVERSED", -1, "EARNED", frozenset({"LABOR"}), frozenset({"QUANTITY", "AMOUNT"})),
                ],
            ),
            id_factory=counter.__next__, clock=lambda: NOW,
        )
        self.contribution_app = build_clm_contribution_lifecycle_ci_application(
            unit_of_work_factory=self.contribution_uow_factory,
            read_only_session_factory=self.read_only_factory,
            authorization_resolver=authorize,
            query_access_resolver=query_access,
            lock_backend_factory=self.lock_backend_factory,
            audit_event_id_factory=counter.__next__,
            id_factory=counter.__next__,
            clock=lambda: NOW,
            parent_visible=lambda *args: True,
            measurement_attachable=lambda *args: True,
            ledger_posting_service=posting,
            upload_receipt_validator=self.upload_coordinator.receipt_is_trusted,
        )
        self.upload_authorizer = EvidenceUploadAuthorizer(
            unit_of_work_factory=self.contribution_uow_factory,
            authorization_resolver=authorize,
            lock_backend_factory=lambda uow: NoopLocks(),
        )
        self.agreement_app = build_agreement_draft_ci_application(
            unit_of_work_factory=self.contribution_uow_factory,
            read_only_session_factory=self.read_only_factory,
            authorization_resolver=authorize,
            lock_backend_factory=self.lock_backend_factory,
            audit_event_id_factory=counter.__next__,
            id_factory=counter.__next__,
            clock=lambda: NOW,
        )
        self.project_decision_app = build_project_decision_ci_application(
            unit_of_work_factory=self.contribution_uow_factory,
            read_only_session_factory=self.read_only_factory,
            authorization_resolver=authorize,
            query_access_resolver=query_access,
            lock_backend_factory=self.lock_backend_factory,
            audit_event_id_factory=counter.__next__,
            id_factory=counter.__next__,
            clock=lambda: NOW,
        )
        self.profile_clock = [NOW]
        self.labor_compensation_app = build_labor_compensation_application(
            unit_of_work_factory=self.contribution_uow_factory,
            read_only_session_factory=self.read_only_factory,
            repository_bundle_factory=self.contribution_app.repository_bundle_factory,
            authorization_resolver=authorize,
            query_access_resolver=query_access,
            lock_backend_factory=self.lock_backend_factory,
            audit_event_id_factory=counter.__next__,
            id_factory=counter.__next__,
            clock=lambda: NOW,
        )

        def profile_query_access(actor, project_id, permission):
            base = query_access(actor, project_id, permission)
            return QueryAccessFacts(
                base.user_active, base.participant_active, base.participant_user_id,
                base.participant_project_id, permission in self.contribution_grants,
            )

        self.process_profile_app = build_project_process_profile_ci_application(
            unit_of_work_factory=self.contribution_uow_factory,
            read_only_session_factory=self.read_only_factory,
            authorization_resolver=authorize,
            query_access_resolver=profile_query_access,
            lock_backend_factory=self.lock_backend_factory,
            audit_event_id_factory=counter.__next__,
            id_factory=counter.__next__,
            clock=lambda: self.profile_clock[0],
        )
        self.agreement = SimpleNamespace(
            actor_pp=self.contribution_actor_pp, other_pp=self.owner_pp,
        )
        self.project_decision = SimpleNamespace(
            actor_pp=self.contribution_actor_pp, other_pp=self.owner_pp,
        )
        self.applications = {
            "clm_contribution_lifecycle_ci": self.contribution_app,
            "agreement_draft_ci": self.agreement_app,
            "project_decision_ci": self.project_decision_app,
            "project_process_profile_ci": self.process_profile_app,
            "labor_compensation_ci": self.labor_compensation_app,
        }
        self.unified_application = compose_unified_core_application(
            applications=self.applications,
        )

    async def asyncTearDown(self):
        self.contribution_db.close()
        self.contribution_temp.cleanup()

    @asynccontextmanager
    async def client(self):
        app = create_ci_authenticated_catalog_business_app(
            application=self.unified_application,
            token_verifier=CatalogVerifier(),
            identity_resolver=CatalogResolver(),
        )
        upload_runtime = create_durable_evidence_upload_runtime(
            core_database_path=self.contribution_path,
            registry_database_path=Path(self.contribution_temp.name) / "upload-registry.sqlite",
            storage_root=self.evidence_storage_root,
            authorize=self.upload_authorizer,
            register=lambda actor, project_id, receipt: self.unified_application.command_endpoint.handle(
                CommandRequest("evidence.upload.register", project_id, {"upload_receipt": receipt}),
                actor,
            ),
            coordinator=self.upload_coordinator,
            janitor_interval_seconds=1,
        )
        mount_durable_evidence_upload_runtime(app, upload_runtime)
        async with app.router.lifespan_context(app):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app),
                base_url="http://127.0.0.1:8765",
                headers={"Authorization": "Bearer alice"},
            ) as http_client:
                self.http_client = http_client
                async with Client(streamable_http_client(
                    "http://127.0.0.1:8765/mcp", http_client=http_client,
                )) as mcp_client:
                    yield mcp_client

    async def call(self, client, operation, payload=None, *, query=False, project=PROJECT_ID):
        args = {"project_id": uuid_text(project)}
        args["filters" if query else "payload"] = (payload if payload is not None else {}) if query else payload
        return await client.call_tool("clm." + operation, args)

    async def test_unified_core_surface_exposes_each_component_command_once(self):
        command_names = set(self.unified_application.command_registry.definitions)
        expected = set()
        for application in self.applications.values():
            expected.update(application.command_registry.definitions)
        self.assertEqual(command_names, expected)
        self.assertEqual(len(command_names), len(expected))
        self.assertTrue(self.unified_application.command_registry.frozen)
        self.assertTrue(self.unified_application.query_registry.frozen)
        self.assertIs(
            self.contribution_app.unit_of_work_factory,
            self.agreement_app.unit_of_work_factory,
        )
        self.assertIs(
            self.contribution_app.unit_of_work_factory,
            self.project_decision_app.unit_of_work_factory,
        )
        self.assertIs(
            self.unified_application.unit_of_work_factory,
            self.contribution_uow_factory,
        )
        self.assertEqual(
            set(self.unified_application.query_registry.definitions),
            {
                "contribution_input.list_own", "contribution_input.list_project",
                "review.list_project", "measurement.list_project",
                "contribution.list_project", "ledger.list_own", "ledger.list_project",
                "ledger.balance_own", "ledger.balance_project", "project.decision.list",
                "contribution_input.review_process", "evidence.list_for_input",
                "evidence.list_for_measurement", PROFILE_LIST,
                "labor_compensation.summary",
            },
        )
        with self.assertRaises(CommandError):
            self.unified_application.command_registry.get("not.registered")
        with self.assertRaises(CommandError):
            self.unified_application.query_registry.get("not.registered")


    async def test_project_process_profile_lifecycle_runs_through_shared_core(self):
        self.contribution_grants.update({
            CREATE_OWN, "project.process_profile.manage", "project.process_profile.view",
        })
        actor = ActorContext(ACTOR_ID)

        # Version publication is immediate and does not rewrite historical assignments.
        created = self.unified_application.command_endpoint.handle(
            CommandRequest(PROFILE_CREATE, PROJECT_ID, {
                "profile_code": "EXTENDED",
                "specification_revision": "PROFILE-2",
                "profile_config": {"evidence_required": True, "scoring": {"mode": "weighted"}},
                "reason": "Enable evidence and weighted scoring",
            }), actor,
        )
        self.assertIsInstance(created["project_process_profile_version_id"], bytes)
        self.assertEqual(len(created["project_process_profile_version_id"]), 16)
        self.assertEqual(created["version_no"], 2)
        self.assertEqual(created["profile_code"], "EXTENDED")

        # A newly submitted input captures the currently effective version.
        new_input = self.unified_application.command_endpoint.handle(
            CommandRequest(CREATE_OWN, PROJECT_ID, {
                "contribution_type_id": self.contribution_type,
                "input_kind": "WORK_RESULT",
                "description": "Created after profile version 2 publication",
            }), actor,
        )
        input_id = new_input.contribution_input_id
        initial_assignment = self.contribution_db.execute(
            "SELECT project_process_profile_version_id,valid_to FROM contribution_input_profile_assignments WHERE contribution_input_id=?",
            (input_id,),
        ).fetchone()
        self.assertEqual(initial_assignment, (created["project_process_profile_version_id"], None))

        # A third version is published. Existing inputs retain their assigned version.
        self.unified_application.command_endpoint.handle(
            CommandRequest(PROFILE_CREATE, PROJECT_ID, {
                "profile_code": "FULL",
                "specification_revision": "PROFILE-3",
                "profile_config": {"verification_required": True},
                "reason": "Enable full verification workflow",
            }), actor,
        )
        retained_assignment = self.contribution_db.execute(
            "SELECT project_process_profile_version_id FROM contribution_input_profile_assignments WHERE contribution_input_id=? AND valid_to IS NULL",
            (self.owner_input,),
        ).fetchone()
        self.assertEqual(retained_assignment[0], uid(42))
        current_before_reassignment = self.contribution_db.execute(
            "SELECT project_process_profile_version_id FROM contribution_input_profile_assignments WHERE contribution_input_id=? AND valid_to IS NULL",
            (input_id,),
        ).fetchone()
        self.assertEqual(current_before_reassignment[0], created["project_process_profile_version_id"])
        self.profile_clock[0] = "2026-12-21T10:05:00.000000Z"
        reassigned = self.unified_application.command_endpoint.handle(
            CommandRequest(PROFILE_REASSIGN, PROJECT_ID, {
                "contribution_input_id": input_id,
                "profile_version_id": uid(42),
                "reason": "Keep this input on the EXTENDED workflow",
            }), actor,
        )
        self.assertEqual(reassigned["from_profile_version_id"], self.contribution_db.execute(
            "SELECT project_process_profile_version_id FROM contribution_input_profile_assignments WHERE contribution_input_id=? AND valid_to IS NOT NULL",
            (input_id,),
        ).fetchone()[0])

        # The existing owner input has downstream acceptance and measurement records;
        # reassignment must be rejected and leave its assignment untouched.
        with self.assertRaises(CommandError):
            self.unified_application.command_endpoint.handle(
                CommandRequest(PROFILE_REASSIGN, PROJECT_ID, {
                    "contribution_input_id": self.owner_input,
                    "profile_version_id": created["project_process_profile_version_id"],
                    "reason": "Must be rejected after downstream records",
                }), actor,
            )

        listed = self.unified_application.query_endpoint.handle(
            QueryRequest(PROFILE_LIST, PROJECT_ID, {}), actor,
        )
        self.assertEqual([item["version_no"] for item in listed.data["versions"]], [3, 2, 1])
        history = [item for item in listed.data["assignment_history"] if item["contribution_input_id"] == input_id]
        self.assertEqual(len(history), 2)
        self.assertIsNotNone(history[0]["valid_to"])
        self.assertIsNone(history[1]["valid_to"])
        self.assertEqual(history[1]["profile_version_id"], uid(42))

        audit_codes = [row[0] for row in self.contribution_db.execute(
            "SELECT action_code FROM audit_events WHERE project_id=? ORDER BY occurred_at,audit_event_id",
            (PROJECT_ID,),
        ).fetchall()]
        self.assertIn("PROJECT_PROCESS_PROFILE_VERSION_CREATED", audit_codes)
        self.assertIn("CONTRIBUTION_INPUT_PROCESS_PROFILE_REASSIGNED", audit_codes)

    async def test_upload_register_and_attach_share_the_catalog_core_endpoint(self):
        self.contribution_grants.update({CREATE_OWN, "evidence.upload", "evidence.attach_own", "evidence.view"})
        async with self.client() as client:
            created = await self.call(client, "contribution_input.create_own", {
                "contribution_type_id": uuid_text(self.contribution_type),
                "input_kind": "WORK_RESULT",
                "description": "Evidence uploaded through the shared authenticated application",
            })
            self.assertFalse(created.is_error, created.content)
            input_id = created.structured_content["contribution_input_id"]

            staged = await self.http_client.post(
                f"/evidence/uploads/{uuid_text(PROJECT_ID)}",
                headers={
                    "Content-Type": "application/octet-stream",
                    "X-Evidence-Filename": "shared-runtime-proof.pdf",
                },
                content=b"%PDF-1.7\\nshared MCP runtime evidence",
            )
            self.assertEqual(staged.status_code, 201, staged.text)
            self.assertNotIn("evidence/", staged.text)
            capability = staged.json()["capability"]

            registered = await self.http_client.post(
                f"/evidence/uploads/{uuid_text(PROJECT_ID)}/register",
                json={"capability": capability},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            evidence_id = registered.json()["evidence_id"]

            attached = await self.call(client, "evidence.attach_own", {
                "contribution_input_id": input_id,
                "evidence_id": evidence_id,
                "relation_description": "Uploaded and registered in the same Core application",
            })
            self.assertFalse(attached.is_error, attached.content)
            listed_evidence = await self.call(client, "evidence.list_for_input", {
                "contribution_input_id": input_id,
            }, query=True)
            self.assertFalse(listed_evidence.is_error, listed_evidence.content)
            self.assertEqual(listed_evidence.structured_content["items"][0]["id"], evidence_id)
            self.assertNotIn("storage_key", str(listed_evidence.structured_content))

            row = self.contribution_db.execute(
                "SELECT project_id,owner_user_id,filename,storage_provider,uri_or_storage_key "
                "FROM evidence WHERE evidence_id=?",
                (uuid.UUID(evidence_id).bytes,),
            ).fetchone()
            self.assertEqual(row[:3], (PROJECT_ID, ACTOR_ID, "shared-runtime-proof.pdf"))
            self.assertEqual(row[3], "LOCAL_FS")
            self.assertTrue(row[4].startswith("evidence/"))
            self.assertEqual(
                self.contribution_db.execute(
                    "SELECT COUNT(*) FROM contribution_input_evidence WHERE contribution_input_id=? AND evidence_id=?",
                    (uuid.UUID(input_id).bytes, uuid.UUID(evidence_id).bytes),
                ).fetchone()[0],
                1,
            )
            replay = await self.http_client.post(
                f"/evidence/uploads/{uuid_text(PROJECT_ID)}/register",
                json={"capability": capability},
            )
            self.assertEqual(replay.status_code, 403)

    async def test_real_core_success_paths_cover_all_query_routes_and_mutation_surfaces(self):
        async with self.client() as client:
            listed = await client.list_tools()
            self.assertEqual(len(listed.tools), 43)

            self.contribution_grants.update({
                "contribution_input.verify", "acceptance.decide",
                "contribution.recognize", "valuation.create",
                "evidence.attach_own", "measurement.evidence.attach", "evidence.view", "ledger.adjust",
                "contribution.review.view",
            })
            created_input = await self.call(client, "contribution_input.create_own", {
                "contribution_type_id": uuid_text(self.contribution_type),
                "input_kind": "WORK_RESULT",
                "description": "Created through real SQLite Core",
            })
            self.assertFalse(created_input.is_error, created_input.content)
            own_input_id = created_input.structured_content["contribution_input_id"]

            attached = await self.call(client, "evidence.attach_own", {
                "contribution_input_id": own_input_id,
                "evidence_id": uuid_text(self.own_evidence),
                "relation_description": "MCP-owned evidence attachment",
            })
            self.assertFalse(attached.is_error, attached.content)

            measured = await self.call(client, "measurement.evidence.attach", {
                "measurement_record_id": uuid_text(self.measurement_record),
                "evidence_id": uuid_text(self.measurement_evidence),
                "relation_description": "MCP measurement evidence",
            })
            self.assertFalse(measured.is_error, measured.content)

            verified = await self.call(client, "contribution_input.verify", {
                "contribution_input_id": uuid_text(self.owner_input),
                "result": "VERIFIED",
                "comment": "MCP E2E verification",
            })
            self.assertFalse(verified.is_error, verified.content)

            accepted = await self.call(client, "acceptance.decide", {
                "contribution_input_id": uuid_text(self.owner_input),
                "decision": "ACCEPTED",
                "supersedes_record_id": uuid_text(self.owner_acceptance),
                "comment": "MCP E2E acceptance",
            })
            self.assertFalse(accepted.is_error, accepted.content)

            recognized = await self.call(client, "contribution.recognize", {
                "sources": [{
                    "contribution_input_id": uuid_text(self.owner_input),
                    "contribution_input_value_id": uuid_text(self.owner_input_value),
                    "allocated_value": "2.0000",
                    "unit": "UNIT",
                    "source_role": "PRIMARY",
                }],
            })
            self.assertFalse(recognized.is_error, recognized.content)
            contribution_id = recognized.structured_content["contribution_id"]

            valuation = await self.call(client, "valuation.create", {
                "contribution_id": contribution_id,
                "amount": "125.50",
                "currency_or_unit": "USD",
                "valuation_basis": "Agreed fixed value",
            })
            self.assertFalse(valuation.is_error, valuation.content)

            source_entry = self.contribution_db.execute(
                "SELECT ledger_entry_id FROM contribution_ledger_entries WHERE contribution_id=?",
                (uuid.UUID(contribution_id).bytes,),
            ).fetchone()
            self.assertIsNotNone(source_entry)
            correction = await self.call(client, "ledger.adjust", {
                "source_entry_id": uuid_text(source_entry[0]),
                "reason": "MCP E2E correction",
            })
            self.assertFalse(correction.is_error, correction.content)

            for operation in (
                "contribution_input.list_own", "contribution_input.list_project",
                "review.list_project", "measurement.list_project",
                "contribution.list_project", "ledger.list_own",
                "ledger.list_project", "ledger.balance_own", "ledger.balance_project",
                "project.decision.list", "evidence.list_for_input", "evidence.list_for_measurement",
            ):
                filters = (
                    {"contribution_input_id": own_input_id}
                    if operation == "evidence.list_for_input"
                    else {"measurement_record_id": uuid_text(self.measurement_record)}
                    if operation == "evidence.list_for_measurement" else {}
                )
                result = await self.call(client, operation, filters, query=True)
                self.assertFalse(result.is_error, f"{operation}: {result.content}")
                visible = str(result.structured_content)
                core_filters = (
                    {"contribution_input_id": uuid.UUID(own_input_id).bytes}
                    if operation == "evidence.list_for_input"
                    else {"measurement_record_id": self.measurement_record}
                    if operation == "evidence.list_for_measurement" else {}
                )
                core_result = self.unified_application.query_endpoint.handle(
                    QueryRequest(operation, PROJECT_ID, core_filters),
                    ActorContext(ACTOR_ID),
                )
                core_visible = str(core_result.data)
                expected_root_fields = {
                    "contribution_input.list_own": {"items"},
                    "contribution_input.list_project": {"items"},
                    "review.list_project": {"verification_records", "acceptances"},
                    "measurement.list_project": {"items"},
                    "contribution.list_project": {"items"},
                    "ledger.list_own": {"entries"},
                    "ledger.list_project": {"entries"},
                    "ledger.balance_own": {"balances"},
                    "ledger.balance_project": {"balances"},
                    "project.decision.list": {"items"},
                    "evidence.list_for_input": {"items"},
                    "evidence.list_for_measurement": {"items"},
                }
                self.assertEqual(
                    set(core_result.data), expected_root_fields[operation],
                    f"{operation} Core root allowlist",
                )
                if operation in {"contribution_input.list_own", "contribution_input.list_project"}:
                    for item in core_result.data["items"]:
                        self.assertEqual(set(item), {
                            "id", "project_participant_id", "contribution_type_id",
                            "input_kind", "description", "occurred_at", "submitted_at",
                            "status", "values", "evidence",
                        })
                        for value in item["values"]:
                            self.assertEqual(set(value), {
                                "id", "value", "unit", "value_role", "currency_code",
                            })
                        for evidence in item["evidence"]:
                            self.assertEqual(set(evidence), {
                                "id", "evidence_type", "filename", "mime_type",
                                "size_bytes", "description", "created_at",
                            })
                elif operation == "review.list_project":
                    for item in core_result.data["verification_records"]:
                        self.assertEqual(set(item), {
                            "id", "contribution_input_id", "status",
                            "reviewer_participant_id", "occurred_at",
                            "supersedes_id", "result",
                        })
                    for item in core_result.data["acceptances"]:
                        self.assertEqual(set(item), {
                            "id", "contribution_input_id", "status",
                            "reviewer_participant_id", "occurred_at",
                            "supersedes_id", "decision",
                        })
                elif operation in {"evidence.list_for_input", "evidence.list_for_measurement"}:
                    for item in core_result.data["items"]:
                        self.assertEqual(set(item), {
                            "id", "evidence_type", "filename", "mime_type",
                            "size_bytes", "description", "created_at",
                        })
                elif operation == "measurement.list_project":
                    for item in core_result.data["items"]:
                        self.assertEqual(set(item), {
                            "id", "contribution_input_id", "method_version_id",
                            "measured_value", "unit", "measured_at", "recorded_at",
                            "status", "supersedes_id",
                        })
                elif operation == "contribution.list_project":
                    for item in core_result.data["items"]:
                        self.assertEqual(set(item), {
                            "id", "project_participant_id", "contribution_type_id",
                            "recognized_at", "status", "created_at", "supersedes_id",
                            "sources", "valuations",
                        })
                        for source in item["sources"]:
                            self.assertEqual(set(source), {
                                "contribution_input_id", "contribution_input_value_id",
                                "allocated_value", "unit", "source_role",
                                "shared_result_allocation_line_id",
                            })
                        for valuation in item["valuations"]:
                            self.assertEqual(set(valuation), {
                                "id", "amount", "currency_or_unit", "valuation_basis",
                                "valued_at", "agreement_version_id", "status", "supersedes_id",
                            })
                elif operation in {"ledger.list_own", "ledger.list_project"}:
                    for entry in core_result.data["entries"]:
                        self.assertEqual(set(entry), {
                            "id", "project_participant_id", "contribution_id",
                            "entry_type", "balance_type_code", "balance_type_name",
                            "quantity", "unit", "amount", "currency", "occurred_at",
                            "recorded_at", "source_reference", "reason",
                        })
                elif operation in {"ledger.balance_own", "ledger.balance_project"}:
                    for balance in core_result.data["balances"]:
                        self.assertEqual(set(balance), {
                            "project_participant_id", "balance_type_code",
                            "balance_type_name", "value_kind", "unit_or_currency", "total",
                        })
                for private_field in (
                    "actor_user_id", "recorded_by_user_id", "reviewer_user_id",
                    "created_by_user_id", "submitted_by_user_id", "storage_key",
                    "uri_or_storage_key", "checksum", "parameters_json", "comment",
                    "audit_event_id", "permission_code",
                ):
                    self.assertNotIn(private_field, visible, operation)
                    self.assertNotIn(private_field, core_visible, f"{operation} Core read model")

            economic = await self.call(client, "contribution.list_project", query=True)
            self.assertFalse(economic.is_error, economic.content)
            self.assertTrue(economic.structured_content["items"])
            self.assertTrue(economic.structured_content["items"][0]["valuations"])
            ledger = await self.call(client, "ledger.list_project", query=True)
            self.assertFalse(ledger.is_error, ledger.content)
            self.assertTrue(ledger.structured_content["entries"])
            for entry in ledger.structured_content["entries"]:
                self.assertIn("balance_type_code", entry)
                self.assertNotIn("actor_user_id", entry)
                self.assertNotIn("storage_key", entry)
                self.assertNotIn("audit_event_id", entry)
            balances = await self.call(client, "ledger.balance_project", query=True)
            self.assertFalse(balances.is_error, balances.content)
            for balance in balances.structured_content["balances"]:
                self.assertIn("balance_type_code", balance)
                self.assertIn("total", balance)
                self.assertNotIn("permission_code", balance)

            agreement_id, party_one, party_two, version_id = uid(200), uid(201), uid(202), uid(203)
            result = await self.call(client, "agreement.create", {
                "agreement_id": uuid_text(agreement_id), "agreement_type": "COLLABORATION",
            })
            self.assertFalse(result.is_error, result.content)
            for party_id, participant_id, party_role in (
                (party_one, self.agreement.actor_pp, "FOUNDER"),
                (party_two, self.agreement.other_pp, "EXECUTOR"),
            ):
                result = await self.call(client, "agreement.party.add", {
                    "agreement_id": uuid_text(agreement_id),
                    "agreement_party_id": uuid_text(party_id),
                    "project_participant_id": uuid_text(participant_id),
                    "party_role": party_role,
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
            core_decisions = self.unified_application.query_endpoint.handle(
                QueryRequest("project.decision.list", PROJECT_ID, {}),
                ActorContext(ACTOR_ID),
            )
            self.assertEqual(len(core_decisions.data["items"]), 1)
            self.assertNotIn(
                "recorded_by_user_id", core_decisions.data["items"][0],
            )
            self.assertEqual(
                set(core_decisions.data["items"][0]),
                {
                    "id", "title", "decision_text", "rationale", "recorded_at",
                    "status", "supersedes_decision_id", "participants",
                },
            )
            self.assertEqual(
                set(core_decisions.data["items"][0]["participants"][0]),
                {
                    "participant_row_id", "project_participant_id",
                    "participation_role", "acknowledgement_status", "acknowledged_at",
                },
            )

    async def test_measurement_verification_acceptance_process_runs_entirely_through_mcp(self):
        self.contribution_grants.update({
            "measurement.create", "contribution.review.view",
            "contribution_input.verify", "acceptance.decide",
        })
        async with self.client() as client:
            initial = await self.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(self.process_input),
            }, query=True)
            self.assertFalse(initial.is_error, initial.content)
            self.assertEqual(initial.structured_content["process_state"], "MEASUREMENT_REQUIRED")
            self.assertFalse(initial.structured_content["recognition_ready"])
            measured = await self.call(client, "measurement.record", {
                "contribution_input_id": uuid_text(self.process_input),
                "method_version_id": uuid_text(self.measurement_method_version),
                "measured_value": "10.0000", "unit": "UNIT", "measured_at": NOW,
            })
            self.assertFalse(measured.is_error, measured.content)
            measurement_id = measured.structured_content["measurement_record_id"]
            evidence_id = uid(880)
            self.contribution_db.execute(
                """INSERT INTO evidence
                   (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                    uri_or_storage_key,filename,mime_type,size_bytes,description,created_at,checksum)
                   VALUES(?,?,?,'DOCUMENT','LOCAL_FS',?,'measurement-proof.pdf','application/pdf',64,?,?,NULL)""",
                (evidence_id, PROJECT_ID, ACTOR_ID, "evidence/mcp-measurement-proof.pdf",
                 "Measurement evidence", NOW),
            )
            self.contribution_db.commit()
            self.contribution_grants.update({"measurement.evidence.attach", "evidence.view"})
            attached_measurement = await self.call(client, "measurement.evidence.attach", {
                "measurement_record_id": measurement_id,
                "evidence_id": uuid_text(evidence_id),
                "relation_description": "MCP measurement evidence",
            })
            self.assertFalse(attached_measurement.is_error, attached_measurement.content)
            measurement_evidence = await self.call(client, "evidence.list_for_measurement", {
                "measurement_record_id": measurement_id,
            }, query=True)
            self.assertFalse(measurement_evidence.is_error, measurement_evidence.content)
            self.assertEqual(
                measurement_evidence.structured_content["items"][0]["id"],
                uuid_text(evidence_id),
            )
            self.assertNotIn("storage_key", str(measurement_evidence.structured_content))
            after_measurement = await self.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(self.process_input),
            }, query=True)
            self.assertFalse(after_measurement.is_error, after_measurement.content)
            self.assertEqual(after_measurement.structured_content["process_state"], "VERIFICATION_REQUIRED")
            self.assertEqual(after_measurement.structured_content["current_measurement_record_id"], measurement_id)
            verified = await self.call(client, "contribution_input.verify", {
                "contribution_input_id": uuid_text(self.process_input),
                "result": "VERIFIED", "comment": "MCP E2E measurement verification",
            })
            self.assertFalse(verified.is_error, verified.content)
            after_verification = await self.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(self.process_input),
            }, query=True)
            self.assertFalse(after_verification.is_error, after_verification.content)
            self.assertEqual(after_verification.structured_content["process_state"], "ACCEPTANCE_REQUIRED")
            self.assertEqual(after_verification.structured_content["current_verification_result"], "VERIFIED")
            accepted = await self.call(client, "acceptance.decide", {
                "contribution_input_id": uuid_text(self.process_input),
                "decision": "ACCEPTED", "comment": "MCP E2E acceptance",
            })
            self.assertFalse(accepted.is_error, accepted.content)
            ready = await self.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(self.process_input),
            }, query=True)
            self.assertFalse(ready.is_error, ready.content)
            self.assertEqual(ready.structured_content["process_state"], "READY_FOR_RECOGNITION")
            self.assertTrue(ready.structured_content["recognition_ready"])
            self.assertEqual(len(ready.structured_content["measurement_history"]), 1)
            self.assertEqual(len(ready.structured_content["review_history"]), 2)
            core_ready = self.unified_application.query_endpoint.handle(
                QueryRequest(
                    "contribution_input.review_process", PROJECT_ID,
                    {"contribution_input_id": self.process_input},
                ),
                ActorContext(ACTOR_ID),
            )
            self.assertEqual(
                set(core_ready.data),
                {
                    "contribution_input_id", "input_status",
                    "agreement_contribution_rule_id", "measurement_required",
                    "acceptance_required", "required_method_version_id",
                    "current_measurement_record_id", "current_verification_record_id",
                    "current_verification_result", "current_acceptance_id",
                    "current_acceptance_decision", "measurement_ready",
                    "verification_ready", "acceptance_ready", "recognition_ready",
                    "process_state", "next_action", "measurement_history", "review_history",
                },
            )
            for item in core_ready.data["measurement_history"]:
                self.assertEqual(set(item), {
                    "measurement_record_id", "method_version_id", "measured_value",
                    "unit", "measured_at", "recorded_at", "status",
                    "supersedes_measurement_record_id",
                })
            for item in core_ready.data["review_history"]:
                self.assertEqual(set(item), {
                    "record_kind", "record_id", "result", "status",
                    "recorded_at", "supersedes_record_id",
                })
            for private_field in (
                "actor_user_id", "reviewer_user_id", "created_by_user_id",
                "submitted_by_user_id", "comment", "parameters_json",
                "storage_key", "permission_code", "audit_event_id",
            ):
                self.assertNotIn(private_field, str(core_ready.data), "review_process Core read model")
        self.assertEqual(self.contribution_db.execute(
            "SELECT status,method_version_id,measured_value FROM measurement_records WHERE measurement_record_id=?",
            (uuid.UUID(measurement_id).bytes,),
        ).fetchone(), ("CURRENT", self.measurement_method_version, "10.0000"))
        self.assertEqual(self.contribution_db.execute(
            "SELECT result,record_status FROM verification_records WHERE contribution_input_id=?",
            (self.process_input,),
        ).fetchone(), ("VERIFIED", "CURRENT"))
        self.assertEqual(self.contribution_db.execute(
            "SELECT decision,record_status FROM acceptances WHERE contribution_input_id=?",
            (self.process_input,),
        ).fetchone(), ("ACCEPTED", "CURRENT"))

    async def test_acl_denial_cross_project_and_inactive_membership_are_enforced_by_core(self):
        denied_payloads = {
            "measurement.record": {"contribution_input_id": uuid_text(uid(300)), "method_version_id": uuid_text(self.measurement_method_version), "measured_value": "1.00", "unit": "UNIT", "measured_at": NOW},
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
        process_query = self.contribution_app.query_registry.get("contribution_input.review_process")
        process_query_spy = Mock(wraps=process_query.handler)
        object.__setattr__(process_query, "handler", process_query_spy)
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
            denied_process = await self.call(client, "contribution_input.review_process", {
                "contribution_input_id": uuid_text(self.process_input),
            }, query=True)
            self.assertTrue(denied_process.is_error)
        for operation, spy in handler_spies.items():
            spy.assert_not_called()
        project_query_spy.assert_not_called()
        process_query_spy.assert_not_called()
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
