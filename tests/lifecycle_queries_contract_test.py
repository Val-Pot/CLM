import sqlite3
import unittest
from types import SimpleNamespace

from tools.command_layer.core import CommandError
from tools.command_layer.lifecycle_queries import (
    read_project_review_records, read_project_measurements,
    read_project_contributions, read_own_ledger_entries,
    read_project_ledger_entries, read_own_balances, read_project_balances,
    read_contribution_input_review_process,
)


def uid(n):
    return n.to_bytes(16, "big")


class Repo:
    """Port-shaped test double; SQL is confined to these repository fixtures."""
    def __init__(self, connection):
        self.connection = connection
        self.session = self
        self.memberships = self
        self.reviews = self
        self.measurements = self
        self.contributions = self
        self.valuations = self
        self.ledger = self

    def fetch_all(self, sql, parameters=()):
        return self.connection.execute(sql, parameters).fetchall()

    def get_active_participant(self, project_id, user_id):
        return self.connection.execute(
            "SELECT project_participant_id FROM project_participants WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL",
            (project_id, user_id)).fetchone()

    def list_project_reviews(self, project_id, filters):
        return tuple(self.connection.execute(
            """SELECT 'VERIFICATION',v.verification_record_id,v.contribution_input_id,v.result,
                      v.record_status,v.verified_by_participant_id,v.verified_by_user_id,v.verified_at,
                      v.comment,v.supersedes_verification_id,NULL,pp.project_id,
                      pp.project_participant_id,pp.user_id,
                      previous_input.project_id,previous.contribution_input_id
               FROM verification_records v JOIN contribution_inputs i ON i.contribution_input_id=v.contribution_input_id
               LEFT JOIN project_participants pp ON pp.project_participant_id=v.verified_by_participant_id
               LEFT JOIN verification_records previous ON previous.verification_record_id=v.supersedes_verification_id
               LEFT JOIN contribution_inputs previous_input ON previous_input.contribution_input_id=previous.contribution_input_id
               WHERE i.project_id=?
               UNION ALL
               SELECT 'ACCEPTANCE',a.acceptance_id,a.contribution_input_id,a.decision,a.record_status,
                      a.decided_by_participant_id,a.decided_by_user_id,a.decided_at,a.comment,
                      a.supersedes_acceptance_id,a.parameters_json,pp.project_id,
                      pp.project_participant_id,pp.user_id,
                      previous_input.project_id,previous.contribution_input_id
               FROM acceptances a JOIN contribution_inputs i ON i.contribution_input_id=a.contribution_input_id
               LEFT JOIN project_participants pp ON pp.project_participant_id=a.decided_by_participant_id
               LEFT JOIN acceptances previous ON previous.acceptance_id=a.supersedes_acceptance_id
               LEFT JOIN contribution_inputs previous_input ON previous_input.contribution_input_id=previous.contribution_input_id
               WHERE i.project_id=? ORDER BY 8,2""", (project_id, project_id)).fetchall())

    def get_review_process_facts(self, project_id, input_id):
        input_row = self.connection.execute(
            "SELECT contribution_type_id FROM contribution_inputs WHERE project_id=? AND contribution_input_id=?",
            (project_id,input_id),
        ).fetchone()
        valid = input_row is not None
        if input_row is not None:
            assignments = self.connection.execute(
                """SELECT contribution_input_rule_assignment_id,agreement_contribution_rule_id,
                          supersedes_assignment_id
                   FROM contribution_input_rule_assignments
                   WHERE project_id=? AND contribution_input_id=?""",
                (project_id,input_id),
            ).fetchall()
            for assignment_id, rule_id, predecessor_id in assignments:
                rule = self.connection.execute(
                    """SELECT r.contribution_type_id,ag.project_id
                       FROM agreement_contribution_rules r
                       JOIN agreement_versions v ON v.agreement_version_id=r.agreement_version_id
                       JOIN agreements ag ON ag.agreement_id=v.agreement_id
                       WHERE r.agreement_contribution_rule_id=?""",
                    (rule_id,),
                ).fetchone()
                if rule is None or rule[0] != input_row[0] or rule[1] != project_id:
                    valid = False
                if predecessor_id is not None:
                    predecessor = self.connection.execute(
                        "SELECT project_id,contribution_input_id FROM contribution_input_rule_assignments WHERE contribution_input_rule_assignment_id=?",
                        (predecessor_id,),
                    ).fetchone()
                    if predecessor is None or predecessor != (project_id,input_id):
                        valid = False
                successors = self.connection.execute(
                    "SELECT project_id,contribution_input_id FROM contribution_input_rule_assignments WHERE supersedes_assignment_id=?",
                    (assignment_id,),
                ).fetchall()
                if any(successor != (project_id,input_id) for successor in successors):
                    valid = False
        return (
            "ACTIVE","ACTIVE",None,None,0,0,None,None,None,None,None,None,
            uid(12),uid(12),project_id,int(valid),
        )

    def list_measurement_chain(self, project_id, input_id):
        return tuple(self.connection.execute(
            """SELECT m.measurement_record_id,m.method_version_id,m.measured_value,m.unit,
                      m.measured_at,m.recorded_at,m.status,m.created_by_user_id,
                      m.supersedes_measurement_record_id,mv.measurement_method_id,
                      mv.version_no,mm.code,mm.name,
                      previous.project_id,previous.contribution_input_id,
                      required_rule.method_version_id,required_agreement.project_id,
                      required_rule.contribution_type_id,i.contribution_type_id
               FROM measurement_records m
               JOIN method_versions mv ON mv.method_version_id=m.method_version_id
               JOIN measurement_methods mm ON mm.measurement_method_id=mv.measurement_method_id
               JOIN contribution_inputs i
                 ON i.project_id=m.project_id AND i.contribution_input_id=m.contribution_input_id
               LEFT JOIN agreement_contribution_rules required_rule
                 ON required_rule.agreement_contribution_rule_id=COALESCE(
                   i.agreement_contribution_rule_id,
                   (SELECT assignment.agreement_contribution_rule_id
                      FROM contribution_input_rule_assignments assignment
                     WHERE assignment.project_id=i.project_id
                       AND assignment.contribution_input_id=i.contribution_input_id
                       AND NOT EXISTS (
                         SELECT 1 FROM contribution_input_rule_assignments successor
                          WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                       )
                     ORDER BY assignment.assigned_at DESC,
                              assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
                 )
               LEFT JOIN agreement_versions required_version
                 ON required_version.agreement_version_id=required_rule.agreement_version_id
               LEFT JOIN agreements required_agreement
                 ON required_agreement.agreement_id=required_version.agreement_id
               LEFT JOIN measurement_records previous
                 ON previous.measurement_record_id=m.supersedes_measurement_record_id
               WHERE m.project_id=? AND m.contribution_input_id=?
               ORDER BY m.recorded_at,m.measurement_record_id""",
            (project_id,input_id),
        ).fetchall())

    def list_project_measurements(self, project_id, filters):
        return tuple(self.connection.execute(
            """SELECT m.measurement_record_id,m.contribution_input_id,m.method_version_id,
                      m.measured_value,m.unit,m.measured_at,m.recorded_at,m.status,
                      m.created_by_user_id,m.supersedes_measurement_record_id,
                      i.project_id,i.contribution_input_id,mv.method_version_id,
                      previous.project_id,previous.contribution_input_id,
                      required_rule.method_version_id,required_agreement.project_id,
                      required_rule.contribution_type_id,i.contribution_type_id
               FROM measurement_records m
               LEFT JOIN contribution_inputs i
                 ON i.project_id=m.project_id AND i.contribution_input_id=m.contribution_input_id
               LEFT JOIN method_versions mv ON mv.method_version_id=m.method_version_id
               LEFT JOIN agreement_contribution_rules required_rule
                 ON required_rule.agreement_contribution_rule_id=COALESCE(
                   i.agreement_contribution_rule_id,
                   (SELECT assignment.agreement_contribution_rule_id
                      FROM contribution_input_rule_assignments assignment
                     WHERE assignment.project_id=i.project_id
                       AND assignment.contribution_input_id=i.contribution_input_id
                       AND NOT EXISTS (
                         SELECT 1 FROM contribution_input_rule_assignments successor
                          WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                       )
                     ORDER BY assignment.assigned_at DESC,
                              assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
                 )
               LEFT JOIN agreement_versions required_version
                 ON required_version.agreement_version_id=required_rule.agreement_version_id
               LEFT JOIN agreements required_agreement
                 ON required_agreement.agreement_id=required_version.agreement_id
               LEFT JOIN measurement_records previous
                 ON previous.measurement_record_id=m.supersedes_measurement_record_id
               WHERE m.project_id=? ORDER BY m.measured_at,m.recorded_at,m.measurement_record_id""",
            (project_id,)).fetchall())

    def list_project_contributions(self, project_id, filters):
        return tuple(self.connection.execute(
            """SELECT c.contribution_id,c.project_participant_id,c.contribution_type_id,
                      c.recognized_at,c.status,c.created_at,c.supersedes_contribution_id,
                      pp.project_id,pp.project_participant_id,previous.project_id,previous.contribution_id
               FROM contributions c
               LEFT JOIN project_participants pp
                 ON pp.project_id=c.project_id AND pp.project_participant_id=c.project_participant_id
               LEFT JOIN contributions previous
                 ON previous.contribution_id=c.supersedes_contribution_id
               WHERE c.project_id=? ORDER BY c.recognized_at,c.contribution_id""",
            (project_id,)).fetchall())

    def list_sources(self, project_id, contribution_ids):
        if not contribution_ids: return ()
        marks=",".join("?" for _ in contribution_ids)
        return tuple(self.connection.execute(
            f"""SELECT cs.contribution_source_id,cs.contribution_id,cs.contribution_input_id,cs.contribution_input_value_id,
                       cs.allocated_value,cs.unit,cs.source_role,cs.shared_result_allocation_line_id,
                       i.project_id,i.project_participant_id,i.contribution_type_id,
                       iv.contribution_input_id,allocation_line.project_id,
                       allocation_line.contribution_input_id,allocation_line.contribution_input_value_id,
                       COALESCE(
              i.agreement_contribution_rule_id,
              (SELECT assignment.agreement_contribution_rule_id
                 FROM contribution_input_rule_assignments assignment
                WHERE assignment.project_id=i.project_id
                  AND assignment.contribution_input_id=i.contribution_input_id
                  AND NOT EXISTS (
                    SELECT 1 FROM contribution_input_rule_assignments successor
                     WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                  )
                ORDER BY assignment.assigned_at DESC,
                         assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
            ),source_rule.contribution_type_id,
                       source_agreement.project_id,
            CASE WHEN EXISTS (
              SELECT 1 FROM contribution_input_rule_assignments history
              LEFT JOIN agreement_contribution_rules history_rule
                ON history_rule.agreement_contribution_rule_id=history.agreement_contribution_rule_id
              LEFT JOIN agreement_versions history_version
                ON history_version.agreement_version_id=history_rule.agreement_version_id
              LEFT JOIN agreements history_agreement
                ON history_agreement.agreement_id=history_version.agreement_id
              LEFT JOIN contribution_input_rule_assignments predecessor
                ON predecessor.contribution_input_rule_assignment_id=history.supersedes_assignment_id
              WHERE history.project_id=i.project_id
                AND history.contribution_input_id=i.contribution_input_id
                AND (
                  history_rule.agreement_contribution_rule_id IS NULL
                  OR history_rule.contribution_type_id IS NULL
                  OR history_rule.contribution_type_id<>i.contribution_type_id
                  OR history_agreement.project_id IS NULL
                  OR history_agreement.project_id<>i.project_id
                  OR (history.supersedes_assignment_id IS NOT NULL AND (
                    predecessor.contribution_input_rule_assignment_id IS NULL
                    OR predecessor.project_id<>i.project_id
                    OR predecessor.contribution_input_id<>i.contribution_input_id
                  ))
                )
            ) OR EXISTS (
              SELECT 1 FROM contribution_input_rule_assignments predecessor
              JOIN contribution_input_rule_assignments successor
                ON successor.supersedes_assignment_id=predecessor.contribution_input_rule_assignment_id
              WHERE predecessor.project_id=i.project_id
                AND predecessor.contribution_input_id=i.contribution_input_id
                AND (successor.project_id<>i.project_id
                  OR successor.contribution_input_id<>i.contribution_input_id)
            ) THEN 0 ELSE 1 END
                FROM contribution_sources cs JOIN contributions c ON c.contribution_id=cs.contribution_id
                JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
                LEFT JOIN contribution_input_values iv
                  ON iv.contribution_input_value_id=cs.contribution_input_value_id
                LEFT JOIN shared_result_allocation_lines allocation_line
                  ON allocation_line.shared_result_allocation_line_id=cs.shared_result_allocation_line_id
                LEFT JOIN agreement_contribution_rules source_rule
                  ON source_rule.agreement_contribution_rule_id=COALESCE(
                    i.agreement_contribution_rule_id,
                    (SELECT assignment.agreement_contribution_rule_id
                       FROM contribution_input_rule_assignments assignment
                      WHERE assignment.project_id=i.project_id
                        AND assignment.contribution_input_id=i.contribution_input_id
                        AND NOT EXISTS (
                          SELECT 1 FROM contribution_input_rule_assignments successor
                           WHERE successor.supersedes_assignment_id=assignment.contribution_input_rule_assignment_id
                        )
                      ORDER BY assignment.assigned_at DESC,
                               assignment.contribution_input_rule_assignment_id DESC LIMIT 1)
                  )
                LEFT JOIN agreement_versions source_version
                  ON source_version.agreement_version_id=source_rule.agreement_version_id
                LEFT JOIN agreements source_agreement
                  ON source_agreement.agreement_id=source_version.agreement_id
                WHERE c.project_id=? AND cs.contribution_id IN ({marks}) ORDER BY cs.contribution_id,cs.contribution_source_id""",
            (project_id,*contribution_ids)).fetchall())

    def list_contribution_valuations(self, project_id, contribution_ids):
        if not contribution_ids: return ()
        marks=",".join("?" for _ in contribution_ids)
        return tuple(self.connection.execute(
            f"""SELECT v.contribution_valuation_id,v.contribution_id,v.amount,v.currency_or_unit,v.valuation_basis,
                       v.valued_at,v.agreement_version_id,v.created_by_user_id,v.status,v.supersedes_valuation_id,
                       a.project_id,previous_c.project_id,previous_v.contribution_id
                FROM contribution_valuations v JOIN contributions c ON c.contribution_id=v.contribution_id
                LEFT JOIN agreement_versions av ON av.agreement_version_id=v.agreement_version_id
                LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
                LEFT JOIN contribution_valuations previous_v ON previous_v.contribution_valuation_id=v.supersedes_valuation_id
                LEFT JOIN contributions previous_c ON previous_c.contribution_id=previous_v.contribution_id
                WHERE c.project_id=? AND v.contribution_id IN ({marks}) ORDER BY v.valued_at,v.contribution_valuation_id""",
            (project_id,*contribution_ids)).fetchall())

    def _ledger_rows(self, project_id, participant_id=None):
        sql="""SELECT e.ledger_entry_id,e.project_participant_id,e.contribution_id,e.entry_type,e.balance_type_id,
                      e.quantity,e.unit,e.amount,e.currency,e.occurred_at,e.recorded_at,e.source_reference,e.reason,bt.code,bt.name,
                      pp.project_id,pp.project_participant_id,c.project_id,c.contribution_id
               FROM contribution_ledger_entries e JOIN balance_types bt ON bt.balance_type_id=e.balance_type_id
               LEFT JOIN project_participants pp
                 ON pp.project_id=e.project_id AND pp.project_participant_id=e.project_participant_id
               LEFT JOIN contributions c
                 ON c.project_id=e.project_id AND c.contribution_id=e.contribution_id
               WHERE e.project_id=?"""
        params=(project_id,)
        if participant_id is not None:
            sql+=" AND e.project_participant_id=?"; params+=(participant_id,)
        sql+=" ORDER BY e.occurred_at,e.recorded_at,e.ledger_entry_id"
        return tuple(self.connection.execute(sql,params).fetchall())

    def list_project_entries(self, project_id, filters):
        return self._ledger_rows(project_id)

    def list_own_entries(self, project_id, participant_id, filters):
        return self._ledger_rows(project_id, participant_id)


class LifecycleReadModelTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript("""
        CREATE TABLE contribution_inputs (
            contribution_input_id BLOB PRIMARY KEY, project_id BLOB NOT NULL,
            project_participant_id BLOB, contribution_type_id BLOB,
            agreement_contribution_rule_id BLOB
        );
        CREATE TABLE verification_records (
            verification_record_id BLOB PRIMARY KEY, contribution_input_id BLOB,
            result TEXT, record_status TEXT, verified_by_participant_id BLOB,
            verified_by_user_id BLOB, verified_at TEXT, comment TEXT,
            supersedes_verification_id BLOB
        );
        CREATE TABLE acceptances (
            acceptance_id BLOB PRIMARY KEY, contribution_input_id BLOB,
            decision TEXT, record_status TEXT, decided_by_participant_id BLOB,
            decided_by_user_id BLOB, decided_at TEXT, comment TEXT,
            supersedes_acceptance_id BLOB, parameters_json TEXT
        );
        CREATE TABLE measurement_methods (
            measurement_method_id BLOB PRIMARY KEY
        );
        CREATE TABLE method_versions (
            method_version_id BLOB PRIMARY KEY, measurement_method_id BLOB
        );
        CREATE TABLE measurement_records (
            measurement_record_id BLOB PRIMARY KEY, project_id BLOB,
            contribution_input_id BLOB, method_version_id BLOB,
            measured_value TEXT, unit TEXT, measured_at TEXT, recorded_at TEXT,
            status TEXT, created_by_user_id BLOB, supersedes_measurement_record_id BLOB
        );
        CREATE TABLE contributions (
            contribution_id BLOB PRIMARY KEY, project_id BLOB,
            project_participant_id BLOB, contribution_type_id BLOB,
            recognized_at TEXT, status TEXT, created_at TEXT,
            supersedes_contribution_id BLOB
        );
        CREATE TABLE contribution_input_values (
            contribution_input_value_id BLOB PRIMARY KEY, contribution_input_id BLOB
        );
        CREATE TABLE agreement_contribution_rules (
            agreement_contribution_rule_id BLOB PRIMARY KEY,
            agreement_version_id BLOB, contribution_type_id BLOB,
            method_version_id BLOB
        );
        CREATE TABLE contribution_input_rule_assignments (
            contribution_input_rule_assignment_id BLOB PRIMARY KEY,
            project_id BLOB, contribution_input_id BLOB,
            agreement_contribution_rule_id BLOB, supersedes_assignment_id BLOB,
            assigned_at TEXT
        );
        CREATE TABLE shared_result_allocation_lines (
            shared_result_allocation_line_id BLOB PRIMARY KEY, project_id BLOB,
            contribution_input_id BLOB, contribution_input_value_id BLOB
        );
        CREATE TABLE contribution_sources (
            contribution_source_id BLOB PRIMARY KEY, contribution_id BLOB,
            contribution_input_id BLOB, contribution_input_value_id BLOB,
            allocated_value TEXT, unit TEXT, source_role TEXT,
            shared_result_allocation_line_id BLOB
        );
        CREATE TABLE agreements (
            agreement_id BLOB PRIMARY KEY, project_id BLOB
        );
        CREATE TABLE agreement_versions (
            agreement_version_id BLOB PRIMARY KEY, agreement_id BLOB
        );
        CREATE TABLE contribution_valuations (
            contribution_valuation_id BLOB PRIMARY KEY, contribution_id BLOB,
            amount TEXT, currency_or_unit TEXT, valuation_basis TEXT, valued_at TEXT,
            agreement_version_id BLOB, created_by_user_id BLOB, status TEXT,
            supersedes_valuation_id BLOB
        );
        CREATE TABLE project_participants (
            project_participant_id BLOB PRIMARY KEY, project_id BLOB,
            user_id BLOB, status TEXT, left_at TEXT
        );
        CREATE TABLE balance_types (
            balance_type_id BLOB PRIMARY KEY, code TEXT, name TEXT
        );
        CREATE TABLE contribution_ledger_entries (
            ledger_entry_id BLOB PRIMARY KEY, project_id BLOB,
            project_participant_id BLOB, contribution_id BLOB, entry_type TEXT,
            balance_type_id BLOB, quantity TEXT, unit TEXT, amount TEXT,
            currency TEXT, occurred_at TEXT, recorded_at TEXT,
            source_reference TEXT, reason TEXT, created_by_user_id BLOB
        );
        """)
        self.project = uid(1)
        self.user_a, self.user_b = uid(2), uid(3)
        self.participant_a, self.participant_b = uid(4), uid(5)
        self.input_id, self.contribution_id = uid(6), uid(7)
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (self.input_id,self.project,self.participant_a,uid(12),None),
        )
        self.db.execute(
            "INSERT INTO verification_records VALUES(?,?,?,?,?,?,?,?,?)",
            (uid(8),self.input_id,"VERIFIED","CURRENT",self.participant_b,
             self.user_b,"2026-12-20T09:00:00.000000Z",None,None),
        )
        self.db.execute(
            "INSERT INTO acceptances VALUES(?,?,?,?,?,?,?,?,?,?)",
            (uid(9),self.input_id,"ACCEPTED","CURRENT",self.participant_b,
             self.user_b,"2026-12-20T09:01:00.000000Z",None,None,"{}"),
        )
        self.db.execute("INSERT INTO measurement_methods VALUES(?)",(uid(22),))
        self.db.execute("INSERT INTO method_versions VALUES(?,?)",(uid(11),uid(22)))
        self.db.execute("INSERT INTO agreements VALUES(?,?)",(uid(23),self.project))
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)",(uid(24),uid(23)))
        self.db.execute(
            "INSERT INTO agreement_contribution_rules VALUES(?,?,?,?)",
            (uid(25),uid(24),uid(12),uid(11)),
        )
        self.db.execute(
            "UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
            (uid(25),self.input_id),
        )
        self.db.execute(
            "INSERT INTO measurement_records VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (uid(10),self.project,self.input_id,uid(11),"3.5","hours",
             "2026-12-20T08:00:00.000000Z","2026-12-20T08:01:00.000000Z",
             "RECORDED",self.user_a,None),
        )
        self.db.execute(
            "INSERT INTO contributions VALUES(?,?,?,?,?,?,?,?)",
            (self.contribution_id,self.project,self.participant_a,uid(12),
             "2026-12-20T09:02:00.000000Z","ACTIVE",
             "2026-12-20T09:02:00.000000Z",None),
        )
        self.db.execute(
            "INSERT INTO contribution_input_values VALUES(?,?)",
            (uid(14), self.input_id),
        )
        self.db.execute(
            "INSERT INTO contribution_sources VALUES(?,?,?,?,?,?,?,?)",
            (uid(13),self.contribution_id,self.input_id,uid(14),"3.5","hours",
             "LABOR",None),
        )
        self.db.execute(
            "INSERT INTO contribution_valuations VALUES(?,?,?,?,?,?,?,?,?,?)",
            (uid(15),self.contribution_id,"100","USD","AGREED",
             "2026-12-20T09:03:00.000000Z",None,self.user_b,"ACTIVE",None),
        )
        self.db.execute("INSERT INTO project_participants VALUES(?,?,?,?,?)",
                        (self.participant_a,self.project,self.user_a,"ACTIVE",None))
        self.db.execute("INSERT INTO project_participants VALUES(?,?,?,?,?)",
                        (self.participant_b,self.project,self.user_b,"ACTIVE",None))
        self.db.execute("INSERT INTO balance_types VALUES(?,?,?)",(uid(16),"LABOR","Labor"))
        self.db.execute(
            "INSERT INTO contribution_ledger_entries VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid(17),self.project,self.participant_a,self.contribution_id,"EARN",
             uid(16),"3.5","hours",None,None,"2026-12-20T09:04:00.000000Z",
             "2026-12-20T09:04:00.000000Z","batch-a",None,self.user_b),
        )
        self.db.execute(
            "INSERT INTO contribution_ledger_entries VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid(18),self.project,self.participant_b,self.contribution_id,"EARN",
             uid(16),"2","hours",None,None,"2026-12-20T09:05:00.000000Z",
             "2026-12-20T09:05:00.000000Z","batch-b",None,self.user_b),
        )
        self.db.execute(
            "INSERT INTO contribution_ledger_entries VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid(19),self.project,self.participant_a,self.contribution_id,"REVERSAL",
             uid(16),"1","hours",None,None,"2026-12-20T09:06:00.000000Z",
             "2026-12-20T09:06:00.000000Z","batch-c",None,self.user_b),
        )
        self.db.commit()
        self.repo = Repo(self.db)

    def tearDown(self):
        self.db.close()

    def test_review_query_rejects_foreign_input_verification_supersession(self):
        foreign_project, foreign_input, foreign_review = uid(90), uid(91), uid(92)
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (foreign_input,foreign_project,self.participant_b,uid(12),None),
        )
        self.db.execute(
            "INSERT INTO verification_records VALUES(?,?,?,?,?,?,?,?,?)",
            (foreign_review,foreign_input,"VERIFIED","SUPERSEDED",self.participant_b,
             self.user_b,"2026-12-20T09:08:00.000000Z",None,None),
        )
        self.db.execute(
            "UPDATE verification_records SET supersedes_verification_id=? WHERE verification_record_id=?",
            (foreign_review,uid(8)),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_review_records(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_review_process_rejects_foreign_rule_assignment_successor(self):
        foreign_project, foreign_input = uid(99), uid(100)
        agreement, version, rule = uid(101), uid(102), uid(103)
        self.db.execute("INSERT INTO agreements VALUES(?,?)",(agreement,self.project))
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)",(version,agreement))
        self.db.execute(
            "INSERT INTO agreement_contribution_rules VALUES(?,?,?,?)",
            (rule,version,uid(12),uid(11)),
        )
        predecessor = uid(104)
        self.db.execute(
            "INSERT INTO contribution_input_rule_assignments VALUES(?,?,?,?,?,?)",
            (predecessor,self.project,self.input_id,rule,None,"2026-12-20T09:11:00.000000Z"),
        )
        self.db.execute(
            "INSERT INTO contribution_input_rule_assignments VALUES(?,?,?,?,?,?)",
            (uid(105),foreign_project,foreign_input,rule,predecessor,"2026-12-20T09:12:00.000000Z"),
        )
        with self.assertRaises(CommandError) as failure:
            read_contribution_input_review_process(
                self.repo,None,self.project,{"contribution_input_id":self.input_id},
            )
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_review_process_rejects_foreign_input_review_supersession(self):
        foreign_project, foreign_input, foreign_review = uid(96), uid(97), uid(98)
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (foreign_input,foreign_project,self.participant_b,uid(12),None),
        )
        self.db.execute(
            "INSERT INTO verification_records VALUES(?,?,?,?,?,?,?,?,?)",
            (foreign_review,foreign_input,"VERIFIED","SUPERSEDED",self.participant_b,
             self.user_b,"2026-12-20T09:10:00.000000Z",None,None),
        )
        self.db.execute(
            "UPDATE verification_records SET supersedes_verification_id=? WHERE verification_record_id=?",
            (foreign_review,uid(8)),
        )
        with self.assertRaises(CommandError) as failure:
            read_contribution_input_review_process(
                self.repo,None,self.project,{"contribution_input_id":self.input_id},
            )
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_review_query_rejects_foreign_input_acceptance_supersession(self):
        foreign_project, foreign_input, foreign_acceptance = uid(93), uid(94), uid(95)
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (foreign_input,foreign_project,self.participant_b,uid(12),None),
        )
        self.db.execute(
            "INSERT INTO acceptances VALUES(?,?,?,?,?,?,?,?,?,?)",
            (foreign_acceptance,foreign_input,"ACCEPTED","SUPERSEDED",self.participant_b,
             self.user_b,"2026-12-20T09:09:00.000000Z",None,None,"{}"),
        )
        self.db.execute(
            "UPDATE acceptances SET supersedes_acceptance_id=? WHERE acceptance_id=?",
            (foreign_acceptance,uid(9)),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_review_records(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_review_query_returns_immutable_verification_and_acceptance_history(self):
        result = read_project_review_records(self.repo, None, self.project, {})
        self.assertEqual(len(result.data["verification_records"]), 1)
        self.assertEqual(result.data["verification_records"][0]["result"], "VERIFIED")
        self.assertEqual(result.data["acceptances"][0]["decision"], "ACCEPTED")
        for item in (*result.data["verification_records"], *result.data["acceptances"]):
            for private_field in ("reviewer_user_id", "comment", "parameters_json"):
                self.assertNotIn(private_field, item)

    def test_measurement_query_returns_project_measurements(self):
        result = read_project_measurements(self.repo, None, self.project, {})
        self.assertEqual(len(result.data["items"]), 1)
        self.assertEqual(result.data["items"][0]["measured_value"], "3.5")
        self.assertNotIn("created_by_user_id", result.data["items"][0])

    def test_contribution_query_returns_sources_and_valuation_history(self):
        result = read_project_contributions(self.repo, None, self.project, {})
        item = result.data["items"][0]
        self.assertEqual(item["id"], self.contribution_id.hex())
        self.assertEqual(item["sources"][0]["source_role"], "LABOR")
        self.assertEqual(item["valuations"][0]["amount"], "100")
        self.assertNotIn("created_by_user_id", item["valuations"][0])

    def test_own_ledger_query_is_scoped_to_active_actor_participation(self):
        class Actor:
            actor_user_id = self.user_a
        result = read_own_ledger_entries(self.repo, Actor(), self.project, {})
        self.assertEqual(len(result.data["entries"]), 2)
        self.assertTrue(all(
            entry["project_participant_id"] == self.participant_a.hex()
            for entry in result.data["entries"]
        ))

    def test_project_ledger_query_returns_all_project_entries(self):
        result = read_project_ledger_entries(self.repo, None, self.project, {})
        self.assertEqual(len(result.data["entries"]), 3)

    def test_own_balance_uses_trusted_entry_direction_and_exact_decimal(self):
        actor = SimpleNamespace(actor_user_id=self.user_a)
        definitions = {"EARN": SimpleNamespace(direction=1),
                       "REVERSAL": SimpleNamespace(direction=-1)}
        result = read_own_balances(self.repo, actor, self.project, {}, definitions)
        self.assertEqual(result.data["balances"][0]["total"], "2.5")

    def test_balance_aggregation_preserves_large_decimal_values_exactly(self):
        self.db.execute(
            "INSERT INTO contribution_ledger_entries VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid(20),self.project,self.participant_a,self.contribution_id,"EARN",
             uid(16),"123456789012345678901234567890.123456789012345678","hours",
             None,None,"2026-12-20T09:07:00.000000Z",
             "2026-12-20T09:07:00.000000Z","batch-large",None,self.user_b),
        )
        definitions = {"EARN": SimpleNamespace(direction=1),
                       "REVERSAL": SimpleNamespace(direction=-1)}
        result = read_own_balances(
            self.repo, SimpleNamespace(actor_user_id=self.user_a),
            self.project, {}, definitions,
        )
        self.assertEqual(
            result.data["balances"][0]["total"],
            "123456789012345678901234567892.623456789012345678",
        )

    def test_project_contribution_query_rejects_foreign_participant_and_supersession(self):
        foreign_project, foreign_participant, foreign_contribution = uid(62), uid(63), uid(64)
        self.db.execute(
            "INSERT INTO project_participants VALUES(?,?,?,?,?)",
            (foreign_participant, foreign_project, self.user_b, "ACTIVE", None),
        )
        self.db.execute(
            "INSERT INTO contributions VALUES(?,?,?,?,?,?,?,?)",
            (foreign_contribution, foreign_project, foreign_participant, uid(12),
             "2026-12-20T09:04:00.000000Z", "ACTIVE",
             "2026-12-20T09:04:00.000000Z", None),
        )
        self.db.execute(
            "UPDATE contributions SET project_participant_id=? WHERE contribution_id=?",
            (foreign_participant, self.contribution_id),
        )
        with self.assertRaises(CommandError) as participant_failure:
            read_project_contributions(self.repo, None, self.project, {})
        self.assertEqual(participant_failure.exception.code, "DOMAIN_INVARIANT")

        self.db.execute(
            "UPDATE contributions SET project_participant_id=?,supersedes_contribution_id=? WHERE contribution_id=?",
            (self.participant_a, foreign_contribution, self.contribution_id),
        )
        with self.assertRaises(CommandError) as supersession_failure:
            read_project_contributions(self.repo, None, self.project, {})
        self.assertEqual(supersession_failure.exception.code, "DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_foreign_direct_input_rule(self):
        foreign_project, foreign_agreement, foreign_version, foreign_rule = (
            uid(70), uid(71), uid(72), uid(73),
        )
        self.db.execute("INSERT INTO agreements VALUES(?,?)",(foreign_agreement,foreign_project))
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)",(foreign_version,foreign_agreement))
        self.db.execute(
            "INSERT INTO agreement_contribution_rules VALUES(?,?,?,?)",
            (foreign_rule,foreign_version,uid(12),None),
        )
        self.db.execute(
            "UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
            (foreign_rule,self.input_id),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_contributions(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_foreign_rule_assignment_successor(self):
        foreign_project, foreign_input = uid(80), uid(81)
        project_agreement, project_version, project_rule = uid(82), uid(83), uid(84)
        self.db.execute("INSERT INTO agreements VALUES(?,?)",(project_agreement,self.project))
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)",(project_version,project_agreement))
        self.db.execute(
            "INSERT INTO agreement_contribution_rules VALUES(?,?,?,?)",
            (project_rule,project_version,uid(12),uid(11)),
        )
        predecessor = uid(85)
        self.db.execute(
            "INSERT INTO contribution_input_rule_assignments VALUES(?,?,?,?,?,?)",
            (predecessor,self.project,self.input_id,project_rule,None,"2026-12-20T09:06:00.000000Z"),
        )
        self.db.execute(
            "INSERT INTO contribution_input_rule_assignments VALUES(?,?,?,?,?,?)",
            (uid(86),foreign_project,foreign_input,project_rule,predecessor,"2026-12-20T09:07:00.000000Z"),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_contributions(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_missing_direct_input_rule(self):
        missing_rule = uid(79)
        self.db.execute(
            "UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
            (missing_rule,self.input_id),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_contributions(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_foreign_assigned_input_rule(self):
        foreign_project, foreign_agreement, foreign_version, foreign_rule = (
            uid(74), uid(75), uid(76), uid(77),
        )
        self.db.execute("INSERT INTO agreements VALUES(?,?)",(foreign_agreement,foreign_project))
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)",(foreign_version,foreign_agreement))
        self.db.execute(
            "INSERT INTO agreement_contribution_rules VALUES(?,?,?,?)",
            (foreign_rule,foreign_version,uid(12),None),
        )
        self.db.execute(
            "INSERT INTO contribution_input_rule_assignments VALUES(?,?,?,?,?,?)",
            (uid(78),self.project,self.input_id,foreign_rule,None,"2026-12-20T09:05:00.000000Z"),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_contributions(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_foreign_input_value_reference(self):
        foreign_project, foreign_input, foreign_value = uid(45), uid(46), uid(47)
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (foreign_input, foreign_project, self.participant_b, uid(12), None),
        )
        self.db.execute(
            "INSERT INTO contribution_input_values VALUES(?,?)",
            (foreign_value, foreign_input),
        )
        self.db.execute(
            "UPDATE contribution_sources SET contribution_input_value_id=? WHERE contribution_id=?",
            (foreign_value, self.contribution_id),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_contributions(self.repo, None, self.project, {})
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_foreign_allocation_line_reference(self):
        foreign_project, foreign_input, foreign_value, foreign_line = (
            uid(48), uid(49), uid(50), uid(51),
        )
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (foreign_input, foreign_project, self.participant_b, uid(12), None),
        )
        self.db.execute(
            "INSERT INTO contribution_input_values VALUES(?,?)",
            (foreign_value, foreign_input),
        )
        self.db.execute(
            "INSERT INTO shared_result_allocation_lines VALUES(?,?,?,?)",
            (foreign_line, foreign_project, foreign_input, foreign_value),
        )
        self.db.execute(
            """UPDATE contribution_sources
               SET contribution_input_value_id=?,shared_result_allocation_line_id=?
               WHERE contribution_id=?""",
            (uid(14), foreign_line, self.contribution_id),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_contributions(self.repo, None, self.project, {})
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_project_ledger_query_rejects_foreign_contribution_reference(self):
        foreign_project, foreign_contribution = uid(60), uid(61)
        self.db.execute(
            "INSERT INTO contributions VALUES(?,?,?,?,?,?,?,?)",
            (foreign_contribution, foreign_project, self.participant_b, uid(12),
             "2026-12-20T09:02:00.000000Z", "ACTIVE",
             "2026-12-20T09:02:00.000000Z", None),
        )
        self.db.execute(
            "UPDATE contribution_ledger_entries SET contribution_id=? WHERE ledger_entry_id=?",
            (foreign_contribution, uid(17)),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_ledger_entries(self.repo, None, self.project, {})
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_review_process_rejects_measurement_method_version_outside_input_rule(self):
        other_method_version = uid(114)
        self.db.execute("INSERT INTO method_versions VALUES(?,?)",(other_method_version,uid(22)))
        self.db.execute(
            "UPDATE measurement_records SET method_version_id=? WHERE measurement_record_id=?",
            (other_method_version,uid(10)),
        )
        with self.assertRaises(CommandError) as failure:
            read_contribution_input_review_process(
                self.repo,None,self.project,{"contribution_input_id":self.input_id},
            )
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_measurement_query_rejects_rule_for_another_contribution_type(self):
        self.db.execute(
            "UPDATE agreement_contribution_rules SET contribution_type_id=? WHERE agreement_contribution_rule_id=?",
            (uid(115),uid(25)),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_measurements(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_measurement_query_rejects_missing_input_rule(self):
        self.db.execute(
            "UPDATE contribution_inputs SET agreement_contribution_rule_id=NULL WHERE contribution_input_id=?",
            (self.input_id,),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_measurements(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_measurement_query_rejects_method_version_outside_input_rule(self):
        agreement, version, rule = uid(110), uid(111), uid(112)
        other_method_version = uid(113)
        self.db.execute("INSERT INTO agreements VALUES(?,?)",(agreement,self.project))
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)",(version,agreement))
        self.db.execute(
            "INSERT INTO method_versions VALUES(?,?)",
            (other_method_version,uid(22)),
        )
        self.db.execute(
            "INSERT INTO agreement_contribution_rules VALUES(?,?,?,?)",
            (rule,version,uid(12),uid(11)),
        )
        self.db.execute(
            "UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
            (rule,self.input_id),
        )
        self.db.execute(
            "UPDATE measurement_records SET method_version_id=? WHERE measurement_record_id=?",
            (other_method_version,uid(10)),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_measurements(self.repo,None,self.project,{})
        self.assertEqual(failure.exception.code,"DOMAIN_INVARIANT")

    def test_project_measurement_query_rejects_foreign_input_supersession(self):
        foreign_project, foreign_input = uid(40), uid(41)
        foreign_measurement, current_measurement = uid(42), uid(43)
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (foreign_input, foreign_project, self.participant_b, uid(12), None),
        )
        self.db.execute(
            "INSERT INTO measurement_records VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (foreign_measurement, foreign_project, foreign_input, uid(11),
             "2", "hours", "2026-12-20T07:00:00.000000Z",
             "2026-12-20T07:01:00.000000Z", "SUPERSEDED", self.user_b, None),
        )
        self.db.execute(
            "INSERT INTO measurement_records VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (current_measurement, self.project, self.input_id, uid(11),
             "4", "hours", "2026-12-20T08:00:00.000000Z",
             "2026-12-20T08:01:00.000000Z", "CURRENT", self.user_a, foreign_measurement),
        )
        with self.assertRaises(CommandError) as failure:
            read_project_measurements(self.repo, None, self.project, {})
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_foreign_project_source_input(self):
        foreign_project, foreign_input = uid(30), uid(31)
        self.db.execute(
            "INSERT INTO contribution_inputs(contribution_input_id,project_id) VALUES(?,?)",
            (foreign_input, foreign_project),
        )
        self.db.execute(
            """INSERT INTO contribution_sources
               (contribution_source_id,contribution_id,contribution_input_id,
                contribution_input_value_id,allocated_value,unit,source_role,
                shared_result_allocation_line_id)
               VALUES(?,?,?,NULL,NULL,NULL,'SECONDARY',NULL)""",
            (uid(32), self.contribution_id, foreign_input),
        )
        self.db.commit()

        with self.assertRaises(CommandError) as failure:
            read_project_contributions(self.repo, None, self.project, {})
        self.assertEqual(failure.exception.code, "DOMAIN_INVARIANT")

    def test_project_contribution_query_rejects_foreign_valuation_references(self):
        foreign_project, foreign_agreement, foreign_version = uid(40), uid(41), uid(42)
        foreign_contribution, foreign_valuation = uid(43), uid(44)
        self.db.execute("INSERT INTO agreements VALUES(?,?)", (foreign_agreement, foreign_project))
        self.db.execute("INSERT INTO agreement_versions VALUES(?,?)", (foreign_version, foreign_agreement))
        self.db.execute(
            "UPDATE contribution_valuations SET agreement_version_id=? WHERE contribution_valuation_id=?",
            (foreign_version, uid(15)),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as agreement_failure:
            read_project_contributions(self.repo, None, self.project, {})
        self.assertEqual(agreement_failure.exception.code, "DOMAIN_INVARIANT")

        self.db.execute(
            "UPDATE contribution_valuations SET agreement_version_id=NULL WHERE contribution_valuation_id=?",
            (uid(15),),
        )
        self.db.execute(
            "INSERT INTO contributions VALUES(?,?,?,?,?,?,?,?)",
            (foreign_contribution, foreign_project, self.participant_b, uid(12),
             "2026-12-20T09:02:00.000000Z", "ACTIVE", "2026-12-20T09:02:00.000000Z", None),
        )
        self.db.execute(
            "INSERT INTO contribution_valuations VALUES(?,?,?,?,?,?,?,?,?,?)",
            (foreign_valuation, foreign_contribution, "50", "USD", "AGREED",
             "2026-12-20T09:03:00.000000Z", None, self.user_b, "ACTIVE", None),
        )
        self.db.execute(
            "UPDATE contribution_valuations SET supersedes_valuation_id=? WHERE contribution_valuation_id=?",
            (foreign_valuation, uid(15)),
        )
        self.db.commit()
        with self.assertRaises(CommandError) as lineage_failure:
            read_project_contributions(self.repo, None, self.project, {})
        self.assertEqual(lineage_failure.exception.code, "DOMAIN_INVARIANT")

    def test_project_balances_are_separate_by_participant_and_dimension(self):
        definitions = {"EARN": SimpleNamespace(direction=1),
                       "REVERSAL": SimpleNamespace(direction=-1)}
        result = read_project_balances(self.repo, None, self.project, {}, definitions)
        totals = {x["project_participant_id"]: x["total"]
                  for x in result.data["balances"]}
        self.assertEqual(totals[self.participant_a.hex()], "2.5")
        self.assertEqual(totals[self.participant_b.hex()], "2")


    def test_every_project_read_model_excludes_foreign_project_rows(self):
        other_project = uid(50)
        other_input = uid(51)
        other_contribution = uid(52)
        other_participant = uid(53)
        other_user = uid(54)
        other_balance_type = uid(55)
        self.db.execute(
            "INSERT INTO contribution_inputs VALUES(?,?,?,?,?)",
            (other_input, other_project, other_participant, uid(12), None),
        )
        self.db.execute(
            "INSERT INTO verification_records VALUES(?,?,?,?,?,?,?,?,?)",
            (uid(56), other_input, "FOREIGN_VERIFIED", "CURRENT",
             other_participant, other_user, "2026-12-20T10:00:00Z", None, None),
        )
        self.db.execute(
            "INSERT INTO acceptances VALUES(?,?,?,?,?,?,?,?,?,?)",
            (uid(57), other_input, "FOREIGN_ACCEPTED", "CURRENT",
             other_participant, other_user, "2026-12-20T10:01:00Z", None, None, "{}"),
        )
        self.db.execute(
            "INSERT INTO measurement_records VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (uid(58), other_project, other_input, uid(59), "999", "hours",
             "2026-12-20T10:00:00Z", "2026-12-20T10:01:00Z",
             "RECORDED", other_user, None),
        )
        self.db.execute(
            "INSERT INTO contributions VALUES(?,?,?,?,?,?,?,?)",
            (other_contribution, other_project, other_participant, uid(60),
             "2026-12-20T10:02:00Z", "ACTIVE", "2026-12-20T10:02:00Z", None),
        )
        self.db.execute(
            "INSERT INTO contribution_sources VALUES(?,?,?,?,?,?,?,?)",
            (uid(61), other_contribution, other_input, uid(62), "999", "hours",
             "FOREIGN", None),
        )
        self.db.execute(
            "INSERT INTO contribution_valuations VALUES(?,?,?,?,?,?,?,?,?,?)",
            (uid(63), other_contribution, "999999", "USD", "FOREIGN",
             "2026-12-20T10:03:00Z", None, other_user, "ACTIVE", None),
        )
        self.db.execute(
            "INSERT INTO project_participants VALUES(?,?,?,?,?)",
            (other_participant, other_project, other_user, "ACTIVE", None),
        )
        self.db.execute(
            "INSERT INTO balance_types VALUES(?,?,?)",
            (other_balance_type, "FOREIGN", "Foreign balance"),
        )
        self.db.execute(
            "INSERT INTO contribution_ledger_entries VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (uid(64), other_project, other_participant, other_contribution, "EARN",
             other_balance_type, "999", "hours", None, None,
             "2026-12-20T10:04:00Z", "2026-12-20T10:04:00Z",
             "foreign-batch", None, other_user),
        )
        self.db.commit()

        review = read_project_review_records(self.repo, None, self.project, {})
        measurements = read_project_measurements(self.repo, None, self.project, {})
        contributions = read_project_contributions(self.repo, None, self.project, {})
        project_ledger = read_project_ledger_entries(self.repo, None, self.project, {})
        own_ledger = read_own_ledger_entries(
            self.repo, SimpleNamespace(actor_user_id=self.user_a), self.project, {},
        )
        definitions = {
            "EARN": SimpleNamespace(direction=1),
            "REVERSAL": SimpleNamespace(direction=-1),
        }
        own_balances = read_own_balances(
            self.repo, SimpleNamespace(actor_user_id=self.user_a),
            self.project, {}, definitions,
        )
        project_balances = read_project_balances(
            self.repo, None, self.project, {}, definitions,
        )

        self.assertEqual(len(review.data["verification_records"]), 1)
        self.assertEqual(len(review.data["acceptances"]), 1)
        self.assertEqual(len(measurements.data["items"]), 1)
        self.assertEqual(len(contributions.data["items"]), 1)
        self.assertEqual(len(project_ledger.data["entries"]), 3)
        self.assertEqual(len(own_ledger.data["entries"]), 2)
        self.assertEqual(len(own_balances.data["balances"]), 1)
        self.assertEqual(len(project_balances.data["balances"]), 2)
        rendered = str((
            review.data, measurements.data, contributions.data,
            project_ledger.data, own_ledger.data,
            own_balances.data, project_balances.data,
        ))
        self.assertNotIn(other_contribution.hex(), rendered)
        self.assertNotIn(other_input.hex(), rendered)
        self.assertNotIn("999999", rendered)
        self.assertNotIn("foreign-batch", rendered)


if __name__ == "__main__":
    unittest.main()
