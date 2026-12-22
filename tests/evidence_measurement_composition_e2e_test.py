"""Integrated Evidence/Measurement composition contracts."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.evidence_application import (
    ATTACH_MEASUREMENT, ATTACH_OWN_INPUT, LIST_FOR_INPUT, LIST_FOR_MEASUREMENT,
    build_evidence_measurement_application,
)
from tools.command_layer.core import ActorContext, AuthorizationFacts, CommandError, LockBackend, CommandRequest
from tools.command_layer.query import QueryAccessFacts, QueryRequest
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.evidence_upload import EvidenceUploadCoordinator, InMemoryEvidenceStorage
from tools.command_layer.evidence_registration import EvidenceUploadAuthorizer

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


class _NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id): pass
    def lock_resource(self, resource_type, resource_id): pass


class _CountingFactory:
    def __init__(self):
        self.delegate = SQLiteDomainRepositoryBundleFactory()
        self.write_count = 0
        self.read_count = 0
    def for_write(self, uow):
        self.write_count += 1
        return self.delegate.for_write(uow)
    def for_read(self, session):
        self.read_count += 1
        return self.delegate.for_read(session)


class EvidenceMeasurementCompositionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "evidence-measurement-composition.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = bytes.fromhex("00000000000070008000000000000001"), bytes.fromhex("00000000000070008000000000000002")
        self.actor_id, self.participant_id = bytes.fromhex("00000000000070008000000000000003"), bytes.fromhex("00000000000070008000000000000004")
        self.input_id, self.measurement_id = bytes.fromhex("00000000000070008000000000000005"), bytes.fromhex("00000000000070008000000000000006")
        self.evidence_id, self.link_input, self.link_measurement = bytes.fromhex("00000000000070008000000000000007"), bytes.fromhex("00000000000070008000000000000008"), bytes.fromhex("00000000000070008000000000000009")
        self.method_id, self.method_version = bytes.fromhex("0000000000007000800000000000000a"), bytes.fromhex("0000000000007000800000000000000b")
        self.audit_ids = iter(bytes.fromhex(f"000000000000700080000000000000{i:02x}") for i in range(12, 20))
        self.ids = iter((self.evidence_id, self.link_input, self.link_measurement, bytes.fromhex("0000000000007000800000000000000c")))
        for sql, params in (
            ("INSERT INTO workspaces VALUES(?,?,?,?)", (self.workspace,"CI","ACTIVE",NOW)),
            ("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)", (self.project,self.workspace,"CI","ACTIVE",NOW)),
            ("INSERT INTO users VALUES(?,?,?)", (self.actor_id,"ACTIVE",NOW)),
            ("INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,'ACTIVE',?)", (self.participant_id,self.project,self.actor_id,NOW)),
            ("INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')", (bytes.fromhex("0000000000007000800000000000000d"),"CI","CI")),
        ):
            self.db.execute(sql,params)
        type_id=bytes.fromhex("0000000000007000800000000000000d")
        self.db.execute("""INSERT INTO contribution_inputs
            (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
            VALUES(?,?,?,NULL,?,'WORK_RESULT','CI',NULL,?,?,'SUBMITTED','{}')""",
            (self.input_id,self.project,self.participant_id,type_id,NOW,self.actor_id))
        self.db.execute("INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,'ACTIVE')",(self.method_id,"CI_METHOD","CI Method"))
        self.db.execute("""INSERT INTO method_versions(method_version_id,measurement_method_id,version_no,status,definition,valid_from,created_at,created_by_user_id)
            VALUES(?,?,1,'ACTIVE','{}','2026-01-01',?,?)""",(self.method_version,self.method_id,NOW,self.actor_id))
        self.db.execute("""INSERT INTO measurement_records
            (measurement_record_id,project_id,contribution_input_id,method_version_id,measured_value,unit,measured_at,recorded_at,status,created_by_user_id)
            VALUES(?,?,?,?,?,'unit',?,?, 'RECORDED',?)""",
            (self.measurement_id,self.project,self.input_id,self.method_version,"1",NOW,NOW,self.actor_id))
        self.db.commit()
        self.actor=ActorContext(self.actor_id)
        self.storage=InMemoryEvidenceStorage()
        self.uploader=EvidenceUploadCoordinator(self.storage,key_factory=lambda:"d"*32)
        self.factory=_CountingFactory()
        self.allowed=True
        self.parent_visible=True
        self.measurement_mutable=True

        def auth(uow, actor, project_id, permission):
            user=uow.execute("SELECT status FROM users WHERE user_id=?",(actor.actor_user_id,)).fetchone()
            participant=uow.execute("SELECT project_participant_id,status,left_at FROM project_participants WHERE project_id=? AND user_id=? ORDER BY joined_at DESC LIMIT 1",(project_id,actor.actor_user_id)).fetchone()
            return AuthorizationFacts(bool(user and user[0]=="ACTIVE"), bool(participant and participant[1]=="ACTIVE" and participant[2] is None),
                participant[0] if participant else self.participant_id,actor.actor_user_id,project_id,
                direct_grant_valid=self.allowed,grant_project_id=project_id,grant_permission_code=permission)
        self.auth_resolver=auth
        self.upload_authorizer=EvidenceUploadAuthorizer(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda:self.db),
            authorization_resolver=auth, lock_backend_factory=lambda uow:_NoopLocks(),
        )
        def query_access(actor, project, permission):
            return QueryAccessFacts(True,True,actor.actor_user_id,project,self.allowed)
        self.app=build_evidence_measurement_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda:self.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(self.db.execute("PRAGMA database_list").fetchone()[2]),
            repository_bundle_factory=self.factory,
            authorization_resolver=auth, query_access_resolver=query_access,
            lock_backend_factory=lambda uow:_NoopLocks(),
            receipt_validator=self.uploader.receipt_is_trusted,
            id_factory=lambda:next(self.ids), audit_event_id_factory=lambda:next(self.audit_ids),
            clock=lambda:NOW,
            measurement_parent_visible=lambda context,mid:self.parent_visible,
            measurement_attachable=lambda context,mid:self.measurement_mutable,
            query_parent_visible=lambda actor,project,kind,parent:self.parent_visible,
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def register_upload(self):
        return self.uploader.upload(
            actor=self.actor,project_id=self.project,filename="proof.pdf",content=b"%PDF-1.7\nproof",
            authorize=self.upload_authorizer,
            register=lambda actor,project,receipt:self.app.command_endpoint.handle(
                CommandRequest("evidence.register_upload",project,{"upload_receipt":receipt}),actor,
            ),
        )

    def test_upload_attach_to_input_and_measurement_then_read_both_projections(self):
        registered=self.register_upload()
        self.assertEqual(registered.evidence_id,self.evidence_id)
        self.app.command_endpoint.handle(CommandRequest(ATTACH_OWN_INPUT,self.project,{
            "contribution_input_id":self.input_id,"evidence_id":self.evidence_id,
        }),self.actor)
        self.app.command_endpoint.handle(CommandRequest(ATTACH_MEASUREMENT,self.project,{
            "measurement_record_id":self.measurement_id,"evidence_id":self.evidence_id,
        }),self.actor)
        input_result=self.app.query_endpoint.handle(QueryRequest(LIST_FOR_INPUT,self.project,{"contribution_input_id":self.input_id}),self.actor)
        measurement_result=self.app.query_endpoint.handle(QueryRequest(LIST_FOR_MEASUREMENT,self.project,{"measurement_record_id":self.measurement_id}),self.actor)
        self.assertEqual(input_result.data["items"][0]["evidence_id"],self.evidence_id.hex())
        self.assertEqual(measurement_result.data["items"][0]["evidence_id"],self.evidence_id.hex())
        self.assertGreaterEqual(self.factory.write_count,3)
        self.assertGreaterEqual(self.factory.read_count,2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],3)

    def test_measurement_parent_visibility_and_immutability_are_enforced_in_composition(self):
        self.register_upload()
        self.parent_visible=False
        with self.assertRaises(CommandError):
            self.app.command_endpoint.handle(CommandRequest(ATTACH_MEASUREMENT,self.project,{
                "measurement_record_id":self.measurement_id,"evidence_id":self.evidence_id,
            }),self.actor)
        self.parent_visible=True
        self.measurement_mutable=False
        with self.assertRaises(CommandError):
            self.app.command_endpoint.handle(CommandRequest(ATTACH_MEASUREMENT,self.project,{
                "measurement_record_id":self.measurement_id,"evidence_id":self.evidence_id,
            }),self.actor)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM measurement_evidence").fetchone()[0],0)

    def test_query_rechecks_parent_visibility_and_hides_storage_locator(self):
        self.register_upload()
        self.app.command_endpoint.handle(CommandRequest(ATTACH_OWN_INPUT,self.project,{
            "contribution_input_id":self.input_id,"evidence_id":self.evidence_id,
        }),self.actor)
        self.parent_visible=False
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(QueryRequest(LIST_FOR_INPUT,self.project,{"contribution_input_id":self.input_id}),self.actor)
        self.parent_visible=True
        result=self.app.query_endpoint.handle(QueryRequest(LIST_FOR_INPUT,self.project,{"contribution_input_id":self.input_id}),self.actor)
        self.assertNotIn("storage_provider",result.data["items"][0])
        self.assertNotIn("uri_or_storage_key",result.data["items"][0])

    def test_audit_failure_rolls_back_attachment_and_audit(self):
        self.register_upload()
        self.audit_ids=iter((b"bad",))
        with self.assertRaises(CommandError):
            self.app.command_endpoint.handle(CommandRequest(ATTACH_OWN_INPUT,self.project,{
                "contribution_input_id":self.input_id,"evidence_id":self.evidence_id,
            }),self.actor)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_input_evidence").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
