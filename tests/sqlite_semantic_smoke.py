import sqlite3
from decimal import Decimal
from pathlib import Path

DDL = Path("db/sqlite/schema.sql").read_text(encoding="utf-8")

def drop_result_immutability_guards(conn):
    # Isolated command-predicate fixtures deliberately mutate historical rows
    # to test predicates independently. The dedicated relational smoke test
    # exercises the actual immutable-payload triggers.
    for trigger_name in (
        "trg_verification_records_status_only","trg_verification_records_no_delete",
        "trg_acceptances_status_only","trg_acceptances_no_delete",
        "trg_contributions_status_only","trg_contributions_no_delete",
        "trg_contribution_valuations_status_only","trg_contribution_valuations_no_delete",
    ):
        conn.execute(f"DROP TRIGGER IF EXISTS {trigger_name}")

db = sqlite3.connect(":memory:")
db.execute("PRAGMA foreign_keys=ON")
db.executescript(DDL)

def must_reject(label, sql, params=()):
    try:
        db.execute(sql, params)
    except sqlite3.IntegrityError:
        return
    raise AssertionError(f"{label}: invalid row was accepted")

def must_accept(label, sql, params=()):
    try:
        db.execute(sql, params)
    except sqlite3.IntegrityError as exc:
        raise AssertionError(f"{label}: valid row rejected: {exc}") from exc

# UUID storage: exactly 16-byte BLOB.
must_reject("UUID length", "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (b"short", "ACTIVE", "2026-01-01T00:00:00.000000Z"))
uid = bytes(range(16))
must_accept("UUID valid", "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (uid, "ACTIVE", "2026-01-01T00:00:00.000000Z"))
must_accept("UTC DATETIME canonical six-digit microseconds",
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (bytes([249])*16,"ACTIVE","2026-01-01T12:30:45.123456Z"))
must_reject("UTC DATETIME rejects missing microseconds",
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (bytes([248])*16,"ACTIVE","2026-01-01T12:30:45Z"))
must_reject("UTC DATETIME rejects timezone offsets",
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (bytes([247])*16,"ACTIVE","2026-01-01T12:30:45.000000+00:00"))
must_reject("UTC DATETIME rejects invalid calendar date",
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (bytes([246])*16,"ACTIVE","2026-02-30T12:30:45.000000Z"))

# JSON fields must contain JSON objects, not arrays/scalars/malformed text.
# Disable FK temporarily so this probe isolates JSON CHECK semantics.
db.commit()
db.execute("PRAGMA foreign_keys=OFF")
must_reject("JSON array rejected",
            "INSERT INTO agreement_terms(agreement_term_id,agreement_version_id,term_type,rate_amount,currency_code,parameters) VALUES(?,?,?,?,?,?)",
            (bytes([1])*16, bytes([2])*16, "HOURLY_RATE", "100.00", "EUR", "[]"))
must_accept("JSON object accepted",
            "INSERT INTO agreement_terms(agreement_term_id,agreement_version_id,term_type,rate_amount,currency_code,parameters) VALUES(?,?,?,?,?,?)",
            (bytes([3])*16, bytes([4])*16, "HOURLY_RATE", "100.00", "EUR", '{"schema_version":1}'))

must_reject("ISO currency code rejects lowercase", 
            "INSERT INTO agreement_terms(agreement_term_id,agreement_version_id,term_type,rate_amount,currency_code) VALUES(?,?,?,?,?)",
            (bytes([6])*16,bytes([7])*16,"HOURLY_RATE","10.00","eur"))
must_reject("ISO currency code requires three letters",
            "INSERT INTO agreement_terms(agreement_term_id,agreement_version_id,term_type,rate_amount,currency_code) VALUES(?,?,?,?,?)",
            (bytes([8])*16,bytes([9])*16,"HOURLY_RATE","10.00","EU"))

# FK enforcement is independently exercised with a missing parent.
db.commit()
db.execute("PRAGMA foreign_keys=ON")
must_reject("FK missing workspace",
            "INSERT INTO workspace_members(workspace_member_id,workspace_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
            (bytes([5])*16, bytes([6])*16, uid, "ACTIVE", "2026-01-01T00:00:00.000000Z"))

# Isolate row CHECK/index tests from parent-row setup; FK checks are tested above.
db.commit()
db.execute("PRAGMA foreign_keys=OFF")
base = (bytes([10])*16, bytes([11])*16, "MEASUREMENT")
must_reject("REVISED requires both source and replacement",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             source_measurement_record_id,decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?,?)""",
            (base[0], base[1], base[2], bytes([12])*16, "REVISED", uid, "2026-01-01T00:00:00.000000Z"))
must_accept("REVISED with source and replacement",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             source_measurement_record_id,replacement_measurement_record_id,
             decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (bytes([13])*16, base[1], "MEASUREMENT", bytes([14])*16, bytes([15])*16,
             "REVISED", uid, "2026-01-01T00:00:00.000000Z"))
must_accept("NO_EXISTING_RESULT has no source",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?)""",
            (bytes([16])*16, base[1], "MEASUREMENT", "NO_EXISTING_RESULT", uid, "2026-01-01T00:00:00.000000Z"))

must_reject("NOT_APPLICABLE requires rationale",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?)""",
            (bytes([17])*16, bytes([57])*16, "MEASUREMENT", "NOT_APPLICABLE", uid, "2026-01-01T00:00:00.000000Z"))
must_accept("NOT_APPLICABLE with rationale",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             decision,rationale,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?,?)""",
            (bytes([18])*16, bytes([58])*16, "MEASUREMENT", "NOT_APPLICABLE", "Out of scope", uid, "2026-01-01T00:00:00.000000Z"))
