"""E2E for the integrated Measurement → Verification → Acceptance process."""
import unittest
from tools.command_layer.contribution_process_application import (
    RECORD_MEASUREMENT,VERIFY_INPUT,DECIDE_ACCEPTANCE,GET_REVIEW_PROCESS,build_contribution_process_application,
)
from tools.command_layer.core import ActorContext,AuthorizationFacts,CommandError,CommandRequest,LockBackend
from tools.command_layer.query import QueryAccessFacts,QueryRequest
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory,SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

def uid(n):
    raw=bytearray(n.to_bytes(16,"big"));raw[6]=(raw[6]&15)|112;raw[8]=(raw[8]&63)|128;return bytes(raw)
NOW="2026-12-22T12:00:00.000000Z"

class _NoopLocks(LockBackend):
    def lock_project_anchor(self,project_id): pass
    def lock_resource(self,resource_type,resource_id): pass

class ContributionProcessApplicationE2E(unittest.TestCase):
    def setUp(self):
        from tests.contribution_review_command_contract_test import ReviewCommandTests
        self.fixture=ReviewCommandTests();self.fixture.setUp();f=self.fixture
        self.method_id,self.method_version_id=uid(201),uid(202)
        f.db.execute("INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
                     (self.method_id,"PROCESS_COUNT","Process count"))
        f.db.execute("""INSERT INTO method_versions(method_version_id,measurement_method_id,version_no,status,definition,valid_from,created_at,created_by_user_id)
            VALUES(?,?,1,'ACTIVE','{}','2026-01-01',?,?)""",(self.method_version_id,self.method_id,NOW,f.owner_user))
        f.db.commit()
        f._attach_agreement_rule(True,measurement_required=True,method_version_id=self.method_version_id)
        self.allowed=True;self.parent_visible=True;self.ids=iter(uid(i) for i in range(210,230));self.audit_ids=iter(uid(i) for i in range(230,250))
        def authorize(uow,actor,project,permission):
            user=uow.execute("SELECT status FROM users WHERE user_id=?",(actor.actor_user_id,)).fetchone()
            pp=uow.execute("SELECT project_participant_id,status,left_at FROM project_participants WHERE project_id=? AND user_id=? ORDER BY joined_at DESC LIMIT 1",
                           (project,actor.actor_user_id)).fetchone()
            return AuthorizationFacts(bool(user and user[0]=="ACTIVE"),bool(pp and pp[1]=="ACTIVE" and pp[2] is None),
                pp[0] if pp else None,actor.actor_user_id,project,direct_grant_valid=self.allowed,
                grant_project_id=project,grant_permission_code=permission)
        def query_access(actor,project,permission):return QueryAccessFacts(True,True,actor.actor_user_id,project,self.allowed)
        self.app=build_contribution_process_application(
          unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda:f.db),
          read_only_session_factory=SQLiteReadOnlySessionFactory(f.db.execute("PRAGMA database_list").fetchone()[2]),
          repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),authorization_resolver=authorize,
          query_access_resolver=query_access,lock_backend_factory=lambda uow:_NoopLocks(),
          id_factory=lambda:next(self.ids),audit_event_id_factory=lambda:next(self.audit_ids),clock=lambda:NOW,
          review_parent_visible=lambda context,input_id:self.parent_visible,
          query_parent_visible=lambda actor,project,input_id:self.parent_visible)
    def tearDown(self):self.fixture.tearDown()
    def query(self):
        return self.app.query_endpoint.handle(QueryRequest(GET_REVIEW_PROCESS,self.fixture.project,
            {"contribution_input_id":self.fixture.input_id}),ActorContext(self.fixture.reviewer_user)).data
    def command(self,name,payload):
        return self.app.command_endpoint.handle(CommandRequest(name,self.fixture.project,payload),
                                                ActorContext(self.fixture.reviewer_user))
    def test_complete_gated_process_and_downstream_correction_guards(self):
        f=self.fixture;initial=self.query()
        self.assertEqual(initial["process_state"],"MEASUREMENT_REQUIRED");self.assertFalse(initial["recognition_ready"])
        with self.assertRaises(CommandError):
            self.command(VERIFY_INPUT,{"contribution_input_id":f.input_id,"result":"VERIFIED"})
        measurement=self.command(RECORD_MEASUREMENT,{"contribution_input_id":f.input_id,
            "method_version_id":self.method_version_id,"measured_value":"7.500","unit":"ITEM",
            "measured_at":"2026-12-22T10:00:00.000000Z"})
        after_measurement=self.query()
        self.assertEqual(after_measurement["process_state"],"VERIFICATION_REQUIRED")
        self.assertEqual(after_measurement["current_measurement_record_id"],measurement.measurement_record_id.hex())
        verification=self.command(VERIFY_INPUT,{"contribution_input_id":f.input_id,"result":"VERIFIED"})
        after_verification=self.query()
        self.assertEqual(after_verification["process_state"],"ACCEPTANCE_REQUIRED")
        self.assertEqual(after_verification["current_verification_result"],"VERIFIED")
        acceptance=self.command(DECIDE_ACCEPTANCE,{"contribution_input_id":f.input_id,"decision":"ACCEPTED"})
        ready=self.query()
        self.assertEqual(ready["process_state"],"READY_FOR_RECOGNITION");self.assertTrue(ready["recognition_ready"])
        self.assertEqual(ready["current_acceptance_id"],acceptance.record_id.hex())
        self.assertEqual(len(ready["measurement_history"]),1);self.assertEqual(len(ready["review_history"]),2)
        with self.assertRaises(CommandError):
            self.command(RECORD_MEASUREMENT,{"contribution_input_id":f.input_id,"method_version_id":self.method_version_id,
                "measured_value":"8.000","unit":"ITEM","measured_at":"2026-12-22T10:05:00.000000Z",
                "supersedes_measurement_record_id":measurement.measurement_record_id})
        with self.assertRaises(CommandError):
            self.command(VERIFY_INPUT,{"contribution_input_id":f.input_id,"result":"NOT_VERIFIED",
                "supersedes_record_id":verification.record_id})
        self.assertEqual(f.db.execute("SELECT status FROM measurement_records WHERE measurement_record_id=?",
            (measurement.measurement_record_id,)).fetchone()[0],"CURRENT")
        self.assertEqual(f.db.execute("SELECT record_status FROM verification_records WHERE verification_record_id=?",
            (verification.record_id,)).fetchone()[0],"CURRENT")

if __name__=="__main__":unittest.main(verbosity=2)
