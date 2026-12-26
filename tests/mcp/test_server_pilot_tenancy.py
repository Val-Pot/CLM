from __future__ import annotations
import secrets, sqlite3, tempfile, time, unittest, uuid
from pathlib import Path
from types import SimpleNamespace
from tools.command_layer.core import ActorContext, AuthorizationGuard, CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.project_registration import SQLiteSelfServiceProjectRegistration
from tools.mcp_server.server_pilot import ServerPilotAuthorization, initialize_database, query_access

def uuid7_text():
    ms=int(time.time()*1000)&((1<<48)-1)
    value=(ms<<80)|(0x7<<76)|(secrets.randbits(12)<<64)|(0b10<<62)|secrets.randbits(62)
    return str(uuid.UUID(int=value))

class MultiFreelancerTenantIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.database=Path(self.temp.name)/"clm.sqlite"
        initialize_database(self.database)
        self.registration=SQLiteSelfServiceProjectRegistration(
            connection_factory=lambda:sqlite3.connect(self.database,timeout=30),
            initial_project_status="ACTIVE",
        )
        self.acl=ServerPilotAuthorization(self.database)
        self.acl.founder_permissions=frozenset({"agreement.create","project.view"})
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
    def test_users_are_isolated_for_command_and_query_access(self):
        actor=SimpleNamespace(actor_user_id=self.freelancer_a["user_id"])
        own=self.acl(None,actor,self.freelancer_a["project_id"],"agreement.create")
        other=self.acl(None,actor,self.freelancer_b["project_id"],"agreement.create")
        self.assertTrue(own.direct_grant_valid, f"membership={self.acl._membership(actor.actor_user_id, self.freelancer_a['project_id'])!r}; permissions={self.acl.founder_permissions!r}; project={self.freelancer_a!r}")
        self.assertFalse(other.direct_grant_valid)
        with self.assertRaises(CommandError) as denied:
            AuthorizationGuard().require(
                ActorContext(actor.actor_user_id),self.freelancer_b["project_id"],
                "agreement.create",other,
            )
        self.assertEqual(denied.exception.code,"FORBIDDEN")
        self.assertTrue(query_access(
            self.database,actor,self.freelancer_a["project_id"],"contract.agreement.summary"
        ).query_allowed)
        self.assertFalse(query_access(
            self.database,actor,self.freelancer_b["project_id"],"contract.agreement.summary"
        ).query_allowed)
    def test_one_identity_can_own_multiple_projects(self):
        second=self._register("freelancer-a","A second project")
        actor=SimpleNamespace(actor_user_id=self.freelancer_a["user_id"])
        self.assertEqual(second["user_id"],self.freelancer_a["user_id"])
        self.assertNotEqual(second["project_id"],self.freelancer_a["project_id"])
        self.assertTrue(self.acl(None,actor,second["project_id"],"agreement.create").direct_grant_valid)
    def test_registration_idempotency_replay_and_payload_conflict(self):
        principal=self._principal("freelancer-replay")
        key=uuid7_text()
        first=self.registration.create_project(principal=principal,idempotency_key=key,project_name="Original")
        replay=self.registration.create_project(principal=principal,idempotency_key=key,project_name="Original")
        self.assertEqual(first["project_id"],replay["project_id"])
        self.assertTrue(replay["replayed"])
        with self.assertRaises(CommandError):
            self.registration.create_project(principal=principal,idempotency_key=key,project_name="Changed")

if __name__=="__main__":
    unittest.main()
