import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools/command_layer"))

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandDefinition, CommandDispatcher,
    CommandError, CommandRegistry, CommandRequest, DelegationFacts, LockPlan,
)
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.contribution_input import (
    CreateContributionInputForOther, write_contribution_input_audit,
)
from tools.command_layer.delegation_policy import SQLiteDelegationUseReader

DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-19T12:00:00.000000Z"
START = "2026-12-19T11:00:00.000000Z"
END = "2026-12-20T12:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class DelegatedContributionInputCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "delegated_command.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.delegator, self.delegate = uid(3), uid(4)
        self.delegator_pp, self.delegate_pp = uid(5), uid(6)
        self.delegation, self.contribution_type = uid(7), uid(8)
        self.new_input, self.assignment_id, self.audit_id = uid(9), uid(12), uid(10)
        self.profile_version = uid(13)
        self.db.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (self.workspace, "CI", "ACTIVE", NOW),
        )
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (self.project, self.workspace, "CI", "ACTIVE", NOW),
        )
        for user in (self.delegator, self.delegate):
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                (user, "ACTIVE", NOW),
            )
        for pp, user in ((self.delegator_pp, self.delegator),
                         (self.delegate_pp, self.delegate)):
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at)
                   VALUES(?,?,?,?,?)""",
                (pp, self.project, user, "ACTIVE", NOW),
            )
        self.db.execute(
            "INSERT INTO permissions(permission_id,code,description,scope_type) VALUES(?,?,?,?)",
            (uid(11), "contribution_input.create_for_other", "CI fixture only", "PROJECT"),
        )
        self.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
            (self.contribution_type, "CI_TEST", "CI test type", "ACTIVE"),
        )
        self.db.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'BASIC','CI-1',?,?,?,'CI profile fixture')""",
            (self.profile_version, self.project, START, self.delegator, NOW),
        )
        self.db.execute(
            """INSERT INTO delegations
               (delegation_id,project_id,delegator_participant_id,delegate_user_id,
                permission_code,object_type,object_id,valid_from,valid_to,status,
                created_at,revoked_at,reason,created_by_user_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (self.delegation, self.project, self.delegator_pp, self.delegate,
             "contribution_input.create_for_other", None, None, START, END,
             "ACTIVE", NOW, None, "CI-only fixture", self.delegator),
        )
        self.db.commit()
        self._id_values = iter((
            self.new_input, self.assignment_id, self.audit_id, uid(16), uid(17),
        ))
        self.handler = CreateContributionInputForOther(
            id_factory=lambda: next(self._id_values), clock=lambda: NOW,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        )
        self.reader = SQLiteDelegationUseReader(
            delegation_repository_factory=lambda uow: SQLiteDomainRepositoryBundleFactory().for_write(uow).delegations,
            direct_permission_resolver=lambda **kwargs: (
                kwargs["uow"].active and kwargs["delegator_user_id"] == self.delegator
            ),
        )
        self.audit_failure = False

        def authorization_resolver(uow, actor, project_id, permission_code):
            participant = uow.execute(
                """SELECT project_participant_id,status FROM project_participants
                   WHERE project_id=? AND user_id=?""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            if participant is None:
                raise CommandError("FORBIDDEN", "active ProjectParticipant required")
            target_id = payload_holder["payload"].get("project_participant_id")
            decision = self.reader.resolve(
                uow, actor_user_id=actor.actor_user_id,
                delegation_id=self.delegation,
                permission_code=permission_code,
                project_id=project_id,
                subject_participant_id=target_id,
                object_type=None, object_id=None, now=NOW,
            )
            facts = DelegationFacts(
                delegation_id=decision.delegation_id,
                delegator_user_id=self.delegator,
                delegate_user_id=actor.actor_user_id,
                project_id=project_id,
                permission_code=permission_code,
                object_id=None,
                active=True,
                source_grant_valid=True,
            )
            return AuthorizationFacts(
                user_active=True,
                participant_active=(participant[1] == "ACTIVE"),
                participant_id=participant[0],
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=False,
                grant_project_id=project_id,
                grant_permission_code=permission_code,
                delegation=facts,
            )

        payload_holder = {"payload": None}
        self.registry = CommandRegistry()
        self.registry.register(CommandDefinition(
            name="contribution_input.create_for_other",
            permission_code="contribution_input.create_for_other",
            lock_plan_resolver=lambda payload, actor, project_id:
                LockPlan.build([project_id]),
            handler=lambda context, payload: self.handler(context, payload),
            delegation_allowed=True,
            subject_participant_id_resolver=lambda uow, payload, actor, project_id:
                payload.get("project_participant_id"),
        ))
        self.registry.freeze()

        def audit_writer(context, result):
            if self.audit_failure:
                write_contribution_input_audit(
                    context, result, repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(), audit_event_id_factory=lambda: b"bad",
                    clock=lambda: NOW,
                )
            else:
                write_contribution_input_audit(
                    context, result,
                    repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
                    audit_event_id_factory=lambda: self.audit_id,
                    clock=lambda: NOW,
                )

        # Bind payload before the authorization resolver runs. This fixture
        # resolver is deliberately server-side; transport cannot provide actor.
        self.auth_resolver = authorization_resolver
        self.dispatcher = CommandDispatcher(
            self.registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=lambda uow, actor, project_id, permission:
                self.auth_resolver(uow, actor, project_id, permission),
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_writer=audit_writer,
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def request(self, **changes):
        payload = {
            "project_participant_id": self.delegator_pp,
            "contribution_type_id": self.contribution_type,
            "input_kind": "WORK_RESULT",
            "description": "Recorded by delegate",
            "parameters": {"source": "CI"},
        }
        payload.update(changes)
        return CommandRequest(
            command_name="contribution_input.create_for_other",
            project_id=self.project,
            payload=payload,
        )

    def dispatch(self, request=None, actor=None):
        request = request or self.request()
        # Keep this value in the test fixture's trusted server-side resolver.
        self.auth_resolver = self._make_authorization_resolver(request.payload)
        return self.dispatcher.dispatch(
            request, actor or ActorContext(self.delegate)
        )

    def _make_authorization_resolver(self, payload):
        def resolve(uow, actor, project_id, permission_code):
            participant = uow.execute(
                """SELECT project_participant_id,status FROM project_participants
                   WHERE project_id=? AND user_id=?""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            if participant is None:
                raise CommandError("FORBIDDEN", "active ProjectParticipant required")
            decision = self.reader.resolve(
                uow, actor_user_id=actor.actor_user_id,
                delegation_id=self.delegation,
                permission_code=permission_code,
                project_id=project_id,
                subject_participant_id=payload.get("project_participant_id"),
                object_type=None, object_id=None, now=NOW,
            )
            return AuthorizationFacts(
                user_active=True,
                participant_active=(participant[1] == "ACTIVE"),
                participant_id=participant[0],
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=False,
                grant_project_id=project_id,
                grant_permission_code=permission_code,
                delegation=DelegationFacts(
                    delegation_id=decision.delegation_id,
                    delegator_user_id=self.delegator,
                    delegate_user_id=actor.actor_user_id,
                    project_id=project_id,
                    permission_code=permission_code,
                    object_id=None,
                    active=True,
                    source_grant_valid=True,
                ),
            )
        return resolve

    def test_delegated_command_creates_input_for_owner_and_audits_actual_actor(self):
        result = self.dispatch()
        self.assertEqual(result.project_participant_id, self.delegator_pp)
        self.assertEqual(result.submitted_by_user_id, self.delegate)
        row = self.db.execute(
            """SELECT project_participant_id,submitted_by_user_id,status,parameters_json
               FROM contribution_inputs WHERE contribution_input_id=?""",
            (self.new_input,),
        ).fetchone()
        self.assertEqual(row, (
            self.delegator_pp, self.delegate, "SUBMITTED", '{"source":"CI"}'
        ))
        assignment = self.db.execute(
            """SELECT project_id,contribution_input_id,
                      project_process_profile_version_id,valid_from,valid_to,
                      assigned_by_user_id,reason
               FROM contribution_input_profile_assignments
               WHERE contribution_input_profile_assignment_id=?""",
            (self.assignment_id,),
        ).fetchone()
        self.assertEqual(
            assignment,
            (
                self.project, self.new_input, self.profile_version, NOW, None,
                self.delegate,
                "Initial profile assignment at ContributionInput creation",
            ),
        )
        audit = self.db.execute(
            """SELECT actor_user_id,action_code,object_type,object_id,delegation_id,result
               FROM audit_events WHERE audit_event_id=?""",
            (self.audit_id,),
        ).fetchone()
        self.assertEqual(audit, (
            self.delegate, "CONTRIBUTION_INPUT_CREATED_FOR_OTHER",
            "ContributionInput", self.new_input, self.delegation, "SUCCESS",
        ))

    def test_command_persists_typed_input_values_with_exact_decimal_text(self):
        self.dispatch(self.request(values=[
            {
                "value": "1.2500", "value_role": "EFFORT",
                "unit": "HOUR", "currency_code": None,
            },
            {
                "value": "125.75", "value_role": "MONETARY_AMOUNT",
                "unit": None, "currency_code": "MAD",
            },
        ]))
        rows = self.db.execute(
            """SELECT value,unit,value_role,currency_code
               FROM contribution_input_values
               WHERE contribution_input_id=?
               ORDER BY value_role""",
            (self.new_input,),
        ).fetchall()
        self.assertEqual(
            rows,
            [
                ("1.2500", "HOUR", "EFFORT", None),
                ("125.75", None, "MONETARY_AMOUNT", "MAD"),
            ],
        )

    def test_invalid_input_value_payloads_are_rejected_before_any_insert(self):
        invalid_values = [
            [{"value": 1.25, "value_role": "EFFORT", "unit": "HOUR", "currency_code": None}],
            [{"value": "NaN", "value_role": "EFFORT", "unit": "HOUR", "currency_code": None}],
            [{"value": "1", "value_role": "UNKNOWN", "unit": "HOUR", "currency_code": None}],
            [{"value": "1", "value_role": "EFFORT", "unit": "UNIT", "currency_code": None}],
            [{"value": "1", "value_role": "MONETARY_AMOUNT", "unit": "MAD", "currency_code": None}],
            [{"value": "1", "value_role": "EFFORT", "unit": None, "currency_code": None}],
            [{"value": "1", "value_role": "EFFORT", "unit": "HOUR", "currency_code": "USD"}],
            [{"value": "1", "value_role": "EFFORT", "unit": "NOPE", "currency_code": None}],
            [{"value": "1", "value_role": "EFFORT", "unit": "HOUR", "currency_code": None, "extra": True}],
        ]
        for values in invalid_values:
            with self.subTest(values=values):
                with self.assertRaises(CommandError):
                    self.dispatch(self.request(values=values))
                self.assertEqual(
                    self.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    self.db.execute("SELECT COUNT(*) FROM contribution_input_values").fetchone()[0],
                    0,
                )
                self.assertEqual(
                    self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],
                    0,
                )

    def test_initial_assignment_uses_latest_effective_profile_not_future_version(self):
        effective_version = uid(14)
        future_version = uid(15)
        self.db.executemany(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,?,'EXTENDED','CI-2',?,?,?,'CI profile fixture')""",
            (
                (effective_version, self.project, 2,
                 "2026-12-19T11:30:00.000000Z", self.delegator, NOW),
                (future_version, self.project, 3,
                 "2026-12-19T13:00:00.000000Z", self.delegator, NOW),
            ),
        )
        self.db.commit()

        self.dispatch()

        assigned_version = self.db.execute(
            """SELECT project_process_profile_version_id
               FROM contribution_input_profile_assignments
               WHERE contribution_input_id=?""",
            (self.new_input,),
        ).fetchone()[0]
        self.assertEqual(assigned_version, effective_version)

    def test_missing_effective_profile_rejects_input_without_partial_writes(self):
        # Construct an impossible legacy state only inside this isolated fixture:
        # immutable profile versions cannot be deleted through normal application SQL.
        self.db.execute("DROP TRIGGER trg_project_process_profile_version_immutable_delete")
        self.db.execute(
            "DELETE FROM project_process_profile_versions WHERE project_process_profile_version_id=?",
            (self.profile_version,),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as error:
            self.dispatch()
        self.assertEqual(error.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM contribution_inputs").fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM contribution_input_profile_assignments"
            ).fetchone()[0],
            0,
        )
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0],
            0,
        )

    def test_wrong_target_participant_is_denied_before_insert(self):
        with self.assertRaises(CommandError):
            self.dispatch(self.request(project_participant_id=uid(99)))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_inputs"
        ).fetchone()[0], 0)

    def test_revoked_delegation_is_denied_before_insert(self):
        self.db.execute(
            "UPDATE delegations SET status='REVOKED',revoked_at=? WHERE delegation_id=?",
            (NOW, self.delegation),
        )
        self.db.commit()
        with self.assertRaises(CommandError):
            self.dispatch()
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_inputs"
        ).fetchone()[0], 0)

    def test_unsupported_payload_fields_cannot_override_actor_or_delegation(self):
        with self.assertRaises(CommandError):
            self.dispatch(self.request(
                submitted_by_user_id=self.delegator,
                delegation_id=uid(99),
            ))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_inputs"
        ).fetchone()[0], 0)

    def test_audit_failure_rolls_back_contribution_input(self):
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.dispatch()
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_inputs"
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events"
        ).fetchone()[0], 0)


class _NoopLocks:
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


if __name__ == "__main__":
    unittest.main()
