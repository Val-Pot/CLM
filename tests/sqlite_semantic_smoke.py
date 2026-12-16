import sqlite3
from pathlib import Path

DDL = Path("db/sqlite/schema.sql").read_text(encoding="utf-8")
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
            (b"short", "ACTIVE", "2026-01-01T00:00:00Z"))
uid = bytes(range(16))
must_accept("UUID valid", "INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
            (uid, "ACTIVE", "2026-01-01T00:00:00Z"))

# JSON fields must contain JSON objects, not arrays/scalars/malformed text.
# Disable FK temporarily so this probe isolates JSON CHECK semantics.
db.commit()
db.execute("PRAGMA foreign_keys=OFF")
must_reject("JSON array rejected",
            "INSERT INTO agreement_terms(agreement_term_id,agreement_version_id,term_type,parameters) VALUES(?,?,?,?)",
            (bytes([1])*16, bytes([2])*16, "CUSTOM", "[]"))
must_accept("JSON object accepted",
            "INSERT INTO agreement_terms(agreement_term_id,agreement_version_id,term_type,parameters) VALUES(?,?,?,?)",
            (bytes([3])*16, bytes([4])*16, "CUSTOM", '{"schema_version":1}'))

# FK enforcement is independently exercised with a missing parent.
db.commit()
db.execute("PRAGMA foreign_keys=ON")
must_reject("FK missing workspace",
            "INSERT INTO workspace_members(workspace_member_id,workspace_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",
            (bytes([5])*16, bytes([6])*16, uid, "ACTIVE", "2026-01-01T00:00:00Z"))

# Isolate row CHECK/index tests from parent-row setup; FK checks are tested above.
db.commit()
db.execute("PRAGMA foreign_keys=OFF")
base = (bytes([10])*16, bytes([11])*16, "MEASUREMENT")
must_reject("REVISED requires both source and replacement",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             source_measurement_record_id,decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?,?)""",
            (base[0], base[1], base[2], bytes([12])*16, "REVISED", uid, "2026-01-01T00:00:00Z"))
must_accept("REVISED with source and replacement",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             source_measurement_record_id,replacement_measurement_record_id,
             decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (bytes([13])*16, base[1], "MEASUREMENT", bytes([14])*16, bytes([15])*16,
             "REVISED", uid, "2026-01-01T00:00:00Z"))
must_accept("NO_EXISTING_RESULT has no source",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?)""",
            (bytes([16])*16, base[1], "MEASUREMENT", "NO_EXISTING_RESULT", uid, "2026-01-01T00:00:00Z"))

must_reject("NOT_APPLICABLE requires rationale",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             decision,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?)""",
            (bytes([17])*16, bytes([57])*16, "MEASUREMENT", "NOT_APPLICABLE", uid, "2026-01-01T00:00:00Z"))
must_accept("NOT_APPLICABLE with rationale",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             decision,rationale,reviewed_by_user_id,reviewed_at)
            VALUES(?,?,?,?,?,?,?)""",
            (bytes([18])*16, bytes([58])*16, "MEASUREMENT", "NOT_APPLICABLE", "Out of scope", uid, "2026-01-01T00:00:00Z"))
must_reject("pending review item cannot contain replacement",
            """INSERT INTO work_log_correction_review_items
            (work_log_correction_review_item_id,work_log_correction_id,stage_code,
             replacement_measurement_record_id)
            VALUES(?,?,?,?)""",
            (bytes([19])*16, base[1], "MEASUREMENT", bytes([20])*16))

# Active lock is unique per typed resource; released locks may be followed by a new lock.
lock_cols = """(review_lock_id,work_log_correction_id,resource_type,resource_id,
 contribution_input_id,acquired_at,released_at)"""
lock_sql = "INSERT INTO review_lock_registry "+lock_cols+" VALUES(?,?,?,?,?,?,?)"
resource = bytes([21])*16
must_accept("first active lock", lock_sql,
            (bytes([22])*16, bytes([23])*16, "CONTRIBUTION_INPUT", resource, resource, "2026-01-01T00:00:00Z", None))
must_reject("duplicate active lock", lock_sql,
            (bytes([24])*16, bytes([25])*16, "CONTRIBUTION_INPUT", resource, resource, "2026-01-01T00:00:00Z", None))
db.execute("UPDATE review_lock_registry SET released_at='2026-01-02T00:00:00Z'")
must_accept("reacquire released lock", lock_sql,
            (bytes([26])*16, bytes([27])*16, "CONTRIBUTION_INPUT", resource, resource, "2026-01-03T00:00:00Z", None))
