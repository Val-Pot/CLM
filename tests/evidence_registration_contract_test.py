"""SQLite CI integration contracts for trusted Evidence upload registration."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandDefinition, CommandDispatcher,
    CommandError, CommandRegistry, CommandRequest, LockPlan,
)
from tools.command_layer.evidence_upload import EvidenceUploadCoordinator, InMemoryEvidenceStorage
from tools.command_layer.evidence_registration import (EvidenceUploadAuthorizer, RegisterEvidenceUpload, write_evidence_upload_audit)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"
PDF = b"%PDF-1.7\n% registration fixture\n"

def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)

class _NoopLocks:
    def lock_project_anchor(self, project_id): pass
    def lock_resource(self, resource_type, resource_id): pass

class EvidenceRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "evidence-register.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(20)
        self.actor_id, self.other_user, self.pp = uid(3), uid(4), uid(5)
        self.evidence_id, self.audit_id = uid(6), uid(7)
        self.allowed = True
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
                        (self.workspace, "CI", "ACTIVE", NOW))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                        (self.project, self.workspace, "CI", "ACTIVE", NOW))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                        (self.other_project, self.workspace, "Foreign", "ACTIVE", NOW))
        for user in (self.actor_id, self.other_user):
            self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                            (user, "ACTIVE", NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,'ACTIVE',?)""",
            (self.pp, self.project, self.actor_id, NOW))
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.storage = InMemoryEvidenceStorage()
        self.uploader = EvidenceUploadCoordinator(self.storage, key_factory=lambda: "b" * 32)
        handler = RegisterEvidenceUpload(
            receipt_validator=self.uploader.receipt_is_trusted,
            id_factory=lambda: self.evidence_id, clock=lambda: NOW,
        )
        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="evidence.register_upload", permission_code="evidence.upload",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=handler, delegation_allowed=False,
        ))
        registry.freeze()
        def resolve(uow, actor, project, permission):
            user = uow.execute("SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)).fetchone()
            pp = uow.execute("""SELECT project_participant_id,status,left_at FROM project_participants
                WHERE project_id=? AND user_id=? ORDER BY joined_at DESC LIMIT 1""",
                (project, actor.actor_user_id)).fetchone()
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(pp and pp[1] == "ACTIVE" and pp[2] is None),
                participant_id=pp[0] if pp else self.pp,
                participant_user_id=actor.actor_user_id, participant_project_id=project,
                direct_grant_valid=self.allowed, grant_project_id=project,
                grant_permission_code=permission,
            )
        def audit(context, result):
            write_evidence_upload_audit(context, result,
                audit_event_id_factory=lambda: self.audit_id, clock=lambda: NOW)
        self.uow_factory = SQLiteUnitOfWorkFactory(lambda: self.db)
        self.dispatcher = CommandDispatcher(
            registry, authorization_resolver=resolve,
            lock_backend_factory=lambda uow: _NoopLocks(), audit_writer=audit,
            unit_of_work_factory=self.uow_factory,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        )
        self.authorizer = EvidenceUploadAuthorizer(
            unit_of_work_factory=self.uow_factory, authorization_resolver=resolve,
            lock_backend_factory=lambda uow: _NoopLocks(),
        )
    def tearDown(self):
        self.db.close(); self.temp.cleanup()
    def register_receipt(self, actor, project, receipt):
        return self.dispatcher.dispatch(
            CommandRequest("evidence.register_upload", project, {"upload_receipt": receipt}), actor)
    def upload(self, **changes):
        args = dict(actor=self.actor, project_id=self.project, filename="receipt.pdf", content=PDF,
                    authorize=self.authorizer, register=self.register_receipt)
        args.update(changes)
        return self.uploader.upload(**args)
    def test_upload_registers_metadata_and_audit_in_one_transaction(self):
        result = self.upload()
        row = self.db.execute("""SELECT project_id,owner_user_id,evidence_type,storage_provider,
            uri_or_storage_key,filename,mime_type,size_bytes,checksum FROM evidence WHERE evidence_id=?""",
            (result.evidence_id,)).fetchone()
        self.assertEqual(row, (self.project,self.actor_id,"DOCUMENT","CI_PRIVATE",
            "evidence/"+"b"*32,"receipt.pdf","application/pdf",str(len(PDF)),
            __import__("hashlib").sha256(PDF).digest()))
        audit = self.db.execute("""SELECT actor_user_id,action_code,object_type,object_id,result
            FROM audit_events WHERE audit_event_id=?""", (self.audit_id,)).fetchone()
        self.assertEqual(audit,(self.actor_id,"EVIDENCE_UPLOADED","Evidence",self.evidence_id,"SUCCESS"))
    def test_permission_denial_cleans_staged_object(self):
        self.allowed = False
        with self.assertRaises(CommandError): self.upload()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0],0)
        self.assertEqual(self.storage.objects,{})
    def test_audit_failure_rolls_back_metadata_and_cleans_object(self):
        self.audit_id = b"bad"
        with self.assertRaises(CommandError): self.upload()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0],0)
        self.assertEqual(self.storage.objects,{})
    def test_actor_is_always_metadata_owner(self):
        result = self.upload()
        owner = self.db.execute("SELECT owner_user_id FROM evidence WHERE evidence_id=?",
                                (result.evidence_id,)).fetchone()[0]
        self.assertEqual(owner,self.actor_id)
    def test_registration_rejects_untrusted_receipt(self):
        from tools.command_layer.evidence_upload import UploadReceipt
        forged = UploadReceipt("CI_PRIVATE","evidence/"+"c"*32,"x.pdf","application/pdf",5,b"x"*32,object())
        with self.assertRaises(CommandError):
            self.register_receipt(self.actor,self.project,forged)
    def test_duplicate_storage_locator_is_rejected_and_new_stage_is_cleaned(self):
        existing_key = "evidence/" + "c" * 32
        self.db.execute("""INSERT INTO evidence
            (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
             uri_or_storage_key,filename,mime_type,size_bytes,created_at,checksum)
            VALUES(?,?,?,'DOCUMENT','CI_PRIVATE',?,'old.pdf','application/pdf','5',?,?)""",
            (uid(8), self.project, self.actor_id, existing_key, NOW, b"x" * 32))
        self.db.commit()
        self.uploader._key_factory = lambda: "c" * 32
        with self.assertRaises(CommandError): self.upload()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0],1)
        self.assertEqual(self.storage.objects,{})
        self.assertEqual(self.storage.delete_calls,[existing_key])
    def test_registration_payload_rejects_extra_client_fields(self):
        receipt = self.uploader.upload(actor=self.actor, project_id=self.project, filename="x.pdf",
            content=PDF, authorize=self.authorizer,
            register=lambda a,p,r: r)
        with self.assertRaises(CommandError):
            self.dispatcher.dispatch(CommandRequest("evidence.register_upload",self.project,
                {"upload_receipt":receipt,"owner_user_id":self.other_user}),self.actor)
    def test_storage_object_staged_before_db_registration(self):
        events=[]
        def register(actor, project, receipt):
            events.append(("registered", receipt.uri_or_storage_key in self.storage.objects))
            return self.register_receipt(actor, project, receipt)
        self.uploader.upload(actor=self.actor,project_id=self.project,filename="x.pdf",content=PDF,
            authorize=lambda a,p: (self.authorizer(a,p), events.append(("authorized",True)))[1],register=register)
        self.assertEqual(events,[("authorized",True),("registered",True)])

    def test_upload_registration_is_denied_in_foreign_project_and_cleans_staging(self):
        with self.assertRaises(CommandError):
            self.upload(project_id=self.other_project)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM evidence").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 0)
        self.assertEqual(self.storage.objects, {})


if __name__ == "__main__": unittest.main()
