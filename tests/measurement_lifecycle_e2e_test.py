"""Integrated MeasurementRecord lifecycle through shared Command/Query application."""
import sqlite3,tempfile,unittest
from pathlib import Path
from tools.command_layer.measurement_application import LIST_MEASUREMENTS_FOR_INPUT,RECORD_MEASUREMENT,build_measurement_application
from tools.command_layer.core import ActorContext,AuthorizationFacts,CommandError,CommandRequest,LockBackend
from tools.command_layer.query import QueryAccessFacts,QueryRequest
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory,SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
ROOT=Path(__file__).resolve().parents[1]
DDL=(ROOT/"db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW="2026-12-22T12:00:00.000000Z"
def uid(n):
    raw=bytearray(n.to_bytes(16,"big"));raw[6]=(raw[6]&15)|112;raw[8]=(raw[8]&63)|128;return bytes(raw)
class NoopLocks(LockBackend):
    def lock_project_anchor(self,project_id): pass
    def lock_resource(self,resource_type,resource_id): pass
class MeasurementLifecycleE2E(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.db=sqlite3.connect(Path(self.temp.name)/"measurement.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON");self.db.executescript(DDL)
        self.workspace,self.project=uid(1),uid(2);self.actor_id,self.participant_id=uid(3),uid(4)
        self.type_id,self.agreement_id,self.version_id=uid(5),uid(6),uid(7)
        self.rule_id,self.method_id,self.method_version_id=uid(8),uid(9),uid(10)
        self.input_id,self.other_method_version_id=uid(11),uid(12)
        self.measurement_ids=iter((uid(13),uid(14),uid(15)));self.audit_ids=iter((uid(30),uid(31),uid(32),uid(33)))
        seeds=[
          ("INSERT INTO workspaces VALUES(?,?,?,?)",(self.workspace,"CI","ACTIVE",NOW)),
          ("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",(self.project,self.workspace,"CI","ACTIVE",NOW)),
          ("INSERT INTO users VALUES(?,?,?)",(self.actor_id,"ACTIVE",NOW)),
          ("INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,'ACTIVE',?)",(self.participant_id,self.project,self.actor_id,NOW)),
          ("INSERT INTO contribution_types VALUES(?,?,?,?,?)",(self.type_id,"MEASURED","Measured work",None,"ACTIVE")),
          ("INSERT INTO agreements(agreement_id,project_id,agreement_type,status,created_at,created_by_user_id) VALUES(?,?,'SERVICE','ACTIVE',?,?)",(self.agreement_id,self.project,NOW,self.actor_id)),
          ("INSERT INTO agreement_versions(agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id) VALUES(?,?,1,'ACTIVE','2026-01-01','agreement','{}',?,?)",(self.version_id,self.agreement_id,NOW,self.actor_id)),
          ("INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,'ACTIVE')",(self.method_id,"COUNT_V1","Count method")),
          ("INSERT INTO method_versions(method_version_id,measurement_method_id,version_no,status,definition,valid_from,created_at,created_by_user_id) VALUES(?,?,1,'ACTIVE','{}','2026-01-01',?,?)",(self.method_version_id,self.method_id,NOW,self.actor_id)),
          ("INSERT INTO method_versions(method_version_id,measurement_method_id,version_no,status,definition,valid_from,created_at,created_by_user_id) VALUES(?,?,2,'ACTIVE','{}','2026-01-01',?,?)",(self.other_method_version_id,self.method_id,NOW,self.actor_id)),
          ("INSERT INTO agreement_contribution_rules(agreement_contribution_rule_id,agreement_version_id,contribution_type_id,method_version_id,measurement_required,acceptance_required,valuation_required) VALUES(?,?,?,?,1,0,0)",(self.rule_id,self.version_id,self.type_id,self.method_version_id)),
          ("""INSERT INTO contribution_inputs(contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
              VALUES(?,?,?,?,?,'WORK','measured result',NULL,?,?,'SUBMITTED','{}')""",(self.input_id,self.project,self.participant_id,self.rule_id,self.type_id,NOW,self.actor_id)),
        ]
        for sql,args in seeds:self.db.execute(sql,args)
        self.db.commit();self.actor=ActorContext(self.actor_id);self.allowed=True;self.parent_visible=True
        def auth(uow,actor,project,permission):
            user=uow.execute("SELECT status FROM users WHERE user_id=?",(actor.actor_user_id,)).fetchone()
            pp=uow.execute("SELECT project_participant_id,status,left_at FROM project_participants WHERE project_id=? AND user_id=?",(project,actor.actor_user_id)).fetchone()
            return AuthorizationFacts(bool(user and user[0]=="ACTIVE"),bool(pp and pp[1]=="ACTIVE" and pp[2] is None),
                pp[0] if pp else self.participant_id,actor.actor_user_id,project,direct_grant_valid=self.allowed,
                grant_project_id=project,grant_permission_code=permission)
        def query_access(actor,project,permission):return QueryAccessFacts(True,True,actor.actor_user_id,project,self.allowed)
        self.app=build_measurement_application(
          unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda:self.db),
          read_only_session_factory=SQLiteReadOnlySessionFactory(self.db.execute("PRAGMA database_list").fetchone()[2]),
          repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),authorization_resolver=auth,
          query_access_resolver=query_access,lock_backend_factory=lambda uow:NoopLocks(),
          id_factory=lambda:next(self.measurement_ids),audit_event_id_factory=lambda:next(self.audit_ids),
          clock=lambda:NOW,query_parent_visible=lambda actor,project,input_id:self.parent_visible)
    def tearDown(self):self.db.close();self.temp.cleanup()
    def record(self,**extra):
        payload={"contribution_input_id":self.input_id,"method_version_id":self.method_version_id,
          "measured_value":"12.5000","unit":"ITEM","measured_at":"2026-12-22T10:00:00.000000Z"}
        payload.update(extra)
        return self.app.command_endpoint.handle(CommandRequest(RECORD_MEASUREMENT,self.project,payload),self.actor)
    def test_initial_record_explicit_supersession_and_history(self):
        first=self.record();self.assertEqual(first.measurement_record_id,uid(13))
        with self.assertRaises(CommandError):self.record()
        second=self.record(measured_value="13.0000",supersedes_measurement_record_id=first.measurement_record_id)
        self.assertEqual(second.superseded_measurement_record_id,first.measurement_record_id)
        rows=self.db.execute("SELECT measurement_record_id,status,supersedes_measurement_record_id FROM measurement_records").fetchall()
        self.assertEqual({x[1] for x in rows},{"CURRENT","SUPERSEDED"})
        result=self.app.query_endpoint.handle(QueryRequest(LIST_MEASUREMENTS_FOR_INPUT,self.project,{"contribution_input_id":self.input_id}),self.actor)
        self.assertEqual(len(result.data["items"]),2)
        self.assertEqual(result.data["items"][1]["supersedes_measurement_record_id"],first.measurement_record_id.hex())
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],2)
    def test_method_version_is_fixed_by_agreement_and_validity_window(self):
        with self.assertRaises(CommandError):self.record(method_version_id=self.other_method_version_id)
        with self.assertRaises(CommandError):self.record(measured_at="2025-12-31T23:59:59.000000Z")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM measurement_records").fetchone()[0],0)
    def test_supersession_requires_current_id_and_is_blocked_after_downstream_review(self):
        first=self.record()
        with self.assertRaises(CommandError):self.record(supersedes_measurement_record_id=uid(99))
        self.db.execute("""INSERT INTO verification_records(verification_record_id,contribution_input_id,result,record_status,verified_by_participant_id,verified_by_user_id,verified_at,comment)
            VALUES(?,?,'VERIFIED','CURRENT',?,?,?,NULL)""",(uid(50),self.input_id,self.participant_id,self.actor_id,NOW));self.db.commit()
        with self.assertRaises(CommandError):self.record(supersedes_measurement_record_id=first.measurement_record_id)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM measurement_records").fetchone()[0],1)
    def test_parent_visibility_is_rechecked_on_history_query(self):
        self.record();self.parent_visible=False
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(QueryRequest(LIST_MEASUREMENTS_FOR_INPUT,self.project,{"contribution_input_id":self.input_id}),self.actor)
    def test_audit_failure_rolls_back_new_record_and_supersession(self):
        first=self.record();self.audit_ids=iter((b"bad",))
        with self.assertRaises(CommandError):self.record(supersedes_measurement_record_id=first.measurement_record_id)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM measurement_records").fetchone()[0],1)
        self.assertEqual(self.db.execute("SELECT status FROM measurement_records WHERE measurement_record_id=?",(first.measurement_record_id,)).fetchone()[0],"CURRENT")
    def test_database_rejects_multiple_current_measurements_and_verifications(self):
        measurement = self.record()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("""INSERT INTO measurement_records
                (measurement_record_id,project_id,contribution_input_id,method_version_id,
                 measured_value,unit,measured_at,recorded_at,status,created_by_user_id)
                VALUES(?,?,?,?,?,?,?,?,'CURRENT',?)""",
                (uid(80),self.project,self.input_id,self.method_version_id,
                 "14.0","ITEM",NOW,NOW,self.actor_id))

        self.db.execute("""INSERT INTO verification_records
            (verification_record_id,contribution_input_id,result,record_status,
             verified_by_participant_id,verified_by_user_id,verified_at,comment)
            VALUES(?,?,'VERIFIED','CURRENT',?,?,?,NULL)""",
            (uid(81),self.input_id,self.participant_id,self.actor_id,NOW))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("""INSERT INTO verification_records
                (verification_record_id,contribution_input_id,result,record_status,
                 verified_by_participant_id,verified_by_user_id,verified_at,comment)
                VALUES(?,?,'NOT_VERIFIED','CURRENT',?,?,?,NULL)""",
                (uid(82),self.input_id,self.participant_id,self.actor_id,NOW))

        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM measurement_records WHERE contribution_input_id=? AND status='CURRENT'",
            (self.input_id,)).fetchone()[0],1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM verification_records WHERE contribution_input_id=? AND record_status='CURRENT'",
            (self.input_id,)).fetchone()[0],1)

if __name__=="__main__":unittest.main(verbosity=2)