must_reject("lock resource type/column mismatch", lock_sql,
            (bytes([28])*16, bytes([29])*16, "WORK_LOG", resource, resource, "2026-01-01T00:00:00Z", None))

# WorkLogCorrection row-level lifecycle constraints.
correction_sql = """INSERT INTO work_log_corrections
(work_log_correction_id,project_id,source_work_log_id,replacement_work_log_id,
 correction_type,reason,corrected_by_user_id,corrected_at,downstream_review_status,
 reviewed_by_user_id,reviewed_at)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""
correction_row = (bytes([80])*16, bytes([81])*16, bytes([82])*16,
                  bytes([83])*16, "REPLACE", "Correction reason", uid,
                  "2026-01-01T00:00:00Z", "PENDING", None, None)
must_accept("WorkLogCorrection REPLACE with replacement", correction_sql, correction_row)
must_reject("WorkLogCorrection REPLACE requires replacement", correction_sql,
            (bytes([84])*16, bytes([81])*16, bytes([85])*16, None, "REPLACE",
             "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_accept("WorkLogCorrection CANCEL without replacement", correction_sql,
            (bytes([86])*16, bytes([81])*16, bytes([87])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_reject("WorkLogCorrection CANCEL forbids replacement", correction_sql,
            (bytes([88])*16, bytes([81])*16, bytes([89])*16, bytes([90])*16,
             "CANCEL", "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_reject("WorkLogCorrection source can be corrected only once", correction_sql,
            (bytes([91])*16, bytes([81])*16, bytes([82])*16, bytes([92])*16,
             "REPLACE", "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_reject("WorkLogCorrection replacement has one parent", correction_sql,
            (bytes([93])*16, bytes([81])*16, bytes([94])*16, bytes([83])*16,
             "REPLACE", "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_reject("closed WorkLogCorrection requires reviewer and timestamp", correction_sql,
            (bytes([95])*16, bytes([81])*16, bytes([96])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "COMPLETED", None, None))
must_reject("NOT_APPLICABLE WorkLogCorrection has no reviewer", correction_sql,
            (bytes([97])*16, bytes([81])*16, bytes([98])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "NOT_APPLICABLE",
             uid, "2026-01-02T00:00:00Z"))

# ReviewerAssignment row-level lifecycle and active uniqueness.
assignment_sql = """INSERT INTO work_log_correction_reviewer_assignments
(work_log_correction_reviewer_assignment_id,project_id,work_log_correction_id,
 reviewer_project_participant_id,assigned_by_project_participant_id,assigned_at,
 assignment_reason,revoked_at,revoked_by_project_participant_id,revocation_reason)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
assignment_base = (bytes([100])*16, bytes([101])*16, bytes([102])*16,
                   bytes([103])*16, bytes([104])*16, "2026-01-01T00:00:00Z",
                   "Assigned for review", None, None, None)
must_accept("first active Reviewer assignment", assignment_sql, assignment_base)
must_reject("only one active Reviewer assignment per correction", assignment_sql,
            (bytes([105])*16,)+assignment_base[1:])
must_reject("Reviewer revoke fields must be all null or all set", assignment_sql,
            (bytes([106])*16,)+assignment_base[1:7]+
            ("2026-01-02T00:00:00Z", None, "Revoked"))
must_reject("Reviewer revocation must be after assignment", assignment_sql,
            (bytes([107])*16,)+assignment_base[1:7]+
            ("2026-01-01T00:00:00Z", bytes([108])*16, "Revoked"))
# Revoke the first row, then a new active assignment is permitted.
db.execute("""UPDATE work_log_correction_reviewer_assignments
SET revoked_at=?, revoked_by_project_participant_id=?, revocation_reason=?
WHERE work_log_correction_reviewer_assignment_id=?""",
           ("2026-01-02T00:00:00Z", bytes([109])*16, "Reviewer replaced", bytes([100])*16))
must_accept("new Reviewer assignment after revocation", assignment_sql,
            (bytes([110])*16,)+assignment_base[1:])

# Ledger amount/quantity representation is an XOR pair.
ledger_sql = """INSERT INTO contribution_ledger_entries
(ledger_entry_id,project_id,project_participant_id,entry_type,balance_type_id,
 quantity,unit,amount,currency,occurred_at,recorded_at,source_reference,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)"""
ledger_prefix = (bytes([31])*16, bytes([32])*16, bytes([33])*16, "ADJUSTMENT", bytes([34])*16)
ledger_suffix = ("2026-01-01T00:00:00Z","2026-01-01T00:00:00Z","test",uid)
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
                  "2026-01-01T00:00:00Z", uid)
