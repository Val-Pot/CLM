"""Shared Command Layer contracts for Contribution recognition and valuation."""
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
from tools.command_layer.contribution_recognition import (
    RecognizeContribution, CreateContributionValuation,
    recognition_lock_plan, valuation_lock_plan,
    write_recognition_audit, write_valuation_audit,
)

ROOT = Path(__file__).resolve().parents[1]
DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T09:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class RecognitionValuationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = sqlite3.connect(Path(self.temp.name) / "recognition.sqlite")
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(DDL)
        self.project, self.workspace = uid(1), uid(2)
        self.actor_user, self.owner_user = uid(3), uid(4)
        self.actor_pp, self.owner_pp = uid(5), uid(6)
        self.type_id, self.agreement_id = uid(7), uid(8)
        self.version_id, self.full_profile_id, self.basic_profile_id = uid(9), uid(10), uid(22)
        self.rule_id, self.rule2_id = uid(11), uid(12)
        self.agreement2_id, self.version2_id = uid(19), uid(20)
        self.input1, self.input2, self.input3 = uid(13), uid(14), uid(15)
        self.no_accept_input = uid(21)
        self.value1, self.value2, self.value3 = uid(16), uid(17), uid(18)
        self.db.execute("INSERT INTO workspaces VALUES(?,?,?,?)",
                        (self.workspace, "CI", "ACTIVE", NOW))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                        (self.project, self.workspace, "CI", "ACTIVE", NOW))
        for user in (self.actor_user, self.owner_user):
            self.db.execute("INSERT INTO users VALUES(?,?,?)", (user, "ACTIVE", NOW))
        for pp, user in ((self.actor_pp, self.actor_user), (self.owner_pp, self.owner_user)):
            self.db.execute("""INSERT INTO project_participants
                (project_participant_id,project_id,user_id,status,joined_at)
                VALUES(?,?,?,'ACTIVE',?)""", (pp, self.project, user, NOW))
        self.db.execute("INSERT INTO contribution_types VALUES(?,?,?,?,?)",
                        (self.type_id, "CI", "CI", None, "ACTIVE"))
        self.db.execute("""INSERT INTO agreements
            (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
            VALUES(?,?,'CI','ACTIVE',?,?)""",
            (self.agreement_id, self.project, NOW, self.actor_user))
        self.db.execute("""INSERT INTO agreement_versions
            (agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,
             parameterized_agreed_text,created_at,created_by_user_id)
            VALUES(?,?,1,'ACTIVE','2026-01-01','raw','{}',?,?)""",
            (self.version_id, self.agreement_id, NOW, self.actor_user))
        self.db.execute("""INSERT INTO agreements
            (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
            VALUES(?,?,'CI2','ACTIVE',?,?)""",
            (self.agreement2_id, self.project, NOW, self.actor_user))
        self.db.execute("""INSERT INTO agreement_versions
            (agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,
             parameterized_agreed_text,created_at,created_by_user_id)
            VALUES(?,?,1,'ACTIVE','2026-01-01','raw','{}',?,?)""",
            (self.version2_id, self.agreement2_id, NOW, self.actor_user))
        self._insert_rule(self.rule_id, acceptance_required=True, valuation_required=True)
        self._insert_rule(self.rule2_id, acceptance_required=True, valuation_required=True,
                          version_id=self.version2_id)
        self.db.execute("""INSERT INTO project_process_profile_versions
            (project_process_profile_version_id,project_id,version_no,profile_code,
             specification_revision,valid_from,created_by_user_id,created_at,reason)
            VALUES(?,?,1,'FULL','CI',?,?,?,'fixture')""",
            (self.full_profile_id, self.project, NOW, self.actor_user, NOW))
        self.db.execute("""INSERT INTO project_process_profile_versions
            (project_process_profile_version_id,project_id,version_no,profile_code,
             specification_revision,valid_from,created_by_user_id,created_at,reason)
            VALUES(?,?,2,'BASIC','CI',?,?,?,'fixture')""",
            (self.basic_profile_id, self.project, NOW, self.actor_user, NOW))
        for index, (iid, vid, value_id, rule_id, value) in enumerate((
            (self.input1, self.version_id, self.value1, self.rule_id, "10.0000"),
            (self.input2, self.version_id, self.value2, self.rule_id, "8.0000"),
            (self.input3, self.version_id, self.value3, self.rule2_id, "4.0000"),
        )):
            self.db.execute("""INSERT INTO contribution_inputs
                (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                 contribution_type_id,input_kind,description,occurred_at,submitted_at,
                 submitted_by_user_id,status,parameters_json)
                VALUES(?,?,?,?,?,'WORK','fixture',NULL,?,?,'SUBMITTED','{}')""",
                (iid, self.project, self.owner_pp, rule_id, self.type_id, NOW, self.owner_user))
            self.db.execute("""INSERT INTO contribution_input_values
                (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
                VALUES(?,?,?,'UNIT','QUANTITY',NULL)""", (value_id, iid, value))
            self.db.execute("""INSERT INTO contribution_input_profile_assignments
                (contribution_input_profile_assignment_id,project_id,contribution_input_id,
                 project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason)
                VALUES(?,?,?,?,?,NULL,?,'fixture')""",
                (uid(40+index), self.project, iid, self.basic_profile_id if index == 2 else self.full_profile_id, NOW, self.actor_user))
            self.db.execute("""INSERT INTO acceptances
                (acceptance_id,contribution_input_id,decision,record_status,
                 decided_by_participant_id,decided_by_user_id,decided_at,comment,
                 supersedes_acceptance_id,parameters_json)
                VALUES(?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')""",
                (uid(70+index), iid, self.actor_pp, self.actor_user, NOW))
        self.db.execute("""INSERT INTO contribution_inputs
            (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
             contribution_type_id,input_kind,description,occurred_at,submitted_at,
             submitted_by_user_id,status,parameters_json)
            VALUES(?,?,?,?,?,'WORK','without acceptance',NULL,?,?,'SUBMITTED','{}')""",
            (self.no_accept_input, self.project, self.owner_pp, self.rule_id,
             self.type_id, NOW, self.owner_user))
        self.db.commit()
        self.actor = ActorContext(self.actor_user)
        self.allowed = True
        self.audit_failure = False
        self.ids = iter(uid(i) for i in range(100, 250))
        self.audit_ids = iter(uid(i) for i in range(250, 350))
        self.registry = CommandRegistry()
        self.registry.register(CommandDefinition(
            name="contribution.recognize", permission_code="contribution.recognize",
            lock_plan_resolver=recognition_lock_plan,
            handler=RecognizeContribution(id_factory=lambda: next(self.ids), clock=lambda: NOW),
        ))
        self.registry.register(CommandDefinition(
            name="contribution.withdraw", permission_code="contribution.recognize",
            lock_plan_resolver=recognition_lock_plan,
            handler=RecognizeContribution(id_factory=lambda: next(self.ids), clock=lambda: NOW),
        ))
        self.registry.register(CommandDefinition(
            name="valuation.create", permission_code="valuation.create",
            lock_plan_resolver=valuation_lock_plan,
            handler=CreateContributionValuation(id_factory=lambda: next(self.ids), clock=lambda: NOW),
        ))
        self.registry.register(CommandDefinition(
            name="valuation.withdraw", permission_code="valuation.create",
            lock_plan_resolver=valuation_lock_plan,
            handler=CreateContributionValuation(id_factory=lambda: next(self.ids), clock=lambda: NOW),
        ))
        self.registry.freeze()

        def resolve(uow, actor, project_id, permission):
            user = uow.execute("SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)).fetchone()
            pp = uow.execute("""SELECT project_participant_id,status,left_at
                FROM project_participants WHERE project_id=? AND user_id=?""",
                (project_id, actor.actor_user_id)).fetchone()
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(pp and pp[1] == "ACTIVE" and pp[2] is None),
                participant_id=pp[0] if pp else self.actor_pp,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=self.allowed,
                grant_project_id=project_id,
                grant_permission_code=permission,
            )

        def audit(context, result):
            event_id = b"bad" if self.audit_failure else next(self.audit_ids)
            if result.__class__.__name__.startswith("Valuation"):
                write_valuation_audit(context, result, audit_event_id_factory=lambda: event_id, clock=lambda: NOW)
            else:
                write_recognition_audit(context, result, audit_event_id_factory=lambda: event_id, clock=lambda: NOW)

        self.dispatcher = CommandDispatcher(
            self.registry,
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            authorization_resolver=resolve,
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_writer=audit,
            repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        )

    def _insert_rule(self, rule_id, *, acceptance_required, valuation_required, measurement_required=False, version_id=None):
        self.db.execute("""INSERT INTO agreement_contribution_rules
            (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
             method_version_id,measurement_required,acceptance_required,valuation_required)
            VALUES(?,?,?,NULL,?,?,?)""",
            (rule_id, version_id or self.version_id, self.type_id, int(measurement_required),
             int(acceptance_required), int(valuation_required)))

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def dispatch(self, name, payload):
        return self.dispatcher.dispatch(CommandRequest(name, self.project, payload), self.actor)

    def source(self, iid=None, value_id=None, allocation="2.0000"):
        return {
            "contribution_input_id": iid or self.input1,
            "contribution_input_value_id": value_id or self.value1,
            "allocated_value": allocation,
            "unit": "UNIT",
            "source_role": "PRIMARY",
        }

    def recognize(self, sources=None, **extra):
        payload = {"sources": sources or [self.source()]}
        payload.update(extra)
        return self.dispatch("contribution.recognize", payload)

    def test_recognition_creates_contribution_sources_and_audit_atomically(self):
        result = self.recognize([self.source(), self.source(self.input2, self.value2, "3.0000")])
        self.assertEqual(result.source_count, 2)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_sources WHERE contribution_id=?",
                                         (result.contribution_id,)).fetchone()[0], 2)
        self.assertEqual(self.db.execute("SELECT action_code FROM audit_events").fetchone()[0],
                         "CONTRIBUTION_RECOGNIZED")

    def test_recognition_requires_exact_permission(self):
        self.allowed = False
        with self.assertRaises(CommandError) as failure:
            self.recognize()
        self.assertEqual(failure.exception.code, "FORBIDDEN")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0], 0)

    def test_recognition_rejects_current_acceptance_with_foreign_project_actor(self):
        foreign_project, foreign_participant, foreign_user = uid(901), uid(902), uid(903)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Foreign review project",NOW),
        )
        self.db.execute("INSERT INTO users VALUES(?,?,?)",(foreign_user,"ACTIVE",NOW))
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (foreign_participant,foreign_project,foreign_user,NOW),
        )
        self.db.execute("DROP TRIGGER trg_acceptances_status_only")
        self.db.execute(
            "UPDATE acceptances SET decided_by_participant_id=?,decided_by_user_id=? WHERE contribution_input_id=?",
            (foreign_participant,foreign_user,self.input1),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.recognize()
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0],0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_ledger_entries").fetchone()[0],0)

    def test_foreign_contribution_source_does_not_consume_input_value_capacity(self):
        foreign_project, foreign_participant, foreign_user = uid(921), uid(922), uid(923)
        foreign_contribution, foreign_source = uid(924), uid(925)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Foreign source project",NOW),
        )
        self.db.execute("INSERT INTO users VALUES(?,?,?)",(foreign_user,"ACTIVE",NOW))
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (foreign_participant,foreign_project,foreign_user,NOW),
        )
        self.db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (foreign_contribution,foreign_project,foreign_participant,self.type_id,NOW,NOW),
        )
        self.db.execute(
            """INSERT INTO contribution_sources
               (contribution_source_id,contribution_id,contribution_input_id,
                contribution_input_value_id,allocated_value,unit,source_role)
               VALUES(?,?,?,?,?,'UNIT','PRIMARY')""",
            (foreign_source,foreign_contribution,self.input1,self.value1,"9.0000"),
        )
        self.db.commit()
        result = self.recognize()
        self.assertEqual(result.source_count,1)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contributions WHERE project_id=?", (self.project,),
        ).fetchone()[0],1)

    def test_recognition_requires_accepted_source_when_rule_requires_acceptance(self):
        with self.assertRaises(CommandError) as failure:
            self.recognize([{
                "contribution_input_id": self.no_accept_input,
                "source_role": "PRIMARY",
            }])
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_recognition_requires_measurement_when_rule_requires_it(self):
        method, method_version = uid(30), uid(31)
        self.db.execute("INSERT INTO measurement_methods VALUES(?,?,?,?,?)",
                        (method, "M", "M", None, "ACTIVE"))
        self.db.execute("""INSERT INTO method_versions
            (method_version_id,measurement_method_id,version_no,status,definition,valid_from,
             valid_to,created_at,created_by_user_id)
            VALUES(?,?,1,'ACTIVE','{}','2026-01-01',NULL,?,?)""",
            (method_version, method, NOW, self.actor_user))
        self.db.execute("UPDATE agreement_contribution_rules SET method_version_id=?,measurement_required=1 WHERE agreement_contribution_rule_id=?",
                        (method_version, self.rule_id))
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.recognize()
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_recognition_rejects_cross_project_and_mixed_participant_sources(self):
        with self.assertRaises(CommandError):
            self.recognize([self.source(), self.source(uid(99), uid(98))])
        self.db.execute("INSERT INTO users VALUES(?,?,?)", (uid(33), "ACTIVE", NOW))
        self.db.execute("INSERT INTO project_participants VALUES(?,?,?,?,?,?)",
                        (uid(32), self.project, uid(33), "ACTIVE", NOW, None))
        self.db.execute("""INSERT INTO contribution_inputs
            (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
             contribution_type_id,input_kind,submitted_at,submitted_by_user_id,status,parameters_json)
            VALUES(?,?,?,?,?,'WORK',?,?,'SUBMITTED','{}')""",
            (uid(34), self.project, uid(32), self.rule_id, self.type_id, NOW, uid(33)))
        self.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.recognize([self.source(), {
                "contribution_input_id": uid(34), "source_role": "PRIMARY",
            }])
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_recognition_rejects_value_belonging_to_another_input(self):
        with self.assertRaises(CommandError) as failure:
            self.recognize([self.source(self.input1, self.value2)])
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_recognition_enforces_exact_decimal_cumulative_cap(self):
        self.recognize([self.source(allocation="6.0000")])
        with self.assertRaises(CommandError) as failure:
            self.recognize([self.source(allocation="4.0001")])
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_recognition_supersession_preserves_sources_and_releases_active_cap(self):
        first = self.recognize([self.source(allocation="8.0000")])
        second = self.recognize([self.source(allocation="9.0000")],
                                supersedes_contribution_id=first.contribution_id)
        self.assertEqual(self.db.execute("SELECT status FROM contributions WHERE contribution_id=?",
                                         (first.contribution_id,)).fetchone()[0], "SUPERSEDED")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_sources WHERE contribution_id=?",
                                         (first.contribution_id,)).fetchone()[0], 1)
        self.assertEqual(second.superseded_contribution_id, first.contribution_id)

    def test_recognition_withdrawal_requires_reason_and_is_audited(self):
        result = self.recognize()
        withdrawn = self.dispatch("contribution.withdraw", {
            "operation": "withdraw", "contribution_id": result.contribution_id, "reason": "Correction",
        })
        self.assertEqual(withdrawn.reason, "Correction")
        self.assertEqual(self.db.execute("SELECT status FROM contributions WHERE contribution_id=?",
                                         (result.contribution_id,)).fetchone()[0], "WITHDRAWN")

    def test_recognition_audit_failure_rolls_back_contribution_and_sources(self):
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.recognize()
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM contribution_sources").fetchone()[0], 0)

    def test_valuation_requires_full_historical_profile_and_agreement_rule(self):
        contribution = self.recognize([self.source(self.input3, self.value3, "2.0000")])
        with self.assertRaises(CommandError) as failure:
            self.dispatch("valuation.create", {
                "contribution_id": contribution.contribution_id, "amount": "12.50",
                "currency_or_unit": "USD", "valuation_basis": "AGREED",
            })
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_valuation_requires_consistent_valuation_required_true(self):
        contribution = self.recognize()
        self.db.execute("UPDATE agreement_contribution_rules SET valuation_required=0 WHERE agreement_contribution_rule_id=?",
                        (self.rule_id,))
        self.db.commit()
        with self.assertRaises(CommandError):
            self.dispatch("valuation.create", {
                "contribution_id": contribution.contribution_id, "amount": "12.50",
                "currency_or_unit": "USD", "valuation_basis": "AGREED",
            })

    def test_valuation_create_and_supersede_preserve_basis(self):
        contribution = self.recognize()
        first = self.dispatch("valuation.create", {
            "contribution_id": contribution.contribution_id, "amount": "12.5000",
            "currency_or_unit": "USD", "valuation_basis": "AGREED",
        })
        second = self.dispatch("valuation.create", {
            "contribution_id": contribution.contribution_id, "amount": "13.0000",
            "currency_or_unit": "USD", "valuation_basis": "AGREED",
            "supersedes_valuation_id": first.contribution_valuation_id,
        })
        self.assertEqual(second.superseded_valuation_id, first.contribution_valuation_id)
        self.assertEqual(self.db.execute("SELECT status FROM contribution_valuations WHERE contribution_valuation_id=?",
                                         (first.contribution_valuation_id,)).fetchone()[0], "SUPERSEDED")

    def test_valuation_rejects_changed_basis_on_supersession(self):
        contribution = self.recognize()
        first = self.dispatch("valuation.create", {
            "contribution_id": contribution.contribution_id, "amount": "12.50",
            "currency_or_unit": "USD", "valuation_basis": "AGREED",
        })
        with self.assertRaises(CommandError):
            self.dispatch("valuation.create", {
                "contribution_id": contribution.contribution_id, "amount": "13.00",
                "currency_or_unit": "EUR", "valuation_basis": "AGREED",
                "supersedes_valuation_id": first.contribution_valuation_id,
            })

    def test_valuation_basis_or_unit_change_starts_a_separate_series(self):
        contribution = self.recognize()
        first = self.dispatch("valuation.create", {
            "contribution_id": contribution.contribution_id, "amount": "12.50",
            "currency_or_unit": "USD", "valuation_basis": "AGREED",
        })
        second = self.dispatch("valuation.create", {
            "contribution_id": contribution.contribution_id, "amount": "10.00",
            "currency_or_unit": "EUR", "valuation_basis": "MARKET",
        })
        self.assertNotEqual(first.contribution_valuation_id, second.contribution_valuation_id)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM contribution_valuations WHERE contribution_id=? AND status='ACTIVE'",
            (contribution.contribution_id,),
        ).fetchone()[0], 2)

    def test_valuation_withdrawal_and_audit_rollback(self):
        contribution = self.recognize()
        valuation = self.dispatch("valuation.create", {
            "contribution_id": contribution.contribution_id, "amount": "12.50",
            "currency_or_unit": "USD", "valuation_basis": "AGREED",
        })
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.dispatch("valuation.withdraw", {
                "operation": "withdraw", "contribution_valuation_id": valuation.contribution_valuation_id,
                "reason": "No longer applicable",
            })
        self.assertEqual(self.db.execute("SELECT status FROM contribution_valuations WHERE contribution_valuation_id=?",
                                         (valuation.contribution_valuation_id,)).fetchone()[0], "ACTIVE")

    def test_valuation_accepts_same_project_agreement_version_per_physical_spec(self):
        contribution = self.recognize()
        # The physical specification requires an explicitly supplied
        # AgreementVersion to belong to the Contribution's Project. It does
        # not require that it be the source rule's version (unlike the
        # atomic initial_valuation path in contribution.recognize).
        valuation = self.dispatch("valuation.create", {
            "contribution_id": contribution.contribution_id,
            "amount": "12.50",
            "currency_or_unit": "USD",
            "valuation_basis": "AGREED",
            "agreement_version_id": self.version2_id,
        })
        stored = self.db.execute(
            "SELECT agreement_version_id FROM contribution_valuations WHERE contribution_valuation_id=?",
            (valuation.contribution_valuation_id,),
        ).fetchone()
        self.assertEqual(stored[0], self.version2_id)

    def test_valuation_rejects_persisted_foreign_project_source_input(self):
        contribution = self.recognize()
        other_project, other_participant = uid(810), uid(811)
        other_agreement, other_version, other_rule = uid(812), uid(813), uid(814)
        other_profile, other_input, foreign_source = uid(815), uid(816), uid(817)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project, self.workspace, "Foreign source project", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (other_participant, other_project, self.owner_user, NOW),
        )
        self.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,'FOREIGN','ACTIVE',?,?)""",
            (other_agreement, other_project, NOW, self.actor_user),
        )
        self.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,
                parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'ACTIVE','2026-01-01','raw','{}',?,?)""",
            (other_version, other_agreement, NOW, self.actor_user),
        )
        self.db.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required)
               VALUES(?,?,?,NULL,0,1,1)""",
            (other_rule, other_version, self.type_id),
        )
        self.db.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'FULL','CI',?,?,?,'foreign fixture')""",
            (other_profile, other_project, NOW, self.actor_user, NOW),
        )
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                contribution_type_id,input_kind,description,occurred_at,submitted_at,
                submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,'WORK','foreign source',NULL,?,?,'SUBMITTED','{}')""",
            (other_input, other_project, other_participant, other_rule, self.type_id, NOW, self.owner_user),
        )
        self.db.execute(
            """INSERT INTO contribution_input_profile_assignments
               (contribution_input_profile_assignment_id,project_id,contribution_input_id,
                project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason)
               VALUES(?,?,?,?,?,NULL,?,'foreign fixture')""",
            (uid(818), other_project, other_input, other_profile, NOW, self.actor_user),
        )
        # The current SQLite physical schema has single-column FKs for these
        # links, so a direct persisted cross-Project source can exist. The
        # application command must independently reject it.
        self.db.execute(
            """INSERT INTO contribution_sources
               (contribution_source_id,contribution_id,contribution_input_id,
                contribution_input_value_id,allocated_value,unit,source_role,
                shared_result_allocation_line_id)
               VALUES(?,?,?,NULL,NULL,NULL,'SECONDARY',NULL)""",
            (foreign_source, contribution.contribution_id, other_input),
        )
        self.db.commit()

        with self.assertRaises(CommandError) as failure:
            self.dispatch("valuation.create", {
                "contribution_id": contribution.contribution_id,
                "amount": "12.50",
                "currency_or_unit": "USD",
                "valuation_basis": "AGREED",
            })
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM contribution_valuations WHERE contribution_id=?",
                (contribution.contribution_id,),
            ).fetchone()[0],
            0,
        )

    def test_valuation_rejects_contribution_identifier_from_another_project(self):
        other_project = uid(80)
        other_participant = uid(81)
        foreign_contribution = uid(82)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (other_project, self.workspace, "Foreign", "ACTIVE", NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at)
               VALUES(?,?,?,'ACTIVE',?)""",
            (other_participant, other_project, self.owner_user, NOW),
        )
        self.db.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,NULL)""",
            (foreign_contribution, other_project, other_participant,
             self.type_id, NOW, NOW),
        )
        self.db.commit()

        with self.assertRaises(CommandError) as failure:
            self.dispatch("valuation.create", {
                "contribution_id": foreign_contribution,
                "amount": "12.50",
                "currency_or_unit": "USD",
                "valuation_basis": "AGREED",
            })
        self.assertEqual(failure.exception.code, "NOT_FOUND")
        self.assertEqual(
            self.db.execute(
                "SELECT COUNT(*) FROM contribution_valuations WHERE contribution_id=?",
                (foreign_contribution,),
            ).fetchone()[0],
            0,
        )


class _NoopLocks:
    def lock_project_anchor(self, project_id): pass
    def lock_resource(self, resource_type, resource_id): pass


if __name__ == "__main__":
    unittest.main(verbosity=2)
