"""Shared-pipeline CI contracts for VerificationRecord and Acceptance."""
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
from tools.command_layer.contribution_review import (
    CreateVerificationRecord, DecideAcceptance, write_review_record_audit,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class ReviewCommandTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "review.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.workspace, self.project, self.other_project = uid(1), uid(2), uid(3)
        self.owner_user, self.reviewer_user, self.other_user = uid(4), uid(5), uid(6)
        self.owner_pp, self.reviewer_pp, self.other_pp = uid(7), uid(8), uid(9)
        self.type_id, self.input_id, self.other_input = uid(10), uid(11), uid(12)
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
                        (self.workspace, "CI", "ACTIVE", NOW))
        for project in (self.project, self.other_project):
            self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                            (project, self.workspace, "CI", "ACTIVE", NOW))
        for user in (self.owner_user, self.reviewer_user, self.other_user):
            self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                            (user, "ACTIVE", NOW))
        for pp, project, user in (
            (self.owner_pp, self.project, self.owner_user),
            (self.reviewer_pp, self.project, self.reviewer_user),
            (self.other_pp, self.other_project, self.other_user),
        ):
            self.db.execute("""INSERT INTO project_participants
                (project_participant_id,project_id,user_id,status,joined_at)
                VALUES(?,?,?,'ACTIVE',?)""", (pp, project, user, NOW))
        self.db.execute("INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
                        (self.type_id, "CI_REVIEW", "CI review"))
        for iid, project, pp, user in (
            (self.input_id, self.project, self.owner_pp, self.owner_user),
            (self.other_input, self.other_project, self.other_pp, self.other_user),
        ):
            self.db.execute("""INSERT INTO contribution_inputs
                (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                 contribution_type_id,input_kind,description,occurred_at,submitted_at,submitted_by_user_id,
                 status,parameters_json)
                VALUES(?,?,?,NULL,?,'WORK_RESULT','CI',NULL,?,?,'SUBMITTED','{}')""",
                (iid, project, pp, self.type_id, NOW, user))
        self.db.commit()
        self.actor = ActorContext(self.reviewer_user)
        self.allowed = True
        self.visible = True
        self.audit_failure = False
        self.id_values = iter(uid(i) for i in range(30, 80))
        self.audit_values = iter(uid(i) for i in range(80, 130))
        self.registry = CommandRegistry()
        self.registry.register(CommandDefinition(
            name="contribution_input.verify", permission_code="contribution_input.verify",
            lock_plan_resolver=lambda p, a, project: LockPlan.build(
                [project], {"ContributionInput": [p["contribution_input_id"]]}
            ),
            handler=CreateVerificationRecord(id_factory=lambda: next(self.id_values), clock=lambda: NOW,
                                          parent_visible=lambda context, input_id: self.visible),
        ))
        self.registry.register(CommandDefinition(
            name="acceptance.decide", permission_code="acceptance.decide",
            lock_plan_resolver=lambda p, a, project: LockPlan.build(
                [project], {"ContributionInput": [p["contribution_input_id"]]}
            ),
            handler=DecideAcceptance(id_factory=lambda: next(self.id_values), clock=lambda: NOW,
                                    parent_visible=lambda context, input_id: self.visible),
        ))
        self.registry.freeze()

        def resolve(uow, actor, project_id, permission):
            user = uow.execute("SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)).fetchone()
            pp = uow.execute("""SELECT project_participant_id,status,left_at
                FROM project_participants WHERE project_id=? AND user_id=?
                ORDER BY joined_at DESC LIMIT 1""", (project_id, actor.actor_user_id)).fetchone()
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(pp and pp[1] == "ACTIVE" and pp[2] is None),
                participant_id=pp[0] if pp else self.reviewer_pp,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=self.allowed,
                grant_project_id=project_id,
                grant_permission_code=permission,
            )

        def audit(context, result):
            event_id = b"bad" if self.audit_failure else next(self.audit_values)
            write_review_record_audit(context, result, audit_event_id_factory=lambda: event_id,
                                      clock=lambda: NOW)

        self.dispatcher = CommandDispatcher(
            self.registry, unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=resolve, lock_backend_factory=lambda uow: _NoopLocks(),
            audit_writer=audit,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        )

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def dispatch(self, name, payload, actor=None, project=None):
        return self.dispatcher.dispatch(
            CommandRequest(name, project or self.project, payload), actor or self.actor
        )

    def test_verification_and_acceptance_are_independent_and_audited(self):
        verification = self.dispatch("contribution_input.verify", {
            "contribution_input_id": self.input_id, "result": "VERIFIED",
        })
        acceptance = self.dispatch("acceptance.decide", {
            "contribution_input_id": self.input_id, "decision": "ACCEPTED",
            "parameters": {"basis": "reviewed"},
        })
        self.assertEqual(verification.record_kind, "VERIFICATION")
        self.assertEqual(acceptance.record_kind, "ACCEPTANCE")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM verification_records WHERE record_status='CURRENT'").fetchone()[0], 1)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances WHERE record_status='CURRENT'").fetchone()[0], 1)
        actions = {row[0] for row in self.db.execute("SELECT action_code FROM audit_events")}
        self.assertEqual(actions, {"CONTRIBUTION_INPUT_VERIFIED", "CONTRIBUTION_INPUT_ACCEPTANCE_DECIDED"})

    def test_verification_requires_exact_permission(self):
        self.allowed = False
        with self.assertRaises(CommandError) as failure:
            self.dispatch("contribution_input.verify", {
                "contribution_input_id": self.input_id, "result": "VERIFIED",
            })
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM verification_records").fetchone()[0], 0)

    def test_acceptance_requires_exact_permission(self):
        self.allowed = False
        with self.assertRaises(CommandError) as failure:
            self.dispatch("acceptance.decide", {
                "contribution_input_id": self.input_id, "decision": "ACCEPTED",
            })
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances").fetchone()[0], 0)

    def test_owner_cannot_verify_or_accept_own_input(self):
        owner = ActorContext(self.owner_user)
        for name, key, value in (
            ("contribution_input.verify", "result", "VERIFIED"),
            ("acceptance.decide", "decision", "ACCEPTED"),
        ):
            with self.assertRaises(CommandError) as failure:
                self.dispatch(name, {"contribution_input_id": self.input_id, key: value}, actor=owner)
            self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM verification_records").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances").fetchone()[0], 0)

    def test_parent_visibility_is_required_for_both_review_commands(self):
        self.visible = False
        for name, key, value in (("contribution_input.verify", "result", "VERIFIED"),
                                 ("acceptance.decide", "decision", "ACCEPTED")):
            with self.assertRaises(CommandError) as failure:
                self.dispatch(name, {"contribution_input_id": self.input_id, key: value})
            self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM verification_records").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances").fetchone()[0], 0)

    def test_cross_project_input_is_not_found(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatch("contribution_input.verify", {
                "contribution_input_id": self.other_input, "result": "VERIFIED",
            })
        self.assertEqual(failure.exception.code, "NOT_FOUND")

    def _verify_first(self):
        return self.dispatch("contribution_input.verify", {
            "contribution_input_id": self.input_id, "result": "VERIFIED",
        })

    def _attach_agreement_rule(self, acceptance_required, measurement_required=False, method_version_id=None):
        agreement_id, version_id, rule_id = uid(13), uid(14), uid(15)
        self.db.execute("""INSERT INTO agreements
            (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
            VALUES(?,?, 'CI','ACTIVE',?,?)""",
            (agreement_id, self.project, NOW, self.owner_user))
        self.db.execute("""INSERT INTO agreement_versions
            (agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,
             parameterized_agreed_text,created_at,created_by_user_id)
            VALUES(?,?,1,'ACTIVE','2026-01-01','raw','{}',?,?)""",
            (version_id, agreement_id, NOW, self.owner_user))
        self.db.execute("""INSERT INTO agreement_contribution_rules
            (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,method_version_id,
             measurement_required,acceptance_required,valuation_required)
            VALUES(?,?,?,?,?,?,0)""",
            (rule_id, version_id, self.type_id, method_version_id, int(measurement_required), int(acceptance_required)))
        self.db.execute("UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
                        (rule_id, self.input_id))
        self.db.commit()

    def test_acceptance_obeys_linked_agreement_rule(self):
        self._attach_agreement_rule(False)
        with self.assertRaises(CommandError) as failure:
            self.dispatch("acceptance.decide", {
                "contribution_input_id": self.input_id, "decision": "ACCEPTED",
            })
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances").fetchone()[0], 0)

    def test_acceptance_is_allowed_when_linked_agreement_requires_it(self):
        self._attach_agreement_rule(True)
        self._verify_first()
        result = self.dispatch("acceptance.decide", {
            "contribution_input_id": self.input_id, "decision": "ACCEPTED",
        })
        self.assertEqual(result.result_code, "ACCEPTED")

    def test_new_current_record_requires_explicit_supersede(self):
        first = self.dispatch("contribution_input.verify", {
            "contribution_input_id": self.input_id, "result": "VERIFIED",
        })
        with self.assertRaises(CommandError) as failure:
            self.dispatch("contribution_input.verify", {
                "contribution_input_id": self.input_id, "result": "NOT_VERIFIED",
            })
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")
        self.assertEqual(self.db.execute("SELECT record_status FROM verification_records WHERE verification_record_id=?",
                                         (first.record_id,)).fetchone()[0], "CURRENT")

    def test_supersede_is_atomic_and_preserves_history(self):
        first = self.dispatch("contribution_input.verify", {
            "contribution_input_id": self.input_id, "result": "NEEDS_CLARIFICATION",
        })
        second = self.dispatch("contribution_input.verify", {
            "contribution_input_id": self.input_id, "result": "VERIFIED",
            "supersedes_record_id": first.record_id,
        })
        rows = self.db.execute("""SELECT result,record_status,supersedes_verification_id
            FROM verification_records ORDER BY rowid""").fetchall()
        self.assertEqual(rows, [
            ("NEEDS_CLARIFICATION", "SUPERSEDED", None),
            ("VERIFIED", "CURRENT", first.record_id),
        ])
        self.assertEqual(second.superseded_record_id, first.record_id)

    def test_wrong_or_stale_supersede_target_is_rejected(self):
        self._verify_first()
        first = self.dispatch("acceptance.decide", {
            "contribution_input_id": self.input_id, "decision": "REJECTED",
        })
        with self.assertRaises(CommandError):
            self.dispatch("acceptance.decide", {
                "contribution_input_id": self.input_id, "decision": "ACCEPTED",
                "supersedes_record_id": uid(99),
            })
        self.assertEqual(self.db.execute("SELECT record_status FROM acceptances WHERE acceptance_id=?",
                                         (first.record_id,)).fetchone()[0], "CURRENT")

    def test_audit_failure_rolls_back_new_record_and_supersede(self):
        self._verify_first()
        first = self.dispatch("acceptance.decide", {
            "contribution_input_id": self.input_id, "decision": "REJECTED",
        })
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.dispatch("acceptance.decide", {
                "contribution_input_id": self.input_id, "decision": "ACCEPTED",
                "supersedes_record_id": first.record_id,
            })
        rows = self.db.execute("SELECT decision,record_status FROM acceptances").fetchall()
        self.assertEqual(rows, [("REJECTED", "CURRENT")])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM audit_events").fetchone()[0], 2)

    def test_acceptance_requires_current_positive_verification(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatch("acceptance.decide", {
                "contribution_input_id": self.input_id, "decision": "ACCEPTED",
            })
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances").fetchone()[0], 0)

    def test_acceptance_rejects_current_verification_with_foreign_project_actor(self):
        self.dispatch("contribution_input.verify", {
            "contribution_input_id": self.input_id, "result": "VERIFIED",
        })
        foreign_project, foreign_participant, foreign_user = uid(911), uid(912), uid(913)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Foreign verification project",NOW),
        )
        self.db.execute("INSERT INTO users VALUES(?,?,?)",(foreign_user,"ACTIVE",NOW))
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (foreign_participant,foreign_project,foreign_user,NOW),
        )
        self.db.execute("DROP TRIGGER trg_verification_records_status_only")
        self.db.execute(
            "UPDATE verification_records SET verified_by_participant_id=?,verified_by_user_id=? WHERE contribution_input_id=?",
            (foreign_participant,foreign_user,self.input_id),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.dispatch("acceptance.decide", {
                "contribution_input_id": self.input_id, "decision": "ACCEPTED",
            })
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM acceptances").fetchone()[0],0)

    def test_payload_cannot_override_actor_or_project_fields(self):
        with self.assertRaises(CommandError) as failure:
            self.dispatch("acceptance.decide", {
                "contribution_input_id": self.input_id, "decision": "ACCEPTED",
                "decided_by_user_id": self.owner_user,
            })
        self.assertEqual(failure.exception.code, "INVALID_REQUEST")


class _NoopLocks:
    def lock_project_anchor(self, project_id): pass
    def lock_resource(self, resource_type, resource_id): pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