must_accept("AgreementVersion same-day inclusive end", agreement_sql, agreement_base)
must_reject("AgreementVersion version_no must be positive", agreement_sql,
            (bytes([63])*16, bytes([62])*16, 0, "DRAFT", "2026-01-01", None,
             "raw", "parameterized", "2026-01-01T00:00:00Z", uid))
must_reject("AgreementVersion end cannot precede start", agreement_sql,
            (bytes([64])*16, bytes([62])*16, 2, "DRAFT", "2026-01-02", "2026-01-01",
             "raw", "parameterized", "2026-01-01T00:00:00Z", uid))

method_sql = """INSERT INTO method_versions
(method_version_id,measurement_method_id,version_no,status,definition,
 valid_from,valid_to,created_at,created_by_user_id)
VALUES(?,?,?,?,?,?,?,?,?)"""
method_base = (bytes([65])*16, bytes([66])*16, 1, "ACTIVE", '{"schema_version":1}',
               "2026-01-01", "2026-01-02", "2026-01-01T00:00:00Z", uid)
must_accept("MethodVersion positive half-open interval", method_sql, method_base)
must_reject("MethodVersion interval must be non-empty", method_sql,
            (bytes([67])*16, bytes([66])*16, 2, "ACTIVE", '{"schema_version":1}',
             "2026-01-01", "2026-01-01", "2026-01-01T00:00:00Z", uid))
must_reject("MethodVersion version_no must be positive", method_sql,
            (bytes([68])*16, bytes([66])*16, 0, "ACTIVE", '{"schema_version":1}',
             "2026-01-01", None, "2026-01-01T00:00:00Z", uid))
must_reject("MethodVersion number unique within method", method_sql,
            (bytes([69])*16, bytes([66])*16, 1, "ACTIVE", '{"schema_version":1}',
             "2026-01-03", None, "2026-01-01T00:00:00Z", uid))

measurement_sql = """INSERT INTO measurement_records
(measurement_record_id,project_id,contribution_input_id,method_version_id,
 measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
 supersedes_measurement_record_id)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""
measurement_base = (bytes([70])*16, bytes([71])*16, bytes([72])*16,
                    bytes([73])*16, "10.5", "HOUR", "2026-01-01T00:00:00Z",
                    "2026-01-01T00:00:00Z", "ACTIVE", uid)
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
                   bytes([45])*16, "Correction reason", uid, "2026-01-01T00:00:00Z")
must_accept("LedgerCorrection with distinct legs", correction_sql, correction_base)
must_reject("LedgerCorrection cannot reuse source as reversal", correction_sql,
            (bytes([46])*16, bytes([42])*16, bytes([47])*16, bytes([47])*16,
             None, "Reason", uid, "2026-01-01T00:00:00Z"))
must_reject("LedgerCorrection cannot reuse source as replacement", correction_sql,
            (bytes([48])*16, bytes([42])*16, bytes([49])*16, bytes([50])*16,
             bytes([49])*16, "Reason", uid, "2026-01-01T00:00:00Z"))
must_reject("LedgerEntry source cannot be corrected twice", correction_sql,
            (bytes([51])*16, bytes([42])*16, bytes([43])*16, bytes([52])*16,
             None, "Reason", uid, "2026-01-01T00:00:00Z"))
must_reject("LedgerEntry reversal cannot be reused", correction_sql,
            (bytes([53])*16, bytes([42])*16, bytes([54])*16, bytes([44])*16,
             None, "Reason", uid, "2026-01-01T00:00:00Z"))
must_accept("LedgerCorrection replacement is optional", correction_sql,
            (bytes([55])*16, bytes([42])*16, bytes([56])*16, bytes([57])*16,
             None, "Reason", uid, "2026-01-01T00:00:00Z"))
must_accept("Current replacement may become next correction source", correction_sql,
            (bytes([58])*16, bytes([42])*16, bytes([45])*16, bytes([59])*16,
             None, "Reason", uid, "2026-01-01T00:00:00Z"))
must_reject("LedgerEntry replacement leg cannot be reused", correction_sql,
            (bytes([60])*16, bytes([42])*16, bytes([61])*16, bytes([62])*16,
             bytes([45])*16, "Reason", uid, "2026-01-01T00:00:00Z"))

# WorkLogCorrection row-level shape and closed-review metadata.
correction_worklog_sql = """INSERT INTO work_log_corrections
(work_log_correction_id,project_id,source_work_log_id,replacement_work_log_id,
 correction_type,reason,corrected_by_user_id,corrected_at,downstream_review_status,
 reviewed_by_user_id,reviewed_at)
