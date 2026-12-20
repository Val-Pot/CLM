"""Composed SQLite E2E for rule assignment, Evidence, review and recognition."""
import unittest

from tools.command_layer.core import ActorContext, AuthorizationFacts, CommandError, CommandRequest
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.contribution_input_application import CREATE_OWN
from tools.command_layer.clm_contribution_lifecycle_application import (
    VERIFY, ACCEPT, RECOGNIZE, EVIDENCE_ATTACH, RULE_ASSIGN,
    build_clm_contribution_lifecycle_ci_application,
)
from tools.command_layer.ledger_posting import LedgerPostingConfig, LedgerPostingRule, LedgerPostingService

from contribution_input_create_own_contract_test import CreateOwnContributionInputTests, uid


NOW = "2026-12-20T09:00:00.000000Z"


class _NoopLocks:
    def lock_project_anchor(self, project_id):
        pass

    def lock_resource(self, resource_type, resource_id):
        pass


class ContributionInputPostSubmissionLifecycleE2E(unittest.TestCase):
    def setUp(self):
        self.fixture = CreateOwnContributionInputTests()
        self.fixture.setUp()
        f = self.fixture
        self.reviewer = ActorContext(f.other_user)
        self.grants = {
            f.actor_id: {CREATE_OWN, EVIDENCE_ATTACH, RULE_ASSIGN},
            f.other_user: {VERIFY, ACCEPT, RECOGNIZE},
        }
        self.audit_failure = False
        self.ids = iter(uid(i) for i in range(100, 300))
        self.audit_ids = iter(uid(i) for i in range(400, 600))

        # Recognition requires an explicitly assigned Project-scoped Agreement rule.
        self.agreement_id, self.version_id, self.rule_id = uid(20), uid(21), uid(22)
        f.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,'CI','ACTIVE',?,?)""",
            (self.agreement_id, f.project, NOW, f.actor_id),
        )
        f.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,raw_agreed_text,
                parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'ACTIVE','2026-01-01','fixture','{}',?,?)""",
            (self.version_id, self.agreement_id, NOW, f.actor_id),
        )
        f.db.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required)
               VALUES(?,?,?,NULL,0,1,0)""",
            (self.rule_id, self.version_id, f.type_id),
        )
        f.db.commit()

        def authorize(uow, actor, project_id, permission):
            user = uow.execute(
                "SELECT status FROM users WHERE user_id=?", (actor.actor_user_id,)
            ).fetchone()
            participant = uow.execute(
                """SELECT project_participant_id,status,left_at FROM project_participants
                   WHERE project_id=? AND user_id=? ORDER BY joined_at DESC LIMIT 1""",
                (project_id, actor.actor_user_id),
            ).fetchone()
            return AuthorizationFacts(
                user_active=bool(user and user[0] == "ACTIVE"),
                participant_active=bool(participant and participant[1] == "ACTIVE"
                                        and participant[2] is None),
                participant_id=participant[0] if participant else uid(999),
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id,
                direct_grant_valid=permission in self.grants.get(actor.actor_user_id, set()),
                grant_project_id=project_id,
                grant_permission_code=permission,
            )

        def query_access(actor, project_id, permission):
            return QueryAccessFacts(
                user_active=True, participant_active=True,
                participant_user_id=actor.actor_user_id,
                participant_project_id=project_id, query_allowed=True,
            )

        def audit_id():
            return b"bad" if self.audit_failure else next(self.audit_ids)

        posting = LedgerPostingService(
            config=LedgerPostingConfig(
                version="ci-lifecycle-v1",
                rules=(LedgerPostingRule(self.rule_id, "NONE"),),
                entry_types=(),
            ),
            id_factory=lambda: next(self.ids), clock=lambda: NOW,
        )
        self.app = build_clm_contribution_lifecycle_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: f.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(
                f.db.execute("PRAGMA database_list").fetchone()[2]
            ),
            authorization_resolver=authorize,
            query_access_resolver=query_access,
            lock_backend_factory=lambda uow: _NoopLocks(),
            audit_event_id_factory=audit_id,
            id_factory=lambda: next(self.ids),
            clock=lambda: NOW,
            parent_visible=lambda context, input_id: True,
            measurement_attachable=lambda context, measurement_id: True,
            ledger_posting_service=posting,
            upload_receipt_validator=lambda receipt: False,
        )

    def tearDown(self):
        self.fixture.tearDown()

    def create_input(self):
        f = self.fixture
        created = self.app.command_endpoint.handle(
            f.request(), ActorContext(f.actor_id)
        )
        assigned = self.command(RULE_ASSIGN, {
            "contribution_input_id": created.contribution_input_id,
            "agreement_contribution_rule_id": self.rule_id,
            "reason": "Apply the active project agreement rule to this submitted fact",
        }, ActorContext(f.actor_id))
        self.assertEqual(assigned.agreement_contribution_rule_id, self.rule_id)
        return created

    def add_owned_evidence(self):
        f = self.fixture
        evidence_id = uid(30)
        f.db.execute(
            """INSERT INTO evidence
               (evidence_id,project_id,owner_user_id,evidence_type,storage_provider,
                uri_or_storage_key,filename,mime_type,size_bytes,created_at,checksum)
               VALUES(?,?,?,'DOCUMENT','CI_PRIVATE',?,'proof.pdf','application/pdf','128',?,?)""",
            (evidence_id, f.project, f.actor_id, "evidence/" + "a" * 32, NOW, b"x" * 32),
        )
        f.db.commit()
        return evidence_id

    def command(self, name, payload, actor):
        return self.app.command_endpoint.handle(
            CommandRequest(name, self.fixture.project, payload), actor
        )

    def test_evidence_verification_acceptance_and_recognition_compose(self):
        f = self.fixture
        created = self.create_input()
        evidence_id = self.add_owned_evidence()

        attached = self.command(EVIDENCE_ATTACH, {
            "contribution_input_id": created.contribution_input_id,
            "evidence_id": evidence_id,
            "relation_description": "Proof of completed work",
        }, ActorContext(f.actor_id))
        self.assertEqual(attached.evidence_id, evidence_id)

        verified = self.command(VERIFY, {
            "contribution_input_id": created.contribution_input_id,
            "result": "VERIFIED",
            "comment": "Evidence reviewed",
        }, self.reviewer)
        accepted = self.command(ACCEPT, {
            "contribution_input_id": created.contribution_input_id,
            "decision": "ACCEPTED",
            "comment": "Work accepted",
        }, self.reviewer)

        value_id = f.db.execute(
            "SELECT contribution_input_value_id FROM contribution_input_values "
            "WHERE contribution_input_id=?",
            (created.contribution_input_id,),
        ).fetchone()[0]
        recognized = self.command(RECOGNIZE, {
            "sources": [{
                "contribution_input_id": created.contribution_input_id,
                "contribution_input_value_id": value_id,
                "allocated_value": "1.0000",
                "unit": "HOUR",
                "source_role": "PRIMARY",
            }],
        }, self.reviewer)

        self.assertEqual(verified.result_code, "VERIFIED")
        self.assertEqual(accepted.result_code, "ACCEPTED")
        self.assertEqual(f.db.execute(
            "SELECT decision FROM acceptances WHERE acceptance_id=?", (accepted.record_id,)
        ).fetchone()[0], "ACCEPTED")
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM contribution_input_evidence WHERE contribution_input_id=?",
            (created.contribution_input_id,),
        ).fetchone()[0], 1)
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM contribution_sources WHERE contribution_id=?",
            (recognized.contribution_id,),
        ).fetchone()[0], 1)
        actions = [row[0] for row in f.db.execute(
            "SELECT action_code FROM audit_events ORDER BY occurred_at,audit_event_id"
        ).fetchall()]
        self.assertEqual(actions.count("CONTRIBUTION_INPUT_CREATED"), 1)
        self.assertEqual(actions.count("CONTRIBUTION_INPUT_RULE_ASSIGNED"), 1)
        self.assertEqual(actions.count("EVIDENCE_ATTACHED_TO_OWN_INPUT"), 1)
        self.assertEqual(actions.count("CONTRIBUTION_INPUT_VERIFIED"), 1)
        self.assertEqual(actions.count("CONTRIBUTION_INPUT_ACCEPTANCE_DECIDED"), 1)
        self.assertEqual(actions.count("CONTRIBUTION_RECOGNIZED"), 1)


    def test_rule_assignment_rejects_repeat_without_explicit_supersession(self):
        f = self.fixture
        created = self.create_input()
        with self.assertRaises(CommandError) as failure:
            self.command(RULE_ASSIGN, {
                "contribution_input_id": created.contribution_input_id,
                "agreement_contribution_rule_id": self.rule_id,
                "reason": "duplicate",
            }, ActorContext(f.actor_id))
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM contribution_input_rule_assignments"
        ).fetchone()[0], 1)


    def test_rule_replacement_appends_history_without_mutating_predecessor(self):
        f = self.fixture
        created = self.create_input()
        first = f.db.execute(
            """SELECT contribution_input_rule_assignment_id
               FROM contribution_input_rule_assignments
               WHERE contribution_input_id=?""", (created.contribution_input_id,)
        ).fetchone()[0]
        replaced = self.command(RULE_ASSIGN, {
            "contribution_input_id": created.contribution_input_id,
            "agreement_contribution_rule_id": self.rule_id,
            "supersedes_assignment_id": first,
            "reason": "Explicitly reconfirm applicable agreement rule before review",
        }, ActorContext(f.actor_id))
        rows = f.db.execute(
            """SELECT contribution_input_rule_assignment_id,supersedes_assignment_id,reason
               FROM contribution_input_rule_assignments
               WHERE contribution_input_id=? ORDER BY assigned_at,contribution_input_rule_assignment_id""",
            (created.contribution_input_id,),
        ).fetchall()
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0][0], first)
        self.assertIsNone(rows[0][1])
        self.assertEqual(rows[1][0], replaced.assignment_id)
        self.assertEqual(rows[1][1], first)
        self.assertEqual(rows[1][2], "Explicitly reconfirm applicable agreement rule before review")

    def test_rule_replacement_is_blocked_after_verification_starts(self):
        f = self.fixture
        created = self.create_input()
        first = f.db.execute(
            """SELECT contribution_input_rule_assignment_id
               FROM contribution_input_rule_assignments
               WHERE contribution_input_id=?""", (created.contribution_input_id,)
        ).fetchone()[0]
        self.command(VERIFY, {
            "contribution_input_id": created.contribution_input_id,
            "result": "VERIFIED",
            "comment": "Downstream review has started",
        }, self.reviewer)
        with self.assertRaises(CommandError) as failure:
            self.command(RULE_ASSIGN, {
                "contribution_input_id": created.contribution_input_id,
                "agreement_contribution_rule_id": self.rule_id,
                "supersedes_assignment_id": first,
                "reason": "Attempted late replacement",
            }, ActorContext(f.actor_id))
        self.assertEqual(failure.exception.code, "STATE_CONFLICT")
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM contribution_input_rule_assignments WHERE contribution_input_id=?",
            (created.contribution_input_id,),
        ).fetchone()[0], 1)

    def test_rule_assignment_requires_matching_contribution_type(self):
        f = self.fixture
        created = self.app.command_endpoint.handle(f.request(), ActorContext(f.actor_id))
        other_type, other_rule = uid(88), uid(89)
        f.db.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
            (other_type, "OTHER_CI", "Other CI type", "ACTIVE"),
        )
        f.db.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required)
               VALUES(?,?,?,NULL,0,1,0)""",
            (other_rule, self.version_id, other_type),
        )
        f.db.commit()
        with self.assertRaises(CommandError) as failure:
            self.command(RULE_ASSIGN, {
                "contribution_input_id": created.contribution_input_id,
                "agreement_contribution_rule_id": other_rule,
                "reason": "wrong contribution type",
            }, ActorContext(f.actor_id))
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM contribution_input_rule_assignments"
        ).fetchone()[0], 0)

    def test_rule_assignment_audit_failure_rolls_back_assignment(self):
        f = self.fixture
        created = self.app.command_endpoint.handle(f.request(), ActorContext(f.actor_id))
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.command(RULE_ASSIGN, {
                "contribution_input_id": created.contribution_input_id,
                "agreement_contribution_rule_id": self.rule_id,
                "reason": "audit rollback",
            }, ActorContext(f.actor_id))
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM contribution_input_rule_assignments"
        ).fetchone()[0], 0)

    def test_recognition_is_blocked_until_positive_acceptance_exists(self):
        f = self.fixture
        created = self.create_input()
        value_id = f.db.execute(
            "SELECT contribution_input_value_id FROM contribution_input_values "
            "WHERE contribution_input_id=?",
            (created.contribution_input_id,),
        ).fetchone()[0]
        with self.assertRaises(CommandError) as failure:
            self.command(RECOGNIZE, {"sources": [{
                "contribution_input_id": created.contribution_input_id,
                "contribution_input_value_id": value_id,
                "allocated_value": "1.0000", "unit": "HOUR", "source_role": "PRIMARY",
            }]}, self.reviewer)
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(f.db.execute("SELECT COUNT(*) FROM contributions").fetchone()[0], 0)

    def test_review_audit_failure_rolls_back_verification_record(self):
        f = self.fixture
        created = self.create_input()
        self.audit_failure = True
        with self.assertRaises(CommandError):
            self.command(VERIFY, {
                "contribution_input_id": created.contribution_input_id,
                "result": "VERIFIED",
            }, self.reviewer)
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM verification_records WHERE contribution_input_id=?",
            (created.contribution_input_id,),
        ).fetchone()[0], 0)
        self.assertEqual(f.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE action_code='CONTRIBUTION_INPUT_VERIFIED'"
        ).fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
