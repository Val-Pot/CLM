from __future__ import annotations
import json, secrets, sqlite3, tempfile, time, unittest, uuid
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from tools.command_layer.core import ActorContext, AuthorizationGuard, CommandError
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver, SQLiteRoleAssignmentReader
from tools.command_layer.economic_acl import load_economic_acl_manifest
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.project_registration import SQLiteSelfServiceProjectRegistration
from tools.mcp_server.server_pilot import ServerPilotAuthorization, initialize_database, query_access

ROOT=Path(__file__).resolve().parents[2]
def uuid7_text():
    ms=int(time.time()*1000)&((1<<48)-1)
    value=(ms<<80)|(0x7<<76)|(secrets.randbits(12)<<64)|(0b10<<62)|secrets.randbits(62)
    return str(uuid.UUID(int=value))

class MultiFreelancerTenantIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.database=Path(self.temp.name)/"clm.sqlite"
        initialize_database(self.database)
        self.uow_factory=SQLiteUnitOfWorkFactory(lambda:sqlite3.connect(self.database,timeout=30),close_connections=True)
        manifest=load_economic_acl_manifest(
            ROOT/"config/acl/acl-manifest.v1.json",
            ROOT/"config/acl/economic-application-acl-extension.v1.json",
        )
        self.role_reader=SQLiteRoleAssignmentReader(ApprovedRolePermissionResolver(manifest))
        self.acl=ServerPilotAuthorization(self.role_reader,self.uow_factory)
        self.registration=SQLiteSelfServiceProjectRegistration(
            connection_factory=lambda:sqlite3.connect(self.database,timeout=30),
            initial_project_status="ACTIVE",
        )
        self.freelancer_a=self._register("freelancer-a","A project")
        self.freelancer_b=self._register("freelancer-b","B project")
    def tearDown(self):
        self.temp.cleanup()
    def _principal(self,subject):
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://identity.example",subject),
            frozenset({"clm:mcp","clm:register"}),
        )
    def _register(self,subject,name):
        return self.registration.create_project(
            principal=self._principal(subject),idempotency_key=uuid7_text(),project_name=name
        )
    def _facts(self,actor,project_id,permission):
        with self.uow_factory.begin() as uow:
            return self.acl(uow,actor,project_id,permission)
    def test_owned_uow_factory_closes_connection_after_command(self):
        connections = []

        def connect():
            connection = sqlite3.connect(self.database, timeout=30)
            connections.append(connection)
            return connection

        factory = SQLiteUnitOfWorkFactory(connect, close_connections=True)
        with factory.begin() as uow:
            self.assertEqual(uow.execute("SELECT 1").fetchone()[0], 1)
            uow._commit()

        with self.assertRaises(sqlite3.ProgrammingError):
            connections[0].execute("SELECT 1")

    def test_users_are_isolated_for_command_and_query_access(self):
        actor=ActorContext(self.freelancer_a["user_id"])
        own=self._facts(actor,self.freelancer_a["project_id"],"agreement.create")
        other=self._facts(actor,self.freelancer_b["project_id"],"agreement.create")
        self.assertTrue(own.direct_grant_valid)
        self.assertFalse(other.direct_grant_valid)
        with self.assertRaises(CommandError) as denied:
            AuthorizationGuard().require(actor,self.freelancer_b["project_id"],"agreement.create",other)
        self.assertEqual(denied.exception.code,"FORBIDDEN")
        self.assertTrue(query_access(
            self.database,actor,self.freelancer_a["project_id"],"contract.agreement.summary",
            self.role_reader,self.uow_factory
        ).query_allowed)
        self.assertFalse(query_access(
            self.database,actor,self.freelancer_b["project_id"],"contract.agreement.summary",
            self.role_reader,self.uow_factory
        ).query_allowed)
    def test_server_authorization_rechecks_mapping_status_when_registry_entry_remains(self):
        manifest_path=ROOT/"config/acl/acl-manifest.v1.json"
        manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
        mapping=next(
            item for item in manifest["permissions"] if item["code"]=="evidence.view"
        )["role_grants"]["CONTRIBUTOR"]
        self.assertEqual(mapping["approval_status"],"approved")
        mapping["approval_status"]="candidate"
        with tempfile.TemporaryDirectory() as directory:
            changed=Path(directory)/"acl-manifest.json"
            changed.write_text(json.dumps(manifest),encoding="utf-8")
            from tools.command_layer.sqlite_economic_authorization import SQLiteEconomicAuthorizationResolver
            resolver=SQLiteEconomicAuthorizationResolver(
                clock=lambda:"2026-12-21T12:00:00.000000Z",
                base_manifest_path=changed,
                extension_path=ROOT/"config/acl/economic-application-acl-extension.v1.json",
            )
            acl=ServerPilotAuthorization(self.role_reader,self.uow_factory,resolver)
            with self.uow_factory.begin() as uow:
                facts=acl(uow,ActorContext(self.freelancer_a["user_id"]),
                          self.freelancer_a["project_id"],"evidence.view")
            self.assertFalse(facts.direct_grant_valid)

    def test_server_authorization_requires_registry_entry_even_when_mapping_is_approved(self):
        manifest_path=ROOT/"config/acl/acl-manifest.v1.json"
        manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
        grant=next(
            row for row in manifest["approval_policy"]["approved_grants"]
            if row["permission_code"]=="evidence.view" and row["role_code"]=="CONTRIBUTOR"
        )
        manifest["approval_policy"]["approved_grants"].remove(grant)
        with tempfile.TemporaryDirectory() as directory:
            changed=Path(directory)/"acl-manifest.json"
            changed.write_text(json.dumps(manifest),encoding="utf-8")
            from tools.command_layer.sqlite_economic_authorization import SQLiteEconomicAuthorizationResolver
            resolver=SQLiteEconomicAuthorizationResolver(
                clock=lambda:"2026-12-21T12:00:00.000000Z",
                base_manifest_path=changed,
                extension_path=ROOT/"config/acl/economic-application-acl-extension.v1.json",
            )
            acl=ServerPilotAuthorization(self.role_reader,self.uow_factory,resolver)
            with self.uow_factory.begin() as uow:
                facts=acl(uow,ActorContext(self.freelancer_a["user_id"]),
                          self.freelancer_a["project_id"],"evidence.view")
            self.assertFalse(facts.direct_grant_valid)

    def test_one_identity_can_own_multiple_projects(self):
        second=self._register("freelancer-a","A second project")
        actor=ActorContext(self.freelancer_a["user_id"])
        self.assertEqual(second["user_id"],self.freelancer_a["user_id"])
        self.assertNotEqual(second["project_id"],self.freelancer_a["project_id"])
        self.assertTrue(self._facts(actor,second["project_id"],"agreement.create").direct_grant_valid)
    def test_registration_idempotency_replay_and_payload_conflict(self):
        principal=self._principal("freelancer-replay")
        key=uuid7_text()
        first=self.registration.create_project(principal=principal,idempotency_key=key,project_name="Original")
        replay=self.registration.create_project(principal=principal,idempotency_key=key,project_name="Original")
        self.assertEqual(first["project_id"],replay["project_id"])
        self.assertTrue(replay["replayed"])
        with self.assertRaises(CommandError):
            self.registration.create_project(principal=principal,idempotency_key=key,project_name="Changed")
    def test_project_manager_precedence_applies_when_member_has_multiple_roles(self):
        actor=ActorContext(self.freelancer_a["user_id"])
        with closing(sqlite3.connect(self.database)) as db:
            role_id=uuid.UUID(uuid7_text()).bytes
            db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",(role_id,"PROJECT_MANAGER","Project Manager"))
            participant=self.freelancer_a["project_participant_id"]
            db.execute(
                "INSERT INTO project_role_assignments(role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id) VALUES(?,?,?,?,NULL,?)",
                (uuid.UUID(uuid7_text()).bytes,participant,role_id,"2026-01-01T00:00:00.000000Z",self.freelancer_a["user_id"])
            )
            db.commit()
        # PROJECT_MANAGER precedence blocks inherited Founder economic permission.
        self.assertFalse(self._facts(actor,self.freelancer_a["project_id"],"agreement.close").direct_grant_valid)
        self.assertTrue(self._facts(actor,self.freelancer_a["project_id"],"project.process_profile.view").direct_grant_valid)

if __name__=="__main__":
    unittest.main()
