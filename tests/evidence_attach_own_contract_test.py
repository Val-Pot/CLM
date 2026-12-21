"""CI contracts for attaching Actor-owned Evidence to Actor-owned Input."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandDefinition, CommandDispatcher,
    CommandError, CommandRegistry, CommandRequest, LockPlan,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.evidence import AttachEvidenceToOwnInput, write_evidence_attach_audit

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class AttachOwnEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "evidence-attach.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(3)
        self.actor_id, self.other_user = uid(4), uid(5)
        self.actor_pp, self.other_pp = uid(6), uid(7)
        self.input_id, self.other_input = uid(8), uid(9)
        self.evidence_id, self.other_evidence = uid(10), uid(11)
        self.type_id = uid(12)
        self.link_id, self.audit_id = uid(13), uid(14)
        self.actor = ActorContext(self.actor_id)
        self.allowed = True
        self.audit_failure = False

        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        for project in (self.project, self.other_project):
            self.db.execute(
                "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                (project, self.workspace, "CI", "ACTIVE", NOW),
            )
        for user in (self.actor_id, self.other_user):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user, "ACTIVE", NOW),
            )
        for pp, project, user in (
            (self.actor_pp, self.project, self.actor_id),
            (self.other_pp, self.project, self.other_user),
        ):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at)
                   VALUES(?,?,?,?,?)""",
                (pp, project, user, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
            (self.type_id, "CI_TEST", "CI test type", "ACTIVE"),
        )
        for input_id, pp, submitter, description in (
            (self.input_id, self.actor_pp, self.actor_id, "Own input"),
            (self.other_input, self.other_pp, self.other_user, "Other input"),
        ):
            self.db.execute(
                """INSERT INTO contribution_inputs
                   (contribution_input_id,project_id,project_participant_id,
                    agreement_contribution_rule_id,contribution_type_id,input_kind,
                    description,occurred_at,submitted_at,submitted_by_user_id,
                    status,parameters_json)
                   VALUES(?,?,?,NULL,?,?,?,?,?,?,'SUBMITTED','{}')""",
                (input_id, self.project, pp, self.type_id, "WORK_RESULT",
                 description, None, NOW, submitter),
            )
        self.db.executemany(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,filename,mime_type,size_bytes,created_at)
               VALUES(?,?,?,'DOCUMENT','CI_PRIVATE',?,?,?, ?,?)""",
            (
                (self.evidence_id, self.project, self.actor_id,
                 "private://actor/evidence-a", "evidence-a.pdf", "application/pdf", "100", NOW),
                (self.other_evidence, self.project, self.other_user,
                 "private://other/evidence-b", "evidence-b.pdf", "application/pdf", "200", NOW),
            ),
        )
        self.db.commit()

        self.handler = AttachEvidenceToOwnInput(id_factory=lambda: self.link_id)
        registry = CommandRegistry()
        registry.register(CommandDefinition(
            name="evidence.attach_own",
            permission_code="evidence.attach_own",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=self.handler,
        ))
        registry.freeze()

        def resolve(uow, actor, project_id, permission):
            user = uow.execute(
                "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
            ).fetchone()
            participant = uow.execute(
                """SELECT project_participant_id,status,left_at
                   FROM project_participants WHERE project_id=? AND user_id=?
                   ORDER BY joined_at DESC LIMIT 1""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(
                    participant and participant[1] == "ACTIVE" and participant[2] is None
                ),
                participant_id=participant[0] if participant else self.actor_pp,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=self.allowed,
                grant_project_id=project_id,
                grant_permission_code=permission,
            )

        def audit_writer(context, result):
            write_evidence_attach_audit(
                context, result,
                audit_event_id_factory=lambda: b"invalid" if self.audit_failure else self.audit_id,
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

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def request(self, **changes):
        payload = {
            "contribution_input_id": self.input_id,
            "evidence_id": self.evidence_id,
            "relation_description": "Supports the submitted fact",
        }
        payload.update(changes)
        return CommandRequest("evidence.attach_own", self.project, payload)

    def dispatch(self, request=None):
        return self.dispatcher.dispatch(request or self.request(), self.actor)

    def test_attaches_own_evidence_to_own_input_and_audits_atomically(self):
        result = self.dispatch()
        self.assertEqual(result.contribution_input_evidence_id, self.link_id)
        self.assertEqual(result.actor_user_id, self.actor_id)
        link = self.db.execute(
            """SELECT project_id,contribution_input_id,evidence_id,relation_description
               FROM contribution_input_evidence WHERE contribution_input_evidence_id=?""",
            (self.link_id,),
        ).fetchone()
        self.assertEqual(
            link, (self.project, self.input_id, self.evidence_id, "Supports the submitted fact")
        )
        audit = self.db.execute(
            """SELECT actor_user_id,action_code,object_type,object_id,delegation_id,result
               FROM audit_events WHERE audit_event_id=?""",
            (self.audit_id,),
        ).fetchone()
        self.assertEqual(
            audit, (
                self.actor_id, "EVIDENCE_ATTACHED_TO_OWN_INPUT",
                "ContributionInputEvidence", self.link_id, None, "SUCCESS",
            )
        )

    def test_cannot_attach_to_another_participants_input(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatch(self.request(contribution_input_id=self.other_input))
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence"
        ).fetchone()[0], 0)

    def test_cannot_attach_another_users_evidence(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatch(self.request(evidence_id=self.other_evidence))
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence"
        ).fetchone()[0], 0)

    def test_cannot_attach_evidence_from_another_project(self):
        other_project_evidence = uid(20)
        self.db.execute(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,created_at)
               VALUES(?,?,?,'DOCUMENT','CI_PRIVATE','private://other-project',?)""",
            (other_project_evidence, self.other_project, self.actor_id, NOW),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.dispatch(self.request(evidence_id=other_project_evidence))
        self.assertEqual(failure.exception.code, "NOT_FOUND")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence"
        ).fetchone()[0], 0)

    def test_duplicate_link_returns_state_conflict(self):
        self.dispatch()
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence"
        ).fetchone()[0], 1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE action_code='EVIDENCE_ATTACHED_TO_OWN_INPUT'"
        ).fetchone()[0], 1)

    def test_missing_permission_is_denied(self):
        self.allowed = False
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence"
        ).fetchone()[0], 0)

    def test_audit_failure_rolls_back_link(self):
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.dispatch()
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence"
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0], 0)

    def test_unsupported_payload_fields_are_rejected(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatch(self.request(owner_user_id=self.other_user))
        self.assertEqual(failure.exception.code, "INVALID_REQUEST")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence"
        ).fetchone()[0], 0)


class _NoopLocks:
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


if __name__ == "__main__":
    unittest.main()
