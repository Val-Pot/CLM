import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandDefinition, CommandDispatcher,
    CommandError, CommandExecutionContext, CommandRegistry, CommandRequest, LockPlan,
    _PIPELINE_CONTEXT_CAPABILITY,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from types import SimpleNamespace
from tools.command_layer.measurement_evidence import (
    AttachEvidenceToMeasurement, EvidenceContentAccess,
    write_measurement_evidence_attach_audit,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class Uow:
    active = True
    def __init__(self, db): self.db = db
    def execute(self, sql, params=()): return self.db.execute(sql, params)


class Provider:
    def __init__(self): self.calls = []
    def issue_short_lived_access(self, storage_provider, storage_key, ttl_seconds):
        self.calls.append((storage_provider, storage_key, ttl_seconds))
        return "ci-private://one-time/" + str(len(self.calls))


class MeasurementEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "measurement-evidence.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(3)
        self.actor_id, self.other_user = uid(4), uid(5)
        self.input_id, self.measurement_id, self.other_measurement = uid(6), uid(7), uid(8)
        self.method_id, self.version_id = uid(9), uid(10)
        self.evidence_id, self.other_evidence, self.other_project_evidence = uid(11), uid(12), uid(13)
        self.link_id, self.audit_id = uid(14), uid(15)
        self.db.execute("INSERT INTO workspaces VALUES(?,?,?,?)", (self.workspace, "CI", "ACTIVE", NOW))
        for project in (self.project, self.other_project):
            self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                            (project, self.workspace, "CI", "ACTIVE", NOW))
        for user in (self.actor_id, self.other_user):
            self.db.execute("INSERT INTO users VALUES(?,?,?)", (user, "ACTIVE", NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,'ACTIVE',?)""",
            (uid(16), self.project, self.actor_id, NOW))
        self.db.execute("""INSERT INTO contribution_types
            (contribution_type_id,code,name,status) VALUES(?,?,?,?)""",
            (uid(17), "CI", "CI", "ACTIVE"))
        self.db.execute("""INSERT INTO contribution_inputs
            (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
             contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,
             status,parameters_json)
            VALUES(?,?,?,NULL,?,'WORK_RESULT','CI',NULL,?,?,'SUBMITTED','{}')""",
            (self.input_id, self.project, uid(16), uid(17), NOW, self.actor_id))
        self.db.execute("""INSERT INTO measurement_methods
            (measurement_method_id,code,name,status) VALUES(?,?,?,'ACTIVE')""",
            (self.method_id, "CI_METHOD", "CI method"))
        self.db.execute("""INSERT INTO method_versions
            (method_version_id,measurement_method_id,version_no,status,definition,valid_from,created_at,created_by_user_id)
            VALUES(?,?,1,'ACTIVE','{}','2026-01-01',?,?)""", (self.version_id, self.method_id, NOW, self.actor_id))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,'ACTIVE',?)""",
            (uid(19), self.other_project, self.actor_id, NOW))
        for mid, project in ((self.measurement_id, self.project), (self.other_measurement, self.other_project)):
            input_id = self.input_id if project == self.project else uid(18)
            if project != self.project:
                self.db.execute("""INSERT INTO contribution_inputs
                    (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                     contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,
                     status,parameters_json) VALUES(?,?,?,NULL,?,'WORK_RESULT','CI',NULL,?,?,'SUBMITTED','{}')""",
                    (input_id, project, uid(19), uid(17), NOW, self.actor_id))
            self.db.execute("""INSERT INTO measurement_records
                (measurement_record_id,project_id,contribution_input_id,method_version_id,measured_value,
                 unit,measured_at,recorded_at,status,created_by_user_id)
                VALUES(?,?,?,?,?,'unit',?,?, 'RECORDED',?)""",
                (mid, project, input_id, self.version_id, "1", NOW, NOW, self.actor_id))
        for eid, project, owner, key in (
            (self.evidence_id, self.project, self.other_user, "evidence/" + "a"*32),
            (self.other_evidence, self.project, self.actor_id, "evidence/" + "b"*32),
            (self.other_project_evidence, self.other_project, self.actor_id, "evidence/" + "c"*32),
        ):
            self.db.execute("""INSERT INTO evidence
                (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,uri_or_storage_key,created_at)
                VALUES(?,?,?,'DOCUMENT','CI_PRIVATE',?,?)""", (eid, project, owner, key, NOW))
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.uow = Uow(self.db)
        class EvidenceRepoStub:
            def get_evidence_in_project(inner, project_id, evidence_id):
                return self.db.execute(
                    """SELECT evidence_id,project_id,owner_user_id,evidence_type,filename,mime_type,
                              size_bytes,description,created_at FROM evidence
                       WHERE project_id=? AND evidence_id=?""", (project_id, evidence_id),
                ).fetchone()
            def has_measurement_attachment(inner, measurement_id, evidence_id):
                return self.db.execute(
                    "SELECT 1 FROM measurement_evidence WHERE measurement_record_id=? AND evidence_id=?",
                    (measurement_id, evidence_id),
                ).fetchone() is not None
            def attach_to_measurement(inner, link):
                self.db.execute(
                    """INSERT INTO measurement_evidence
                       (measurement_evidence_id,project_id,measurement_record_id,evidence_id,relation_description)
                       VALUES(?,?,?,?,?)""",
                    (link["id"],link["project_id"],link["measurement_id"],link["evidence_id"],link.get("relation_description")),
                )
            def get_attached_storage_locator(inner, project_id, parent_kind, parent_id, evidence_id):
                if parent_kind != "MEASUREMENT_RECORD":
                    raise CommandError("INVALID_REQUEST", "unsupported Evidence parent")
                return self.db.execute(
                    """SELECT e.storage_provider,e.uri_or_storage_key
                       FROM measurement_evidence l JOIN evidence e
                         ON e.project_id=l.project_id AND e.evidence_id=l.evidence_id
                       WHERE l.project_id=? AND l.measurement_record_id=? AND l.evidence_id=?""",
                    (project_id,parent_id,evidence_id),
                ).fetchone()
        class MeasurementRepoStub:
            def get_measurement_in_project(inner, project_id, measurement_id):
                return self.db.execute(
                    "SELECT project_id FROM measurement_records WHERE project_id=? AND measurement_record_id=?",
                    (project_id,measurement_id),
                ).fetchone()
        self.context = CommandExecutionContext(
            actor=self.actor, project_id=self.project, permission_code="measurement.evidence.attach",
            delegation_id=None, unit_of_work=self.uow,
            repositories=SimpleNamespace(evidence=EvidenceRepoStub(), measurements=MeasurementRepoStub()),
            _pipeline_capability=_PIPELINE_CONTEXT_CAPABILITY,
        )
        self.visible = True
        self.attachable = True
        self.audit_failure = False
        self.allowed = True
        self.handler = AttachEvidenceToMeasurement(
            id_factory=lambda: self.link_id,
            parent_visible=lambda ctx, mid: self.visible,
            measurement_attachable=lambda ctx, mid: self.attachable,
        )

        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="measurement.evidence.attach",
            permission_code="measurement.evidence.attach",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build(
                [project], {"MeasurementRecord": [payload["measurement_record_id"]]}
            ),
            handler=self.handler,
        ))
        registry.freeze()

        def resolve(uow, actor, project_id, permission):
            user = uow.execute("SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)).fetchone()
            participant = uow.execute(
                """SELECT project_participant_id,status,left_at FROM project_participants
                   WHERE project_id=? AND user_id=? ORDER BY joined_at DESC LIMIT 1""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(participant and participant[1] == "ACTIVE" and participant[2] is None),
                participant_id=participant[0] if participant else uid(16),
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=self.allowed,
                grant_project_id=project_id,
                grant_permission_code=permission,
            )

        def audit_writer(context, result):
            write_measurement_evidence_attach_audit(
                context, result,
                audit_event_id_factory=lambda: b"bad" if self.audit_failure else self.audit_id,
                clock=lambda: NOW,
            )

        self.dispatcher = CommandDispatcher(
            registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=resolve,
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_writer=audit_writer,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        )
    def dispatch(self, payload=None):
        return self.dispatcher.dispatch(
            CommandRequest("measurement.evidence.attach", self.project, payload or {
                "measurement_record_id": self.measurement_id,
                "evidence_id": self.evidence_id,
            }), self.actor
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()
    def test_attaches_same_project_evidence_and_audits(self):
        result = self.dispatch()
        self.assertEqual(self.db.execute("SELECT evidence_id FROM measurement_evidence").fetchone()[0],
                         self.evidence_id)
        self.assertEqual(self.db.execute("SELECT action_code FROM audit_events WHERE audit_event_id=?",
                                         (self.audit_id,)).fetchone()[0],
                         "EVIDENCE_ATTACHED_TO_MEASUREMENT")
    def test_cross_project_parent_or_evidence_is_not_attachable(self):
        with self.assertRaises(CommandError):
            self.dispatch({"measurement_record_id": self.other_measurement,
                           "evidence_id": self.evidence_id})
        with self.assertRaises(CommandError):
            self.dispatch({"measurement_record_id": self.measurement_id,
                           "evidence_id": self.other_project_evidence})
    def test_parent_visibility_is_independent_and_required(self):
        self.visible = False
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "FORBIDDEN")
    def test_fixed_measurement_rejects_new_evidence(self):
        self.attachable = False
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")
    def test_duplicate_link_is_rejected(self):
        self.dispatch()
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")

    def test_missing_measurement_attach_permission_is_denied(self):
        self.allowed = False
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM measurement_evidence").fetchone()[0], 0)

    def test_audit_failure_rolls_back_measurement_evidence_link(self):
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.dispatch()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM measurement_evidence").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 0)

    def test_binary_access_requires_parent_visibility_and_evidence_view_each_time(self):
        self.handler(self.context, {"measurement_record_id": self.measurement_id,
                                    "evidence_id": self.evidence_id})
        provider = Provider()
        allowed, visible = [True], [True]
        service = EvidenceContentAccess(
            provider=provider,
            authorize_evidence_view=lambda ctx, eid: (_ for _ in ()).throw(CommandError("FORBIDDEN", "no evidence.view"))
                if not allowed[0] else None,
            parent_visible=lambda ctx, kind, pid: visible[0], ttl_seconds=90,
        )
        grant = service.issue(context=self.context, parent_kind="MEASUREMENT_RECORD",
                              parent_id=self.measurement_id, evidence_id=self.evidence_id)
        self.assertEqual(grant.expires_in_seconds, 90)
        self.assertEqual(provider.calls, [("CI_PRIVATE", "evidence/" + "a"*32, 90)])
        allowed[0] = False
        with self.assertRaises(CommandError):
            service.issue(context=self.context, parent_kind="MEASUREMENT_RECORD",
                          parent_id=self.measurement_id, evidence_id=self.evidence_id)
        self.assertEqual(len(provider.calls), 1)
    def test_binary_access_rejects_unlinked_or_invisible_parent_before_provider(self):
        provider = Provider()
        service = EvidenceContentAccess(
            provider=provider, authorize_evidence_view=lambda ctx, eid: None,
            parent_visible=lambda ctx, kind, pid: False,
        )
        with self.assertRaises(CommandError):
            service.issue(context=self.context, parent_kind="MEASUREMENT_RECORD",
                          parent_id=self.measurement_id, evidence_id=self.evidence_id)
        self.assertEqual(provider.calls, [])


class _NoopLocks:
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


if __name__ == "__main__":
    unittest.main()
