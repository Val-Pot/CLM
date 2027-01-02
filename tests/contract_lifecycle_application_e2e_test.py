"""Unified Founder/Executor contract lifecycle through Core CommandEndpoint."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandError, CommandRequest, LockBackend,
)
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
from tools.command_layer.query import QueryRequest
from tools.command_layer.contract_lifecycle_application import (
    AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, AGREEMENT_CONFIRM, AGREEMENT_PROPOSE, AGREEMENT_PUBLISH, AGREEMENT_CLOSE,
    REPAYMENT_POLICY_CONFIGURE, PROJECT_REPAYMENT_POLICY_CONFIGURE, AGREEMENT_RULE_CREATE,
    WORK_ITEM_CREATE, WORK_ITEM_COMPLETE, WORK_LOG_RECORD, WORK_VERIFY, WORK_ACCEPT, WORK_RECOGNIZE, OBLIGATION_CREATE,
    INCOME_RECORD, REPAYMENT_ALLOCATE, SETTLEMENT_CONFIRM, SETTLEMENT_CANCEL, REVIEWER_ASSIGN, REVIEWER_REVOKE, CONSULTANT_ASSIGN, CONSULTANT_REVOKE,
    build_contract_lifecycle_ci_application,
)

ROOT = Path(__file__).resolve().parents[1]
BASE_DDL = (ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW = "2026-12-20T12:00:00.000000Z"


def uid(n):
    raw = bytearray(n.to_bytes(16, "big"))
    raw[6] = (raw[6] & 0x0F) | 0x70
    raw[8] = (raw[8] & 0x3F) | 0x80
    return bytes(raw)


class NoopLocks(LockBackend):
    def lock_project_anchor(self, project_id):
        pass
    def lock_resource(self, resource_type, resource_id):
        pass


class ContractLifecycleE2ETests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "contract.sqlite"
        # MCP Streamable HTTP executes synchronous tools in a worker thread.
        # This CI fixture is shared across the setup thread and that worker.
        self.db = sqlite3.connect(self.path, check_same_thread=False)
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript(BASE_DDL)
        self.workspace, self.project = uid(1), uid(2)
        self.founder_user, self.executor_user, self.executor_two_user = uid(3), uid(4), uid(35)
        self.founder_pp, self.executor_pp, self.executor_two_pp = uid(5), uid(6), uid(36)
        self.contribution_type = uid(7)
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
                        (self.workspace, "Contract E2E", "ACTIVE", NOW))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                        (self.project, self.workspace, "Contract E2E", "ACTIVE", NOW))
        for user in (self.founder_user, self.executor_user, self.executor_two_user):
            self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                            (user, "ACTIVE", NOW))
        for pp, user in ((self.founder_pp, self.founder_user), (self.executor_pp, self.executor_user), (self.executor_two_pp, self.executor_two_user)):
            self.db.execute("""INSERT INTO project_participants
                (project_participant_id,project_id,user_id,status,joined_at,left_at)
                VALUES(?,?,?,'ACTIVE',?,NULL)""", (pp, self.project, user, NOW))
        founder_role_id, founder_assignment_id = uid(8), uid(9)
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'FOUNDER','Founder')",
                        (founder_role_id,))
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
            VALUES(?,?,?,?,NULL,?)""",
            (founder_assignment_id,self.founder_pp,founder_role_id,NOW,self.founder_user))
        self.db.execute("INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
                        (self.contribution_type, "CONTRACT_WORK", "Contract work"))
        self.inputs = (uid(20), uid(21))
        for i, input_id in enumerate(self.inputs):
            self.db.execute("""INSERT INTO contribution_inputs
                (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                 contribution_type_id,input_kind,description,occurred_at,submitted_at,
                 submitted_by_user_id,status,parameters_json)
                VALUES(?,?,?,NULL,?,'WORK_RESULT',?,NULL,?,?,'SUBMITTED','{}')""",
                (input_id, self.project, self.executor_pp, self.contribution_type,
                 f"Accepted work {i+1}", NOW, self.executor_user))
        self.db.commit()
        self.grants = {self.founder_user: set(), self.executor_user: set(), self.executor_two_user: set()}
        self.app = build_contract_lifecycle_ci_application(
            unit_of_work_factory=SQLiteUnitOfWorkFactory(lambda: self.db),
            read_only_session_factory=SQLiteReadOnlySessionFactory(self.path),
            authorization_resolver=self.authorize,
            lock_backend_factory=lambda uow: NoopLocks(),
            audit_event_id_factory=iter(uid(1000+i) for i in range(500)).__next__,
            id_factory=iter(uid(2000+i) for i in range(500)).__next__,
            clock=lambda: NOW,
        )
        self.agreement = uid(30)
        self.version = uid(31)
        self.work_item = uid(32)
        self.work_item_two = uid(34)
        self.obligation = uid(33)
        if getattr(self, 'prepare_agreement', True):
            self._prepare_published_agreement()

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def authorize(self, uow, actor, project_id, permission):
        row = uow.execute(
            """SELECT pp.project_participant_id,pp.project_id,u.status
               FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
               WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE' AND pp.left_at IS NULL""",
            (actor.actor_user_id, project_id),
        ).fetchone()
        if row is None:
            return AuthorizationFacts(False, False, uid(99), actor.actor_user_id,
                project_id, False, project_id, permission)
        return AuthorizationFacts(row[2] == "ACTIVE", True, row[0], actor.actor_user_id,
            row[1], permission in self.grants.get(actor.actor_user_id, set()),
            project_id, permission)

    def call_as(self, user, name, payload):
        if (
            name == AGREEMENT_CONFIRM
            and "snapshot_hash" not in payload
            and payload.get("agreement_id") is not None
        ):
            summary = self.app.query_endpoint.handle(
                QueryRequest(
                    "contract.agreement.summary",
                    self.project,
                    {"agreement_id": payload["agreement_id"]},
                ),
                ActorContext(user),
            )
            payload = {**payload, "snapshot_hash": summary.data["snapshot_hash"]}
        return self.app.command_endpoint.handle(
            CommandRequest(name, self.project, payload), ActorContext(user)
        )

    def founder(self, name, payload):
        return self.call_as(self.founder_user, name, payload)

    def executor(self, name, payload):
        return self.call_as(self.executor_user, name, payload)

    def _prepare_published_agreement(self):
        self.grants[self.founder_user].update({AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, AGREEMENT_CONFIRM, AGREEMENT_PUBLISH, REPAYMENT_POLICY_CONFIGURE})
        self.grants[self.executor_user].update({AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, AGREEMENT_CONFIRM, AGREEMENT_PUBLISH})
        self.founder(AGREEMENT_CREATE, {"agreement_id": self.agreement, "agreement_type": "SERVICE"})
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(40),
            "project_participant_id": self.founder_pp, "party_role": "FOUNDER",
        })
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(41),
            "project_participant_id": self.executor_pp, "party_role": "EXECUTOR",
        })
        self.founder("agreement.version.create_draft", {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "valid_from": "2026-12-20", "valid_to": None,
            "raw_agreed_text": "Two accepted work products for 1000 TST, repaid from project income.",
            "parameterized_agreed_text": "Principal=1000 TST; repayment=50% of positive net project income.",
            "change_reason": None,
        })
        rule_id = uid(42)
        self.db.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required,
                shared_result_allocation_required,rule_parameters)
               VALUES(?,?,?,NULL,0,1,0,0,'{}')""",
            (rule_id, self.version, self.contribution_type),
        )
        self.db.executemany(
            "UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
            ((rule_id, input_id) for input_id in self.inputs),
        )
        self.db.commit()
        self.founder(REPAYMENT_POLICY_CONFIGURE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "currency": "TST", "principal": "1000.00",
        })
        self.founder(PROJECT_REPAYMENT_POLICY_CONFIGURE, {
            "currency": "TST", "allocation_rate": "0.50",
        })
        self.founder(AGREEMENT_CONFIRM, {"agreement_id": self.agreement, "agreement_version_id": self.version})
        with self.assertRaises(CommandError):
            self.founder(AGREEMENT_PUBLISH, {"agreement_id": self.agreement, "agreement_version_id": self.version})
        self.executor(AGREEMENT_CONFIRM, {"agreement_id": self.agreement, "agreement_version_id": self.version})
        self.founder(AGREEMENT_PUBLISH, {"agreement_id": self.agreement, "agreement_version_id": self.version})

    def test_project_repayment_rate_is_independent_from_version_principal_and_snapshotted(self):
        self.grants[self.founder_user].add(INCOME_RECORD)
        first_event, second_event = uid(7400), uid(7401)
        self.founder(INCOME_RECORD, {
            "income_event_id": first_event, "currency": "TST",
            "income_amount": "100.00", "eligible_expenses": "0.00",
            "occurred_at": NOW, "source_reference": "PROJECT-POLICY-V1",
        })

        amendment = uid(7402)
        self.founder("agreement.version.create_draft", {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
            "valid_from": "2026-12-21", "valid_to": None,
            "raw_agreed_text": "Amended principal terms.",
            "parameterized_agreed_text": "Principal=2000 TST; project repayment rate unchanged.",
            "change_reason": "Increase AgreementVersion principal.",
        })
        self.founder(REPAYMENT_POLICY_CONFIGURE, {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
            "currency": "TST", "principal": "2000.00",
        })
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM project_repayment_policy_versions WHERE project_id=? AND currency='TST'",
            (self.project,),
        ).fetchone()[0], 1)

        self.founder(PROJECT_REPAYMENT_POLICY_CONFIGURE, {
            "currency": "TST", "allocation_rate": "0.40",
        })
        self.founder(INCOME_RECORD, {
            "income_event_id": second_event, "currency": "TST",
            "income_amount": "100.00", "eligible_expenses": "0.00",
            "occurred_at": NOW, "source_reference": "PROJECT-POLICY-V2",
        })
        snapshots = self.db.execute(
            """SELECT income_event_id,policy_version,allocation_rate
               FROM income_event_repayment_policy_snapshots
               WHERE income_event_id IN (?,?) ORDER BY policy_version""",
            (first_event, second_event),
        ).fetchall()
        self.assertEqual(snapshots, [
            (first_event, 1, "0.50"),
            (second_event, 2, "0.40"),
        ])

        project_founder_user, project_founder_pp, role_assignment = uid(7410), uid(7411), uid(7412)
        self.db.execute(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            (project_founder_user, NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            (project_founder_pp, self.project, project_founder_user, NOW),
        )
        founder_role_id = self.db.execute(
            "SELECT project_role_id FROM project_roles WHERE code='FOUNDER'"
        ).fetchone()[0]
        self.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            (role_assignment, project_founder_pp, founder_role_id, NOW, self.founder_user),
        )
        self.db.commit()
        self.grants[project_founder_user] = {REPAYMENT_POLICY_CONFIGURE}
        self.call_as(project_founder_user, PROJECT_REPAYMENT_POLICY_CONFIGURE, {
            "currency": "TST", "allocation_rate": "0.45",
        })
        with self.assertRaises(CommandError) as version_principal_denial:
            self.call_as(project_founder_user, REPAYMENT_POLICY_CONFIGURE, {
                "agreement_id": self.agreement, "agreement_version_id": amendment,
                "currency": "TST", "principal": "2100.00",
            })
        self.assertEqual(version_principal_denial.exception.code, "FORBIDDEN")
        third_event = uid(7403)
        self.founder(INCOME_RECORD, {
            "income_event_id": third_event, "currency": "TST",
            "income_amount": "100.00", "eligible_expenses": "0.00",
            "occurred_at": NOW, "source_reference": "PROJECT-POLICY-V3",
        })
        self.assertEqual(self.db.execute(
            """SELECT policy_version,allocation_rate
               FROM income_event_repayment_policy_snapshots WHERE income_event_id=?""",
            (third_event,),
        ).fetchone(), (3, "0.45"))
        columns = {
            row[1] for row in self.db.execute("PRAGMA table_info(repayment_policies)")
        }
        self.assertNotIn("allocation_rate", columns)

    def test_work_and_compensation_queries_reject_foreign_participant_references(self):
        self.grants[self.founder_user].add(WORK_ITEM_CREATE)
        self.founder(WORK_ITEM_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "work_item_id": self.work_item, "title": "Participant provenance test",
            "description": "WorkLog and obligation participant references must be local",
        })
        foreign_project, foreign_participant = uid(780), uid(781)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Foreign participant project",NOW),
        )
        self.db.execute(
            "INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at,left_at) VALUES(?,?,?,'ACTIVE',?,NULL)",
            (foreign_participant,foreign_project,self.executor_user,NOW),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            """INSERT INTO work_logs
               (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
                created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'ACTIVE')""",
            (uid(782),self.project,self.work_item,foreign_participant,self.inputs[0],
             self.executor_user,NOW,NOW,"1.00","DELIVERABLE","foreign participant log",NOW),
        )
        invalid_obligation = uid(783)
        self.db.execute(
            """INSERT INTO compensation_obligations
               (obligation_id,project_id,agreement_version_id,executor_participant_id,currency,principal,paid)
               VALUES(?,?,?,?,?,'100.00','0.00')""",
            (invalid_obligation,self.project,self.version,foreign_participant,"TST"),
        )
        self.db.execute(
            """INSERT INTO settlements
               (settlement_id,allocation_id,obligation_id,currency,amount,status)
               VALUES(?,?,?,'TST','100.00','PENDING')""",
            (uid(784),uid(785),invalid_obligation),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.assertRaises(CommandError) as work_failure:
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.list",self.project,{"agreement_id":self.agreement}),
                ActorContext(self.founder_user),
            )
        self.assertEqual(work_failure.exception.code,"DOMAIN_INVARIANT")
        with self.assertRaises(CommandError) as compensation_failure:
            self.app.query_endpoint.handle(
                QueryRequest("contract.compensation.summary",self.project,{"agreement_id":self.agreement}),
                ActorContext(self.founder_user),
            )
        self.assertEqual(compensation_failure.exception.code,"DOMAIN_INVARIANT")
        with self.assertRaises(CommandError) as settlement_failure:
            self.app.query_endpoint.handle(
                QueryRequest("contract.settlements.list",self.project,{"agreement_id":self.agreement}),
                ActorContext(self.founder_user),
            )
        self.assertEqual(settlement_failure.exception.code,"DOMAIN_INVARIANT")
        self.grants[self.founder_user].add(AGREEMENT_CLOSE)
        with self.assertRaises(CommandError) as close_failure:
            self.founder(AGREEMENT_CLOSE,{"agreement_id":self.agreement})
        self.assertEqual(close_failure.exception.code,"DOMAIN_INVARIANT")

    def test_project_manager_work_list_rejects_foreign_agreement_version_link(self):
        self.grants[self.founder_user].add(WORK_ITEM_CREATE)
        work_item_id = uid(770)
        self.founder(WORK_ITEM_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "work_item_id": work_item_id, "title": "Project A work item",
            "description": "Must not appear under a foreign agreement",
        })
        foreign_project, foreign_agreement, foreign_version = uid(771), uid(772), uid(773)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project, self.workspace, "Project B", NOW),
        )
        self.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?,?,'ACTIVE',?,?)""",
            (foreign_agreement, foreign_project, "SERVICE", NOW, self.founder_user),
        )
        self.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'PUBLISHED','2026-12-20','Foreign terms','{}',?,?)""",
            (foreign_version, foreign_agreement, NOW, self.founder_user),
        )
        self.db.commit()
        # Drop the canonical write-time guard only in this adversarial fixture
        # so the read model is tested against an already-corrupt persisted row.
        self.db.execute("DROP TRIGGER trg_work_item_agreement_project")
        self.db.execute("DROP TRIGGER trg_obligation_agreement_project")
        self.db.execute("DROP TRIGGER trg_compensation_obligation_agreement_principal_cap")
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            "UPDATE work_item_agreements SET agreement_version_id=? WHERE work_item_id=?",
            (foreign_version, work_item_id),
        )
        # Drop its write-time guard above so the query is tested against
        # an already-corrupt A-project obligation referencing Project B.
        self.db.execute(
            """INSERT INTO compensation_obligations
               (obligation_id,project_id,agreement_version_id,executor_participant_id,
                currency,principal,paid)
               VALUES(?,?,?,?,?,'100.00','0.00')""",
            (uid(776), self.project, foreign_version, self.executor_pp, "TST"),
        )
        self.db.commit()
        manager_role = uid(774)
        self.db.execute(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'PROJECT_MANAGER','Project Manager')",
            (manager_role,),
        )
        self.db.execute(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            (uid(775), self.founder_pp, manager_role, NOW, self.founder_user),
        )
        self.db.commit()

        result = self.app.query_endpoint.handle(
            QueryRequest("contract.work.list", self.project, {"agreement_id": foreign_agreement}),
            ActorContext(self.founder_user),
        )
        self.assertEqual(result.data["work_items"], [])
        with SQLiteReadOnlySessionFactory(self.path).open() as session:
            repositories = SQLiteDomainRepositoryBundleFactory().for_read(session)
            obligations = repositories.compensation.list_agreement_obligations(
                self.project, foreign_agreement,
            )
        self.assertEqual(obligations, ())

    def test_executor_work_list_isolated_between_multiple_executor_parties(self):
        self.grants[self.founder_user].add(WORK_ITEM_CREATE)
        self.grants[self.executor_user].add(WORK_LOG_RECORD)
        self.grants[self.executor_two_user].add(WORK_LOG_RECORD)
        second_party_id, second_input_id = uid(760), uid(761)
        second_work_item_id = uid(762)
        self.db.execute(
            """INSERT INTO agreement_parties
               (agreement_party_id,project_id,agreement_id,project_participant_id,party_role)
               VALUES(?,?,?,?,'EXECUTOR')""",
            (second_party_id,self.project,self.agreement,self.executor_two_pp),
        )
        rule_id = self.db.execute(
            "SELECT agreement_contribution_rule_id FROM contribution_inputs WHERE contribution_input_id=?",
            (self.inputs[0],),
        ).fetchone()[0]
        self.db.execute(
            """INSERT INTO contribution_inputs
               (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
                contribution_type_id,input_kind,description,occurred_at,submitted_at,
                submitted_by_user_id,status,parameters_json)
               VALUES(?,?,?,?,?,'WORK_RESULT','Second Executor deliverable',NULL,?,?,'SUBMITTED','{}')""",
            (second_input_id,self.project,self.executor_two_pp,rule_id,self.contribution_type,
             NOW,self.executor_two_user),
        )
        self.db.commit()
        first_work_item_id = uid(763)
        for work_item_id, title in (
            (first_work_item_id,"First Executor task"),
            (second_work_item_id,"Second Executor task"),
        ):
            self.founder(WORK_ITEM_CREATE,{
                "agreement_id":self.agreement,"agreement_version_id":self.version,
                "work_item_id":work_item_id,"title":title,"description":title,
            })
        self.executor(WORK_LOG_RECORD,{
            "agreement_id":self.agreement,"work_item_id":first_work_item_id,
            "work_log_id":uid(764),"contribution_input_id":self.inputs[0],
            "started_at":NOW,"ended_at":NOW,"quantity":"1","unit":"ITEM","description":"First Executor work",
        })
        self.call_as(self.executor_two_user,WORK_LOG_RECORD,{
            "agreement_id":self.agreement,"work_item_id":second_work_item_id,
            "work_log_id":uid(765),"contribution_input_id":second_input_id,
            "started_at":NOW,"ended_at":NOW,"quantity":"1","unit":"ITEM","description":"Second Executor work",
        })
        obligation_one, obligation_two = uid(766), uid(767)
        income_event_id = uid(768)
        allocation_one, allocation_two = uid(769), uid(770)
        settlement_one, settlement_two = uid(771), uid(772)
        self.db.executemany(
            """INSERT INTO compensation_obligations
               (obligation_id,project_id,agreement_version_id,executor_participant_id,currency,principal,paid)
               VALUES(?,?,?,?,?,'100.00','0.00')""",
            (
                (obligation_one,self.project,self.version,self.executor_pp,"TST"),
                (obligation_two,self.project,self.version,self.executor_two_pp,"TST"),
            ),
        )
        self.db.execute(
            """INSERT INTO project_income_events
               (income_event_id,project_id,currency,income_amount,eligible_expenses,occurred_at,
                source_reference,created_by_user_id)
               VALUES(?,?,'TST','200.00','0.00',?,'MULTI-EXECUTOR-ISOLATION',?)""",
            (income_event_id,self.project,NOW,self.founder_user),
        )
        self.db.executemany(
            """INSERT INTO repayment_allocations
               (allocation_id,income_event_id,obligation_id,project_id,currency,amount)
               VALUES(?,?,?,?,'TST','10.00')""",
            (
                (allocation_one,income_event_id,obligation_one,self.project),
                (allocation_two,income_event_id,obligation_two,self.project),
            ),
        )
        self.db.executemany(
            """INSERT INTO settlements
               (settlement_id,allocation_id,obligation_id,currency,amount,status)
               VALUES(?,?,?,'TST','10.00','PENDING')""",
            (
                (settlement_one,allocation_one,obligation_one),
                (settlement_two,allocation_two,obligation_two),
            ),
        )
        self.db.commit()
        first_view=self.app.query_endpoint.handle(
            QueryRequest("contract.work.list",self.project,{"agreement_id":self.agreement}),
            ActorContext(self.executor_user),
        )
        second_view=self.app.query_endpoint.handle(
            QueryRequest("contract.work.list",self.project,{"agreement_id":self.agreement}),
            ActorContext(self.executor_two_user),
        )
        self.assertEqual({bytes.fromhex(row["work_item_id"]) for row in first_view.data["work_items"]},
                         {first_work_item_id})
        self.assertEqual({bytes.fromhex(row["work_item_id"]) for row in second_view.data["work_items"]},
                         {second_work_item_id})
        first_comp=self.app.query_endpoint.handle(
            QueryRequest("contract.compensation.summary",self.project,{"agreement_id":self.agreement}),
            ActorContext(self.executor_user),
        )
        second_comp=self.app.query_endpoint.handle(
            QueryRequest("contract.compensation.summary",self.project,{"agreement_id":self.agreement}),
            ActorContext(self.executor_two_user),
        )
        self.assertEqual({bytes.fromhex(row["obligation_id"]) for row in first_comp.data["obligations"]},
                         {obligation_one})
        self.assertEqual({bytes.fromhex(row["obligation_id"]) for row in second_comp.data["obligations"]},
                         {obligation_two})
        first_settlements=self.app.query_endpoint.handle(
            QueryRequest("contract.settlements.list",self.project,{"agreement_id":self.agreement}),
            ActorContext(self.executor_user),
        )
        second_settlements=self.app.query_endpoint.handle(
            QueryRequest("contract.settlements.list",self.project,{"agreement_id":self.agreement}),
            ActorContext(self.executor_two_user),
        )
        self.assertEqual({bytes.fromhex(row["settlement_id"]) for row in first_settlements.data["settlements"]},
                         {settlement_one})
        self.assertEqual({bytes.fromhex(row["settlement_id"]) for row in second_settlements.data["settlements"]},
                         {settlement_two})

    def test_founder_cancels_pending_settlement_and_releases_reservation(self):
        self.grants[self.founder_user].update({
            INCOME_RECORD, REPAYMENT_ALLOCATE, SETTLEMENT_CONFIRM,
        })
        self.grants[self.executor_user].add(SETTLEMENT_CONFIRM)
        self.db.execute(
            """INSERT INTO compensation_obligations
               (obligation_id,project_id,agreement_version_id,executor_participant_id,
                currency,principal,paid,created_at)
               VALUES(?,?,?,?,?,'1000.00','0.00',?)""",
            (self.obligation,self.project,self.version,self.executor_pp,"TST",NOW),
        )
        self.db.commit()

        first_event, first_allocation, settlement = uid(8000), uid(8001), uid(8002)
        self.founder(INCOME_RECORD, {
            "income_event_id": first_event, "currency": "TST",
            "income_amount": "600.00", "eligible_expenses": "100.00",
            "occurred_at": NOW, "source_reference": "CANCEL-RESERVATION-1",
        })
        payload = {
            "agreement_id": self.agreement, "obligation_id": self.obligation,
            "income_event_id": first_event, "allocation_id": first_allocation,
            "settlement_id": settlement,
        }
        self.founder(REPAYMENT_ALLOCATE, payload)

        cancellation = {
            "agreement_id": self.agreement, "settlement_id": settlement,
            "reason": "Reservation withdrawn before payment",
        }
        with self.assertRaises(CommandError) as executor_denied:
            self.executor(SETTLEMENT_CANCEL, cancellation)
        self.assertEqual(executor_denied.exception.code, "FORBIDDEN")

        self.founder(SETTLEMENT_CANCEL, cancellation)
        self.assertEqual(self.db.execute(
            "SELECT status FROM settlements WHERE settlement_id=?", (settlement,),
        ).fetchone()[0], "CANCELLED")
        audit = self.db.execute(
            """SELECT cancelled_by_user_id,cancelled_at,reason
               FROM settlement_cancellations WHERE settlement_id=?""", (settlement,),
        ).fetchone()
        self.assertEqual(audit, (
            self.founder_user, NOW, "Reservation withdrawn before payment",
        ))
        with self.assertRaises(CommandError) as confirmation_denied:
            self.founder(SETTLEMENT_CONFIRM, {
                "agreement_id": self.agreement, "settlement_id": settlement,
            })
        self.assertEqual(confirmation_denied.exception.code, "DOMAIN_INVARIANT")

        second_event, second_allocation, second_settlement = uid(8003), uid(8004), uid(8005)
        self.founder(INCOME_RECORD, {
            "income_event_id": second_event, "currency": "TST",
            "income_amount": "600.00", "eligible_expenses": "100.00",
            "occurred_at": NOW, "source_reference": "CANCEL-RESERVATION-2",
        })
        self.founder(REPAYMENT_ALLOCATE, {
            "agreement_id": self.agreement, "obligation_id": self.obligation,
            "income_event_id": second_event, "allocation_id": second_allocation,
            "settlement_id": second_settlement,
        })
        self.assertEqual(self.db.execute(
            "SELECT amount FROM settlements WHERE settlement_id=?", (second_settlement,),
        ).fetchone()[0], "250.00")
        self.assertEqual(self.db.execute(
            "SELECT action_code FROM audit_events WHERE object_id=? AND action_code=?",
            (settlement, SETTLEMENT_CANCEL),
        ).fetchone()[0], SETTLEMENT_CANCEL)

    def test_full_founder_executor_contract_and_four_repayments(self):
        self.grants[self.founder_user].update({
            WORK_ITEM_CREATE, WORK_ITEM_COMPLETE, WORK_VERIFY, WORK_ACCEPT, WORK_RECOGNIZE,
            REPAYMENT_POLICY_CONFIGURE, OBLIGATION_CREATE, INCOME_RECORD,
            REPAYMENT_ALLOCATE, SETTLEMENT_CONFIRM, AGREEMENT_CLOSE, AGREEMENT_CLOSE,
        })
        self.grants[self.executor_user].update({WORK_LOG_RECORD, SETTLEMENT_CONFIRM})
        work_item_ids = (self.work_item, self.work_item_two)
        for i, work_item_id in enumerate(work_item_ids):
            self.founder(WORK_ITEM_CREATE, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
                "work_item_id": work_item_id, "title": f"Deliverable {i + 1}",
                "description": f"Separate accepted work item {i + 1}",
            })
        for i, input_id in enumerate(self.inputs):
            self.executor(WORK_LOG_RECORD, {
                "agreement_id": self.agreement, "work_item_id": work_item_ids[i],
                "work_log_id": uid(50+i), "contribution_input_id": input_id,
                "started_at": NOW, "ended_at": NOW, "quantity": "1.00",
                "unit": "DELIVERABLE", "description": f"Work product {i+1}",
            })
            self.founder(WORK_VERIFY, {
                "agreement_id": self.agreement, "contribution_input_id": input_id,
                "comment": "Verified against the agreed deliverable",
            })
            self.founder(WORK_ACCEPT, {
                "agreement_id": self.agreement, "contribution_input_id": input_id,
                "comment": "Accepted",
            })
        self.founder(WORK_RECOGNIZE, {
            "agreement_id": self.agreement,
            "sources": [
                {"contribution_input_id": input_id, "source_role": "DELIVERABLE"}
                for input_id in self.inputs
            ],
        })
        for work_item_id in work_item_ids:
            self.founder(WORK_ITEM_COMPLETE, {
                "agreement_id": self.agreement, "work_item_id": work_item_id,
            })
        self.founder(OBLIGATION_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "obligation_id": self.obligation, "executor_participant_id": self.executor_pp,
            "principal": "1000.00",
            "source_contribution_input_ids": list(self.inputs),
        })
        for i in range(4):
            event_id, allocation_id, settlement_id = uid(70+i), uid(80+i), uid(90+i)
            self.founder(INCOME_RECORD, {
                "income_event_id": event_id, "currency": "TST",
                "income_amount": "600.00", "eligible_expenses": "100.00",
                "occurred_at": NOW, "source_reference": f"PROJECT-INCOME-{i+1}",
            })
            self.founder(REPAYMENT_ALLOCATE, {
                "agreement_id": self.agreement, "obligation_id": self.obligation,
                "income_event_id": event_id, "allocation_id": allocation_id,
                "settlement_id": settlement_id,
            })
            self.founder(SETTLEMENT_CONFIRM, {
                "agreement_id": self.agreement, "settlement_id": settlement_id,
            })
            self.assertEqual(self.db.execute(
                "SELECT paid FROM compensation_obligations WHERE obligation_id=?",
                (self.obligation,),
            ).fetchone()[0], str(DecimalExpected(i * 250)))
            self.executor(SETTLEMENT_CONFIRM, {
                "agreement_id": self.agreement, "settlement_id": settlement_id,
            })
            self.assertEqual(self.db.execute(
                "SELECT paid FROM compensation_obligations WHERE obligation_id=?",
                (self.obligation,),
            ).fetchone()[0], DecimalExpected((i + 1) * 250))
        obligation = self.db.execute(
            "SELECT principal,paid FROM compensation_obligations WHERE obligation_id=?",
            (self.obligation,),
        ).fetchone()
        self.assertEqual(obligation, ("1000.00", "1000.00"))
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM settlements WHERE status='PAID' AND obligation_id=?",
            (self.obligation,),
        ).fetchone()[0], 4)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM settlement_confirmations",
        ).fetchone()[0], 8)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM acceptances WHERE decision='ACCEPTED' AND record_status='CURRENT'",
        ).fetchone()[0], 2)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM work_logs WHERE project_id=?",
            (self.project,),
        ).fetchone()[0], 2)
        successful_audits = self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE result='SUCCESS'",
        ).fetchone()[0]
        self.assertGreaterEqual(successful_audits, 37)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE action_code=?",
            (PROJECT_REPAYMENT_POLICY_CONFIGURE,),
        ).fetchone()[0], 1)
        agreement_summary = self.app.query_endpoint.handle(
            QueryRequest("contract.agreement.summary", self.project, {"agreement_id": self.agreement}),
            ActorContext(self.founder_user),
        )
        self.assertEqual(agreement_summary.data["status"], "ACTIVE")
        self.assertEqual(agreement_summary.data["version_status"], "PUBLISHED")
        work_list = self.app.query_endpoint.handle(
            QueryRequest("contract.work.list", self.project, {"agreement_id": self.agreement}),
            ActorContext(self.executor_user),
        )
        self.assertEqual(len(work_list.data["work_items"]), 2)
        self.assertEqual(
            [item["work_log_count"] for item in work_list.data["work_items"]],
            [1, 1],
        )
        compensation = self.app.query_endpoint.handle(
            QueryRequest("contract.compensation.summary", self.project, {"agreement_id": self.agreement}),
            ActorContext(self.founder_user),
        )
        self.assertEqual(compensation.data["totals"], [
            {"currency": "TST", "principal": "1000.00", "paid": "1000.00", "outstanding": "0.00"}
        ])
        settlements = self.app.query_endpoint.handle(
            QueryRequest("contract.settlements.list", self.project, {"agreement_id": self.agreement}),
            ActorContext(self.executor_user),
        )
        self.assertEqual(len(settlements.data["settlements"]), 4)
        self.assertTrue(all(item["founder_confirmed"] and item["executor_confirmed"]
                            for item in settlements.data["settlements"]))
        self.assertTrue(all(item["status"] == "COMPLETED"
                            for item in work_list.data["work_items"]))
        self.founder(AGREEMENT_CLOSE, {"agreement_id": self.agreement})
        closed = self.app.query_endpoint.handle(
            QueryRequest("contract.agreement.summary", self.project, {"agreement_id": self.agreement}),
            ActorContext(self.founder_user),
        )
        self.assertEqual(closed.data["status"], "CLOSED")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM audit_events WHERE result='SUCCESS'",
        ).fetchone()[0], 38)

    def test_project_manager_and_observer_receive_only_approved_query_surfaces(self):
        users = ((uid(700), uid(701), "PROJECT_MANAGER"),
                 (uid(702), uid(703), "OBSERVER"))
        for user_id, participant_id, role_code in users:
            self.db.execute(
                "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
                (user_id, NOW),
            )
            self.db.execute(
                """INSERT INTO project_participants
                   (project_participant_id,project_id,user_id,status,joined_at,left_at)
                   VALUES(?,?,?,'ACTIVE',?,NULL)""",
                (participant_id, self.project, user_id, NOW),
            )
            role_id = uid(710 if role_code == "PROJECT_MANAGER" else 712)
            assignment_id = uid(711 if role_code == "PROJECT_MANAGER" else 713)
            self.db.execute(
                "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
                (role_id, role_code, role_code.replace("_", " ").title()),
            )
            self.db.execute(
                """INSERT INTO project_role_assignments
                   (role_assignment_id,project_participant_id,project_role_id,
                    valid_from,valid_to,assigned_by_user_id)
                   VALUES(?,?,?,?,NULL,?)""",
                (assignment_id, participant_id, role_id, "2026-01-01T00:00:00.000000Z",
                 self.founder_user),
            )
        self.db.commit()

        manager = ActorContext(uid(700))
        observer = ActorContext(uid(702))
        summary = QueryRequest("contract.agreement.summary", self.project,
                               {"agreement_id": self.agreement})
        work = QueryRequest("contract.work.list", self.project,
                            {"agreement_id": self.agreement})
        finance = QueryRequest("contract.compensation.summary", self.project,
                               {"agreement_id": self.agreement})

        self.assertEqual(self.app.query_endpoint.handle(summary, manager).data["status"], "ACTIVE")
        self.assertEqual(len(self.app.query_endpoint.handle(work, manager).data["work_items"]), 0)
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(finance, manager)

        self.assertEqual(self.app.query_endpoint.handle(summary, observer).data["status"], "ACTIVE")
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(work, observer)

        manager_user = uid(700)
        self.grants[manager_user] = {
            AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, WORK_ITEM_CREATE, WORK_ITEM_COMPLETE,
            INCOME_RECORD,
        }
        pm_agreement, pm_version = uid(714), uid(715)
        self.call_as(manager_user, AGREEMENT_CREATE, {
            "agreement_id": pm_agreement, "agreement_type": "SERVICE",
        })
        self.call_as(manager_user, "agreement.party.add", {
            "agreement_id": pm_agreement, "agreement_party_id": uid(716),
            "project_participant_id": self.executor_pp, "party_role": "EXECUTOR",
        })
        with self.assertRaises(CommandError):
            self.call_as(manager_user, "agreement.party.add", {
                "agreement_id": pm_agreement, "agreement_party_id": uid(717),
                "project_participant_id": uid(701), "party_role": "FOUNDER",
            })
        with self.assertRaises(CommandError):
            self.call_as(manager_user, "agreement.party.add", {
                "agreement_id": pm_agreement, "agreement_party_id": uid(720),
                "project_participant_id": uid(701), "party_role": "EXECUTOR",
            })
        self.call_as(manager_user, "agreement.version.create_draft", {
            "agreement_id": pm_agreement, "agreement_version_id": pm_version,
            "valid_from": "2026-12-20", "valid_to": None,
            "raw_agreed_text": "PM-created draft for Founder review.",
            "parameterized_agreed_text": "Draft only; no economic authority.",
            "change_reason": None,
        })
        founder_party = uid(718)
        self.founder("agreement.party.add", {
            "agreement_id": pm_agreement, "agreement_party_id": founder_party,
            "project_participant_id": self.founder_pp, "party_role": "FOUNDER",
        })
        with self.assertRaises(CommandError):
            self.call_as(manager_user, "agreement.party.remove", {
                "agreement_id": pm_agreement, "agreement_party_id": founder_party,
            })

        pm_work_item = uid(719)
        self.call_as(manager_user, WORK_ITEM_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "work_item_id": pm_work_item, "title": "PM-managed task",
            "description": "Operational task created without Founder party impersonation.",
        })
        with self.assertRaises(CommandError):
            self.call_as(manager_user, WORK_ITEM_COMPLETE, {
                "agreement_id": self.agreement, "work_item_id": pm_work_item,
            })
        with self.assertRaises(CommandError) as income_denial:
            self.call_as(manager_user, INCOME_RECORD, {
                "income_event_id": uid(721), "currency": "TST",
                "income_amount": "100.00", "eligible_expenses": "0.00",
                "occurred_at": NOW, "source_reference": "PM must not register income",
            })
        self.assertEqual(income_denial.exception.code, "FORBIDDEN")
        denied_economic_commands = (
            WORK_LOG_RECORD, WORK_VERIFY, WORK_ACCEPT, WORK_RECOGNIZE,
            OBLIGATION_CREATE, REPAYMENT_ALLOCATE, SETTLEMENT_CONFIRM, SETTLEMENT_CANCEL,
            AGREEMENT_CONFIRM, AGREEMENT_PROPOSE, AGREEMENT_PUBLISH, REPAYMENT_POLICY_CONFIGURE,
            PROJECT_REPAYMENT_POLICY_CONFIGURE, AGREEMENT_CLOSE, REVIEWER_ASSIGN, REVIEWER_REVOKE,
            CONSULTANT_ASSIGN, CONSULTANT_REVOKE,
        )
        for command_name in denied_economic_commands:
            with self.subTest(project_manager_command=command_name):
                payload = (
                    {"agreement_id": self.agreement, "agreement_version_id": self.version}
                    if command_name == AGREEMENT_PROPOSE else {}
                )
                with self.assertRaises(CommandError) as denied:
                    self.call_as(manager_user, command_name, payload)
                self.assertEqual(denied.exception.code, "FORBIDDEN")
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(finance, observer)

    def test_reviewer_assignment_is_object_scoped_revocable_and_audited(self):
        reviewer_user, reviewer_pp = uid(720), uid(721)
        reviewer_role, reviewer_role_assignment = uid(722), uid(723)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
                        (reviewer_user,NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,'ACTIVE',?,NULL)""",(reviewer_pp,self.project,reviewer_user,NOW))
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'REVIEWER','Reviewer')",
                        (reviewer_role,))
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
            VALUES(?,?,?,?,NULL,?)""",
            (reviewer_role_assignment,reviewer_pp,reviewer_role,NOW,self.founder_user))
        other_project=uid(726)
        foreign_reviewer_pp=uid(727)
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
                        (other_project,self.workspace,"Foreign reviewer project",NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,'ACTIVE',?,NULL)""",(foreign_reviewer_pp,other_project,reviewer_user,NOW))
        self.db.commit()

        self.grants[self.founder_user].update({WORK_ITEM_CREATE,REVIEWER_ASSIGN,REVIEWER_REVOKE})
        self.grants[self.executor_user].add(WORK_LOG_RECORD)
        self.grants[reviewer_user] = {WORK_VERIFY,WORK_ACCEPT}
        self.founder(WORK_ITEM_CREATE, {
            "agreement_id":self.agreement,"agreement_version_id":self.version,
            "work_item_id":self.work_item,"title":"Reviewable deliverable","description":"Scoped review",
        })
        self.executor(WORK_LOG_RECORD, {
            "agreement_id":self.agreement,"work_item_id":self.work_item,
            "work_log_id":uid(724),"contribution_input_id":self.inputs[0],
            "started_at":NOW,"ended_at":NOW,"quantity":"1","unit":"ITEM","description":"First item",
        })
        with self.assertRaises(CommandError):
            self.call_as(reviewer_user,WORK_VERIFY,{
                "agreement_id":self.agreement,"contribution_input_id":self.inputs[0],"comment":"Before assignment",
            })
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.list",self.project,{"agreement_id":self.agreement}),
                ActorContext(reviewer_user),
            )
        with self.assertRaises(CommandError):
            self.founder(REVIEWER_ASSIGN,{
                "agreement_id":self.agreement,"contribution_input_id":self.inputs[0],
                "reviewer_project_participant_id":foreign_reviewer_pp,"reason":"Cross-project attempt",
            })
        assignment_id=uid(725)
        result=self.founder(REVIEWER_ASSIGN,{
            "agreement_id":self.agreement,"contribution_input_id":self.inputs[0],
            "reviewer_project_participant_id":reviewer_pp,"reason":"Independent deliverable review",
        })
        assignment_id=result.object_id
        visible=self.app.query_endpoint.handle(
            QueryRequest("contract.work.list",self.project,{"agreement_id":self.agreement}),
            ActorContext(reviewer_user),
        )
        self.assertEqual(len(visible.data["review_materials"]),1)
        self.assertEqual(visible.data["review_materials"][0]["contribution_input_id"],self.inputs[0].hex())
        self.assertEqual(visible.data["review_materials"][0]["work_log"]["description"],"First item")
        with self.assertRaises(CommandError):
            self.call_as(reviewer_user,WORK_VERIFY,{
                "agreement_id":self.agreement,"contribution_input_id":self.inputs[1],"comment":"Wrong assigned object",
            })
        self.call_as(reviewer_user,WORK_VERIFY,{
            "agreement_id":self.agreement,"contribution_input_id":self.inputs[0],"comment":"Verified by assigned Reviewer",
        })
        with self.assertRaises(CommandError):
            self.call_as(reviewer_user,WORK_ACCEPT,{
                "agreement_id":self.agreement,"contribution_input_id":self.inputs[0],"comment":"Reviewer cannot accept",
            })
        self.founder(REVIEWER_REVOKE,{
            "agreement_id":self.agreement,"assignment_id":assignment_id,"reason":"Review completed",
        })
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.list",self.project,{"agreement_id":self.agreement}),
                ActorContext(reviewer_user),
            )
        with self.assertRaises(CommandError):
            self.call_as(reviewer_user,WORK_VERIFY,{
                "agreement_id":self.agreement,"contribution_input_id":self.inputs[1],"comment":"Unassigned item",
            })
        self.assertEqual(self.db.execute(
            "SELECT revoked_at,revocation_reason FROM contract_work_reviewer_assignments WHERE contract_work_reviewer_assignment_id=?",
            (assignment_id,),
        ).fetchone()[1],"Review completed")

    def test_reviewer_read_fails_closed_on_corrupt_cross_project_agreement_links(self):
        reviewer_user, reviewer_pp = uid(760), uid(761)
        reviewer_role, reviewer_role_assignment = uid(762), uid(763)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
                        (reviewer_user,NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,'ACTIVE',?,NULL)""",(reviewer_pp,self.project,reviewer_user,NOW))
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'REVIEWER','Reviewer')",
                        (reviewer_role,))
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
            VALUES(?,?,?,?,NULL,?)""",
            (reviewer_role_assignment,reviewer_pp,reviewer_role,NOW,self.founder_user))
        self.db.commit()

        self.grants[self.founder_user].update({WORK_ITEM_CREATE,REVIEWER_ASSIGN})
        self.grants[self.executor_user].add(WORK_LOG_RECORD)
        self.founder(WORK_ITEM_CREATE, {
            "agreement_id":self.agreement,"agreement_version_id":self.version,
            "work_item_id":self.work_item,"title":"Isolation fixture","description":"Reviewer boundary",
        })
        self.executor(WORK_LOG_RECORD, {
            "agreement_id":self.agreement,"work_item_id":self.work_item,
            "work_log_id":uid(764),"contribution_input_id":self.inputs[0],
            "started_at":NOW,"ended_at":NOW,"quantity":"1","unit":"ITEM","description":"Private work",
        })
        assigned=self.founder(REVIEWER_ASSIGN,{
            "agreement_id":self.agreement,"contribution_input_id":self.inputs[0],
            "reviewer_project_participant_id":reviewer_pp,"reason":"Isolation fixture",
        })
        foreign_project,foreign_agreement,foreign_version=uid(765),uid(766),uid(767)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Foreign Agreement Project",NOW),
        )
        self.db.execute(
            """INSERT INTO agreements
               (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
               VALUES(?,?, 'SERVICE','ACTIVE',?,?)""",
            (foreign_agreement,foreign_project,NOW,self.founder_user),
        )
        self.db.execute(
            """INSERT INTO agreement_versions
               (agreement_version_id,agreement_id,version_no,status,valid_from,
                raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
               VALUES(?,?,1,'PUBLISHED','2026-12-20','foreign','{}',?,?)""",
            (foreign_version,foreign_agreement,NOW,self.founder_user),
        )
        self.db.commit()
        # Simulate already-persisted corruption beyond the normal composite FKs.
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            "UPDATE work_item_agreements SET agreement_version_id=? WHERE work_item_id=?",
            (foreign_version,self.work_item),
        )
        self.db.execute(
            "UPDATE contract_work_reviewer_assignments SET agreement_id=? WHERE contract_work_reviewer_assignment_id=?",
            (foreign_agreement,assigned.object_id),
        )
        self.db.commit()
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.list",self.project,{"agreement_id":foreign_agreement}),
                ActorContext(reviewer_user),
            )

    def test_obligation_creation_rejects_accepted_review_with_foreign_actor(self):
        self.grants[self.founder_user].update({
            WORK_ITEM_CREATE, WORK_ITEM_COMPLETE, WORK_VERIFY, WORK_ACCEPT,
            WORK_RECOGNIZE, OBLIGATION_CREATE,
        })
        self.grants[self.executor_user].add(WORK_LOG_RECORD)
        self.founder(WORK_ITEM_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "work_item_id": self.work_item, "title": "Review provenance",
            "description": "Compensation source isolation",
        })
        self.executor(WORK_LOG_RECORD, {
            "agreement_id": self.agreement, "work_item_id": self.work_item,
            "work_log_id": uid(768), "contribution_input_id": self.inputs[0],
            "started_at": NOW, "ended_at": NOW, "quantity": "1.00",
            "unit": "DELIVERABLE", "description": "Accepted deliverable",
        })
        self.founder(WORK_VERIFY, {
            "agreement_id": self.agreement, "contribution_input_id": self.inputs[0],
            "comment": "Verified",
        })
        self.founder(WORK_ACCEPT, {
            "agreement_id": self.agreement, "contribution_input_id": self.inputs[0],
            "comment": "Accepted",
        })
        self.founder(WORK_RECOGNIZE, {
            "agreement_id": self.agreement,
            "sources": [{"contribution_input_id": self.inputs[0], "source_role": "DELIVERABLE"}],
        })
        self.founder(WORK_ITEM_COMPLETE, {
            "agreement_id": self.agreement, "work_item_id": self.work_item,
        })

        foreign_project, foreign_participant = uid(769), uid(770)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Foreign Review Project",NOW),
        )
        self.db.execute(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            (foreign_participant,foreign_project,self.founder_user,NOW),
        )
        # Deliberately bypass the production immutability trigger only inside
        # this corruption fixture; production schema and runtime triggers remain intact.
        self.db.execute("DROP TRIGGER trg_acceptances_status_only")
        self.db.execute(
            "UPDATE acceptances SET decided_by_participant_id=? WHERE contribution_input_id=?",
            (foreign_participant,self.inputs[0]),
        )
        self.db.commit()

        with self.assertRaises(CommandError):
            self.founder(OBLIGATION_CREATE, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
                "obligation_id": uid(771), "executor_participant_id": self.executor_pp,
                "principal": "1000.00",
            "source_contribution_input_ids": [self.inputs[0]],
            })
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM compensation_obligations WHERE project_id=?", (self.project,),
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM obligation_sources",
        ).fetchone()[0], 0)

        # A locally stored active Contribution is not sufficient if its
        # participant provenance no longer matches the source Input.
        self.db.execute(
            "UPDATE acceptances SET decided_by_participant_id=?,decided_by_user_id=? WHERE contribution_input_id=?",
            (self.founder_pp,self.founder_user,self.inputs[0]),
        )
        self.db.execute("DROP TRIGGER trg_contributions_status_only")
        self.db.execute(
            """UPDATE contributions SET project_participant_id=?
               WHERE contribution_id=(SELECT contribution_id FROM contribution_sources
                 WHERE contribution_input_id=? LIMIT 1)""",
            (self.executor_two_pp,self.inputs[0]),
        )
        self.db.commit()
        with self.assertRaises(CommandError):
            self.founder(OBLIGATION_CREATE, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
                "obligation_id": uid(772), "executor_participant_id": self.executor_pp,
                "principal": "1000.00",
            "source_contribution_input_ids": [self.inputs[0]],
            })
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM compensation_obligations WHERE project_id=?", (self.project,),
        ).fetchone()[0], 0)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM obligation_sources").fetchone()[0],0)

        # WorkLog actor provenance must also match the source Input owner.
        self.db.execute(
            "UPDATE contributions SET project_participant_id=? WHERE contribution_id=(SELECT contribution_id FROM contribution_sources WHERE contribution_input_id=? LIMIT 1)",
            (self.executor_pp,self.inputs[0]),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            "UPDATE work_logs SET project_participant_id=? WHERE contribution_input_id=?",
            (self.executor_two_pp,self.inputs[0]),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.assertRaises(CommandError):
            self.founder(OBLIGATION_CREATE, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
                "obligation_id": uid(773), "executor_participant_id": self.executor_pp,
                "principal": "1000.00",
            "source_contribution_input_ids": [self.inputs[0]],
            })
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM compensation_obligations WHERE project_id=?", (self.project,),
        ).fetchone()[0], 0)

    def test_consultant_has_no_implicit_work_or_economic_access(self):
        user_id, participant_id = uid(730), uid(731)
        role_id, assignment_id = uid(732), uid(733)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",(user_id,NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,'ACTIVE',?,NULL)""",(participant_id,self.project,user_id,NOW))
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'CONSULTANT','Consultant')",
                        (role_id,))
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
            VALUES(?,?,?,?,NULL,?)""",
            (assignment_id,participant_id,role_id,"2026-01-01T00:00:00.000000Z",self.founder_user))
        self.db.commit()
        actor=ActorContext(user_id)
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.list",self.project,{"agreement_id":self.agreement}),actor,
            )
        for name,filters in (
            ("contract.compensation.summary",{"agreement_id":self.agreement}),
            ("contract.settlements.list",{"agreement_id":self.agreement}),
            ("contract.work.consult",{"agreement_id":self.agreement,"work_item_id":self.work_item,"assignment_id":uid(734)}),
        ):
            with self.assertRaises(CommandError):
                self.app.query_endpoint.handle(QueryRequest(name,self.project,filters),actor)

    def test_consultant_assignment_is_exact_expiring_and_revocable(self):
        consultant_user, consultant_pp = uid(740), uid(741)
        role_id, role_assignment_id = uid(742), uid(743)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
                        (consultant_user,NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,'ACTIVE',?,NULL)""",(consultant_pp,self.project,consultant_user,NOW))
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,'CONSULTANT','Consultant')",
                        (role_id,))
        self.db.execute("""INSERT INTO project_role_assignments
            (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
            VALUES(?,?,?,?,NULL,?)""",
            (role_assignment_id,consultant_pp,role_id,NOW,self.founder_user))
        self.db.commit()
        self.grants[self.founder_user].update({CONSULTANT_ASSIGN,CONSULTANT_REVOKE,WORK_ITEM_CREATE})
        self.founder(WORK_ITEM_CREATE,{
            "agreement_id":self.agreement,"agreement_version_id":self.version,
            "work_item_id":self.work_item,"title":"Consultant review item","description":"One assigned item",
        })
        other_work_item=uid(750)
        self.founder(WORK_ITEM_CREATE,{
            "agreement_id":self.agreement,"agreement_version_id":self.version,
            "work_item_id":other_work_item,"title":"Unassigned item","description":"Outside Consultant scope",
        })
        result=self.founder(CONSULTANT_ASSIGN,{
            "agreement_id":self.agreement,"work_item_id":self.work_item,
            "consultant_project_participant_id":consultant_pp,
            "valid_until":"2026-12-22T12:00:00.000000Z","reason":"Review one deliverable",
        })
        assignment_id=result.object_id
        visible=self.app.query_endpoint.handle(
            QueryRequest("contract.work.consult",self.project,{
                "agreement_id":self.agreement,"work_item_id":self.work_item,"assignment_id":assignment_id,
            }),ActorContext(consultant_user),
        )
        self.assertEqual(visible.data["work_item"]["work_item_id"],self.work_item.hex())
        with self.assertRaises(CommandError):
            self.founder(CONSULTANT_ASSIGN,{
                "agreement_id":self.agreement,"work_item_id":self.work_item,
                "consultant_project_participant_id":consultant_pp,
                "valid_until":"2026-12-23T12:00:00.000000Z","reason":"Duplicate active assignment",
            })
        self.db.execute(
            "UPDATE contract_work_consultant_assignments SET assigned_at=?,valid_until=? WHERE assignment_id=?",
            ("2026-12-18T12:00:00.000000Z","2026-12-19T12:00:00.000000Z",assignment_id),
        )
        self.db.commit()
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.consult",self.project,{
                    "agreement_id":self.agreement,"work_item_id":self.work_item,"assignment_id":assignment_id,
                }),ActorContext(consultant_user),
            )
        replacement=self.founder(CONSULTANT_ASSIGN,{
            "agreement_id":self.agreement,"work_item_id":self.work_item,
            "consultant_project_participant_id":consultant_pp,
            "valid_until":"2026-12-23T12:00:00.000000Z","reason":"Renew after expiry",
        }).object_id
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.consult",self.project,{
                    "agreement_id":self.agreement,"work_item_id":self.work_item,"assignment_id":assignment_id,
                }),ActorContext(consultant_user),
            )
        replacement_visible=self.app.query_endpoint.handle(
            QueryRequest("contract.work.consult",self.project,{
                "agreement_id":self.agreement,"work_item_id":self.work_item,"assignment_id":replacement,
            }),ActorContext(consultant_user),
        )
        self.assertEqual(replacement_visible.data["work_item"]["work_item_id"],self.work_item.hex())
        foreign_project, foreign_participant = uid(751), uid(752)
        self.db.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,'ACTIVE',?)",
            (foreign_project,self.workspace,"Consultant foreign participant",NOW),
        )
        self.db.execute(
            "INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at,left_at) VALUES(?,?,?,'ACTIVE',?,NULL)",
            (foreign_participant,foreign_project,self.executor_user,NOW),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=OFF")
        self.db.execute(
            """INSERT INTO work_logs
               (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
                created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'ACTIVE')""",
            (uid(753),self.project,self.work_item,foreign_participant,self.inputs[0],
             self.executor_user,NOW,NOW,"1.00","DELIVERABLE","foreign consultant log",NOW),
        )
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys=ON")
        with self.assertRaises(CommandError) as consult_failure:
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.consult",self.project,{
                    "agreement_id":self.agreement,"work_item_id":self.work_item,"assignment_id":replacement,
                }),ActorContext(consultant_user),
            )
        self.assertEqual(consult_failure.exception.code,"DOMAIN_INVARIANT")
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.consult",self.project,{
                    "agreement_id":self.agreement,"work_item_id":other_work_item,"assignment_id":replacement,
                }),ActorContext(consultant_user),
            )
        for query_name,filters in (
            ("contract.work.list",{"agreement_id":self.agreement}),
            ("contract.compensation.summary",{"agreement_id":self.agreement}),
            ("contract.settlements.list",{"agreement_id":self.agreement}),
        ):
            with self.assertRaises(CommandError):
                self.app.query_endpoint.handle(QueryRequest(query_name,self.project,filters),ActorContext(consultant_user))
        self.founder(CONSULTANT_REVOKE,{
            "agreement_id":self.agreement,"assignment_id":replacement,"reason":"Review complete",
        })
        audit_rows=self.db.execute(
            """SELECT action_code,object_id,result FROM audit_events
               WHERE object_id IN (?,?) ORDER BY occurred_at,action_code""",
            (assignment_id,replacement),
        ).fetchall()
        self.assertEqual({row[0] for row in audit_rows},{CONSULTANT_ASSIGN,CONSULTANT_REVOKE})
        self.assertTrue(all(row[2]=="SUCCESS" for row in audit_rows))
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.work.consult",self.project,{
                    "agreement_id":self.agreement,"work_item_id":self.work_item,"assignment_id":replacement,
                }),ActorContext(consultant_user),
            )

    def test_party_role_cannot_be_smuggled_and_non_party_is_denied(self):
        with self.assertRaises(CommandError):
            self.executor(AGREEMENT_CONFIRM, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
                "party_role": "FOUNDER",
            })
        outsider = uid(500)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)", (outsider, NOW))
        self.db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,'ACTIVE',?,NULL)""", (uid(501), self.project, outsider, NOW))
        self.db.commit()
        with self.assertRaises(CommandError):
            self.call_as(outsider, AGREEMENT_CONFIRM, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
            })
        with self.assertRaises(CommandError):
            self.app.query_endpoint.handle(
                QueryRequest("contract.compensation.summary", self.project, {"agreement_id": self.agreement}),
                ActorContext(outsider),
            )

    def test_executor_cannot_publish_or_create_obligation_and_founder_cannot_log_work(self):
        self.grants[self.founder_user].update({WORK_ITEM_CREATE, WORK_LOG_RECORD, OBLIGATION_CREATE})
        self.grants[self.executor_user].update({WORK_ITEM_CREATE, WORK_LOG_RECORD, OBLIGATION_CREATE})
        with self.assertRaises(CommandError):
            self.executor(AGREEMENT_PUBLISH, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
            })
        with self.assertRaises(CommandError):
            self.founder(WORK_LOG_RECORD, {
                "agreement_id": self.agreement, "work_item_id": uid(32),
                "work_log_id": uid(600), "contribution_input_id": self.inputs[0],
                "started_at": NOW, "ended_at": NOW, "quantity": None,
                "unit": None, "description": None,
            })


def DecimalExpected(value):
    return f"{value:.2f}"


    def test_c6_amended_version_rules_gate_new_work_registration(self):
        self.grants[self.founder_user].add(AGREEMENT_RULE_CREATE)
        self.grants[self.founder_user].add(WORK_ITEM_CREATE)
        amended = uid(7600)
        self.founder("agreement.version.create_draft", {
            "agreement_id": self.agreement, "agreement_version_id": amended,
            "valid_from": "2026-12-21", "valid_to": None,
            "raw_agreed_text": "Amended scope with a new work rule.",
            "parameterized_agreed_text": "Principal=1200 TST; new rule applies to new work.",
            "change_reason": "Add amended deliverable.",
        })
        self.founder(REPAYMENT_POLICY_CONFIGURE, {
            "agreement_id": self.agreement, "agreement_version_id": amended,
            "currency": "TST", "principal": "1200.00",
        })
        with self.assertRaises(CommandError) as incomplete_confirmation:
            self.founder(AGREEMENT_CONFIRM, {
                "agreement_id": self.agreement, "agreement_version_id": amended,
            })
        self.assertEqual(incomplete_confirmation.exception.code, "DOMAIN_INVARIANT")
        with self.assertRaises(CommandError) as incomplete_publication:
            self.founder(AGREEMENT_PUBLISH, {
                "agreement_id": self.agreement, "agreement_version_id": amended,
            })
        self.assertEqual(incomplete_publication.exception.code, "DOMAIN_INVARIANT")
        self.founder(AGREEMENT_RULE_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": amended,
            "agreement_contribution_rule_id": uid(7601),
            "contribution_type_id": self.contribution_type,
            "method_version_id": None, "measurement_required": False,
            "acceptance_required": True, "valuation_required": False,
            "shared_result_allocation_required": False,
            "allocation_unit_or_currency": None, "allocation_value_role": None,
            "full_allocation_required": False, "rule_parameters": {},
        })
        self.founder(AGREEMENT_PROPOSE, {
            "agreement_id": self.agreement, "agreement_version_id": amended,
        })
        self.founder(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": amended,
        })
        self.executor(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": amended,
        })
        self.founder(AGREEMENT_PUBLISH, {
            "agreement_id": self.agreement, "agreement_version_id": amended,
        })
        with self.assertRaises(CommandError) as superseded_version:
            self.founder(WORK_ITEM_CREATE, {
                "agreement_id": self.agreement, "agreement_version_id": self.version,
                "work_item_id": uid(7602), "title": "Stale-version work",
                "description": None,
            })
        self.assertEqual(superseded_version.exception.code, "DOMAIN_INVARIANT")
        work_id = uid(7603)
        self.founder(WORK_ITEM_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": amended,
            "work_item_id": work_id, "title": "Amended-version work",
            "description": None,
        })
        self.assertEqual(self.db.execute(
            "SELECT agreement_version_id FROM work_item_agreements WHERE work_item_id=?",
            (work_id,),
        ).fetchone(), (amended,))


if __name__ == "__main__":
    unittest.main(verbosity=2)

class OnboardingAgreementLifecycleE2ETests(unittest.TestCase):

    def test_c8_withdrawal_recovery_runs_through_command_endpoint(self):
        self._grant_onboarding()
        self.grants[self.founder_user].add(AGREEMENT_RULE_CREATE)
        self.founder(AGREEMENT_CREATE, {
            "agreement_id": self.agreement, "agreement_type": "SERVICE",
        })
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(7610),
            "project_participant_id": self.founder_pp, "party_role": "FOUNDER",
        })
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(7611),
            "project_participant_id": self.executor_pp, "party_role": "EXECUTOR",
        })
        def prepare_version(version_id, principal, currency="TST", rule_id=7612):
            self.founder("agreement.version.create_draft", {
                "agreement_id": self.agreement, "agreement_version_id": version_id,
                "valid_from": "2026-12-20", "valid_to": None,
                "raw_agreed_text": f"Version principal {principal}.",
                "parameterized_agreed_text": f"Principal={principal} {currency}.",
                "change_reason": "Recovery regression.",
            })
            self.founder(REPAYMENT_POLICY_CONFIGURE, {
                "agreement_id": self.agreement, "agreement_version_id": version_id,
                "currency": currency, "principal": principal,
            })
            self.founder(AGREEMENT_RULE_CREATE, {
                "agreement_id": self.agreement, "agreement_version_id": version_id,
                "agreement_contribution_rule_id": uid(rule_id),
                "contribution_type_id": self.contribution_type,
                "method_version_id": None, "measurement_required": False,
                "acceptance_required": True, "valuation_required": False,
                "shared_result_allocation_required": False,
                "allocation_unit_or_currency": None, "allocation_value_role": None,
                "full_allocation_required": False, "rule_parameters": {},
            })
        first, rejected, successor = uid(7613), uid(7614), uid(7615)
        prepare_version(first, "1000.00", rule_id=7616)
        for actor in (self.founder, self.executor):
            actor(AGREEMENT_CONFIRM, {"agreement_id": self.agreement, "agreement_version_id": first})
        self.founder(AGREEMENT_PUBLISH, {"agreement_id": self.agreement, "agreement_version_id": first})
        self.founder("agreement.version.create_draft", {
            "agreement_id": self.agreement, "agreement_version_id": rejected,
            "valid_from": "2026-12-21", "valid_to": None,
            "raw_agreed_text": "Rejected currency amendment.",
            "parameterized_agreed_text": "Principal=1100.00 USD.",
            "change_reason": "Intentionally rejected currency change.",
        })
        self.founder(REPAYMENT_POLICY_CONFIGURE, {
            "agreement_id": self.agreement, "agreement_version_id": rejected,
            "currency": "TST", "principal": "1100.00",
        })
        self.founder(AGREEMENT_RULE_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": rejected,
            "agreement_contribution_rule_id": uid(7617),
            "contribution_type_id": self.contribution_type,
            "method_version_id": None, "measurement_required": False,
            "acceptance_required": True, "valuation_required": False,
            "shared_result_allocation_required": False,
            "allocation_unit_or_currency": None, "allocation_value_role": None,
            "full_allocation_required": False, "rule_parameters": {},
        })
        with self.assertRaises(CommandError) as invalid_currency:
            self.founder(REPAYMENT_POLICY_CONFIGURE, {
                "agreement_id": self.agreement, "agreement_version_id": rejected,
                "currency": "USD", "principal": "1100.00",
            })
        self.assertEqual(invalid_currency.exception.code, "DOMAIN_INVARIANT")
        self.founder(AGREEMENT_PROPOSE, {
            "agreement_id": self.agreement, "agreement_version_id": rejected,
        })
        for actor in (self.founder, self.executor):
            actor(AGREEMENT_CONFIRM, {"agreement_id": self.agreement, "agreement_version_id": rejected})
        confirmations_before = self.db.execute(
            "SELECT COUNT(*) FROM agreement_version_confirmations WHERE agreement_version_id=?",
            (rejected,),
        ).fetchone()[0]
        self.founder("agreement.version.withdraw_draft", {
            "agreement_id": self.agreement, "agreement_version_id": rejected,
            "reason": "Currency change rejected; preserve this amendment in history.",
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreement_versions WHERE agreement_version_id=?", (rejected,),
        ).fetchone()[0], "WITHDRAWN")
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM agreement_version_confirmations WHERE agreement_version_id=?",
            (rejected,),
        ).fetchone()[0], confirmations_before)
        prepare_version(successor, "1050.00", rule_id=7618)
        self.founder(AGREEMENT_PROPOSE, {
            "agreement_id": self.agreement, "agreement_version_id": successor,
        })
        for actor in (self.founder, self.executor):
            actor(AGREEMENT_CONFIRM, {"agreement_id": self.agreement, "agreement_version_id": successor})
        self.founder(AGREEMENT_PUBLISH, {
            "agreement_id": self.agreement, "agreement_version_id": successor,
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreement_versions WHERE agreement_version_id=?", (successor,),
        ).fetchone()[0], "PUBLISHED")

    # Reuse only the shared fixture helpers; do not inherit the unrelated
    # pre-existing contract lifecycle tests.
    prepare_agreement = False
    setUp = ContractLifecycleE2ETests.setUp
    tearDown = ContractLifecycleE2ETests.tearDown
    authorize = ContractLifecycleE2ETests.authorize
    call_as = ContractLifecycleE2ETests.call_as
    founder = ContractLifecycleE2ETests.founder
    executor = ContractLifecycleE2ETests.executor

    def _grant_onboarding(self):
        self.grants[self.founder_user].update({
            AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, AGREEMENT_CONFIRM,
            AGREEMENT_PUBLISH, REPAYMENT_POLICY_CONFIGURE, AGREEMENT_CLOSE,
        })
        self.grants[self.executor_user].update({
            AGREEMENT_EDIT_DRAFT, AGREEMENT_CONFIRM, AGREEMENT_CLOSE,
        })
        self.grants[self.executor_two_user].update({AGREEMENT_EDIT_DRAFT})

    def _create_case(self, case_id, candidate_id, label, expires_at=None):
        self.founder("onboarding.case.create", {
            "onboarding_case_id": case_id,
            "candidate_id": candidate_id,
            "display_label": label,
            "contact_reference": None,
            "expires_at": expires_at,
        })

    def test_c9_onboarding_submission_requires_complete_economic_snapshot(self):
        self._grant_onboarding()
        self.grants[self.founder_user].add(AGREEMENT_RULE_CREATE)
        case_id, candidate_id = uid(74), uid(75)
        self._create_case(case_id, candidate_id, "Candidate without complete terms")
        self.founder(AGREEMENT_CREATE, {
            "agreement_id": self.agreement, "agreement_type": "SERVICE",
        })
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(76),
            "project_participant_id": self.founder_pp, "party_role": "FOUNDER",
        })
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(77),
            "project_participant_id": self.executor_pp, "party_role": "EXECUTOR",
        })
        self.founder("agreement.version.create_draft", {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "valid_from": "2026-12-20", "valid_to": None,
            "raw_agreed_text": "Incomplete agreement.",
            "parameterized_agreed_text": "Terms pending.",
            "change_reason": None,
        })
        self.founder("onboarding.case.link_agreement", {
            "onboarding_case_id": case_id, "agreement_id": self.agreement,
        })
        with self.assertRaises(CommandError) as missing_economics:
            self.founder("onboarding.case.submit_version", {
                "onboarding_case_id": case_id, "agreement_version_id": self.version,
            })
        self.assertEqual(missing_economics.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute(
            "SELECT status,current_version_id FROM onboarding_cases WHERE onboarding_case_id=?",
            (case_id,),
        ).fetchone(), ("NEGOTIATING", None))

        self.founder(REPAYMENT_POLICY_CONFIGURE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "currency": "TST", "principal": "1000.00",
        })
        with self.assertRaises(CommandError) as missing_rule:
            self.founder("onboarding.case.submit_version", {
                "onboarding_case_id": case_id, "agreement_version_id": self.version,
            })
        self.assertEqual(missing_rule.exception.code, "DOMAIN_INVARIANT")
        self.assertEqual(self.db.execute(
            "SELECT status,current_version_id FROM onboarding_cases WHERE onboarding_case_id=?",
            (case_id,),
        ).fetchone(), ("NEGOTIATING", None))
        self.founder(AGREEMENT_RULE_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "agreement_contribution_rule_id": uid(78),
            "contribution_type_id": self.contribution_type,
            "method_version_id": None, "measurement_required": False,
            "acceptance_required": True, "valuation_required": False,
            "shared_result_allocation_required": False,
            "allocation_unit_or_currency": None, "allocation_value_role": None,
            "full_allocation_required": False, "rule_parameters": {},
        })
        self.founder("onboarding.case.submit_version", {
            "onboarding_case_id": case_id, "agreement_version_id": self.version,
        })
        self.assertEqual(self.db.execute(
            "SELECT status,current_version_id FROM onboarding_cases WHERE onboarding_case_id=?",
            (case_id,),
        ).fetchone(), ("AWAITING_ACCEPTANCE", self.version))
        self.founder("onboarding.candidate.link_user", {
            "candidate_id": candidate_id, "user_id": self.executor_user,
        })
        self.founder(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
        })
        self.executor(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], "ACTIVATION_READY")
        self.founder("onboarding.case.activate", {"onboarding_case_id": case_id})
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], "ACTIVATED")
        self.assertEqual(self.db.execute(
            "SELECT status,agreement_version_id FROM execution_handoffs WHERE onboarding_case_id=?",
            (case_id,),
        ).fetchone(), ("READY", self.version))

    def test_bilateral_activation_amendment_handoff_and_termination(self):
        self._grant_onboarding()
        case_id, candidate_id = uid(70), uid(71)
        self._create_case(case_id, candidate_id, "Executor candidate")
        self.founder("onboarding.candidate.link_user", {
            "candidate_id": candidate_id, "user_id": self.executor_user,
        })
        self.founder(AGREEMENT_CREATE, {
            "agreement_id": self.agreement, "agreement_type": "SERVICE",
        })
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(72),
            "project_participant_id": self.founder_pp, "party_role": "FOUNDER",
        })
        self.founder("agreement.party.add", {
            "agreement_id": self.agreement, "agreement_party_id": uid(73),
            "project_participant_id": self.executor_pp, "party_role": "EXECUTOR",
        })
        self.founder("agreement.version.create_draft", {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "valid_from": "2026-12-20", "valid_to": None,
            "raw_agreed_text": "Initial service agreement.",
            "parameterized_agreed_text": "Principal=1000 TST; allocation=0.50.",
            "change_reason": None,
        })
        self.founder(REPAYMENT_POLICY_CONFIGURE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "currency": "TST", "principal": "1000.00",
        })
        self.grants[self.founder_user].add(AGREEMENT_RULE_CREATE)
        self.founder(AGREEMENT_RULE_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
            "agreement_contribution_rule_id": uid(77),
            "contribution_type_id": self.contribution_type,
            "method_version_id": None, "measurement_required": False,
            "acceptance_required": True, "valuation_required": False,
            "shared_result_allocation_required": False,
            "allocation_unit_or_currency": None, "allocation_value_role": None,
            "full_allocation_required": False, "rule_parameters": {},
        })

        self.founder(PROJECT_REPAYMENT_POLICY_CONFIGURE, {
            "currency": "TST", "allocation_rate": "0.50",
        })
        self.founder("onboarding.case.link_agreement", {
            "onboarding_case_id": case_id, "agreement_id": self.agreement,
        })
        self.founder("onboarding.case.submit_version", {
            "onboarding_case_id": case_id, "agreement_version_id": self.version,
        })
        self.founder(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], "AWAITING_ACCEPTANCE")
        self.executor(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": self.version,
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], "ACTIVATION_READY")
        self.founder("onboarding.case.activate", {"onboarding_case_id": case_id})
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreements WHERE agreement_id=?", (self.agreement,),
        ).fetchone()[0], "ACTIVE")
        self.assertEqual(self.db.execute(
            "SELECT status,agreement_version_id FROM execution_handoffs WHERE onboarding_case_id=?",
            (case_id,),
        ).fetchone(), ("READY", self.version))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "UPDATE agreement_versions SET raw_agreed_text='tampered' WHERE agreement_version_id=?",
                (self.version,),
            )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(
                "DELETE FROM agreement_version_confirmations WHERE agreement_version_id=?",
                (self.version,),
            )
        self.db.rollback()

        amendment = uid(74)
        self.founder("agreement.version.create_draft", {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
            "valid_from": "2026-12-21", "valid_to": None,
            "raw_agreed_text": "Amended service agreement.",
            "parameterized_agreed_text": "Principal=1200 TST; allocation=0.50.",
            "change_reason": "Increase agreed scope.",
        })
        self.founder(REPAYMENT_POLICY_CONFIGURE, {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
            "currency": "TST", "principal": "1200.00",
        })
        self.founder(AGREEMENT_RULE_CREATE, {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
            "agreement_contribution_rule_id": uid(79),
            "contribution_type_id": self.contribution_type,
            "method_version_id": None, "measurement_required": False,
            "acceptance_required": True, "valuation_required": False,
            "shared_result_allocation_required": False,
            "allocation_unit_or_currency": None, "allocation_value_role": None,
            "full_allocation_required": False, "rule_parameters": {},
        })
        self.founder(AGREEMENT_PROPOSE, {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
        })
        self.executor(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
        })
        self.founder(AGREEMENT_CONFIRM, {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
        })
        self.founder(AGREEMENT_PUBLISH, {
            "agreement_id": self.agreement, "agreement_version_id": amendment,
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreement_versions WHERE agreement_version_id=?", (self.version,),
        ).fetchone()[0], "SUPERSEDED")
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreement_versions WHERE agreement_version_id=?", (amendment,),
        ).fetchone()[0], "PUBLISHED")
        self.assertEqual(self.db.execute(
            "SELECT current_version_id FROM onboarding_cases WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], amendment)
        self.assertEqual(self.db.execute(
            "SELECT COUNT(*) FROM execution_handoffs WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], 2)

        self.executor("onboarding.case.request_termination", {
            "onboarding_case_id": case_id, "reason": "Executor requests termination.",
        })
        with self.assertRaises(CommandError):
            self.executor("onboarding.case.confirm_termination", {
                "onboarding_case_id": case_id, "reason": "Self-confirmation is forbidden.",
            })
        self.founder("onboarding.case.confirm_termination", {
            "onboarding_case_id": case_id, "reason": "Termination mutually confirmed.",
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], "TERMINATED")
        # With no unresolved work, allocations or compensation principal, an
        # explicitly requested closeout may close the Agreement after termination.
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreements WHERE agreement_id=?", (self.agreement,),
        ).fetchone()[0], "ACTIVE")
        self.founder("onboarding.case.closeout", {"onboarding_case_id": case_id})
        self.assertEqual(self.db.execute(
            "SELECT status FROM agreements WHERE agreement_id=?", (self.agreement,),
        ).fetchone()[0], "CLOSED")
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (case_id,),
        ).fetchone()[0], "CLOSED")

    def test_explicit_expiry_and_candidate_withdrawal(self):
        self._grant_onboarding()
        expired_case, expired_candidate = uid(80), uid(81)
        self._create_case(
            expired_case, expired_candidate, "Expired candidate",
            expires_at="2026-12-20T11:00:00.000000Z",
        )
        self.founder("onboarding.case.expire", {"onboarding_case_id": expired_case})
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (expired_case,),
        ).fetchone()[0], "EXPIRED")

        withdraw_case, withdraw_candidate = uid(82), uid(83)
        self._create_case(withdraw_case, withdraw_candidate, "Withdrawing candidate")
        self.founder("onboarding.candidate.link_user", {
            "candidate_id": withdraw_candidate, "user_id": self.executor_two_user,
        })
        self.call_as(self.executor_two_user, "onboarding.case.withdraw", {
            "onboarding_case_id": withdraw_case, "reason": "Candidate withdrew before activation.",
        })
        self.assertEqual(self.db.execute(
            "SELECT status FROM onboarding_cases WHERE onboarding_case_id=?", (withdraw_case,),
        ).fetchone()[0], "WITHDRAWN")