VALUES(?,?,?,?,?,?,?,?,?,?,?)"""
must_accept("WorkLogCorrection REPLACE with replacement", correction_worklog_sql,
            (bytes([110])*16, bytes([111])*16, bytes([112])*16, bytes([113])*16,
             "REPLACE", "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_reject("WorkLogCorrection REPLACE requires replacement", correction_worklog_sql,
            (bytes([114])*16, bytes([111])*16, bytes([114])*16, None, "REPLACE",
             "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_accept("WorkLogCorrection CANCEL without replacement", correction_worklog_sql,
            (bytes([115])*16, bytes([111])*16, bytes([115])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_reject("WorkLogCorrection CANCEL forbids replacement", correction_worklog_sql,
            (bytes([116])*16, bytes([111])*16, bytes([116])*16, bytes([117])*16,
             "CANCEL", "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", None, None))
must_reject("WorkLogCorrection unknown status rejected", correction_worklog_sql,
            (bytes([118])*16, bytes([111])*16, bytes([118])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "UNKNOWN", None, None))
must_reject("closed WorkLogCorrection review requires reviewer and time",
            correction_worklog_sql,
            (bytes([119])*16, bytes([111])*16, bytes([119])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "COMPLETED", None, None))
must_reject("WorkLogCorrection reviewer and timestamp must be paired",
            correction_worklog_sql,
            (bytes([130])*16, bytes([111])*16, bytes([130])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "PENDING", uid, None))
must_reject("NOT_APPLICABLE WorkLogCorrection has no reviewer",
            correction_worklog_sql,
            (bytes([131])*16, bytes([111])*16, bytes([131])*16, None, "CANCEL",
             "Reason", uid, "2026-01-01T00:00:00Z", "NOT_APPLICABLE", uid,
             "2026-01-02T00:00:00Z"))

# ReviewerAssignment row-level lifecycle and active uniqueness.
assignment_sql = """INSERT INTO work_log_correction_reviewer_assignments
(work_log_correction_reviewer_assignment_id,project_id,work_log_correction_id,
 reviewer_project_participant_id,assigned_by_project_participant_id,assigned_at,
 assignment_reason,revoked_at,revoked_by_project_participant_id,revocation_reason)
VALUES(?,?,?,?,?,?,?,?,?,?)"""
assignment_base = (bytes([120])*16, bytes([121])*16, bytes([122])*16,
                   bytes([123])*16, bytes([124])*16, "2026-01-01T00:00:00Z",
                   "Assigned for review", None, None, None)
must_accept("ReviewerAssignment active row", assignment_sql, assignment_base)
must_reject("ReviewerAssignment one active row per correction", assignment_sql,
            (bytes([125])*16,)+assignment_base[1:])
must_reject("ReviewerAssignment revoke metadata must be all present",
            assignment_sql,
            (bytes([126])*16,)+assignment_base[1:7]+
            ("2026-01-02T00:00:00Z", bytes([127])*16, None))
must_reject("ReviewerAssignment revoked_at must be after assigned_at",
            assignment_sql,
            (bytes([128])*16,)+assignment_base[1:7]+
            ("2026-01-01T00:00:00Z", bytes([127])*16, "Revoked"))
db.execute("""UPDATE work_log_correction_reviewer_assignments
SET revoked_at=?,revoked_by_project_participant_id=?,revocation_reason=?
WHERE work_log_correction_reviewer_assignment_id=?""",
           ("2026-01-02T00:00:00Z", bytes([127])*16, "Reassigned", bytes([120])*16))
must_accept("ReviewerAssignment new active row after revocation", assignment_sql,
            (bytes([129])*16,)+assignment_base[1:])

print("SEMANTIC_SMOKE=PASS")
print("CASES=UUID,JSON,FK,WORKLOG_CORRECTION_ROW_SHAPE,REVIEW_REVISED,REVIEW_RATIONALE,PENDING_REPLACEMENT,NO_EXISTING_RESULT,REVIEWER_ASSIGNMENT_LIFECYCLE,ACTIVE_LOCK,LOCK_TYPE,LEDGER_XOR,LEDGER_CORRECTION_IDENTITY,LEDGER_CORRECTION_LINEAGE,AGREEMENT_INTERVAL,METHOD_VERSION,MEASUREMENT_SUPERSESSION")
