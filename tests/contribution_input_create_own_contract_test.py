"""CI contracts for contribution_input.create_own."""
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
from tools.command_layer.contribution_input import (
    CreateContributionInputForSelf, write_contribution_input_audit,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class CreateOwnContributionInputTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "create-own.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(20)
        self.actor_id, self.other_user = uid(3), uid(4)
        self.actor_pp, self.other_pp = uid(5), uid(6)
        self.type_id, self.profile_version = uid(7), uid(8)
        self.input_id, self.assignment_id, self.audit_id = uid(9), uid(10), uid(11)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "CI", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.other_project, self.workspace, "Other", "ACTIVE", NOW),
        )
        for user in (self.actor_id, self.other_user):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user, "ACTIVE", NOW),
            )
        for pp, user in ((self.actor_pp, self.actor_id), (self.other_pp, self.other_user)):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at)
                   VALUES(?,?,?,?,?)""",
                (pp, self.project, user, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
            (self.type_id, "CI_TEST", "CI test type", "ACTIVE"),
        )
        self.db.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'BASIC','CI-1',?,?,?,'CI profile fixture')""",
            (self.profile_version, self.project, NOW, self.actor_id, NOW),
        )
        self.db.commit()
        self.actor = ActorContext(self.actor_id)
        self.allowed = True
        self.audit_failure = False
        self.handler = CreateContributionInputForSelf(
            id_factory=iter((self.input_id, self.assignment_id, uid(12))).__next__,
            clock=lambda: NOW,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        )
        self.registry = CommandRegistry()
        self.registry.register(CommandDefinition(
            name="contribution_input.create_own",
            permission_code="contribution_input.create_own",
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=self.handler,
        ))
        self.registry.freeze()

        def resolve(uow, actor, project_id, permission):
            user = uow.execute(
                "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
            ).fetchone()
            participant = uow.execute(
                """SELECT project_participant_id,status,left_at FROM project_participants
                   WHERE project_id=? AND user_id=?""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            if participant is None:
                raise CommandError("FORBIDDEN", "active own ProjectParticipant required")
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=(participant[1] == "ACTIVE" and participant[2] is None),
                participant_id=participant[0],
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=self.allowed,
                grant_project_id=project_id,
                grant_permission_code=permission,
            )

        def audit_writer(context, result):
            write_contribution_input_audit(
                context, result,
                repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
                audit_event_id_factory=lambda: b"bad" if self.audit_failure else self.audit_id,
                clock=lambda: NOW,
            )

        self.dispatcher = CommandDispatcher(
            self.registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=resolve,
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_writer=audit_writer,
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def request(self, **changes):
        payload = {
            "contribution_type_id": self.type_id,
            "input_kind": "WORK_RESULT",
            "description": "Self submitted",
            "parameters": {"source": "CI"},
            "values": [{
                "value": "1.2500", "value_role": "EFFORT",
                "unit": "HOUR", "currency_code": None,
            }],
        }
        payload.update(changes)
        return CommandRequest("contribution_input.create_own", self.project, payload)

    def dispatch(self, request=None):
        return self.dispatcher.dispatch(request or self.request(), self.actor)

    def test_creates_only_for_trusted_actors_own_participant_and_audits(self):
        result = self.dispatch()
        self.assertEqual(result.project_participant_id, self.actor_pp)
        self.assertEqual(result.submitted_by_user_id, self.actor_id)
        row = self.db.execute(
            """SELECT project_participant_id,submitted_by_user_id,status
               FROM contribution_inputs WHERE contribution_input_id=?""",
            (self.input_id,),
        ).fetchone()
        self.assertEqual(row, (self.actor_pp, self.actor_id, "SUBMITTED"))
        value = self.db.execute(
            """SELECT value,unit,value_role,currency_code
               FROM contribution_input_values WHERE contribution_input_id=?""",
            (self.input_id,),
        ).fetchone()
        self.assertEqual(value, ("1.2500", "HOUR", "EFFORT", None))
        audit = self.db.execute(
            """SELECT actor_user_id,action_code,object_id,delegation_id,result
               FROM audit_events WHERE audit_event_id=?""",
            (self.audit_id,),
        ).fetchone()
        self.assertEqual(
            audit, (self.actor_id, "CONTRIBUTION_INPUT_CREATED", self.input_id, None, "SUCCESS")
        )

    def test_client_cannot_select_or_override_project_participant(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatch(self.request(project_participant_id=self.other_pp))
        self.assertEqual(failure.exception.code, "INVALID_REQUEST")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0], 0)

    def test_missing_exact_permission_is_denied_before_insert(self):
        self.allowed = False
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0], 0)

    def test_inactive_own_participant_is_denied_before_insert(self):
        self.db.execute(
            "UPDATE project_participants SET status='LEFT',left_at=? WHERE project_participant_id=?",
            (NOW, self.actor_pp),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.dispatch()
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0], 0)

    def test_audit_failure_rolls_back_input_profile_assignment_and_value(self):
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.dispatch()
        for table in (
            "contribution_inputs", "contribution_input_profile_assignments",
            "contribution_input_values", "audit_events",
        ):
            self.assertEqual(
                self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0, table
            )

    def test_create_own_is_denied_when_actor_targets_another_project(self):
        request = self.request()
        foreign_request = CommandRequest(
            "contribution_input.create_own", self.other_project, request.payload,
        )
        with self.assertRaises(CommandError) as failure:
            self.dispatch(foreign_request)
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM audit_events WHERE action_code='CONTRIBUTION_INPUT_CREATED'"
            ).fetchone()[0],
            0,
        )


class _NoopLocks:
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


if __name__ == "__main__":
    unittest.main()