must_reject("pending review item cannot contain replacement",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             replacement_measurement_record_id)
            VALUES(?,?,?,?)""",
            (bytes([19])*16, base[1], "MEASUREMENT", bytes([20])*16))


# Exhaustive ReviewItem stage/source/replacement CHECK and uniqueness coverage.
review_source_cols = {
    "MEASUREMENT": "source_measurement_record_id",
    "VERIFICATION": "source_verification_record_id",
    "ACCEPTANCE": "source_acceptance_id",
    "CONTRIBUTION": "source_contribution_id",
    "VALUATION": "source_contribution_valuation_id",
    "LEDGER": "source_ledger_entry_id",
}
review_replacement_cols = {
    "MEASUREMENT": "replacement_measurement_record_id",
    "VERIFICATION": "replacement_verification_record_id",
    "ACCEPTANCE": "replacement_acceptance_id",
    "CONTRIBUTION": "replacement_contribution_id",
    "VALUATION": "replacement_contribution_valuation_id",
    "LEDGER": "ledger_correction_id",
}
review_all_source_cols = list(review_source_cols.values())
review_all_replacement_cols = list(review_replacement_cols.values())
review_item_cols = [
    "work_log_correction_review_item_id", "work_log_correction_id", "stage_code",
    *review_all_source_cols, *review_all_replacement_cols,
    "decision", "rationale", "reviewed_by_user_id", "reviewed_at",
]
review_item_sql = (
    "INSERT INTO work_log_correction_review_items ("
    + ",".join(review_item_cols)
    + ") VALUES("
    + ",".join("?" for _ in review_item_cols)
    + ")"
)

def review_item_values(item_id, correction_id, stage, source_col=None,
                       replacement_col=None, decision="REVISED", rationale=None):
    values = {
        "work_log_correction_review_item_id": bytes([item_id]) * 16,
        "work_log_correction_id": bytes([correction_id]) * 16,
        "stage_code": stage,
        "decision": decision,
        "rationale": rationale,
        "reviewed_by_user_id": uid if decision is not None else None,
        "reviewed_at": "2026-01-01T00:00:00.000000Z" if decision is not None else None,
    }
    for col in review_all_source_cols + review_all_replacement_cols:
        values[col] = None
    if source_col:
        values[source_col] = bytes([item_id + 1]) * 16
    if replacement_col:
        values[replacement_col] = bytes([item_id + 2]) * 16
    return tuple(values[col] for col in review_item_cols)

for item_no, stage in enumerate(review_source_cols, start=230):
    must_accept(
        f"ReviewItem REVISED stage mapping {stage}",
        review_item_sql,
        review_item_values(item_no, 220, stage,
                           review_source_cols[stage], review_replacement_cols[stage]),
    )

must_reject(
    "ReviewItem rejects source column for wrong stage",
    review_item_sql,
    review_item_values(240, 221, "VERIFICATION",
                       "source_measurement_record_id", "replacement_verification_record_id"),
)
must_reject(
    "ReviewItem rejects replacement column for wrong stage",
    review_item_sql,
    review_item_values(241, 222, "MEASUREMENT",
                       "source_measurement_record_id", "replacement_verification_record_id"),
)
multi_source_values = list(review_item_values(
    242, 223, "MEASUREMENT", "source_measurement_record_id",
    "replacement_measurement_record_id"))
multi_source_values[review_item_cols.index("source_verification_record_id")] = bytes([243]) * 16
must_reject("ReviewItem rejects multiple source identities", review_item_sql, tuple(multi_source_values))
must_reject(
    "ReviewItem rejects unknown stage",
    review_item_sql,
    review_item_values(244, 224, "UNKNOWN", decision="NO_EXISTING_RESULT"),
)
must_reject(
    "ReviewItem REVISED requires replacement for every stage",
    review_item_sql,
    review_item_values(245, 225, "LEDGER", "source_ledger_entry_id"),
)
must_accept(
    "ReviewItem NO_CHANGE_REQUIRED requires source and rationale",
    review_item_sql,
    review_item_values(246, 226, "VALUATION", "source_contribution_valuation_id",
                       decision="NO_CHANGE_REQUIRED", rationale="No change required"),
)
must_reject(
    "ReviewItem NO_CHANGE_REQUIRED requires rationale",
    review_item_sql,
    review_item_values(247, 227, "VALUATION", "source_contribution_valuation_id",
                       decision="NO_CHANGE_REQUIRED"),
)
must_reject(
    "ReviewItem NO_CHANGE_REQUIRED forbids replacement",
    review_item_sql,
    review_item_values(248, 228, "ACCEPTANCE", "source_acceptance_id",
                       "replacement_acceptance_id", decision="NO_CHANGE_REQUIRED",
                       rationale="No change required"),
)
must_reject(
    "ReviewItem NOT_APPLICABLE forbids source",
    review_item_sql,
    review_item_values(249, 229, "CONTRIBUTION", "source_contribution_id",
                       decision="NOT_APPLICABLE", rationale="Not applicable"),
)
no_review_metadata = list(
    review_item_values(250, 230, "MEASUREMENT", decision="NO_EXISTING_RESULT"))
no_review_metadata[review_item_cols.index("reviewed_by_user_id")] = None
no_review_metadata[review_item_cols.index("reviewed_at")] = None
must_reject(
    "ReviewItem decision requires reviewer and timestamp",
    review_item_sql,
    tuple(no_review_metadata),
)
must_accept(
    "ReviewItem pending stage-level row",
    review_item_sql,
    review_item_values(251, 231, "LEDGER", decision=None),
)
must_reject(
    "ReviewItem one stage-level row per correction and stage",
    review_item_sql,
    review_item_values(252, 231, "LEDGER", decision=None),
)
duplicate_source_values = list(review_item_values(
    253, 220, "MEASUREMENT", "source_measurement_record_id",
    "replacement_measurement_record_id"))
duplicate_source_values[review_item_cols.index("source_measurement_record_id")] = bytes([231]) * 16
must_reject(
    "ReviewItem one source identity per correction and stage",
    review_item_sql,
    tuple(duplicate_source_values),
)


# Identity, delegation and governance row-level interval/scope constraints.
permission_sql="""INSERT INTO permissions(permission_id,code,description,scope_type) VALUES(?,?,?,?)"""
must_accept("Permission PROJECT scope",permission_sql,(bytes([140])*16,"test.project",None,"PROJECT"))
must_accept("Permission BOTH scope",permission_sql,(bytes([141])*16,"test.both",None,"BOTH"))
must_reject("Permission unknown scope",permission_sql,(bytes([142])*16,"test.unknown",None,"GLOBAL"))

must_accept("ASCII code with upper case",permission_sql,
            (bytes([143])*16,"Case.Sensitive",None,"PROJECT"))
must_accept("ASCII binary collation keeps case distinct",permission_sql,
            (bytes([144])*16,"case.sensitive",None,"PROJECT"))
must_reject("ASCII code rejects non-ASCII characters",permission_sql,
            (bytes([145])*16,"тест.permission",None,"PROJECT"))
must_reject("ASCII code rejects control characters",permission_sql,
            (bytes([146])*16,"test"+chr(10)+"permission",None,"PROJECT"))

workspace_assignment_sql="""INSERT INTO workspace_role_assignments
(workspace_role_assignment_id,workspace_member_id,workspace_role_id,valid_from,valid_to,assigned_by_user_id)
VALUES(?,?,?,?,?,?)"""
must_accept("WorkspaceRoleAssignment positive interval",workspace_assignment_sql,
            (bytes([143])*16,bytes([144])*16,bytes([145])*16,"2026-01-01T00:00:00.000000Z","2026-01-02T00:00:00.000000Z",uid))
must_reject("WorkspaceRoleAssignment empty interval",workspace_assignment_sql,
            (bytes([146])*16,bytes([147])*16,bytes([148])*16,"2026-01-01T00:00:00.000000Z","2026-01-01T00:00:00.000000Z",uid))

project_assignment_sql="""INSERT INTO project_role_assignments
(role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
VALUES(?,?,?,?,?,?)"""
must_accept("ProjectRoleAssignment positive interval",project_assignment_sql,
            (bytes([149])*16,bytes([150])*16,bytes([151])*16,"2026-01-01T00:00:00.000000Z","2026-01-02T00:00:00.000000Z",None))
must_reject("ProjectRoleAssignment empty interval",project_assignment_sql,
            (bytes([152])*16,bytes([153])*16,bytes([154])*16,"2026-01-01T00:00:00.000000Z","2026-01-01T00:00:00.000000Z",None))

delegation_sql="""INSERT INTO delegations
(delegation_id,project_id,delegator_participant_id,delegate_user_id,permission_code,
 object_type,object_id,valid_from,valid_to,status,created_at,revoked_at,reason,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
delegation_base=(bytes([155])*16,bytes([156])*16,bytes([157])*16,uid,"test.project",
                 "CONTRIBUTION_INPUT",bytes([158])*16,"2026-01-01T00:00:00.000000Z",
                 "2026-01-02T00:00:00.000000Z","ACTIVE","2026-01-01T00:00:00.000000Z",None,"Reason",uid)
must_accept("Delegation complete object scope and positive interval",delegation_sql,delegation_base)
must_reject("Delegation object type and ID must be paired",delegation_sql,
            (bytes([159])*16,)+delegation_base[1:5]+("CONTRIBUTION_INPUT",None)+delegation_base[7:])
must_reject("Delegation interval must be positive",delegation_sql,
            (bytes([160])*16,)+delegation_base[1:8]+("2026-01-01T00:00:00.000000Z",)+delegation_base[9:])
must_reject("Delegation revocation cannot precede creation",delegation_sql,
            (bytes([161])*16,)+delegation_base[1:11]+("2025-12-31T00:00:00.000000Z",)+delegation_base[12:])

audit_sql="""INSERT INTO audit_events
(audit_event_id,workspace_id,project_id,actor_user_id,action_code,object_type,object_id,
 occurred_at,result,denial_reason,delegation_id,context_reference)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"""
must_reject("Delegated AuditEvent requires Project scope",audit_sql,
            (bytes([162])*16,None,None,uid,"ACTION","OBJECT",bytes([164])*16,
             "2026-01-01T00:00:00.000000Z","SUCCESS",None,bytes([165])*16,None))

policy_sql="""INSERT INTO governance_policies
(governance_policy_id,project_id,version_no,status,valid_from,valid_to,decision_rules,
 created_at,created_by_user_id,approved_by_decision_id)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
policy_base=(bytes([166])*16,bytes([167])*16,1,"DRAFT","2026-01-01T00:00:00.000000Z",None,
             '{"schema_version":1}',"2026-01-01T00:00:00.000000Z",uid,None)
must_accept("GovernancePolicy positive version and open interval",policy_sql,policy_base)
must_reject("GovernancePolicy version must be positive",policy_sql,
            (bytes([168])*16,)+policy_base[1:2]+(0,)+policy_base[3:])
must_reject("GovernancePolicy interval must be positive",policy_sql,
            (bytes([169])*16,)+policy_base[1:5]+("2026-01-01T00:00:00.000000Z",)+policy_base[6:])

# GovernancePolicy intervals are half-open [valid_from, valid_to) and must
# not overlap within a Project. This is a command predicate: row-local CHECKs
# cannot detect overlaps between separate policy rows.
def governance_policy_interval_conflict(project_id, candidate_from, candidate_to, exclude_id=None):
    sql = """
    SELECT 1 FROM governance_policies p
    WHERE p.project_id=?
      AND (? IS NULL OR p.governance_policy_id<>?)
      AND (? IS NULL OR p.valid_from < ?)
      AND (p.valid_to IS NULL OR ? < p.valid_to)
    LIMIT 1
    """
    return db.execute(sql,(
        project_id,exclude_id,exclude_id,
        candidate_to,candidate_to,candidate_from
    )).fetchone() is not None

if not governance_policy_interval_conflict(
    policy_base[1],"2026-01-02T00:00:00.000000Z",
    "2026-01-03T00:00:00.000000Z"
):
    raise AssertionError("GovernancePolicy overlapping interval guard missed overlap")
if governance_policy_interval_conflict(
    bytes([168])*16,"2026-01-02T00:00:00.000000Z",
    "2026-01-03T00:00:00.000000Z"
):
    raise AssertionError("GovernancePolicy interval guard crossed Project scope")
db.execute("UPDATE governance_policies SET valid_to=? WHERE governance_policy_id=?",
           ("2026-01-10T00:00:00.000000Z",policy_base[0]))
if governance_policy_interval_conflict(
    policy_base[1],"2026-01-10T00:00:00.000000Z",
    "2026-01-20T00:00:00.000000Z"
):
    raise AssertionError("GovernancePolicy half-open adjacent intervals must not conflict")
db.execute("UPDATE governance_policies SET valid_to=NULL WHERE governance_policy_id=?",
           (policy_base[0],))

decision_sql="""INSERT INTO governance_decisions
(governance_decision_id,project_id,governance_policy_id,decision_type,subject,description,
 options,current_round_no,status,opened_at,voting_deadline,overall_voting_deadline,closed_at,result,close_reason,
 created_by_user_id,closed_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"""
decision_base=(bytes([170])*16,bytes([167])*16,bytes([171])*16,"TEST","Decision",None,
               '{"schema_version":1,"options":[{"key":"A","label":"Option A"},{"key":"B","label":"Option B"}]}',1,"DRAFT",None,None,None,None,None,None,uid,None)
must_accept("GovernanceDecision initial round",decision_sql,decision_base)
default_decision_id = bytes([195])*16
must_accept("GovernanceDecision defaults current_round_no to one",
            """INSERT INTO governance_decisions
            (governance_decision_id,project_id,governance_policy_id,decision_type,
             subject,options,status,created_by_user_id)
            VALUES(?,?,?,?,?,?,?,?)""",
            (default_decision_id,bytes([167])*16,bytes([171])*16,"TEST","Default round",
             '{"schema_version":1,"options":[{"key":"A","label":"Option A"},{"key":"B","label":"Option B"}]}',"DRAFT",uid))
if db.execute("SELECT current_round_no FROM governance_decisions WHERE governance_decision_id=?",
              (default_decision_id,)).fetchone()[0] != 1:
    raise AssertionError("GovernanceDecision current_round_no default must be 1")
must_reject("GovernanceDecision current_round_no starts at one",decision_sql,
            (bytes([172])*16,)+decision_base[1:7]+(0,)+decision_base[8:])
must_accept("GovernanceDecision accepts maximum 10 rounds",
            decision_sql,(bytes([174])*16,)+decision_base[1:7]+(10,)+decision_base[8:])
must_reject("GovernanceDecision rejects round above MVP maximum",
            decision_sql,(bytes([175])*16,)+decision_base[1:7]+(11,)+decision_base[8:])
must_reject("GovernanceDecision deadline after opened_at",decision_sql,
            (bytes([173])*16,)+decision_base[1:9]+("2026-01-02T00:00:00.000000Z","2026-01-02T00:00:00.000000Z")+decision_base[11:])
must_reject("GovernanceDecision status catalog is closed",decision_sql,
            (bytes([176])*16,)+decision_base[1:8]+("CANCELLED",)+decision_base[9:])
must_reject("GovernanceDecision options require schema version 1",decision_sql,
            (bytes([177])*16,)+decision_base[1:6]+('{"options":[{"key":"A","label":"A"}]}',)+decision_base[7:])
must_reject("GovernanceDecision options require key and label objects",decision_sql,
            (bytes([178])*16,)+decision_base[1:6]+('{"schema_version":1,"options":["A","B"]}',)+decision_base[7:])
must_reject("GovernanceDecision options require unique keys",decision_sql,
            (bytes([179])*16,)+decision_base[1:6]+('{"schema_version":1,"options":[{"key":"A","label":"A"},{"key":"A","label":"Again"}]}',)+decision_base[7:])
must_reject("GovernanceDecision OPEN requires opening timestamp and deadline",decision_sql,
            (bytes([180])*16,)+decision_base[1:8]+("OPEN",)+decision_base[9:])
must_reject("GovernanceDecision CLOSED requires structured result",decision_sql,
            (bytes([181])*16,)+decision_base[1:8]+("CLOSED",)+("2026-01-01T00:00:00.000000Z","2026-01-02T00:00:00.000000Z","2026-01-20T00:00:00.000000Z","2026-01-02T00:00:00.000000Z",None,None)+decision_base[15:])
must_reject("GovernanceDecision CLOSED requires explicit NO_WINNER or WINNER result",decision_sql,
            (bytes([182])*16,)+decision_base[1:8]+("CLOSED",)+("2026-01-01T00:00:00.000000Z","2026-01-02T00:00:00.000000Z","2026-01-20T00:00:00.000000Z","2026-01-02T00:00:00.000000Z",'{"schema_version":1,"outcome":"NO_QUORUM"}',None)+decision_base[15:])
opened_decision=(bytes([183])*16,)+decision_base[1:8]+("OPEN","2026-01-01T00:00:00.000000Z","2026-01-02T00:00:00.000000Z","2026-01-20T00:00:00.000000Z",None,None,None)+decision_base[15:]
must_accept("GovernanceDecision valid OPEN lifecycle row",decision_sql,opened_decision)
must_reject("GovernanceDecision cannot change its fixed deadline", 
            "UPDATE governance_decisions SET voting_deadline=? WHERE governance_decision_id=?",
            ("2026-01-03T00:00:00.000000Z",bytes([183])*16))
must_accept("GovernanceDecision closes with explicit NO_WINNER",
            "UPDATE governance_decisions SET status='CLOSED',closed_at=?,result=? WHERE governance_decision_id=?",
            ("2026-01-02T00:00:00.000000Z",'{"schema_version":1,"outcome":"NO_WINNER"}',bytes([183])*16))
must_reject("GovernanceDecision CLOSED is terminal",
            "UPDATE governance_decisions SET status='OPEN' WHERE governance_decision_id=?",
            (bytes([183])*16,))

electorate_sql="""INSERT INTO governance_electorate_entries
(governance_electorate_entry_id,project_id,governance_decision_id,project_participant_id,
 applied_weight,eligibility_status,eligibility_reason,captured_at)
VALUES(?,?,?,?,?,?,?,?)"""
electorate_base=(bytes([174])*16,bytes([167])*16,bytes([170])*16,bytes([175])*16,
                 "1.0","ELIGIBLE","Eligible","2026-01-01T00:00:00.000000Z")
must_accept("GovernanceElectorateEntry row",electorate_sql,electorate_base)
must_reject("GovernanceElectorateEntry one row per decision and participant",electorate_sql,
            (bytes([176])*16,)+electorate_base[1:])
must_reject("GovernanceElectorateEntry eligibility catalog is closed",electorate_sql,
            (bytes([177])*16,)+electorate_base[1:5]+("PENDING",)+electorate_base[6:])

vote_sql="""INSERT INTO governance_votes
(governance_vote_id,governance_decision_id,round_no,project_participant_id,version_no,
 valid_from,valid_to,vote_status,vote_value,applied_weight,comment,created_by_user_id,created_at)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"""
vote_base=(bytes([177])*16,bytes([170])*16,1,bytes([175])*16,1,
           "2026-01-01T00:00:00.000000Z",None,"ACTIVE","A","1.0",None,uid,"2026-01-01T00:00:00.000000Z")
must_accept("GovernanceVote active current version",vote_sql,vote_base)
must_reject("GovernanceVote one current version per participant and round",vote_sql,
            (bytes([178])*16,)+vote_base[1:4]+(2,)+vote_base[5:])
must_reject("GovernanceVote ACTIVE requires value",vote_sql,
            (bytes([179])*16,)+vote_base[1:3]+(bytes([189])*16,)+vote_base[4:7]+("ACTIVE",None)+vote_base[9:])
db.execute("UPDATE governance_votes SET valid_to=? WHERE governance_vote_id=?",
           ("2026-01-02T00:00:00.000000Z",bytes([177])*16))
must_accept("GovernanceVote WITHDRAWN has no value after closing prior version",vote_sql,
            (bytes([180])*16,)+vote_base[1:4]+(2,"2026-01-02T00:00:00.000000Z",None,"WITHDRAWN",None)+vote_base[9:])
must_reject("GovernanceVote WITHDRAWN forbids value",vote_sql,
            (bytes([181])*16,)+vote_base[1:3]+(bytes([190])*16,)+vote_base[4:7]+("WITHDRAWN","A")+vote_base[9:])
must_reject("GovernanceVote interval must be positive",vote_sql,
            (bytes([182])*16,)+vote_base[1:3]+(bytes([191])*16,)+vote_base[4:6]+("2026-01-01T00:00:00.000000Z",)+vote_base[7:])

draw_sql="""INSERT INTO governance_random_draws
(governance_random_draw_id,governance_decision_id,round_no,draw_purpose,candidates,
 algorithm_id,algorithm_version,seed_commitment,revealed_seed,selected_candidate,drawn_at)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""
draw_base=(bytes([183])*16,bytes([170])*16,1,"TIE_WINNER",'["A","B"]',"TEST","1",
           bytes([184])*32,None,"A","2026-01-01T00:00:00.000000Z")
must_accept("GovernanceRandomDraw array and 32-byte commitment",draw_sql,draw_base)
must_reject("GovernanceRandomDraw candidates must be array",draw_sql,
            (bytes([185])*16,)+draw_base[1:4]+('{"A":1,"B":2}',)+draw_base[5:])
must_reject("GovernanceRandomDraw commitment must be 32 bytes",draw_sql,
            (bytes([186])*16,)+draw_base[1:7]+(bytes([187])*31,)+draw_base[8:])
must_reject("GovernanceRandomDraw revealed seed max 128 bytes",draw_sql,
            (bytes([188])*16,)+draw_base[1:8]+(bytes([189])*129,)+draw_base[9:])
must_reject("GovernanceRandomDraw commitment must be 32 bytes",draw_sql,
            (bytes([186])*16,)+draw_base[1:7]+(bytes([187])*31,)+draw_base[8:])
must_reject("GovernanceRandomDraw unique per decision and round",draw_sql,
            (bytes([188])*16,)+draw_base[1:])

must_reject("GovernanceRandomDraw invalid purpose",draw_sql,
            (bytes([189])*16,)+draw_base[1:3]+("UNKNOWN",)+draw_base[4:])
must_reject("GovernanceRandomDraw round starts at one",draw_sql,
            (bytes([190])*16,)+draw_base[1:2]+(0,)+draw_base[3:])
must_reject("GovernanceVote round starts at one",vote_sql,
            (bytes([191])*16,)+vote_base[1:2]+(0,)+vote_base[3:])
must_reject("GovernanceVote version starts at one",vote_sql,
            (bytes([192])*16,)+vote_base[1:4]+(0,)+vote_base[5:])
weight_assignment_sql="""INSERT INTO voting_weight_assignments
(voting_weight_assignment_id,project_participant_id,weight,valid_from,valid_to,
 assigned_by_user_id,reason,created_at)
VALUES(?,?,?,?,?,?,?,?)"""
must_accept("VotingWeightAssignment positive interval",weight_assignment_sql,
            (bytes([193])*16,bytes([194])*16,"1.0","2026-01-01T00:00:00.000000Z",
             "2026-01-02T00:00:00.000000Z",uid,"Initial","2026-01-01T00:00:00.000000Z"))
must_reject("VotingWeightAssignment empty interval",weight_assignment_sql,
            (bytes([195])*16,bytes([196])*16,"1.0","2026-01-01T00:00:00.000000Z",
             "2026-01-01T00:00:00.000000Z",uid,"Invalid","2026-01-01T00:00:00.000000Z"))


# AgreementTerm typed PD-04 shape and WorkLog/ProjectDecision/profile integrity checks.
term_sql="""INSERT INTO agreement_terms
(agreement_term_id,agreement_version_id,term_type,rate_amount,currency_code,
 risk_coefficient,unit,parameters,description)
VALUES(?,?,?,?,?,?,?,?,?)"""
must_accept("AgreementTerm HOURLY_RATE",term_sql,
            (bytes([200])*16,bytes([201])*16,"HOURLY_RATE","100.00","EUR",None,"HOUR",None,None))
must_accept("AgreementTerm RISK_COEFFICIENT",term_sql,
            (bytes([202])*16,bytes([203])*16,"RISK_COEFFICIENT",None,None,"1.25",None,None,None))
must_reject("AgreementTerm rejects mixed typed values",term_sql,
            (bytes([204])*16,bytes([205])*16,"HOURLY_RATE","100.00","EUR","1.25","HOUR",None,None))
must_reject("AgreementTerm rejects partial hourly rate",term_sql,
            (bytes([206])*16,bytes([207])*16,"HOURLY_RATE","100.00",None,None,"HOUR",None,None))
must_reject("AgreementTerm rejects unknown term type",term_sql,
            (bytes([208])*16,bytes([209])*16,"UNKNOWN",None,None,"1.25",None,None,None))

work_log_sql="""INSERT INTO work_logs
(work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
 created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"""
wl_base=(bytes([210])*16,bytes([211])*16,None,bytes([212])*16,None,uid,
         "2026-01-01T10:00:00.000000Z","2026-01-01T11:00:00.000000Z","1","HOUR",None,
         "2026-01-01T11:00:00.000000Z","ACTIVE")
must_accept("WorkLog valid temporal and quantity shape",work_log_sql,wl_base)
must_reject("WorkLog ended_at before started_at",work_log_sql,
            (bytes([213])*16,)+wl_base[1:7]+("2026-01-01T09:59:59.000000Z",)+wl_base[8:])
must_reject("WorkLog quantity requires unit",work_log_sql,
            (bytes([214])*16,)+wl_base[1:9]+(None,)+wl_base[10:])
must_reject("WorkLog status catalog",work_log_sql,
            (bytes([215])*16,)+wl_base[1:12]+("INVALID",))

revision_sql="""INSERT INTO work_log_revisions
(work_log_revision_id,work_log_id,previous_values,changed_by_user_id,changed_at,reason,change_type)
VALUES(?,?,?,?,?,?,?)"""
must_accept("WorkLogRevision UPDATE",revision_sql,
            (bytes([216])*16,bytes([210])*16,'{"title":"before"}',uid,
             "2026-01-01T12:00:00.000000Z","Correction","UPDATE"))
must_reject("WorkLogRevision rejects unknown change_type",revision_sql,
            (bytes([217])*16,bytes([210])*16,'{"title":"before"}',uid,
             "2026-01-01T12:00:00.000000Z","Correction","DELETE"))

project_decision_sql="""INSERT INTO project_decisions
(project_decision_id,project_id,title,decision_text,rationale,recorded_by_user_id,
 recorded_at,status,supersedes_decision_id)
VALUES(?,?,?,?,?,?,?,?,?)"""
pd_a,pd_b=bytes([218])*16,bytes([219])*16
must_accept("ProjectDecision root",project_decision_sql,
            (pd_a,bytes([220])*16,"Decision","Original",None,uid,
             "2026-01-01T00:00:00.000000Z","RECORDED",None))
must_reject("ProjectDecision rejects self-link",project_decision_sql,
            (pd_b,bytes([220])*16,"Decision","Changed",None,uid,
             "2026-01-02T00:00:00.000000Z","RECORDED",pd_b))
must_reject("ProjectDecision status catalog",project_decision_sql,
            (bytes([221])*16,bytes([220])*16,"Decision","Changed",None,uid,
             "2026-01-02T00:00:00.000000Z","INVALID",None))

decision_participant_sql="""INSERT INTO project_decision_participants
(project_decision_participant_id,project_id,project_decision_id,project_participant_id,
 participation_role,acknowledgement_status,acknowledged_at,comment)
VALUES(?,?,?,?,?,?,?,?)"""
dp_base=(bytes([222])*16,bytes([220])*16,pd_a,bytes([223])*16,
         "DISCUSSANT","PENDING",None,None)
must_accept("ProjectDecisionParticipant pending acknowledgement",decision_participant_sql,dp_base)
must_accept("ProjectDecisionParticipant acknowledged transition",
            """UPDATE project_decision_participants
               SET acknowledgement_status=?, acknowledged_at=?
               WHERE project_decision_participant_id=?""",
            ("ACKNOWLEDGED","2026-01-02T00:00:00.000000Z",bytes([222])*16))
must_reject("ProjectDecisionParticipant ACKNOWLEDGED requires timestamp",
            """UPDATE project_decision_participants
               SET acknowledgement_status=?, acknowledged_at=NULL
               WHERE project_decision_participant_id=?""",
            ("ACKNOWLEDGED",bytes([222])*16))
must_reject("ProjectDecisionParticipant PENDING forbids timestamp",
            """INSERT INTO project_decision_participants
               (project_decision_participant_id,project_id,project_decision_id,
                project_participant_id,participation_role,acknowledgement_status,
                acknowledged_at,comment)
               VALUES(?,?,?,?,?,?,?,?)""",
            (bytes([226])*16,bytes([220])*16,pd_a,bytes([227])*16,
             "DISCUSSANT","PENDING","2026-01-02T00:00:00.000000Z",None))
must_reject("ProjectDecisionParticipant duplicate participant per decision",decision_participant_sql,
            (bytes([228])*16,)+dp_base[1:])

profile_version_sql="""INSERT INTO project_process_profile_versions
(project_process_profile_version_id,project_id,version_no,profile_code,specification_revision,
 valid_from,created_by_user_id,created_at,reason)
VALUES(?,?,?,?,?,?,?,?,?)"""
pv_base=(bytes([228])*16,bytes([229])*16,1,"BASIC","v1","2026-01-01T00:00:00.000000Z",uid,
         "2026-01-01T00:00:00.000000Z","Initial")
must_accept("ProjectProcessProfileVersion BASIC",profile_version_sql,pv_base)
must_reject("ProjectProcessProfileVersion duplicate project version",profile_version_sql,
            (bytes([230])*16,)+pv_base[1:])
must_reject("ProjectProcessProfileVersion invalid profile",profile_version_sql,
            (bytes([231])*16,)+pv_base[1:3]+("INVALID",)+pv_base[4:])

profile_assignment_sql="""INSERT INTO contribution_input_profile_assignments
(contribution_input_profile_assignment_id,project_id,contribution_input_id,
 project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason)
VALUES(?,?,?,?,?,?,?,?)"""
pa_base=(bytes([232])*16,bytes([233])*16,bytes([234])*16,bytes([235])*16,
         "2026-01-01T00:00:00.000000Z",None,uid,"Initial")
must_accept("ProfileAssignment current row",profile_assignment_sql,pa_base)
must_reject("ProfileAssignment second current row per Input",profile_assignment_sql,
            (bytes([236])*16,)+pa_base[1:])
must_accept("ProfileAssignment historical closed row",profile_assignment_sql,
            (bytes([237])*16,)+pa_base[1:4]+("2025-12-01T00:00:00.000000Z","2025-12-31T00:00:00.000000Z")+pa_base[6:])
must_reject("ProfileAssignment interval must be positive",profile_assignment_sql,
            (bytes([238])*16,)+pa_base[1:5]+("2026-01-01T00:00:00.000000Z",)+pa_base[6:])

evidence_sql="""INSERT INTO evidence
(evidence_id,project_id,owner_user_id,evidence_type,storage_provider,uri_or_storage_key,
 filename,mime_type,size_bytes,description,created_at,checksum)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"""
evidence_base=(bytes([239])*16,bytes([240])*16,uid,"DOCUMENT","S3","key",
               None,"application/pdf","10",None,"2026-01-01T00:00:00.000000Z",bytes([241])*32)
must_accept("Evidence 32-byte binary checksum",evidence_sql,evidence_base)
must_reject("Evidence checksum must be 32-byte BLOB",evidence_sql,
            (bytes([242])*16,)+evidence_base[1:11]+(bytes([243])*31,))

must_accept("Evidence size permits zero bytes",evidence_sql,
            (bytes([244])*16,)+evidence_base[1:8]+("0",)+evidence_base[9:])
must_reject("Evidence size rejects leading zero",evidence_sql,
            (bytes([247])*16,)+evidence_base[1:8]+("010",)+evidence_base[9:])
must_reject("Evidence size rejects multiple zero digits",evidence_sql,
            (bytes([248])*16,)+evidence_base[1:8]+("00",)+evidence_base[9:])
must_reject("Evidence size rejects leading zero",evidence_sql,
            (bytes([247])*16,)+evidence_base[1:8]+("010",)+evidence_base[9:])
must_reject("Evidence size rejects multiple zero digits",evidence_sql,
            (bytes([248])*16,)+evidence_base[1:8]+("00",)+evidence_base[9:])
must_accept("Evidence size preserves unsigned BIGINT maximum",evidence_sql,
            (bytes([245])*16,)+evidence_base[1:8]+("18446744073709551615",)+evidence_base[9:])
must_reject("Evidence size rejects negative value",evidence_sql,
            (bytes([246])*16,)+evidence_base[1:8]+("-1",)+evidence_base[9:])
must_reject("Evidence size rejects nonnumeric text",evidence_sql,
            (bytes([247])*16,)+evidence_base[1:8]+("ten",)+evidence_base[9:])
must_reject("Evidence size rejects unsigned BIGINT overflow",evidence_sql,
            (bytes([248])*16,)+evidence_base[1:8]+("18446744073709551616",)+evidence_base[9:])

input_evidence_sql="""INSERT INTO contribution_input_evidence
(contribution_input_evidence_id,project_id,contribution_input_id,evidence_id,relation_description)
VALUES(?,?,?,?,?)"""
ie_base=(bytes([244])*16,bytes([245])*16,bytes([246])*16,bytes([247])*16,None)
must_accept("ContributionInputEvidence link",input_evidence_sql,ie_base)
must_reject("ContributionInputEvidence duplicate input/evidence pair",input_evidence_sql,
            (bytes([248])*16,)+ie_base[1:])
measurement_evidence_sql="""INSERT INTO measurement_evidence
(measurement_evidence_id,project_id,measurement_record_id,evidence_id,relation_description)
VALUES(?,?,?,?,?)"""
me_base=(bytes([249])*16,bytes([250])*16,bytes([251])*16,bytes([252])*16,None)
must_accept("MeasurementEvidence link",measurement_evidence_sql,me_base)
must_reject("MeasurementEvidence duplicate measurement/evidence pair",measurement_evidence_sql,
            (bytes([253])*16,)+me_base[1:])

# Active lock is unique per typed resource; released locks may be followed by a new lock.
lock_cols = """(review_lock_id,work_log_correction_id,resource_type,resource_id,
 contribution_input_id,acquired_at,released_at)"""
lock_sql = "INSERT INTO review_lock_registry "+lock_cols+" VALUES(?,?,?,?,?,?,?)"
resource = bytes([21])*16
must_accept("first active lock", lock_sql,
            (bytes([22])*16, bytes([23])*16, "CONTRIBUTION_INPUT", resource, resource, "2026-01-01T00:00:00.000000Z", None))
must_reject("duplicate active lock", lock_sql,
            (bytes([24])*16, bytes([25])*16, "CONTRIBUTION_INPUT", resource, resource, "2026-01-01T00:00:00.000000Z", None))
db.execute("UPDATE review_lock_registry SET released_at='2026-01-02T00:00:00.000000Z'")
must_accept("reacquire released lock", lock_sql,
            (bytes([26])*16, bytes([27])*16, "CONTRIBUTION_INPUT", resource, resource, "2026-01-03T00:00:00.000000Z", None))
must_reject("lock resource type/column mismatch", lock_sql,
            (bytes([28])*16, bytes([29])*16, "WORK_LOG", resource, resource, "2026-01-01T00:00:00.000000Z", None))

# Ledger amount/quantity representation is an XOR pair.
ledger_sql = """INSERT INTO contribution_ledger_entries
(ledger_entry_id,project_id,project_participant_id,entry_type,balance_type_id,
 quantity,unit,amount,currency,occurred_at,recorded_at,source_reference,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"""
ledger_prefix = (bytes([31])*16, bytes([32])*16, bytes([33])*16, "ADJUSTMENT", bytes([34])*16)
ledger_suffix = ("2026-01-01T00:00:00.000000Z","2026-01-01T00:00:00.000000Z","test",uid)
must_accept("ledger quantity form", ledger_sql,
            ledger_prefix+("1.2500","HOUR",None,None)+ledger_suffix)
must_accept("ledger amount form", ledger_sql,
            (bytes([35])*16,)+ledger_prefix[1:]+(None,None,"12.50","USD")+ledger_suffix)
must_reject("ledger mixed quantity and amount", ledger_sql,
            (bytes([36])*16,)+ledger_prefix[1:]+("1","HOUR","12","USD")+ledger_suffix)
must_reject("ledger incomplete quantity pair", ledger_sql,
            (bytes([37])*16,)+ledger_prefix[1:]+("1",None,None,None)+ledger_suffix)
must_reject("ledger empty measurement", ledger_sql,
            (bytes([38])*16,)+ledger_prefix[1:]+(None,None,None,None)+ledger_suffix)

# AgreementVersion / MethodVersion calendar interval and version identity checks.
agreement_sql = """INSERT INTO agreement_versions
(agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
 raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
agreement_base = (bytes([61])*16, bytes([62])*16, 1, "DRAFT",
                  "2026-01-01", "2026-01-01", "raw", "parameterized",
                  "2026-01-01T00:00:00.000000Z", uid)
must_accept("AgreementVersion same-day inclusive end", agreement_sql, agreement_base)
must_reject("AgreementVersion DATE rejects invalid calendar date",agreement_sql,
            (bytes([196])*16,bytes([62])*16,4,"DRAFT","2026-02-30",None,
             "raw","parameterized","2026-01-01T00:00:00.000000Z",uid))
must_reject("AgreementVersion version_no must be positive", agreement_sql,
            (bytes([63])*16, bytes([62])*16, 0, "DRAFT", "2026-01-01", None,
             "raw", "parameterized", "2026-01-01T00:00:00.000000Z", uid))
must_reject("AgreementVersion end cannot precede start", agreement_sql,
            (bytes([64])*16, bytes([62])*16, 2, "DRAFT", "2026-01-02", "2026-01-01",
             "raw", "parameterized", "2026-01-01T00:00:00.000000Z", uid))

agreement_hash_sql = """INSERT INTO agreement_versions
(agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
 raw_agreed_text,parameterized_agreed_text,raw_text_hash,parameterized_text_hash,
 created_at,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"""
agreement_hash_base = (bytes([192])*16,bytes([62])*16,3,"DRAFT","2026-01-03",None,
                       "raw","parameterized",b"raw-hash",b"parameterized-hash",
                       "2026-01-03T00:00:00.000000Z",uid)
must_accept("AgreementVersion hashes use bounded BLOB",agreement_hash_sql,agreement_hash_base)
must_reject("AgreementVersion raw hash rejects TEXT",agreement_hash_sql,
            (bytes([193])*16,)+agreement_hash_base[1:8]+("text-hash",)+agreement_hash_base[9:])
must_reject("AgreementVersion raw hash max 64 bytes",agreement_hash_sql,
            (bytes([196])*16,)+agreement_hash_base[1:8]+(b"x"*65,)+agreement_hash_base[9:])
must_reject("AgreementVersion parameterized hash max 64 bytes",agreement_hash_sql,
            (bytes([194])*16,)+agreement_hash_base[1:9]+(b"x"*65,)+agreement_hash_base[10:])

method_sql = """INSERT INTO method_versions
(method_version_id,measurement_method_id,version_no,status,definition,
 valid_from,valid_to,created_at,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?)"""
method_base = (bytes([65])*16, bytes([66])*16, 1, "ACTIVE", '{"schema_version":1}',
               "2026-01-01", "2026-01-02", "2026-01-01T00:00:00.000000Z", uid)
must_accept("MethodVersion positive half-open interval", method_sql, method_base)
must_reject("MethodVersion interval must be non-empty", method_sql,
            (bytes([67])*16, bytes([66])*16, 2, "ACTIVE", '{"schema_version":1}',
             "2026-01-01", "2026-01-01", "2026-01-01T00:00:00.000000Z", uid))
must_reject("MethodVersion version_no must be positive", method_sql,
            (bytes([68])*16, bytes([66])*16, 0, "ACTIVE", '{"schema_version":1}',
             "2026-01-01", None, "2026-01-01T00:00:00.000000Z", uid))
must_reject("MethodVersion number unique within method", method_sql,
            (bytes([69])*16, bytes([66])*16, 1, "ACTIVE", '{"schema_version":1}',
             "2026-01-03", None, "2026-01-01T00:00:00.000000Z", uid))

measurement_sql = """INSERT INTO measurement_records
(measurement_record_id,project_id,contribution_input_id,method_version_id,
 measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
 supersedes_measurement_record_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""
measurement_base = (bytes([70])*16, bytes([71])*16, bytes([72])*16,
                    bytes([73])*16, "10.5", "HOUR", "2026-01-01T00:00:00.000000Z",
                    "2026-01-01T00:00:00.000000Z", "ACTIVE", uid)
must_reject("MeasurementRecord cannot supersede itself", measurement_sql,
            measurement_base+(bytes([70])*16,))
must_accept("MeasurementRecord supersedes same-input predecessor", measurement_sql,
            measurement_base+(bytes([74])*16,))
must_reject("Measurement predecessor cannot have two direct successors", measurement_sql,
            (bytes([75])*16,)+measurement_base[1:]+(bytes([74])*16,))

# LedgerCorrection: all legs are distinct and each source/reversal/replacement
# participates in at most one correction. FK is disabled for this row-level test.
correction_sql = """INSERT INTO contribution_ledger_corrections
(ledger_correction_id,project_id,source_entry_id,reversal_entry_id,
 replacement_entry_id,reason,created_by_user_id,created_at)
VALUES(?,?,?,?,?,?,?,?)"""
correction_base = (bytes([41])*16, bytes([42])*16, bytes([43])*16, bytes([44])*16,
                   bytes([45])*16, "Correction reason", uid, "2026-01-01T00:00:00.000000Z")
must_accept("LedgerCorrection with distinct legs", correction_sql, correction_base)
must_reject("LedgerCorrection cannot reuse source as reversal", correction_sql,
            (bytes([46])*16, bytes([42])*16, bytes([47])*16, bytes([47])*16,
             None, "Reason", uid, "2026-01-01T00:00:00.000000Z"))
must_reject("LedgerCorrection cannot reuse source as replacement", correction_sql,
            (bytes([48])*16, bytes([42])*16, bytes([49])*16, bytes([50])*16,
             bytes([49])*16, "Reason", uid, "2026-01-01T00:00:00.000000Z"))
must_reject("LedgerEntry source cannot be corrected twice", correction_sql,
            (bytes([51])*16, bytes([42])*16, bytes([43])*16, bytes([52])*16,
             None, "Reason", uid, "2026-01-01T00:00:00.000000Z"))
must_reject("LedgerEntry reversal cannot be reused", correction_sql,
            (bytes([53])*16, bytes([42])*16, bytes([54])*16, bytes([44])*16,
             None, "Reason", uid, "2026-01-01T00:00:00.000000Z"))
must_accept("LedgerCorrection replacement is optional", correction_sql,
            (bytes([55])*16, bytes([42])*16, bytes([56])*16, bytes([57])*16,
             None, "Reason", uid, "2026-01-01T00:00:00.000000Z"))
must_accept("Current replacement may become next correction source", correction_sql,
            (bytes([58])*16, bytes([42])*16, bytes([45])*16, bytes([59])*16,
             None, "Reason", uid, "2026-01-01T00:00:00.000000Z"))
must_reject("LedgerEntry replacement leg cannot be reused", correction_sql,
            (bytes([60])*16, bytes([42])*16, bytes([61])*16, bytes([62])*16,
             bytes([45])*16, "Reason", uid, "2026-01-01T00:00:00.000000Z"))

# WorkLogCorrection row-level shape and closed-review metadata.
correction_worklog_sql = """INSERT INTO work_log_corrections
(work_log_correction_id,project_id,source_work_log_id,replacement_work_log_id,
 correction_type,reason,corrected_by_user_id,corrected_at,downstream_review_status,
 reviewed_by_user_id,reviewed_at)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""
must_accept("WorkLogCorrection REPLACE with replacement", correction_worklog_sql,
            (bytes([110])*16, bytes([111])*16, bytes([112])*16, bytes([113])*16,
             "REPLACE", "Reason", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_reject("WorkLogCorrection REPLACE requires replacement", correction_worklog_sql,
            (bytes([114])*16, bytes([111])*16, bytes([114])*16, None, "REPLACE",
             "Reason", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_accept("WorkLogCorrection CANCEL without replacement", correction_worklog_sql,
            (bytes([115])*16, bytes([111])*16, bytes([115])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_reject("WorkLogCorrection CANCEL forbids replacement", correction_worklog_sql,
            (bytes([116])*16, bytes([111])*16, bytes([116])*16, bytes([117])*16,
             "CANCEL", "Reason", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_reject("WorkLogCorrection source has one direct correction", correction_worklog_sql,
            (bytes([132])*16, bytes([111])*16, bytes([112])*16, bytes([133])*16,
             "REPLACE", "Reason", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_reject("WorkLogCorrection replacement has one parent", correction_worklog_sql,
            (bytes([134])*16, bytes([111])*16, bytes([135])*16, bytes([113])*16,
             "REPLACE", "Reason", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_reject("WorkLogCorrection unknown status rejected", correction_worklog_sql,
            (bytes([118])*16, bytes([111])*16, bytes([118])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00.000000Z", "UNKNOWN", None, None))
must_reject("closed WorkLogCorrection review requires reviewer and time",
            correction_worklog_sql,
            (bytes([119])*16, bytes([111])*16, bytes([119])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00.000000Z", "COMPLETED", None, None))
must_reject("WorkLogCorrection reviewer and timestamp must be paired",
            correction_worklog_sql,
            (bytes([130])*16, bytes([111])*16, bytes([130])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00.000000Z", "PENDING", uid, None))
must_reject("NOT_APPLICABLE WorkLogCorrection has no reviewer",
            correction_worklog_sql,
            (bytes([131])*16, bytes([111])*16, bytes([131])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00.000000Z", "NOT_APPLICABLE", uid,
             "2026-01-02T00:00:00.000000Z"))

# ReviewerAssignment row-level lifecycle and active uniqueness.
assignment_sql = """INSERT INTO work_log_correction_reviewer_assignments
(work_log_correction_reviewer_assignment_id,project_id,work_log_correction_id,
 reviewer_project_participant_id,assigned_by_project_participant_id,assigned_at,
 assignment_reason,revoked_at,revoked_by_project_participant_id,revocation_reason)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
assignment_base = (bytes([120])*16, bytes([121])*16, bytes([122])*16,
                   bytes([123])*16, bytes([124])*16, "2026-01-01T00:00:00.000000Z",
                   "Assigned for review", None, None, None)
must_accept("ReviewerAssignment active row", assignment_sql, assignment_base)
must_reject("ReviewerAssignment one active row per correction", assignment_sql,
            (bytes([125])*16,)+assignment_base[1:])
must_reject("ReviewerAssignment revoke metadata must be all present",
            assignment_sql,
            (bytes([126])*16,)+assignment_base[1:7]+
            ("2026-01-02T00:00:00.000000Z", bytes([127])*16, None))
must_reject("ReviewerAssignment revoked_at must be after assigned_at",
            assignment_sql,
            (bytes([128])*16,)+assignment_base[1:7]+
            ("2026-01-01T00:00:00.000000Z", bytes([127])*16, "Revoked"))
db.execute("""UPDATE work_log_correction_reviewer_assignments
SET revoked_at=?,revoked_by_project_participant_id=?,revocation_reason=?
WHERE work_log_correction_reviewer_assignment_id=?""",
           ("2026-01-02T00:00:00.000000Z", bytes([127])*16, "Reassigned", bytes([120])*16))
must_accept("ReviewerAssignment new active row after revocation", assignment_sql,
            (bytes([129])*16,)+assignment_base[1:])

# Re-run selected MeasurementRecord checks with FK enforcement enabled.
# The earlier row-level probes intentionally disabled FKs to isolate CHECK/UNIQUE behavior.
fk_db = sqlite3.connect(":memory:")
fk_db.execute("PRAGMA foreign_keys=ON")
fk_db.executescript(DDL)
drop_result_immutability_guards(fk_db)

def fk_must_reject(label, sql, params=()):
    try:
        fk_db.execute(sql, params)
    except sqlite3.IntegrityError:
        return
    raise AssertionError(f"{label}: invalid row was accepted")

def fk_must_accept(label, sql, params=()):
    try:
        fk_db.execute(sql, params)
    except sqlite3.IntegrityError as exc:
        raise AssertionError(f"{label}: valid row rejected: {exc}") from exc

def assert_guard_clean(label, sql, params=()):
    rows = fk_db.execute(sql, params).fetchall()
    if rows:
        raise AssertionError(f"{label}: command guard flagged valid fixture rows: {rows!r}")

def assert_guard_flags(label, sql, params=()):
    rows = fk_db.execute(sql, params).fetchall()
    if not rows:
        raise AssertionError(f"{label}: command guard did not detect invalid fixture")
    return rows

def assert_db_guard_clean(label, sql, params=()):
    rows = db.execute(sql, params).fetchall()
    if rows:
        raise AssertionError(f"{label}: command guard flagged valid fixture rows: {rows!r}")

def assert_db_guard_flags(label, sql, params=()):
    rows = db.execute(sql, params).fetchall()
    if not rows:
        raise AssertionError(f"{label}: command guard did not detect invalid fixture")
    return rows

fk_user = bytes([200])*16
fk_workspace = bytes([201])*16
fk_project = bytes([202])*16
fk_participant = bytes([203])*16
fk_type = bytes([204])*16
fk_method = bytes([205])*16
fk_method_version = bytes([206])*16
fk_input = bytes([207])*16
fk_db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
              (fk_user,"ACTIVE","2026-01-01T00:00:00.000000Z"))
fk_db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
              (fk_workspace,"Test workspace","ACTIVE","2026-01-01T00:00:00.000000Z"))
fk_db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
              (fk_project,fk_workspace,"Test project","ACTIVE","2026-01-01T00:00:00.000000Z"))
fk_db.execute("""INSERT INTO project_participants
(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)""",
              (fk_participant,fk_project,fk_user,"ACTIVE","2026-01-01T00:00:00.000000Z"))
fk_db.execute("""INSERT INTO contribution_types
(contribution_type_id,code,name,status) VALUES(?,?,?,?)""",
              (fk_type,"TEST_TYPE","Test type","ACTIVE"))
fk_db.execute("""INSERT INTO measurement_methods
(measurement_method_id,code,name,status) VALUES(?,?,?,?)""",
              (fk_method,"TEST_METHOD","Test method","ACTIVE"))
fk_db.execute("""INSERT INTO method_versions
(method_version_id,measurement_method_id,version_no,status,definition,valid_from,
 valid_to,created_at,created_by_user_id) VALUES(?,?,?,?,?,?,?,?,?)""",
              (fk_method_version,fk_method,1,"ACTIVE",'{"schema_version":1}',
               "2026-01-01",None,"2026-01-01T00:00:00.000000Z",fk_user))
fk_db.execute("""INSERT INTO contribution_inputs
(contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
 contribution_type_id,input_kind,description,occurred_at,submitted_at,
 submitted_by_user_id,status,parameters_json)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
              (fk_input,fk_project,fk_participant,None,fk_type,"TEST",None,None,
               "2026-01-01T00:00:00.000000Z",fk_user,"SUBMITTED",'{"schema_version":1}'))

fk_measurement_sql = """INSERT INTO measurement_records
(measurement_record_id,project_id,contribution_input_id,method_version_id,
 measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
 supersedes_measurement_record_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""
fk_record_a, fk_record_b, fk_record_c = (bytes([208])*16,bytes([209])*16,bytes([210])*16)
fk_measurement_base = (fk_project,fk_input,fk_method_version,"10","HOUR",
                       "2026-01-01T00:00:00.000000Z","2026-01-01T00:00:00.000000Z","ACTIVE",fk_user)
fk_must_accept("MeasurementRecord root row with FK", fk_measurement_sql,
               (fk_record_a,)+fk_measurement_base+(None,))
fk_must_accept("MeasurementRecord same-Input predecessor FK", fk_measurement_sql,
               (fk_record_b,)+fk_measurement_base+(fk_record_a,))
fk_must_accept("MeasurementRecord multi-step supersedes chain", fk_measurement_sql,
               (fk_record_c,)+fk_measurement_base+(fk_record_b,))

fk_input_2 = bytes([211])*16
fk_db.execute("""INSERT INTO contribution_inputs
(contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
 contribution_type_id,input_kind,description,occurred_at,submitted_at,
 submitted_by_user_id,status,parameters_json)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
              (fk_input_2,fk_project,fk_participant,None,fk_type,"TEST",None,None,
               "2026-01-01T00:00:00.000000Z",fk_user,"SUBMITTED",'{"schema_version":1}'))

# Separate approver/reviewer participant: acceptance must not be self-acceptance.
user2,participant2=bytes([246])*16,bytes([247])*16
fk_db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
              (user2,"ACTIVE","2026-01-01T00:00:00.000000Z"))
fk_db.execute("INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
              (participant2,fk_project,user2,"ACTIVE","2026-01-01T00:00:00.000000Z"))

# VerificationRecord and Acceptance same-Input supersedes lineage.
verify_sql = """INSERT INTO verification_records
(verification_record_id,contribution_input_id,result,record_status,
 verified_by_participant_id,verified_by_user_id,verified_at,comment,supersedes_verification_id)
VALUES(?,?,?,?,?,?,?,?,?)"""
v_a,v_b=bytes([235])*16,bytes([236])*16
fk_must_accept("Verification root",verify_sql,(v_a,fk_input,"VERIFIED","CURRENT",fk_participant,fk_user,"2026-01-01T00:00:00.000000Z",None,None))
# Supersede the root before inserting its successor: only one CURRENT row may exist.
fk_db.execute("UPDATE verification_records SET record_status='SUPERSEDED' WHERE verification_record_id=?",(v_a,))
fk_must_accept("Verification same-Input successor",verify_sql,(v_b,fk_input,"NOT_VERIFIED","CURRENT",fk_participant,fk_user,"2026-01-02T00:00:00.000000Z",None,v_a))
fk_must_reject("Verification cross-Input predecessor",verify_sql,(bytes([237])*16,fk_input_2,"VERIFIED","CURRENT",fk_participant,fk_user,"2026-01-03T00:00:00.000000Z",None,v_a))
fk_must_reject("Verification predecessor branch",verify_sql,(bytes([238])*16,fk_input,"VERIFIED","CURRENT",fk_participant,fk_user,"2026-01-03T00:00:00.000000Z",None,v_a))
fk_must_reject("Verification self-link",verify_sql,(bytes([239])*16,fk_input,"VERIFIED","CURRENT",fk_participant,fk_user,"2026-01-03T00:00:00.000000Z",None,bytes([239])*16))
fk_must_reject("Verification invalid result",verify_sql,(bytes([240])*16,fk_input,"UNKNOWN","CURRENT",fk_participant,fk_user,"2026-01-03T00:00:00.000000Z",None,None))

accept_sql = """INSERT INTO acceptances
(acceptance_id,contribution_input_id,decision,record_status,decided_by_participant_id,
 decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
a_a,a_b=bytes([241])*16,bytes([242])*16
fk_must_accept("Acceptance root",accept_sql,(a_a,fk_input,"ACCEPTED","CURRENT",participant2,user2,"2026-01-01T00:00:00.000000Z",None,None,'{"schema_version":1}'))
fk_must_accept("Acceptance same-Input successor",accept_sql,(a_b,fk_input,"ACCEPTED","CURRENT",participant2,user2,"2026-01-02T00:00:00.000000Z",None,a_a,'{"schema_version":1}'))
fk_must_reject("Acceptance cross-Input predecessor",accept_sql,(bytes([243])*16,fk_input_2,"ACCEPTED","CURRENT",participant2,user2,"2026-01-03T00:00:00.000000Z",None,a_a,'{"schema_version":1}'))
fk_must_reject("Acceptance predecessor branch",accept_sql,(bytes([244])*16,fk_input,"ACCEPTED","CURRENT",participant2,user2,"2026-01-03T00:00:00.000000Z",None,a_a,'{"schema_version":1}'))
fk_must_reject("Acceptance self-link",accept_sql,(bytes([245])*16,fk_input,"ACCEPTED","CURRENT",participant2,user2,"2026-01-03T00:00:00.000000Z",None,bytes([245])*16,'{"schema_version":1}'))

# Command-level actor identity and self-acceptance guards.
verification_guard_sql = """
SELECT vr.verification_record_id
FROM verification_records vr
JOIN contribution_inputs i ON i.contribution_input_id=vr.contribution_input_id
JOIN project_participants p ON p.project_participant_id=vr.verified_by_participant_id
WHERE p.project_id<>i.project_id OR p.user_id<>vr.verified_by_user_id
"""
acceptance_guard_sql = """
SELECT a.acceptance_id
FROM acceptances a
JOIN contribution_inputs i ON i.contribution_input_id=a.contribution_input_id
JOIN project_participants p ON p.project_participant_id=a.decided_by_participant_id
WHERE p.project_id<>i.project_id
   OR p.user_id<>a.decided_by_user_id
   OR p.project_participant_id=i.project_participant_id
"""
assert_guard_clean("VerificationRecord reviewer identity and Project scope",verification_guard_sql)
assert_guard_clean("Acceptance actor identity, Project scope and no self-acceptance",acceptance_guard_sql)
fk_must_accept("VerificationRecord mismatched actor user passes physical FKs",
               verify_sql,(bytes([249])*16,fk_input,"VERIFIED","SUPERSEDED",participant2,fk_user,
                           "2026-01-03T00:00:00.000000Z",None,None))
assert_guard_flags("VerificationRecord command guard detects actor/user mismatch",
                   verification_guard_sql)
fk_must_accept("Acceptance self-acceptance passes physical FKs",
               accept_sql,(bytes([250])*16,fk_input,"ACCEPTED","CURRENT",fk_participant,fk_user,
                           "2026-01-04T00:00:00.000000Z",None,None,'{"schema_version":1}'))
fk_must_accept("Acceptance mismatched actor user passes physical FKs",
               accept_sql,(bytes([251])*16,fk_input,"ACCEPTED","CURRENT",participant2,fk_user,
                           "2026-01-05T00:00:00.000000Z",None,None,'{"schema_version":1}'))
assert_guard_flags("Acceptance command guard detects self-acceptance and actor/user mismatch",
                   acceptance_guard_sql)

# Contribution supersedes preserves Project, Participant and ContributionType.
type2=bytes([248])*16
fk_db.execute("INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",(type2,"TEST_TYPE_2","Test type 2","ACTIVE"))
contrib_sql="""INSERT INTO contributions
(contribution_id,project_id,project_participant_id,contribution_type_id,recognized_at,status,created_at,supersedes_contribution_id)
VALUES(?,?,?,?,?,?,?,?)"""
c_a,c_b=bytes([249])*16,bytes([250])*16
fk_must_accept("Contribution root",contrib_sql,(c_a,fk_project,fk_participant,fk_type,"2026-01-01T00:00:00.000000Z","ACTIVE","2026-01-01T00:00:00.000000Z",None))
fk_must_accept("Contribution same-identity successor",contrib_sql,(c_b,fk_project,fk_participant,fk_type,"2026-01-02T00:00:00.000000Z","ACTIVE","2026-01-02T00:00:00.000000Z",c_a))
fk_must_reject("Contribution predecessor branch",contrib_sql,(bytes([251])*16,fk_project,fk_participant,fk_type,"2026-01-03T00:00:00.000000Z","ACTIVE","2026-01-03T00:00:00.000000Z",c_a))
fk_must_reject("Contribution cross-Participant supersedes",contrib_sql,(bytes([252])*16,fk_project,participant2,fk_type,"2026-01-03T00:00:00.000000Z","ACTIVE","2026-01-03T00:00:00.000000Z",c_a))
fk_must_reject("Contribution cross-Type supersedes",contrib_sql,(bytes([253])*16,fk_project,fk_participant,type2,"2026-01-03T00:00:00.000000Z","ACTIVE","2026-01-03T00:00:00.000000Z",c_a))
fk_must_reject("Contribution self-link",contrib_sql,(bytes([254])*16,fk_project,fk_participant,fk_type,"2026-01-03T00:00:00.000000Z","ACTIVE","2026-01-03T00:00:00.000000Z",bytes([254])*16))
fk_must_reject("Contribution invalid status",contrib_sql,(bytes([255])*16,fk_project,fk_participant,fk_type,"2026-01-03T00:00:00.000000Z","INVALID","2026-01-03T00:00:00.000000Z",None))

# ContributionInputValue closed role/unit/currency catalogue and dimensional compatibility.
domain_input_id = fk_input
def insert_input_value(label, value_id, value, unit, role, currency):
    fk_db.execute(
        "INSERT INTO contribution_input_values(contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code) VALUES(?,?,?,?,?,?)",
        (value_id, domain_input_id, value, unit, role, currency),
    )
def domain_must_reject(label, value_id, value, unit, role, currency):
    try:
        insert_input_value(label, value_id, value, unit, role, currency)
    except sqlite3.IntegrityError:
        return
    raise AssertionError(f"{label}: invalid InputValue domain was accepted")

for n, (role, unit, currency) in enumerate((
    ("EFFORT","MIN",None),("EFFORT","HOUR",None),
    ("QUANTITY","UNIT",None),
    ("CONTRACTUAL_VALUE",None,"MAD"),("CONTRACTUAL_VALUE",None,"EUR"),
    ("CONTRACTUAL_VALUE",None,"USD"),("CONTRACTUAL_VALUE",None,"RUB"),
    ("MONETARY_AMOUNT",None,"MAD"),("MONETARY_AMOUNT",None,"EUR"),
    ("MONETARY_AMOUNT",None,"USD"),("MONETARY_AMOUNT",None,"RUB"),
), start=20):
    insert_input_value("approved role/unit pair", bytes([n])*16, "1.25", unit, role, currency)

for n, (unit, role, currency) in enumerate((
    ("HOUR","EFFORT","EUR"), (None,"EFFORT",None),
    ("HOUR","QUANTITY",None), ("UNIT","EFFORT",None),
    (None,"CONTRACTUAL_VALUE",None), ("MAD","CONTRACTUAL_VALUE",None),
    ("HOUR","MONETARY_AMOUNT",None), (None,"MONETARY_AMOUNT","usd"),
    ("HOUR","UNKNOWN_ROLE",None), ("DAY","EFFORT",None),
    (None,"QUANTITY","EUR"), ("USD","QUANTITY",None),
    ("hrs","EFFORT",None), ("HOUR","effort",None),
), start=40):
    domain_must_reject("invalid role/unit/currency combination", bytes([n])*16,
                       "1", unit, role, currency)

# Both insert and update paths enforce the same semantic rule.
update_probe = bytes([70])*16
insert_input_value("update trigger probe", update_probe, "2", "HOUR", "EFFORT", None)
try:
    fk_db.execute("UPDATE contribution_input_values SET unit='EUR',currency_code=NULL WHERE contribution_input_value_id=?", (update_probe,))
except sqlite3.IntegrityError:
    pass
else:
    raise AssertionError("InputValue update trigger accepted a currency code as a time unit")

# ContributionSource value identity and all-or-none allocation shape.
value_a,value_b=bytes([1])*16,bytes([2])*16
for value_id,input_id,val in ((value_a,fk_input,"10"),(value_b,fk_input_2,"20")):
    fk_db.execute("INSERT INTO contribution_input_values(contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code) VALUES(?,?,?,?,?,?)",(value_id,input_id,val,"HOUR","EFFORT",None))
source_sql="""INSERT INTO contribution_sources
(contribution_source_id,contribution_id,contribution_input_id,contribution_input_value_id,allocated_value,unit,source_role)
VALUES(?,?,?,?,?,?,?)"""
fk_must_accept("ContributionSource matching InputValue",source_sql,(bytes([3])*16,c_a,fk_input,value_a,"5","HOUR","PRIMARY"))
fk_must_accept("Qualitative ContributionSource",source_sql,(bytes([4])*16,c_a,fk_input,None,None,None,"QUALITATIVE"))
fk_must_reject("ContributionSource cross-InputValue",source_sql,(bytes([5])*16,c_a,fk_input_2,value_a,"5","HOUR","PRIMARY"))
fk_must_reject("ContributionSource missing allocation",source_sql,(bytes([6])*16,c_a,fk_input,value_a,None,"HOUR","PRIMARY"))
fk_must_reject("ContributionSource allocation without InputValue",source_sql,(bytes([7])*16,c_a,fk_input,None,"5","HOUR","PRIMARY"))

# Command-level ContributionSource invariants. The DDL proves the selected
# InputValue belongs to the declared Input, but not the full identity chain,
# unit equality or aggregate allocation ceiling.
const_source_identity_guard = """
SELECT cs.contribution_source_id
FROM contribution_sources cs
JOIN contributions c ON c.contribution_id=cs.contribution_id
JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
WHERE c.project_id<>i.project_id
   OR c.project_participant_id<>i.project_participant_id
   OR c.contribution_type_id<>i.contribution_type_id
"""
const_source_unit_guard = """
SELECT cs.contribution_source_id
FROM contribution_sources cs
JOIN contribution_input_values iv
  ON iv.contribution_input_id=cs.contribution_input_id
 AND iv.contribution_input_value_id=cs.contribution_input_value_id
WHERE cs.contribution_input_value_id IS NOT NULL AND cs.unit<>iv.unit
"""
assert_guard_clean("ContributionSource identity and unit guards accept valid rows",
                   const_source_identity_guard)
assert_guard_clean("ContributionSource unit guard accepts valid rows",const_source_unit_guard)
# Deliberately create a Contribution with a different participant/type and
# show that the current physical FK set alone does not reject its source row.
fk_must_accept("Contribution fixture with alternate identity",
               contrib_sql,(bytes([252])*16,fk_project,participant2,type2,
                            "2026-01-04T00:00:00.000000Z","ACTIVE",
                            "2026-01-04T00:00:00.000000Z",None))
fk_must_accept("ContributionSource cross-identity row passes only physical FKs",
               source_sql,(bytes([253])*16,bytes([252])*16,fk_input,value_a,
                           "1","HOUR","PRIMARY"))
assert_guard_flags("ContributionSource command guard detects Project/Participant/Type mismatch",
                   const_source_identity_guard)
fk_must_accept("ContributionSource unit mismatch passes row-local DDL",
               source_sql,(bytes([254])*16,c_a,fk_input,value_a,"1","MINUTE","PRIMARY"))
assert_guard_flags("ContributionSource command guard detects unit mismatch",
                   const_source_unit_guard)
# Exact Decimal aggregation is performed in Python, not SQLite REAL/CAST.
fk_must_accept("ContributionSource second partial allocation",
               source_sql,(bytes([255])*16,c_b,fk_input,value_a,"6","HOUR","SECONDARY"))
allocation_rows = fk_db.execute("""
SELECT cs.contribution_input_value_id, iv.value, cs.allocated_value
FROM contribution_sources cs
JOIN contributions c ON c.contribution_id=cs.contribution_id
JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
JOIN contribution_input_values iv
  ON iv.contribution_input_id=cs.contribution_input_id
 AND iv.contribution_input_value_id=cs.contribution_input_value_id
WHERE c.status='ACTIVE' AND cs.contribution_input_value_id IS NOT NULL
  AND c.project_id=i.project_id
  AND c.project_participant_id=i.project_participant_id
  AND c.contribution_type_id=i.contribution_type_id
  AND cs.unit=iv.unit
ORDER BY cs.contribution_input_value_id
""").fetchall()
allocation_totals = {}
allocation_limits = {}
for value_id, source_value, allocated in allocation_rows:
    allocation_totals[value_id] = allocation_totals.get(value_id, Decimal("0")) + Decimal(allocated)
    allocation_limits[value_id] = Decimal(source_value)
if any(total > allocation_limits[value_id] for value_id,total in allocation_totals.items()):
    pass  # The deliberate 5 + 6 > 10 case below is asserted explicitly.
else:
    raise AssertionError("ContributionSource aggregate allocation guard failed to detect over-allocation")

# ContributionValuation supersedes is linear and non-self-referential.
valuation_sql="""INSERT INTO contribution_valuations
(contribution_valuation_id,contribution_id,amount,currency_or_unit,valuation_basis,valued_at,
 agreement_version_id,created_by_user_id,status,supersedes_valuation_id)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
val_a,val_b=bytes([8])*16,bytes([9])*16
fk_must_accept("Valuation root",valuation_sql,(val_a,c_a,"100","EUR","AGREED","2026-01-01T00:00:00.000000Z",None,fk_user,"ACTIVE",None))
fk_must_accept("Valuation successor",valuation_sql,(val_b,c_a,"120","EUR","AGREED","2026-01-02T00:00:00.000000Z",None,fk_user,"ACTIVE",val_a))
fk_must_reject("Valuation predecessor branch",valuation_sql,(bytes([10])*16,c_a,"130","EUR","AGREED","2026-01-03T00:00:00.000000Z",None,fk_user,"ACTIVE",val_a))
fk_must_reject("Valuation self-link",valuation_sql,(bytes([11])*16,c_a,"130","EUR","AGREED","2026-01-03T00:00:00.000000Z",None,fk_user,"ACTIVE",bytes([11])*16))
fk_must_reject("Valuation invalid status",valuation_sql,(bytes([12])*16,c_a,"130","EUR","AGREED","2026-01-03T00:00:00.000000Z",None,fk_user,"INVALID",None))

fk_must_reject("MeasurementRecord cannot supersede another Input's record",
               fk_measurement_sql,
               (bytes([212])*16,fk_project,fk_input_2,fk_method_version,"11","HOUR",
                "2026-01-02T00:00:00.000000Z","2026-01-02T00:00:00.000000Z","ACTIVE",fk_user,fk_record_a))
fk_project_2 = bytes([213])*16
fk_db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
              (fk_project_2,fk_workspace,"Other project","ACTIVE","2026-01-01T00:00:00.000000Z"))
fk_must_reject("MeasurementRecord project must match its ContributionInput",
               fk_measurement_sql,
               (bytes([214])*16,fk_project_2,fk_input,fk_method_version,"11","HOUR",
                "2026-01-02T00:00:00.000000Z","2026-01-02T00:00:00.000000Z","ACTIVE",fk_user,None))

# Contribution recognition command guard: an applicable AgreementContributionRule
# must match Input Project/ContributionType; a positive current Acceptance is
# required only when acceptance_required=1. Decision-code catalogue remains open,
# so this test uses the ACCEPTED/REJECTED values already present in fixtures.
recognition_agreement_a,recognition_agreement_b = bytes([215])*16,bytes([216])*16
for agreement_id,project_id in ((recognition_agreement_a,fk_project),
                                (recognition_agreement_b,fk_project_2)):
    fk_db.execute("""INSERT INTO agreements
    (agreement_id,project_id,agreement_type,status,created_at,created_by_user_id)
    VALUES(?,?,?,?,?,?)""",
    (agreement_id,project_id,"COLLABORATION","ACTIVE","2026-01-01T00:00:00.000000Z",fk_user))
recognition_version_a,recognition_version_b=bytes([217])*16,bytes([218])*16
for version_id,agreement_id,version_no in (
    (recognition_version_a,recognition_agreement_a,1),
    (recognition_version_b,recognition_agreement_b,1)
):
    fk_db.execute("""INSERT INTO agreement_versions
    (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
     raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
    VALUES(?,?,?,?,?,?,?,?,?,?)""",
    (version_id,agreement_id,version_no,"ACTIVE","2026-01-01",None,
     "Agreed","Agreed","2026-01-01T00:00:00.000000Z",fk_user))
recognition_rule_a,recognition_rule_wrong_type,recognition_rule_wrong_project = (
    bytes([219])*16,bytes([220])*16,bytes([221])*16)
for rule_id,version_id,type_id in (
    (recognition_rule_a,recognition_version_a,fk_type),
    (recognition_rule_wrong_type,recognition_version_a,type2),
    (recognition_rule_wrong_project,recognition_version_b,fk_type)
):
    fk_db.execute("""INSERT INTO agreement_contribution_rules
    (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
     method_version_id,measurement_required,acceptance_required,valuation_required,rule_parameters)
    VALUES(?,?,?,?,?,?,?,?)""",
    (rule_id,version_id,type_id,None,0,1,0,None))
fk_db.execute("UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id IN (?,?)",
              (recognition_rule_a,fk_input,fk_input_2))
# Input A has a positive CURRENT Acceptance (a_a/a_b); Input B has a negative one only.
fk_db.execute("""INSERT INTO acceptances
(acceptance_id,contribution_input_id,decision,record_status,decided_by_participant_id,
 decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
VALUES(?,?,?,?,?,?,?,?,?,?)""",
              (bytes([222])*16,fk_input_2,"REJECTED","CURRENT",participant2,user2,
               "2026-01-03T00:00:00.000000Z",None,None,'{"schema_version":1}'))
recognition_guard_sql = """
SELECT i.contribution_input_id
FROM contribution_inputs i
LEFT JOIN agreement_contribution_rules r
  ON r.agreement_contribution_rule_id=i.agreement_contribution_rule_id
LEFT JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
WHERE i.contribution_input_id IN (?,?)
  AND (r.agreement_contribution_rule_id IS NULL
       OR r.contribution_type_id<>i.contribution_type_id
       OR a.project_id<>i.project_id
       OR (r.acceptance_required=1 AND NOT EXISTS (
           SELECT 1 FROM acceptances ac
           WHERE ac.contribution_input_id=i.contribution_input_id
             AND ac.record_status='CURRENT' AND ac.decision='ACCEPTED'
       )))
"""
recognition_ids=(fk_input,fk_input_2)
recognition_rows=fk_db.execute(recognition_guard_sql,recognition_ids).fetchall()
if [row[0] for row in recognition_rows] != [fk_input_2]:
    raise AssertionError(f"Recognition guard should accept only positively accepted Input A: {recognition_rows!r}")
# When Acceptance is optional, missing/negative Acceptance alone does not block recognition.
fk_db.execute("UPDATE agreement_contribution_rules SET acceptance_required=0 WHERE agreement_contribution_rule_id=?",
              (recognition_rule_a,))
if fk_db.execute(recognition_guard_sql,recognition_ids).fetchall():
    raise AssertionError("Recognition guard incorrectly requires Acceptance when acceptance_required=0")
fk_db.execute("UPDATE agreement_contribution_rules SET acceptance_required=1 WHERE agreement_contribution_rule_id=?",
              (recognition_rule_a,))
# An otherwise valid rule with a different ContributionType is not applicable.
fk_db.execute("UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
              (recognition_rule_wrong_type,fk_input_2))
if not fk_db.execute(recognition_guard_sql,recognition_ids).fetchall():
    raise AssertionError("Recognition guard failed to detect AgreementContributionRule type mismatch")
# A rule whose Agreement belongs to another Project is not applicable either.
fk_db.execute("UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
              (recognition_rule_wrong_project,fk_input_2))
if not fk_db.execute(recognition_guard_sql,recognition_ids).fetchall():
    raise AssertionError("Recognition guard failed to detect Agreement Project mismatch")
fk_must_reject("Used MethodVersion cannot be deleted",
               "DELETE FROM method_versions WHERE method_version_id=?",
               (fk_method_version,))

# Supersession graph cycle audit. A self-FK plus UNIQUE(supersedes_id) prevents
# missing parents, self-links and branches, but can still permit a longer cycle
# when an existing root is updated to point at its descendant. Probe all five
# version chains with the same recursive reachability predicate.
def supersession_cycle_sql(table,id_col,parent_col):
    return f"""
    WITH RECURSIVE walk(start_id,current_id,next_id,path,cycle) AS (
        SELECT {id_col},{id_col},{parent_col},'/' || hex({id_col}) || '/',0
        FROM {table}
        WHERE {parent_col} IS NOT NULL
        UNION ALL
        SELECT w.start_id,t.{id_col},t.{parent_col},
               w.path || hex(t.{id_col}) || '/',
               CASE WHEN instr(w.path,'/' || hex(t.{id_col}) || '/')>0 THEN 1 ELSE 0 END
        FROM walk w
        JOIN {table} t ON t.{id_col}=w.next_id
        WHERE w.next_id IS NOT NULL AND w.cycle=0
    )
    SELECT start_id FROM walk WHERE cycle=1
    """

# These probes deliberately construct an invalid historical cycle by mutating
# a predecessor pointer. Temporarily remove the four payload immutability triggers
# from this isolated fk_db connection so the recursive cycle predicate itself can
# be tested independently. The guards are tested against the live schema in the
# relational smoke suite.
for trigger_name in (
    "trg_verification_records_status_only",
    "trg_acceptances_status_only",
    "trg_contributions_status_only",
    "trg_contribution_valuations_status_only",
):
    fk_db.execute(f"DROP TRIGGER IF EXISTS {trigger_name}")

def probe_supersession_cycle(label,table,id_col,parent_col,root_id,tail_id):
    sql=supersession_cycle_sql(table,id_col,parent_col)
    if fk_db.execute(sql).fetchall():
        raise AssertionError(f"{label}: fixture chain must begin acyclic")
    fk_db.execute(f"UPDATE {table} SET {parent_col}=? WHERE {id_col}=?",(tail_id,root_id))
    rows=fk_db.execute(sql).fetchall()
    if not rows:
        raise AssertionError(f"{label}: recursive command guard failed to detect cycle")
    fk_db.execute(f"UPDATE {table} SET {parent_col}=NULL WHERE {id_col}=?",(root_id,))
    if fk_db.execute(sql).fetchall():
        raise AssertionError(f"{label}: cycle remained after fixture restoration")

probe_supersession_cycle("MeasurementRecord", "measurement_records",
                         "measurement_record_id","supersedes_measurement_record_id",
                         fk_record_a,fk_record_c)
probe_supersession_cycle("VerificationRecord", "verification_records",
                         "verification_record_id","supersedes_verification_id",
                         v_a,v_b)
probe_supersession_cycle("Acceptance", "acceptances",
                         "acceptance_id","supersedes_acceptance_id",
                         a_a,a_b)
probe_supersession_cycle("Contribution", "contributions",
                         "contribution_id","supersedes_contribution_id",
                         c_a,c_b)
probe_supersession_cycle("ContributionValuation", "contribution_valuations",
                         "contribution_valuation_id","supersedes_valuation_id",
                         val_a,val_b)

# Re-enable FK enforcement and verify same-Project composite references.
# These tests prove only the physical scope FKs, not role/ACL/CO-02 command rules.
db.commit()
db.execute("PRAGMA foreign_keys=ON")
user_b = bytes([201])*16
workspace_a, project_a, project_b = bytes([202])*16, bytes([203])*16, bytes([204])*16
participant_a, participant_b = bytes([205])*16, bytes([206])*16
worklog_a1, worklog_a2, worklog_b = bytes([207])*16, bytes([208])*16, bytes([209])*16
correction_a1, correction_a2 = bytes([210])*16, bytes([211])*16

must_accept("FK fixture user B",
            "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (user_b, "ACTIVE", "2026-01-01T00:00:00.000000Z"))
must_accept("FK fixture workspace",
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (workspace_a, "FK test", "ACTIVE", "2026-01-01T00:00:00.000000Z"))
for project_id, name in ((project_a, "Project A"), (project_b, "Project B")):
    must_accept("FK fixture project",
                "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
                (project_id, workspace_a, name, "ACTIVE", "2026-01-01T00:00:00.000000Z"))
must_accept("FK fixture participant A",
            "INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
            (participant_a, project_a, uid, "ACTIVE", "2026-01-01T00:00:00.000000Z"))
must_accept("FK fixture participant B",
            "INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
            (participant_b, project_b, user_b, "ACTIVE", "2026-01-01T00:00:00.000000Z"))

# AuditEvent composite Workspace/Project scope and GovernanceVote electorate FK.
workspace_b = bytes([231])*16
must_accept("FK fixture second Workspace",
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (workspace_b,"Other workspace","ACTIVE","2026-01-01T00:00:00.000000Z"))
audit_fk_sql="""INSERT INTO audit_events
(audit_event_id,workspace_id,project_id,actor_user_id,action_code,object_type,object_id,
 occurred_at,result,denial_reason,delegation_id,context_reference)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"""
must_accept("AuditEvent same Workspace and Project",
            audit_fk_sql,(bytes([232])*16,workspace_a,project_a,uid,"TEST","PROJECT",
                          project_a,"2026-01-01T00:00:00.000000Z","SUCCESS",None,None,None))
must_reject("AuditEvent rejects mismatched Workspace and Project",
             audit_fk_sql,(bytes([233])*16,workspace_b,project_a,uid,"TEST","PROJECT",
                           project_a,"2026-01-01T00:00:00.000000Z","SUCCESS",None,None,None))
must_accept("AuditEvent Project-only scope",
            audit_fk_sql,(bytes([234])*16,None,project_a,uid,"TEST","PROJECT",
                          project_a,"2026-01-01T00:00:00.000000Z","SUCCESS",None,None,None))
must_accept("AuditEvent Workspace-only scope",
            audit_fk_sql,(bytes([235])*16,workspace_a,None,uid,"TEST","WORKSPACE",
                          workspace_a,"2026-01-01T00:00:00.000000Z","SUCCESS",None,None,None))

fk_policy, fk_decision, fk_electorate = bytes([236])*16,bytes([237])*16,bytes([238])*16
must_accept("GovernancePolicy FK fixture",
            """INSERT INTO governance_policies
            (governance_policy_id,project_id,version_no,status,valid_from,valid_to,
             decision_rules,created_at,created_by_user_id,approved_by_decision_id)
            VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (fk_policy,project_a,1,"PUBLISHED","2026-01-01T00:00:00.000000Z",None,
             '{"schema_version":1}',"2026-01-01T00:00:00.000000Z",uid,None))
must_accept("GovernanceDecision FK fixture",
            """INSERT INTO governance_decisions
            (governance_decision_id,project_id,governance_policy_id,decision_type,subject,
             description,options,current_round_no,status,opened_at,voting_deadline,overall_voting_deadline,closed_at,
             result,close_reason,created_by_user_id,closed_by_user_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (fk_decision,project_a,fk_policy,"TEST","Test decision",None,
             '{"schema_version":1,"options":[{"key":"A","label":"Option A"},{"key":"B","label":"Option B"}]}',1,"OPEN",
             "2026-01-01T00:00:00.000000Z","2026-01-02T00:00:00.000000Z","2026-01-11T00:00:00.000000Z",None,None,None,uid,None))
must_accept("GovernanceElectorateEntry FK fixture",
            """INSERT INTO governance_electorate_entries
            (governance_electorate_entry_id,project_id,governance_decision_id,
             project_participant_id,applied_weight,eligibility_status,eligibility_reason,captured_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (fk_electorate,project_a,fk_decision,participant_a,"1.0","ELIGIBLE",
             "Eligible","2026-01-01T00:00:00.000000Z"))
vote_fk_sql="""INSERT INTO governance_votes
(governance_vote_id,governance_decision_id,round_no,project_participant_id,version_no,
 valid_from,valid_to,vote_status,vote_value,applied_weight,comment,created_by_user_id,created_at)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"""
must_accept("GovernanceVote participant in electorate snapshot",
            vote_fk_sql,(bytes([239])*16,fk_decision,1,participant_a,1,
                         "2026-01-01T00:00:00.000000Z",None,"ACTIVE","A","1.0",None,uid,
                         "2026-01-01T00:00:00.000000Z"))
must_reject("GovernanceVote participant absent from electorate snapshot",
             vote_fk_sql,(bytes([240])*16,fk_decision,1,participant_b,1,
                          "2026-01-01T00:00:00.000000Z",None,"ACTIVE","A","1.0",None,uid,
                          "2026-01-01T00:00:00.000000Z"))

# Command-level vote guard: applied weight must equal the immutable electorate
# snapshot and the value must be one of the decision's stored option keys.
vote_guard_sql = """
SELECT v.governance_vote_id
FROM governance_votes v
JOIN governance_decisions d ON d.governance_decision_id=v.governance_decision_id
JOIN governance_electorate_entries e
  ON e.governance_decision_id=v.governance_decision_id
 AND e.project_participant_id=v.project_participant_id
WHERE v.vote_status='ACTIVE'
  AND (v.round_no <> d.current_round_no
       OR v.applied_weight <> e.applied_weight
       OR NOT EXISTS (
         SELECT 1 FROM json_each(json_extract(d.options,'$.options')) opt
         WHERE json_extract(opt.value,'$.key')=v.vote_value
       ))
"""
assert_db_guard_clean("GovernanceVote matches electorate weight and option",vote_guard_sql)
db.execute("UPDATE governance_votes SET valid_to=? WHERE governance_vote_id=?",
           ("2026-01-02T00:00:00.000000Z",bytes([239])*16))
must_accept("GovernanceVote row with invalid snapshot values is physically insertable",
            vote_fk_sql,(bytes([241])*16,fk_decision,1,participant_a,2,
                         "2026-01-02T00:00:00.000000Z",None,"ACTIVE","UNKNOWN","2.0",None,uid,
                         "2026-01-02T00:00:00.000000Z"))
assert_db_guard_flags("GovernanceVote command guard detects weight and option mismatch",vote_guard_sql)

for worklog_id, project_id, participant_id, user_id in (
    (worklog_a1, project_a, participant_a, uid),
    (worklog_a2, project_a, participant_a, uid),
    (worklog_b, project_b, participant_b, user_b),
):
    must_accept("FK fixture WorkLog",
                """INSERT INTO work_logs
                (work_log_id,project_id,project_participant_id,created_by_user_id,
                 started_at,created_at,status)
                VALUES(?,?,?,?,?,?,?)""",
                (worklog_id, project_id, participant_id, user_id,
                 "2026-01-01T00:00:00.000000Z", "2026-01-01T00:00:00.000000Z", "ACTIVE"))

must_accept("same-Project WorkLogCorrection",
            correction_worklog_sql,
            (correction_a1, project_a, worklog_a1, worklog_a2, "REPLACE",
             "FK scope test", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_reject("WorkLogCorrection rejects cross-Project source WorkLog",
            correction_worklog_sql,
            (bytes([212])*16, project_a, worklog_b, None, "CANCEL",
             "Cross-Project source", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_reject("WorkLogCorrection rejects cross-Project replacement WorkLog",
            correction_worklog_sql,
            (bytes([213])*16, project_a, worklog_a2, worklog_b, "REPLACE",
             "Cross-Project replacement", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))
must_accept("second same-Project Correction for Reviewer FK tests",
            correction_worklog_sql,
            (correction_a2, project_a, worklog_a2, None, "CANCEL",
             "Reviewer FK scope test", uid, "2026-01-01T00:00:00.000000Z", "PENDING", None, None))

fk_assignment_sql = """INSERT INTO work_log_correction_reviewer_assignments
(work_log_correction_reviewer_assignment_id,project_id,work_log_correction_id,
 reviewer_project_participant_id,assigned_by_project_participant_id,assigned_at,
 assignment_reason,revoked_at,revoked_by_project_participant_id,revocation_reason)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
must_accept("same-Project ReviewerAssignment",
            fk_assignment_sql,
            (bytes([214])*16, project_a, correction_a2, participant_a, participant_a,
             "2026-01-01T00:00:00.000000Z", "FK scope test", None, None, None))
must_reject("ReviewerAssignment rejects cross-Project Reviewer",
            fk_assignment_sql,
            (bytes([215])*16, project_a, correction_a2, participant_b, participant_a,
             "2026-01-01T00:00:00.000000Z", "Cross-Project Reviewer", None, None, None))
must_reject("ReviewerAssignment rejects cross-Project assigner",
            fk_assignment_sql,
            (bytes([216])*16, project_a, correction_a2, participant_a, participant_b,
             "2026-01-01T00:00:00.000000Z", "Cross-Project assigner", None, None, None))
must_reject("ReviewerAssignment rejects cross-Project revoker",
            fk_assignment_sql,
            (bytes([217])*16, project_a, correction_a2, participant_a, participant_a,
             "2026-01-01T00:00:00.000000Z", "Cross-Project revoker",
             "2026-01-02T00:00:00.000000Z", participant_b, "Revoked"))


# LedgerCorrection legs must all reference LedgerEntries from the declared Project.
fk_balance_type = bytes([218]) * 16
must_accept("FK fixture BalanceType",
            "INSERT INTO balance_types(balance_type_id,code,name,status) VALUES(?,?,?,?)",
            (fk_balance_type, "TEST_BALANCE", "Test balance", "ACTIVE"))
fk_ledger_entry_sql = """INSERT INTO contribution_ledger_entries
(ledger_entry_id,project_id,project_participant_id,entry_type,balance_type_id,
 quantity,unit,amount,currency,occurred_at,recorded_at,source_reference,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"""
fk_ledger_a_source = bytes([219]) * 16
fk_ledger_a_reversal = bytes([220]) * 16
fk_ledger_a_replacement = bytes([221]) * 16
fk_ledger_b = bytes([222]) * 16
for entry_id, project_id, participant_id in (
    (fk_ledger_a_source, project_a, participant_a),
    (fk_ledger_a_reversal, project_a, participant_a),
    (fk_ledger_a_replacement, project_a, participant_a),
    (fk_ledger_b, project_b, participant_b),
):
    quantity_value = "-1" if entry_id == fk_ledger_a_reversal else "1"
    must_accept("FK fixture LedgerEntry",
                fk_ledger_entry_sql,
                (entry_id, project_id, participant_id, "ADJUSTMENT", fk_balance_type,
                 quantity_value, "HOUR", None, None, "2026-01-01T00:00:00.000000Z",
                 "2026-01-01T00:00:00.000000Z", "test-reference", uid))

fk_ledger_correction_sql = """INSERT INTO contribution_ledger_corrections
(ledger_correction_id,project_id,source_entry_id,reversal_entry_id,
 replacement_entry_id,reason,created_by_user_id,created_at)
VALUES(?,?,?,?,?,?,?,?)"""
must_accept(
    "same-Project LedgerCorrection with replacement",
    fk_ledger_correction_sql,
    (bytes([223])*16, project_a, fk_ledger_a_source, fk_ledger_a_reversal,
     fk_ledger_a_replacement, "FK scope test", uid, "2026-01-01T00:00:00.000000Z"),
)
must_reject(
    "LedgerCorrection rejects cross-Project source leg",
    fk_ledger_correction_sql,
    (bytes([224])*16, project_a, fk_ledger_b, bytes([225])*16,
     None, "Cross-Project source", uid, "2026-01-01T00:00:00.000000Z"),
)
must_reject(
    "LedgerCorrection rejects cross-Project reversal leg",
    fk_ledger_correction_sql,
    (bytes([226])*16, project_a, bytes([227])*16, fk_ledger_b,
     None, "Cross-Project reversal", uid, "2026-01-01T00:00:00.000000Z"),
)
must_reject(
    "LedgerCorrection rejects cross-Project replacement leg",
    fk_ledger_correction_sql,
    (bytes([228])*16, project_a, bytes([229])*16, bytes([230])*16,
     fk_ledger_b, "Cross-Project replacement", uid, "2026-01-01T00:00:00.000000Z"),
)

# Command-level LedgerCorrection compatibility guard. Composite FKs enforce
# Project scope; participant, balance type and unit/currency compatibility
# still require the correction command.
must_accept("FK fixture second BalanceType",
               "INSERT INTO balance_types(balance_type_id,code,name,status) VALUES(?,?,?,?)",
               (bytes([231])*16,"OTHER_BALANCE","Other balance","ACTIVE"))
must_accept("LedgerEntry same Project but incompatible correction dimensions",
               fk_ledger_entry_sql,
               (bytes([232])*16,project_a,participant_a,"ADJUSTMENT",bytes([231])*16,
                "-1","MINUTE",None,None,"2026-01-02T00:00:00.000000Z",
                "2026-01-02T00:00:00.000000Z","mismatch-reference",uid))
ledger_correction_guard_sql = """
SELECT lc.ledger_correction_id
FROM contribution_ledger_corrections lc
JOIN contribution_ledger_entries s ON s.ledger_entry_id=lc.source_entry_id
JOIN contribution_ledger_entries r ON r.ledger_entry_id=lc.reversal_entry_id
LEFT JOIN contribution_ledger_entries p ON p.ledger_entry_id=lc.replacement_entry_id
WHERE s.project_id<>r.project_id
   OR s.project_id<>lc.project_id
   OR s.project_participant_id<>r.project_participant_id
   OR s.balance_type_id<>r.balance_type_id
   OR (s.unit IS NOT r.unit)
   OR (s.currency IS NOT r.currency)
   OR (p.ledger_entry_id IS NOT NULL AND (
       s.project_participant_id<>p.project_participant_id
       OR s.balance_type_id<>p.balance_type_id
       OR s.unit IS NOT p.unit
       OR s.currency IS NOT p.currency))
"""
assert_db_guard_clean("LedgerCorrection legs share participant/balance/unit dimensions",
                   ledger_correction_guard_sql)
# Full reversal magnitude is exact Decimal. Entry-type/sign semantics remain
# open, so this probe checks equal magnitude only, not the sign convention.
def ledger_reversal_violations():
    rows=db.execute("""
    SELECT lc.ledger_correction_id,s.quantity,s.unit,s.amount,s.currency,
           r.quantity,r.unit,r.amount,r.currency
    FROM contribution_ledger_corrections lc
    JOIN contribution_ledger_entries s ON s.ledger_entry_id=lc.source_entry_id
    JOIN contribution_ledger_entries r ON r.ledger_entry_id=lc.reversal_entry_id
    """).fetchall()
    violations=[]
    for correction_id,s_qty,s_unit,s_amt,s_currency,r_qty,r_unit,r_amt,r_currency in rows:
        if s_qty is not None and r_qty is not None and s_amt is None and r_amt is None:
            if abs(Decimal(r_qty))!=abs(Decimal(s_qty)):
                violations.append(correction_id)
        elif s_amt is not None and r_amt is not None and s_qty is None and r_qty is None:
            if abs(Decimal(r_amt))!=abs(Decimal(s_amt)):
                violations.append(correction_id)
        else:
            violations.append(correction_id)
    return violations

if ledger_reversal_violations():
    raise AssertionError(f"Valid full LedgerCorrection reversals rejected: {ledger_reversal_violations()!r}")
must_accept("LedgerCorrection incompatible same-Project reversal passes physical FKs",
               fk_ledger_correction_sql,
               (bytes([233])*16,project_a,fk_ledger_a_replacement,bytes([232])*16,
                None,"Deliberate dimension mismatch",uid,"2026-01-03T00:00:00.000000Z"))
assert_db_guard_flags("LedgerCorrection command guard detects incompatible legs",
                   ledger_correction_guard_sql)
# A prior reversal leg is not a current effective source. A prior replacement
# may become the next source, as demonstrated by the valid correction chain above.
ledger_current_source_guard_sql = """
SELECT lc.ledger_correction_id
FROM contribution_ledger_corrections lc
JOIN contribution_ledger_entries s ON s.ledger_entry_id=lc.source_entry_id
WHERE EXISTS (
    SELECT 1 FROM contribution_ledger_corrections prior
    WHERE prior.reversal_entry_id=s.ledger_entry_id
)
"""
if db.execute(ledger_current_source_guard_sql).fetchall():
    raise AssertionError("Valid current-source correction chain was rejected")
must_accept("LedgerEntry replacement reversal leg for stale-source probe",
            fk_ledger_entry_sql,
            (bytes([244])*16,project_a,participant_a,"ADJUSTMENT",fk_balance_type,
             "1","HOUR",None,None,"2026-01-05T00:00:00.000000Z",
             "2026-01-05T00:00:00.000000Z","stale-source-reversal",uid))
must_accept("LedgerCorrection with previously reversed source passes row-level constraints",
            fk_ledger_correction_sql,
            (bytes([243])*16,project_a,fk_ledger_a_reversal,bytes([244])*16,
             None,"Deliberate stale source",uid,"2026-01-05T00:00:00.000000Z"))
if not db.execute(ledger_current_source_guard_sql).fetchall():
    raise AssertionError("LedgerCorrection command guard failed to reject a previously reversed source")
# Deliberately wrong full-reversal arithmetic remains physically insertable.
# Test both quantity and amount forms without assigning DECIMAL(p,s).
for entry_id,quantity,unit,amount,currency in (
    (bytes([234])*16,"2","HOUR",None,None),
    (bytes([235])*16,"-1","HOUR",None,None),
    (bytes([236])*16,None,None,"12.50","EUR"),
    (bytes([237])*16,None,None,"-12.49","EUR"),
    (bytes([240])*16,None,None,"10.25","EUR"),
    (bytes([241])*16,None,None,"-10.25","EUR"),
):
    must_accept("LedgerCorrection arithmetic fixture LedgerEntry",
                fk_ledger_entry_sql,
                (entry_id,project_a,participant_a,"ADJUSTMENT",fk_balance_type,
                 quantity,unit,amount,currency,"2026-01-04T00:00:00.000000Z",
                 "2026-01-04T00:00:00.000000Z","reversal-test",uid))
for correction_id,source_id,reversal_id in (
    (bytes([238])*16,bytes([234])*16,bytes([235])*16),
    (bytes([239])*16,bytes([236])*16,bytes([237])*16),
    (bytes([242])*16,bytes([240])*16,bytes([241])*16),
):
    must_accept("LedgerCorrection arithmetic fixture",
                fk_ledger_correction_sql,
                (correction_id,project_a,source_id,reversal_id,None,
                 "Full reversal arithmetic test",uid,"2026-01-04T00:00:00.000000Z"))
reversal_violations=ledger_reversal_violations()
if len(reversal_violations)!=2:
    raise AssertionError(f"Expected exactly two incorrect full reversals to be detected, got {reversal_violations!r}")

# Secondary access-path index inventory: exact source-spec column order.
# Presence is checked here; optimizer plans and write costs are not.
expected_secondary_indexes = [
    ("workspace_members", "user_id, workspace_id"),
    ("workspace_role_assignments", "workspace_member_id, valid_from"),
    ("workspace_role_assignments", "workspace_role_id, valid_from"),
    ("workspace_role_assignments", "assigned_by_user_id"),
    ("project_participants", "user_id, project_id"),
    ("contribution_inputs", "project_id, submitted_at"),
    ("contribution_inputs", "project_participant_id, occurred_at"),
    ("contribution_inputs", "agreement_contribution_rule_id"),
    ("contribution_inputs", "contribution_type_id, status"),
    ("evidence", "project_id, created_at"),
    ("evidence", "owner_user_id, created_at"),
    ("evidence", "evidence_type, created_at"),
    ("work_logs", "project_participant_id, started_at"),
    ("work_logs", "contribution_input_id"),
    ("work_logs", "work_item_id"),
    ("work_logs", "created_by_user_id, created_at"),
    ("work_logs", "status, created_at"),
    ("work_log_revisions", "work_log_id, changed_at"),
    ("work_log_revisions", "changed_by_user_id, changed_at"),
    ("work_log_measurements", "measurement_record_id, work_log_id"),
    ("work_log_corrections", "downstream_review_status, corrected_at"),
    ("work_log_correction_review_items", "work_log_correction_id, stage_code, decision"),
    ("verification_records", "contribution_input_id, verified_at"),
    ("verification_records", "verified_by_participant_id, verified_at"),
    ("contributions", "project_id, project_participant_id, recognized_at"),
    ("contributions", "project_id, contribution_type_id, status"),
    ("contribution_sources", "contribution_id"),
    ("contribution_sources", "contribution_input_id"),
    ("contribution_valuations", "contribution_id, status, valued_at"),
    ("contribution_valuations", "agreement_version_id"),
    ("contribution_ledger_entries", "project_id, project_participant_id, occurred_at"),
    ("contribution_ledger_entries", "contribution_id, occurred_at"),
    ("contribution_ledger_entries", "project_id, entry_type, occurred_at"),
    ("contribution_ledger_entries", "source_reference"),
    ("contribution_ledger_corrections", "project_id, created_at"),
    ("governance_policies", "project_id, status, valid_from"),
    ("governance_decisions", "project_id, status, voting_deadline"),
    ("governance_decisions", "governance_policy_id"),
    ("governance_decisions", "created_by_user_id, opened_at"),
    ("governance_electorate_entries", "governance_decision_id, eligibility_status"),
    ("governance_electorate_entries", "project_participant_id"),
]
for table_name, columns in expected_secondary_indexes:
    expected_columns = [part.strip() for part in columns.split(",")]
    found = False
    for index in db.execute(f"PRAGMA index_list('{table_name}')").fetchall():
        index_name = index[1]
        actual_columns = [row[2] for row in db.execute(
            f"PRAGMA index_info('{index_name}')").fetchall()]
        if actual_columns == expected_columns:
            found = True
            break
    if not found:
        raise AssertionError(
            f"Missing secondary index: {table_name}({columns})"
        )


# Candidate-key and same-Participant FK parity from the Physical Model.
def has_unique_key(table_name, expected_columns):
    expected = list(expected_columns)
    for index in db.execute(f"PRAGMA index_list('{table_name}')").fetchall():
        if index[2] != 1:
            continue
        actual = [row[2] for row in db.execute(
            f"PRAGMA index_info('{index[1]}')").fetchall()]
        if actual == expected:
            return True
    return False

for table_name, columns in (
    ("projects", ("workspace_id", "project_id")),
    ("project_participants", ("project_id", "project_participant_id")),
    ("agreements", ("project_id", "agreement_id")),
    ("agreement_parties", ("agreement_id", "project_participant_id", "party_role")),
    ("agreement_versions", ("agreement_id", "agreement_version_id")),
    ("agreement_contribution_rules", ("agreement_version_id", "contribution_type_id")),
    ("contribution_inputs", ("project_id", "contribution_input_id")),
    ("contribution_inputs", ("project_participant_id", "contribution_input_id")),
    ("contribution_input_values", ("contribution_input_id", "contribution_input_value_id")),
    ("measurement_records", ("project_id", "measurement_record_id")),
    ("measurement_records", ("contribution_input_id", "measurement_record_id")),
    ("work_items", ("project_id", "work_item_id")),
    ("work_logs", ("project_id", "work_log_id")),
    ("work_log_corrections", ("project_id", "work_log_correction_id")),
    ("project_decisions", ("project_id", "project_decision_id")),
    ("project_decision_participants", ("project_id", "project_decision_participant_id")),
    ("project_decision_participants", ("project_decision_id", "project_participant_id")),
    ("project_process_profile_versions", ("project_id", "project_process_profile_version_id")),
    ("project_process_profile_versions", ("project_id", "version_no")),
    ("contribution_input_profile_assignments", ("project_id", "contribution_input_profile_assignment_id")),
    ("evidence", ("project_id", "evidence_id")),
    ("contribution_input_evidence", ("project_id", "contribution_input_evidence_id")),
    ("contribution_input_evidence", ("contribution_input_id", "evidence_id")),
    ("measurement_evidence", ("project_id", "measurement_evidence_id")),
    ("measurement_evidence", ("measurement_record_id", "evidence_id")),
    ("governance_policies", ("project_id", "governance_policy_id")),
    ("governance_decisions", ("project_id", "governance_decision_id")),
    ("governance_electorate_entries", ("project_id", "governance_electorate_entry_id")),
    ("governance_electorate_entries", ("governance_decision_id", "project_participant_id")),
    ("contributions", ("project_id", "contribution_id")),
    ("contributions", ("project_id", "project_participant_id", "contribution_type_id", "contribution_id")),
    ("contribution_ledger_entries", ("project_id", "ledger_entry_id")),
):
    if not has_unique_key(table_name, columns):
        raise AssertionError(
            f"Missing declared candidate key: {table_name}({', '.join(columns)})"
        )

# Append-only and immutable records: both UPDATE and DELETE must fail.
for label, sql, params in (
    ("AuditEvent UPDATE", "UPDATE audit_events SET result='DENIED' WHERE audit_event_id=?",
     (bytes([232])*16,)),
    ("AuditEvent DELETE", "DELETE FROM audit_events WHERE audit_event_id=?",
     (bytes([232])*16,)),
    ("LedgerEntry UPDATE", "UPDATE contribution_ledger_entries SET source_reference='changed' WHERE ledger_entry_id=?",
     (bytes([31])*16,)),
    ("LedgerEntry DELETE", "DELETE FROM contribution_ledger_entries WHERE ledger_entry_id=?",
     (bytes([31])*16,)),
    ("WorkLogRevision UPDATE", "UPDATE work_log_revisions SET reason='changed' WHERE work_log_revision_id=?",
     (bytes([216])*16,)),
    ("WorkLogRevision DELETE", "DELETE FROM work_log_revisions WHERE work_log_revision_id=?",
     (bytes([216])*16,)),
    ("GovernanceRandomDraw UPDATE", "UPDATE governance_random_draws SET algorithm_version='2' WHERE governance_random_draw_id=?",
     (bytes([183])*16,)),
    ("GovernanceRandomDraw DELETE", "DELETE FROM governance_random_draws WHERE governance_random_draw_id=?",
     (bytes([183])*16,)),
    ("GovernanceElectorateEntry UPDATE", "UPDATE governance_electorate_entries SET applied_weight='2.0' WHERE governance_electorate_entry_id=?",
     (bytes([174])*16,)),
    ("GovernanceElectorateEntry DELETE", "DELETE FROM governance_electorate_entries WHERE governance_electorate_entry_id=?",
     (bytes([174])*16,)),
):
    must_reject(label, sql, params)

trigger_count = db.execute(
    """SELECT COUNT(*) FROM sqlite_master
       WHERE type='trigger' AND name IN (
         'trg_audit_events_no_update','trg_audit_events_no_delete',
         'trg_ledger_entries_no_update','trg_ledger_entries_no_delete',
         'trg_work_log_revisions_no_update','trg_work_log_revisions_no_delete',
         'trg_governance_random_draws_no_update','trg_governance_random_draws_no_delete',
         'trg_governance_electorate_entries_no_update',
         'trg_governance_electorate_entries_no_delete'
       )"""
).fetchone()[0]
if trigger_count != 10:
    raise AssertionError(f"Expected 10 append-only triggers, got {trigger_count}")

work_log_input_fk = db.execute(
    "PRAGMA foreign_key_list('work_logs')"
).fetchall()
if not any(
    row[2] == "contribution_inputs"
    and row[3] == "project_participant_id"
    and row[4] == "project_participant_id"
    for row in work_log_input_fk
) or not any(
    row[2] == "contribution_inputs"
    and row[3] == "contribution_input_id"
    and row[4] == "contribution_input_id"
    for row in work_log_input_fk
):
    raise AssertionError(
        "Missing composite WorkLog → ContributionInput same-Participant FK"
    )


# Global FK structural audit: every referenced ordered column tuple must be
# backed by a PRIMARY KEY or UNIQUE index; no FK may silently cascade.
fk_count = 0
for (table_row,) in db.execute(
    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
):
    table_name = table_row
    grouped = {}
    for row in db.execute(f"PRAGMA foreign_key_list('{table_name}')").fetchall():
        grouped.setdefault(row[0], []).append(row)
    for fk_rows in grouped.values():
        fk_rows.sort(key=lambda row: row[1])
        parent_table = fk_rows[0][2]
        child_columns = [row[3] for row in fk_rows]
        parent_columns = [row[4] for row in fk_rows]
        if any(not col for col in parent_columns):
            parent_info = db.execute(
                f"PRAGMA table_info('{parent_table}')"
            ).fetchall()
            parent_columns = [
                row[1] for row in sorted(
                    (row for row in parent_info if row[5] > 0),
                    key=lambda row: row[5],
                )
            ]
        if not child_columns or not parent_columns or len(child_columns) != len(parent_columns):
            raise AssertionError(
                f"Malformed FK mapping: {table_name}({child_columns}) -> "
                f"{parent_table}({parent_columns})"
            )
        parent_info = db.execute(
            f"PRAGMA table_info('{parent_table}')"
        ).fetchall()
        parent_column_names = {row[1] for row in parent_info}
        if not set(parent_columns).issubset(parent_column_names):
            raise AssertionError(
                f"FK references missing parent column: {table_name} -> "
                f"{parent_table}({parent_columns})"
            )
        pk_columns = [
            row[1] for row in sorted(
                (row for row in parent_info if row[5] > 0),
                key=lambda row: row[5],
            )
        ]
        unique_targets = [pk_columns] if pk_columns else []
        for index in db.execute(f"PRAGMA index_list('{parent_table}')").fetchall():
            if index[2] != 1:
                continue
            indexed = [
                row[2] for row in db.execute(
                    f"PRAGMA index_info('{index[1]}')"
                ).fetchall()
            ]
            if indexed and None not in indexed:
                unique_targets.append(indexed)
        if parent_columns not in unique_targets:
            raise AssertionError(
                f"FK target is not an exact ordered PK/UNIQUE key: "
                f"{table_name}({child_columns}) -> "
                f"{parent_table}({parent_columns})"
            )
        for row in fk_rows:
            if row[5] != "NO ACTION" or row[6] != "NO ACTION":
                raise AssertionError(
                    f"Unexpected referential action on {table_name} FK to "
                    f"{parent_table}: ON UPDATE {row[5]}, ON DELETE {row[6]}"
                )
        fk_count += 1

# Isolated command-invariant fixture for WorkLogMeasurement. The link table's
# independent FKs do not prove shared Project/Participant/Input, exact aggregate
# ceilings, or NULL-as-full exclusivity; those rules belong to the locked command.
wm_db = sqlite3.connect(":memory:")
wm_db.execute("PRAGMA foreign_keys=ON")
wm_db.executescript(DDL)

def wm_accept(label, sql, params=()):
    try:
        wm_db.execute(sql, params)
    except sqlite3.IntegrityError as exc:
        raise AssertionError(f"{label}: valid row rejected: {exc}") from exc

wm_user, wm_user_b = bytes([10])*16, bytes([11])*16
wm_workspace, wm_project = bytes([12])*16, bytes([13])*16
wm_participant, wm_participant_b = bytes([14])*16, bytes([15])*16
wm_type, wm_method, wm_method_version = bytes([16])*16, bytes([17])*16, bytes([18])*16
wm_input, wm_input_b = bytes([19])*16, bytes([20])*16
wm_measurements = [bytes([21+i])*16 for i in range(4)]
wm_partial_log, wm_full_log = bytes([30])*16, bytes([31])*16
wm_time = "2026-01-01T00:00:00.000000Z"

for user_id in (wm_user, wm_user_b):
    wm_accept("WorkLogMeasurement fixture user",
              "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
              (user_id,"ACTIVE",wm_time))
wm_accept("WorkLogMeasurement fixture workspace",
          "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
          (wm_workspace,"WLM fixture","ACTIVE",wm_time))
wm_accept("WorkLogMeasurement fixture project",
          "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
          (wm_project,wm_workspace,"WLM project","ACTIVE",wm_time))
for participant_id,user_id in ((wm_participant,wm_user),(wm_participant_b,wm_user_b)):
    wm_accept("WorkLogMeasurement fixture participant",
              "INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
              (participant_id,wm_project,user_id,"ACTIVE",wm_time))
wm_accept("WorkLogMeasurement fixture contribution type",
          "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
          (wm_type,"WLM_TEST","WLM test","ACTIVE"))
wm_accept("WorkLogMeasurement fixture method",
          "INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,?)",
          (wm_method,"WLM_METHOD","WLM method","ACTIVE"))
wm_accept("WorkLogMeasurement fixture method version",
          """INSERT INTO method_versions
          (method_version_id,measurement_method_id,version_no,status,definition,valid_from,
           valid_to,created_at,created_by_user_id) VALUES(?,?,?,?,?,?,?,?,?)""",
          (wm_method_version,wm_method,1,"ACTIVE",'{"schema_version":1}',
           "2026-01-01",None,wm_time,wm_user))
for input_id,participant_id,user_id in (
    (wm_input,wm_participant,wm_user),(wm_input_b,wm_participant_b,wm_user_b)
):
    wm_accept("WorkLogMeasurement fixture input",
              """INSERT INTO contribution_inputs
              (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
               contribution_type_id,input_kind,description,occurred_at,submitted_at,
               submitted_by_user_id,status,parameters_json)
              VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
              (input_id,wm_project,participant_id,None,wm_type,"WORK","WLM input",None,
               wm_time,user_id,"SUBMITTED",'{"schema_version":1}'))
for idx,measurement_id in enumerate(wm_measurements):
    input_id = wm_input_b if idx == 3 else wm_input
    wm_accept("WorkLogMeasurement fixture measurement",
              """INSERT INTO measurement_records
              (measurement_record_id,project_id,contribution_input_id,method_version_id,
               measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
               supersedes_measurement_record_id)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
              (measurement_id,wm_project,input_id,wm_method_version,"1","TASK",
               wm_time,wm_time,"ACTIVE",wm_user,None))
for log_id in (wm_partial_log,wm_full_log):
    wm_accept("WorkLogMeasurement fixture WorkLog",
              """INSERT INTO work_logs
              (work_log_id,project_id,project_participant_id,contribution_input_id,
               created_by_user_id,started_at,ended_at,quantity,unit,created_at,status)
              VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
              (log_id,wm_project,wm_participant,wm_input,wm_user,
               wm_time,None,"10","HOUR",wm_time,"ACTIVE"))

wm_link_sql = """INSERT INTO work_log_measurements
(work_log_measurement_id,work_log_id,measurement_record_id,included_quantity)
VALUES(?,?,?,?)"""
wm_accept("WorkLogMeasurement partial allocation 4",
          wm_link_sql,(bytes([40])*16,wm_partial_log,wm_measurements[0],"4"))
wm_accept("WorkLogMeasurement partial allocation 5",
          wm_link_sql,(bytes([41])*16,wm_partial_log,wm_measurements[1],"5"))
wm_accept("WorkLogMeasurement full inclusion",
          wm_link_sql,(bytes([42])*16,wm_full_log,wm_measurements[0],None))

wm_identity_guard_sql = """
SELECT wlm.work_log_measurement_id
FROM work_log_measurements wlm
JOIN work_logs wl ON wl.work_log_id=wlm.work_log_id
JOIN measurement_records mr ON mr.measurement_record_id=wlm.measurement_record_id
WHERE wl.project_id<>mr.project_id
   OR wl.contribution_input_id<>mr.contribution_input_id
   OR wl.project_participant_id<>(
       SELECT ci.project_participant_id FROM contribution_inputs ci
       WHERE ci.contribution_input_id=mr.contribution_input_id)
"""
def wm_command_violations():
    identity = wm_db.execute(wm_identity_guard_sql).fetchall()
    totals = []
    exclusivity = []
    logs = wm_db.execute("SELECT work_log_id,quantity FROM work_logs").fetchall()
    for log_id,quantity in logs:
        rows = wm_db.execute(
            "SELECT included_quantity FROM work_log_measurements WHERE work_log_id=?",
            (log_id,)
        ).fetchall()
        values = [row[0] for row in rows]
        if any(value is None for value in values) and len(values)>1:
            exclusivity.append(log_id)
        elif values and all(value is not None for value in values):
            if sum((Decimal(value) for value in values),Decimal("0")) > Decimal(quantity):
                totals.append(log_id)
    return identity,totals,exclusivity

def wm_assert_clean(label):
    violations = wm_command_violations()
    if any(violations):
        raise AssertionError(f"{label}: valid WorkLogMeasurement fixture flagged: {violations!r}")

def wm_assert_flags(label, expected_index):
    violations = wm_command_violations()
    if not violations[expected_index]:
        raise AssertionError(f"{label}: expected command invariant violation not detected")

wm_assert_clean("WorkLogMeasurement valid partial and full inclusion shapes")
# The physical FKs allow an over-allocation; exact Decimal command validation flags it.
wm_accept("WorkLogMeasurement deliberate partial over-allocation",
          wm_link_sql,(bytes([43])*16,wm_partial_log,wm_measurements[2],"2"))
wm_assert_flags("WorkLogMeasurement aggregate exceeds WorkLog quantity",1)
# NULL means full inclusion and must be the only link for that WorkLog.
wm_accept("WorkLogMeasurement deliberate mixed full and partial inclusion",
          wm_link_sql,(bytes([44])*16,wm_full_log,wm_measurements[1],"1"))
wm_assert_flags("WorkLogMeasurement NULL full inclusion is exclusive",2)
# Independent FKs permit a link to a different Input's measurement; command guard rejects it.
wm_accept("WorkLogMeasurement deliberate cross-Input link",
          wm_link_sql,(bytes([45])*16,wm_partial_log,wm_measurements[3],"1"))
wm_assert_flags("WorkLogMeasurement shared Project/Participant/Input identity",0)
wm_db.close()

# Isolated ContributionValuation command fixture. Eligibility is based on the
# historical ProfileAssignment of every source Input, all source rules must
# agree on valuation_required, and an optional AgreementVersion must share Project.
val_db = sqlite3.connect(":memory:")
val_db.execute("PRAGMA foreign_keys=ON")
val_db.executescript(DDL)
drop_result_immutability_guards(val_db)

def val_exec(label, sql, params=()):
    try:
        val_db.execute(sql, params)
    except sqlite3.IntegrityError as exc:
        raise AssertionError(f"{label}: fixture row rejected: {exc}") from exc

v_user, v_workspace = bytes([50])*16, bytes([51])*16
v_project, v_project_other = bytes([52])*16, bytes([53])*16
v_participant, v_type = bytes([54])*16, bytes([55])*16
v_agreement_a, v_agreement_b = bytes([56])*16, bytes([57])*16
v_version_a, v_version_rule_b, v_version_other = bytes([58])*16, bytes([59])*16, bytes([60])*16
v_rule_a, v_rule_b = bytes([61])*16, bytes([62])*16
v_profile_full, v_profile_extended = bytes([63])*16, bytes([64])*16
v_input_a, v_input_b = bytes([65])*16, bytes([66])*16
v_contribution = bytes([67])*16
v_valuation = bytes([68])*16
v_time = "2026-01-01T00:00:00.000000Z"
val_exec("Valuation fixture user","INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
         (v_user,"ACTIVE",v_time))
val_exec("Valuation fixture workspace",
         "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
         (v_workspace,"Valuation fixture","ACTIVE",v_time))
for project_id,name in ((v_project,"Valuation Project"),(v_project_other,"Other Project")):
    val_exec("Valuation fixture project",
             "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
             (project_id,v_workspace,name,"ACTIVE",v_time))
val_exec("Valuation fixture participant",
         "INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
         (v_participant,v_project,v_user,"ACTIVE",v_time))
val_exec("Valuation fixture contribution type",
         "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
         (v_type,"VALUATION_TEST","Valuation test","ACTIVE"))
for agreement_id,project_id in ((v_agreement_a,v_project),(v_agreement_b,v_project_other)):
    val_exec("Valuation fixture agreement",
             "INSERT INTO agreements(agreement_id,project_id,agreement_type,status,created_at,created_by_user_id) VALUES(?,?,?,?,?,?)",
             (agreement_id,project_id,"COLLABORATION","ACTIVE",v_time,v_user))
for version_id,agreement_id,version_no in (
    (v_version_a,v_agreement_a,1),(v_version_rule_b,v_agreement_a,2),
    (v_version_other,v_agreement_b,1)
):
    val_exec("Valuation fixture agreement version",
             """INSERT INTO agreement_versions
             (agreement_version_id,agreement_id,version_no,status,valid_from,valid_to,
              raw_agreed_text,parameterized_agreed_text,created_at,created_by_user_id)
             VALUES(?,?,?,?,?,?,?,?,?,?)""",
             (version_id,agreement_id,version_no,"ACTIVE","2026-01-01",None,
              "Agreed","Agreed","2026-01-01T00:00:00.000000Z",v_user))
for rule_id,version_id,valuation_required in (
    (v_rule_a,v_version_a,1),(v_rule_b,v_version_rule_b,0)
):
    val_exec("Valuation fixture contribution rule",
             """INSERT INTO agreement_contribution_rules
             (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
              method_version_id,measurement_required,acceptance_required,valuation_required,rule_parameters)
             VALUES(?,?,?,?,?,?,?,?)""",
             (rule_id,version_id,v_type,None,0,0,valuation_required,None))
for profile_id,version_no,code in (
    (v_profile_full,1,"FULL"),(v_profile_extended,2,"EXTENDED")
):
    val_exec("Valuation fixture process profile",
             """INSERT INTO project_process_profile_versions
             (project_process_profile_version_id,project_id,version_no,profile_code,
              specification_revision,valid_from,created_by_user_id,created_at,reason)
             VALUES(?,?,?,?,?,?,?,?,?)""",
             (profile_id,v_project,version_no,code,"TEST","2026-01-01T00:00:00.000000Z",
              v_user,v_time,"Fixture"))
for input_id in (v_input_a,v_input_b):
    val_exec("Valuation fixture ContributionInput",
             """INSERT INTO contribution_inputs
             (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
              contribution_type_id,input_kind,description,occurred_at,submitted_at,
              submitted_by_user_id,status,parameters_json)
             VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
             (input_id,v_project,v_participant,v_rule_a,v_type,"WORK","Source",None,
              "2026-01-02T00:00:00.000000Z",v_user,"SUBMITTED",'{"schema_version":1}'))
    val_exec("Valuation fixture FULL profile assignment",
             """INSERT INTO contribution_input_profile_assignments
             (contribution_input_profile_assignment_id,project_id,contribution_input_id,
              project_process_profile_version_id,valid_from,valid_to,assigned_by_user_id,reason)
             VALUES(?,?,?,?,?,?,?,?)""",
             (bytes([70 if input_id==v_input_a else 71])*16,v_project,input_id,
              v_profile_full,"2026-01-01T00:00:00.000000Z",None,v_user,"Initial FULL"))
val_exec("Valuation fixture Contribution",
         """INSERT INTO contributions
         (contribution_id,project_id,project_participant_id,contribution_type_id,
          recognized_at,status,created_at,supersedes_contribution_id)
         VALUES(?,?,?,?,?,?,?,?)""",
         (v_contribution,v_project,v_participant,v_type,v_time,"ACTIVE",v_time,None))
for idx,input_id in enumerate((v_input_a,v_input_b),start=1):
    val_exec("Valuation fixture qualitative source",
             """INSERT INTO contribution_sources
             (contribution_source_id,contribution_id,contribution_input_id,
              contribution_input_value_id,allocated_value,unit,source_role)
             VALUES(?,?,?,?,?,?,?)""",
             (bytes([72+idx])*16,v_contribution,input_id,None,None,None,"SOURCE_"+str(idx)))
val_exec("Valuation fixture ContributionValuation",
         """INSERT INTO contribution_valuations
         (contribution_valuation_id,contribution_id,amount,currency_or_unit,valuation_basis,
          valued_at,agreement_version_id,created_by_user_id,status,supersedes_valuation_id)
         VALUES(?,?,?,?,?,?,?,?,?,?)""",
         (v_valuation,v_contribution,"100","EUR","AGREED",v_time,v_version_a,
          v_user,"ACTIVE",None))

def valuation_command_violations():
    non_full = val_db.execute("""
    SELECT cs.contribution_input_id
    FROM contribution_sources cs
    JOIN contribution_valuations cv ON cv.contribution_id=cs.contribution_id
    JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
    WHERE cv.contribution_valuation_id=?
      AND NOT EXISTS (
        SELECT 1
        FROM contribution_input_profile_assignments pa
        JOIN project_process_profile_versions ppv
          ON ppv.project_process_profile_version_id=pa.project_process_profile_version_id
        WHERE pa.contribution_input_id=i.contribution_input_id
          AND pa.valid_from<=i.submitted_at
          AND (pa.valid_to IS NULL OR i.submitted_at<pa.valid_to)
          AND ppv.profile_code='FULL'
      )
    """,(v_valuation,)).fetchall()
    rule_conflicts = val_db.execute("""
    SELECT cs.contribution_input_id
    FROM contribution_sources cs
    JOIN contribution_valuations cv ON cv.contribution_id=cs.contribution_id
    JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
    LEFT JOIN agreement_contribution_rules r
      ON r.agreement_contribution_rule_id=i.agreement_contribution_rule_id
    WHERE cv.contribution_valuation_id=?
    GROUP BY cs.contribution_id
    HAVING COUNT(r.agreement_contribution_rule_id)<>COUNT(cs.contribution_input_id)
       OR COUNT(DISTINCT r.valuation_required)<>1
    """,(v_valuation,)).fetchall()
    agreement_project = val_db.execute("""
    SELECT cv.contribution_valuation_id
    FROM contribution_valuations cv
    JOIN contributions c ON c.contribution_id=cv.contribution_id
    JOIN agreement_versions av ON av.agreement_version_id=cv.agreement_version_id
    JOIN agreements a ON a.agreement_id=av.agreement_id
    WHERE cv.contribution_valuation_id=? AND a.project_id<>c.project_id
    """,(v_valuation,)).fetchall()
    return non_full,rule_conflicts,agreement_project

def valuation_assert_clean(label):
    violations=valuation_command_violations()
    if any(violations):
        raise AssertionError(f"{label}: valid valuation fixture flagged: {violations!r}")

def valuation_assert_flags(label,index):
    violations=valuation_command_violations()
    if not violations[index]:
        raise AssertionError(f"{label}: expected valuation command violation not detected")

valuation_assert_clean("ContributionValuation all sources FULL, rules agree, AgreementVersion same Project")
# Change the historical profile effective at Input submission to EXTENDED.
val_db.execute("""UPDATE contribution_input_profile_assignments
SET project_process_profile_version_id=?
WHERE contribution_input_id=?""",(v_profile_extended,v_input_b))
valuation_assert_flags("ContributionValuation rejects any non-FULL source Input",0)
val_db.execute("""UPDATE contribution_input_profile_assignments
SET project_process_profile_version_id=?
WHERE contribution_input_id=?""",(v_profile_full,v_input_b))
# Different source rules disagree on valuation_required.
val_db.execute("UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
               (v_rule_b,v_input_b))
valuation_assert_flags("ContributionValuation rejects conflicting source rule requirements",1)
val_db.execute("UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
               (v_rule_a,v_input_b))
# A foreign Project's AgreementVersion is a valid FK but invalid valuation context.
val_db.execute("UPDATE contribution_valuations SET agreement_version_id=? WHERE contribution_valuation_id=?",
               (v_version_other,v_valuation))
valuation_assert_flags("ContributionValuation rejects AgreementVersion from another Project",2)
# MeasurementRecord eligibility: BASIC forbids measurement; EXTENDED/FULL require
# measurement_required=1 and the exact MethodVersion selected by the source rule.
v_method, v_method_version = bytes([80])*16, bytes([81])*16
val_exec("Measurement eligibility fixture method",
         "INSERT INTO measurement_methods(measurement_method_id,code,name,status) VALUES(?,?,?,?)",
         (v_method,"MEASURE_TEST","Measurement test","ACTIVE"))
val_exec("Measurement eligibility fixture MethodVersion",
         """INSERT INTO method_versions
         (method_version_id,measurement_method_id,version_no,status,definition,valid_from,
          valid_to,created_at,created_by_user_id)
         VALUES(?,?,?,?,?,?,?,?,?)""",
         (v_method_version,v_method,1,"ACTIVE",'{"schema_version":1}',
          "2026-01-01",None,v_time,v_user))
val_db.execute("""UPDATE agreement_contribution_rules
SET method_version_id=?,measurement_required=1
WHERE agreement_contribution_rule_id IN (?,?)""",
               (v_method_version,v_rule_a,v_rule_b))
v_measurement_a,v_measurement_b=bytes([82])*16,bytes([83])*16
for measurement_id,input_id in ((v_measurement_a,v_input_a),(v_measurement_b,v_input_b)):
    val_exec("Measurement eligibility fixture MeasurementRecord",
             """INSERT INTO measurement_records
             (measurement_record_id,project_id,contribution_input_id,method_version_id,
              measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
              supersedes_measurement_record_id)
             VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
             (measurement_id,v_project,input_id,v_method_version,"1","HOUR",
              v_time,v_time,"ACTIVE",v_user,None))
measurement_guard_sql = """
SELECT mr.measurement_record_id
FROM measurement_records mr
JOIN contribution_inputs i ON i.contribution_input_id=mr.contribution_input_id
LEFT JOIN contribution_input_profile_assignments pa
  ON pa.contribution_input_id=i.contribution_input_id
 AND pa.valid_from<=i.submitted_at
 AND (pa.valid_to IS NULL OR i.submitted_at<pa.valid_to)
LEFT JOIN project_process_profile_versions ppv
  ON ppv.project_process_profile_version_id=pa.project_process_profile_version_id
LEFT JOIN agreement_contribution_rules r
  ON r.agreement_contribution_rule_id=i.agreement_contribution_rule_id
WHERE mr.measurement_record_id IN (?,?)
  AND (ppv.profile_code IS NULL OR ppv.profile_code='BASIC'
       OR r.measurement_required<>1 OR r.method_version_id IS NULL
       OR mr.method_version_id<>r.method_version_id)
"""
measurement_ids=(v_measurement_a,v_measurement_b)
if val_db.execute(measurement_guard_sql,measurement_ids).fetchall():
    raise AssertionError("Valid EXTENDED/FULL MeasurementRecord fixture was rejected")
# BASIC profile is not eligible even if the rule and method are otherwise valid.
val_db.execute("""UPDATE contribution_input_profile_assignments
SET project_process_profile_version_id=?
WHERE contribution_input_id=?""",(v_profile_extended,v_input_b))
if val_db.execute(measurement_guard_sql,measurement_ids).fetchall():
    raise AssertionError("EXTENDED profile should permit MeasurementRecord when the rule requires measurement")
# Add a BASIC version and switch the historical assignment for Input B.
v_profile_basic=bytes([84])*16
val_exec("Measurement eligibility BASIC profile",
         """INSERT INTO project_process_profile_versions
         (project_process_profile_version_id,project_id,version_no,profile_code,
          specification_revision,valid_from,created_by_user_id,created_at,reason)
         VALUES(?,?,?,?,?,?,?,?,?)""",
         (v_profile_basic,v_project,3,"BASIC","TEST",v_time,v_user,v_time,"Fixture"))
val_db.execute("""UPDATE contribution_input_profile_assignments
SET project_process_profile_version_id=?
WHERE contribution_input_id=?""",(v_profile_basic,v_input_b))
if not val_db.execute(measurement_guard_sql,measurement_ids).fetchall():
    raise AssertionError("BASIC profile command guard failed to reject MeasurementRecord")
val_db.execute("""UPDATE contribution_input_profile_assignments
SET project_process_profile_version_id=?
WHERE contribution_input_id=?""",(v_profile_full,v_input_b))
# A source rule with measurement_required=0 makes the MeasurementRecord ineligible.
val_db.execute("UPDATE agreement_contribution_rules SET measurement_required=0,method_version_id=NULL WHERE agreement_contribution_rule_id=?",
               (v_rule_b,))
val_db.execute("UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
               (v_rule_b,v_input_b))
if not val_db.execute(measurement_guard_sql,measurement_ids).fetchall():
    raise AssertionError("measurement_required command guard failed to reject MeasurementRecord")
val_db.close()

# Isolated command-level actor/participant identity probes for Verification
# and Acceptance. The physical FKs independently prove membership and user
# existence but do not prove that the acting User owns the acting Participant,
# nor do they prohibit self-verification/self-acceptance.
actor_db = sqlite3.connect(":memory:")
actor_db.execute("PRAGMA foreign_keys=ON")
actor_db.executescript(DDL)
drop_result_immutability_guards(actor_db)

def actor_exec(label,sql,params=()):
    try:
        actor_db.execute(sql,params)
    except sqlite3.IntegrityError as exc:
        raise AssertionError(f"{label}: fixture rejected: {exc}") from exc

actor_user_a,actor_user_b=bytes([90])*16,bytes([91])*16
actor_workspace,actor_project=bytes([92])*16,bytes([93])*16
actor_part_a,actor_part_b=bytes([94])*16,bytes([95])*16
actor_type,actor_input=bytes([96])*16,bytes([97])*16
actor_time="2026-01-01T00:00:00.000000Z"
for user_id in (actor_user_a,actor_user_b):
    actor_exec("Actor fixture User","INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
               (user_id,"ACTIVE",actor_time))
actor_exec("Actor fixture Workspace",
           "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
           (actor_workspace,"Actor fixture","ACTIVE",actor_time))
actor_exec("Actor fixture Project",
           "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
           (actor_project,actor_workspace,"Actor Project","ACTIVE",actor_time))
for participant_id,user_id in ((actor_part_a,actor_user_a),(actor_part_b,actor_user_b)):
    actor_exec("Actor fixture ProjectParticipant",
               "INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
               (participant_id,actor_project,user_id,"ACTIVE",actor_time))
actor_exec("Actor fixture ContributionType",
           "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,?)",
           (actor_type,"ACTOR_TEST","Actor test","ACTIVE"))
actor_exec("Actor fixture ContributionInput",
           """INSERT INTO contribution_inputs
           (contribution_input_id,project_id,project_participant_id,agreement_contribution_rule_id,
            contribution_type_id,input_kind,description,occurred_at,submitted_at,
            submitted_by_user_id,status,parameters_json)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
           (actor_input,actor_project,actor_part_a,None,actor_type,"TEST","Actor input",None,
            actor_time,actor_user_a,"SUBMITTED",'{"schema_version":1}'))
actor_verify_sql="""INSERT INTO verification_records
(verification_record_id,contribution_input_id,result,record_status,verified_by_participant_id,
 verified_by_user_id,verified_at,comment,supersedes_verification_id)
VALUES(?,?,?,?,?,?,?,?,?)"""
actor_accept_sql="""INSERT INTO acceptances
(acceptance_id,contribution_input_id,decision,record_status,decided_by_participant_id,
 decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
actor_exec("Verification fixture valid external reviewer",
           actor_verify_sql,(bytes([98])*16,actor_input,"VERIFIED","CURRENT",actor_part_b,
                             actor_user_b,actor_time,None,None))
actor_exec("Acceptance fixture valid external decider",
           actor_accept_sql,(bytes([99])*16,actor_input,"ACCEPTED","CURRENT",actor_part_b,
                             actor_user_b,actor_time,None,None,'{"schema_version":1}'))
actor_guard_sql="""
SELECT 'VERIFICATION' AS kind,vr.verification_record_id AS record_id
FROM verification_records vr
JOIN contribution_inputs i ON i.contribution_input_id=vr.contribution_input_id
JOIN project_participants pp ON pp.project_participant_id=vr.verified_by_participant_id
WHERE pp.project_id<>(SELECT project_id FROM contribution_inputs
                      WHERE contribution_input_id=vr.contribution_input_id)
   OR pp.user_id<>vr.verified_by_user_id
   OR pp.project_participant_id=i.project_participant_id
UNION ALL
SELECT 'ACCEPTANCE',a.acceptance_id
FROM acceptances a
JOIN contribution_inputs i ON i.contribution_input_id=a.contribution_input_id
JOIN project_participants pp ON pp.project_participant_id=a.decided_by_participant_id
WHERE pp.project_id<>(SELECT project_id FROM contribution_inputs
                      WHERE contribution_input_id=a.contribution_input_id)
   OR pp.user_id<>a.decided_by_user_id
   OR pp.project_participant_id=i.project_participant_id
"""
def actor_assert_clean(label):
    rows=actor_db.execute(actor_guard_sql).fetchall()
    if rows: raise AssertionError(f"{label}: valid external actor flagged: {rows!r}")
def actor_assert_flags(label,kind):
    rows=actor_db.execute(actor_guard_sql).fetchall()
    if not any(row[0]==kind for row in rows):
        raise AssertionError(f"{label}: expected {kind} violation not detected")
actor_assert_clean("Verification and Acceptance external actor identity")
# The actor's User must be the User bound to the supplied ProjectParticipant.
actor_exec("Verification mismatched participant/user identity passes independent FKs",
           actor_verify_sql,(bytes([100])*16,actor_input,"VERIFIED","SUPERSEDED",
                             actor_part_b,actor_user_a,actor_time,None,None))
actor_assert_flags("Verification rejects mismatched participant/user", "VERIFICATION")
actor_db.execute("DELETE FROM verification_records WHERE verification_record_id=?",(bytes([100])*16,))
# Acceptance cannot be made by the contributor themself.
actor_exec("Acceptance self-acceptance passes independent FKs",
           actor_accept_sql,(bytes([101])*16,actor_input,"ACCEPTED","CURRENT",
                             actor_part_a,actor_user_a,actor_time,None,None,'{"schema_version":1}'))
actor_assert_flags("Acceptance rejects self-acceptance","ACCEPTANCE")
actor_db.close()

print("SEMANTIC_SMOKE=PASS")
print("FK_STRUCTURAL_AUDIT=PASS")
print("APPEND_ONLY_AUDIT=PASS")
print(f"APPEND_ONLY_TRIGGERS={trigger_count}")
print(f"FK_CONSTRAINTS_CHECKED={fk_count}")
print("CASES=UUID,UUID_BINARY_CODEC,UTC_DATETIME_CANONICAL,DATE_CALENDAR_VALIDATION,JSON,BINARY32_BOUNDARIES,VARBINARY64_AND_128_BOUNDARIES,FK,WORKLOG_CORRECTION_ROW_SHAPE,REVIEW_REVISED,REVIEW_ITEM_ALL_STAGES,REVIEW_ITEM_STAGE_MAPPING,REVIEW_ITEM_UNIQUENESS,REVIEW_RATIONALE,PENDING_REPLACEMENT,NO_EXISTING_RESULT,REVIEWER_ASSIGNMENT_LIFECYCLE,SAME_PROJECT_COMPOSITE_FK,LEDGER_CORRECTION_PROJECT_FK,IDENTITY_PERMISSION_SCOPE,ASCII_BINARY_COLLATION,ISO_CURRENCY_SHAPE,ROLE_INTERVALS,DELEGATION_SCOPE,DELEGATION_TIME,AUDIT_DELEGATION_PROJECT,WORKSPACE_PROJECT_AUDIT_FK,GOVERNANCE_POLICY,GOVERNANCE_POLICY_INTERVAL_COMMAND_GUARDS,DECISION_ROUND_DEFAULT,INT_UNSIGNED_BOUNDARY,ELECTORATE_UNIQUENESS,VOTE_VERSIONING,DRAW_ARRAY_SEED,WEIGHT_INTERVAL,ACTIVE_LOCK,LOCK_TYPE,LEDGER_XOR,LEDGER_CORRECTION_IDENTITY,LEDGER_CORRECTION_LINEAGE,AGREEMENT_INTERVAL,AGREEMENT_HASH_BINARY,METHOD_VERSION,MEASUREMENT_SUPERSESSION,VERIFICATION_LINEAGE,ACCEPTANCE_LINEAGE,CONTRIBUTION_LINEAGE,CONTRIBUTION_SOURCE_INPUT_VALUE,CONTRIBUTION_SOURCE_COMMAND_GUARDS,CONTRIBUTION_RECOGNITION_RULE_AND_ACCEPTANCE_GUARDS,SUPERSESSION_CYCLE_GUARDS,VERIFICATION_ACCEPTANCE_IDENTITY_GUARDS,WORK_LOG_MEASUREMENT_COMMAND_GUARDS,VALUATION_FULL_PROFILE_RULE_AND_PROJECT_GUARDS,MEASUREMENT_PROFILE_RULE_METHOD_GUARDS,VERIFICATION_ACCEPTANCE_ACTOR_AND_SELF_ACCEPTANCE_GUARDS,VALUATION_LINEAGE,LEDGER_CORRECTION_COMMAND_GUARDS,LEDGER_CORRECTION_CURRENT_SOURCE_GUARD,LEDGER_CORRECTION_FULL_REVERSAL_ARITHMETIC,GOVERNANCE_VOTE_SNAPSHOT_GUARDS,EVIDENCE_SIZE_UNSIGNED_BIGINT,CANDIDATE_KEY_PARITY,FK_TARGET_KEY_AND_ACTION_AUDIT,APPEND_ONLY_UPDATE_DELETE_GUARDS")
