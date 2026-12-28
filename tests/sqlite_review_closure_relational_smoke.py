"""Review dependency closure probe against the actual SQLite derivative tables.

The fixture is deliberately small, but all dependency edges are queried from the
real schema tables. It tests fixed-point closure, ContributionSource sibling
expansion, WorkLogMeasurement links, and LedgerCorrection leg expansion.
It does not prove MySQL/InnoDB serialization or production command atomicity.
"""
from pathlib import Path
import sqlite3

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "db" / "sqlite" / "schema.sql"
db = sqlite3.connect(":memory:")
db.execute("PRAGMA foreign_keys=ON")
db.execute("PRAGMA recursive_triggers=ON")
db.executescript(SCHEMA.read_text(encoding="utf-8"))

def uid(n):
    return bytes([n]) * 16

TS = "2026-01-01T00:00:00.000000Z"
db.execute("INSERT INTO users VALUES (?,?,?)", (uid(1), "ACTIVE", TS))
db.execute("INSERT INTO workspaces VALUES (?,?,?,?)", (uid(2), "W", "ACTIVE", TS))
db.execute("INSERT INTO projects VALUES (?,?,?,?,?,?)", (uid(3), uid(2), "P", None, "ACTIVE", TS))
db.execute("INSERT INTO project_participants VALUES (?,?,?,?,?,?)",
           (uid(4), uid(3), uid(1), "ACTIVE", TS, None))
db.execute("INSERT INTO contribution_types VALUES (?,?,?,?,?)",
           (uid(5), "LABOUR", "Labour", None, "ACTIVE"))
db.execute("INSERT INTO measurement_methods VALUES (?,?,?,?,?)",
           (uid(6), "MANUAL", "Manual", None, "ACTIVE"))
db.execute("INSERT INTO method_versions VALUES (?,?,?,?,?,?,?,?,?)",
           (uid(7), uid(6), 1, "ACTIVE", "{}", "2026-01-01", None, TS, uid(1)))
db.execute("INSERT INTO balance_types VALUES (?,?,?,?,?)",
           (uid(8), "CONTRIBUTION", "Contribution", None, "ACTIVE"))

# Three inputs: I0 is the correction root; I1 and I2 are pulled into closure
# through shared Contributions and ContributionSource sibling relationships.
for i in (10, 11, 12):
    db.execute("""INSERT INTO contribution_inputs
      (contribution_input_id,project_id,project_participant_id,
       agreement_contribution_rule_id,contribution_type_id,input_kind,description,
       occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
      VALUES (?,?,?,NULL,?,'WORK','fixture',NULL,?,?, 'SUBMITTED','{}')""",
      (uid(i), uid(3), uid(4), uid(5), TS, uid(1)))

# ContributionInputValue rows are not persistent lock-registry resources, but
# PT-03 requires them in the ordered transient anchor-lock set.
for n, inp in ((13,10),(14,11)):
    db.execute("""INSERT INTO contribution_input_values
      (contribution_input_value_id,contribution_input_id,value,unit,value_role,currency_code)
      VALUES (?,?, '1.0000','UNIT','QUANTITY',NULL)""",
      (uid(n),uid(inp)))

# Four work logs: source/replacement for the root correction and a pair for I1.
for wl, inp in ((20,10),(21,10),(22,11),(23,11)):
    db.execute("""INSERT INTO work_logs
      (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
       created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
      VALUES (?,?,NULL,?,?,?, ?,NULL,'1.0000','HOUR','fixture',?,'ACTIVE')""",
      (uid(wl),uid(3),uid(4),uid(inp),uid(1),TS,TS))

# One measurement per input, with WorkLogMeasurement links for I0 and I1.
for mr, inp in ((30,10),(31,11),(32,12)):
    db.execute("""INSERT INTO measurement_records
      (measurement_record_id,project_id,contribution_input_id,method_version_id,
       measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
       supersedes_measurement_record_id)
      VALUES (?,?,?,?,?,'HOUR',?,?, 'CURRENT',?,NULL)""",
      (uid(mr),uid(3),uid(inp),uid(7),"1.0000",TS,TS,uid(1)))
for w, m in ((20,30),(22,31)):
    db.execute("""INSERT INTO work_log_measurements
      (work_log_measurement_id,work_log_id,measurement_record_id,included_quantity)
      VALUES (?,?,?,'1.0000')""", (uid(100+w),uid(w),uid(m)))

for vr, inp in ((40,10),(41,11),(42,12)):
    db.execute("""INSERT INTO verification_records
      (verification_record_id,contribution_input_id,result,record_status,
       verified_by_participant_id,verified_by_user_id,verified_at,comment,
       supersedes_verification_id)
      VALUES (?,?,'VERIFIED','CURRENT',?,?,?,NULL,NULL)""",
      (uid(vr),uid(inp),uid(4),uid(1),TS))
for ac, inp in ((50,10),(51,11),(52,12)):
    db.execute("""INSERT INTO acceptances
      (acceptance_id,contribution_input_id,decision,record_status,
       decided_by_participant_id,decided_by_user_id,decided_at,comment,
       supersedes_acceptance_id,parameters_json)
      VALUES (?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')""",
      (uid(ac),uid(inp),uid(4),uid(1),TS))

# C0 sources I0 + I1; C1 sources I1 + I2. This forces recursive sibling expansion.
for c in (60,61):
    db.execute("""INSERT INTO contributions
      (contribution_id,project_id,project_participant_id,contribution_type_id,
       recognized_at,status,created_at,supersedes_contribution_id)
      VALUES (?,?,?,?,?,'ACTIVE',?,NULL)""",
      (uid(c),uid(3),uid(4),uid(5),TS,TS))
for n,c,inp in ((70,60,10),(71,60,11),(72,61,11),(73,61,12)):
    db.execute("""INSERT INTO contribution_sources
      (contribution_source_id,contribution_id,contribution_input_id,
       contribution_input_value_id,allocated_value,unit,source_role)
      VALUES (?,?,?,NULL,NULL,NULL,'PRIMARY')""",
      (uid(n),uid(c),uid(inp)))

for v,c in ((80,60),(81,61)):
    db.execute("""INSERT INTO contribution_valuations
      (contribution_valuation_id,contribution_id,amount,currency_or_unit,
       valuation_basis,valued_at,agreement_version_id,created_by_user_id,
       status,supersedes_valuation_id)
      VALUES (?,?, '100.00','USD','FIXTURE',?,NULL,?,'ACTIVE',NULL)""",
      (uid(v),uid(c),TS,uid(1)))

# Two ledger entries point to C0/C1; each has reversal and replacement legs
# in a LedgerCorrection, all of which must be included once any leg is reached.
ledger_ids = [(90,60),(91,61),(92,None),(93,None),(94,None),(95,None)]
for led, contrib in ledger_ids:
    db.execute("""INSERT INTO contribution_ledger_entries
      (ledger_entry_id,project_id,project_participant_id,contribution_id,entry_type,
       balance_type_id,quantity,unit,amount,currency,occurred_at,recorded_at,
       source_reference,reason,created_by_user_id)
      VALUES (?,?,?,?,'ADJUSTMENT',?,NULL,NULL,'100.00','USD',?,?,?,NULL,?)""",
      (uid(led),uid(3),uid(4),uid(contrib) if contrib is not None else None,
       uid(8),TS,TS,f"fixture-{led}",uid(1)))
for lc,src,rev,repl in ((110,90,92,93),(111,91,94,95)):
    db.execute("""INSERT INTO contribution_ledger_corrections
      (ledger_correction_id,project_id,source_entry_id,reversal_entry_id,
       replacement_entry_id,reason,created_by_user_id,created_at)
      VALUES (?,?,?,?,?,'fixture',?,?)""",
      (uid(lc),uid(3),uid(src),uid(rev),uid(repl),uid(1),TS))

# A correction record provides the parent FK required by persistent lock rows.
db.execute("""INSERT INTO work_log_corrections
  (work_log_correction_id,project_id,source_work_log_id,replacement_work_log_id,
   correction_type,reason,corrected_by_user_id,corrected_at,downstream_review_status,
   reviewed_by_user_id,reviewed_at)
  VALUES (?,?,?,?, 'REPLACE','fixture',?,?, 'PENDING',NULL,NULL)""",
  (uid(120),uid(3),uid(20),uid(21),uid(1),TS))

# Edges are derived from actual domain tables, not a hand-authored edge table.
# ContributionSource is traversed in both directions so a reached Contribution
# includes all its sibling input sources. LedgerCorrection expands all legs.
CLOSURE_SQL = """
WITH RECURSIVE
edges(parent_type,parent_id,child_type,child_id) AS (
  SELECT 'CONTRIBUTION_INPUT', contribution_input_id, 'WORK_LOG', work_log_id
    FROM work_logs WHERE contribution_input_id IS NOT NULL
  UNION
  SELECT 'CONTRIBUTION_INPUT', contribution_input_id, 'MEASUREMENT_RECORD', measurement_record_id
    FROM measurement_records
  UNION
  SELECT 'CONTRIBUTION_INPUT', contribution_input_id, 'VERIFICATION_RECORD', verification_record_id
    FROM verification_records
  UNION
  SELECT 'CONTRIBUTION_INPUT', contribution_input_id, 'ACCEPTANCE', acceptance_id
    FROM acceptances
  UNION
  SELECT 'CONTRIBUTION_INPUT', contribution_input_id, 'CONTRIBUTION', contribution_id
    FROM contribution_sources
  UNION
  SELECT 'CONTRIBUTION', contribution_id, 'CONTRIBUTION_INPUT', contribution_input_id
    FROM contribution_sources
  UNION
  SELECT 'CONTRIBUTION', contribution_id, 'CONTRIBUTION_VALUATION', contribution_valuation_id
    FROM contribution_valuations
  UNION
  SELECT 'CONTRIBUTION', contribution_id, 'LEDGER_ENTRY', ledger_entry_id
    FROM contribution_ledger_entries WHERE contribution_id IS NOT NULL
  UNION
  SELECT 'WORK_LOG', work_log_id, 'MEASUREMENT_RECORD', measurement_record_id
    FROM work_log_measurements
  UNION
  SELECT 'MEASUREMENT_RECORD', measurement_record_id, 'WORK_LOG', work_log_id
    FROM work_log_measurements
  UNION
  SELECT 'LEDGER_ENTRY', source_entry_id, 'LEDGER_ENTRY', reversal_entry_id
    FROM contribution_ledger_corrections
  UNION
  SELECT 'LEDGER_ENTRY', source_entry_id, 'LEDGER_ENTRY', replacement_entry_id
    FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
  UNION
  SELECT 'LEDGER_ENTRY', reversal_entry_id, 'LEDGER_ENTRY', source_entry_id
    FROM contribution_ledger_corrections
  UNION
  SELECT 'LEDGER_ENTRY', reversal_entry_id, 'LEDGER_ENTRY', replacement_entry_id
    FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
  UNION
  SELECT 'LEDGER_ENTRY', replacement_entry_id, 'LEDGER_ENTRY', source_entry_id
    FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
  UNION
  SELECT 'LEDGER_ENTRY', replacement_entry_id, 'LEDGER_ENTRY', reversal_entry_id
    FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
),
closure(resource_type,resource_id) AS (
  VALUES ('CONTRIBUTION_INPUT', ?)
  UNION
  SELECT e.child_type,e.child_id
  FROM closure c JOIN edges e
    ON e.parent_type=c.resource_type AND e.parent_id=c.resource_id
)
SELECT resource_type,resource_id FROM closure
"""
actual = set(db.execute(CLOSURE_SQL, (uid(10),)).fetchall())
expected = {
    ("CONTRIBUTION_INPUT",uid(10)),("CONTRIBUTION_INPUT",uid(11)),("CONTRIBUTION_INPUT",uid(12)),
    ("WORK_LOG",uid(20)),("WORK_LOG",uid(21)),("WORK_LOG",uid(22)),("WORK_LOG",uid(23)),
    ("MEASUREMENT_RECORD",uid(30)),("MEASUREMENT_RECORD",uid(31)),("MEASUREMENT_RECORD",uid(32)),
    ("VERIFICATION_RECORD",uid(40)),("VERIFICATION_RECORD",uid(41)),("VERIFICATION_RECORD",uid(42)),
    ("ACCEPTANCE",uid(50)),("ACCEPTANCE",uid(51)),("ACCEPTANCE",uid(52)),
    ("CONTRIBUTION",uid(60)),("CONTRIBUTION",uid(61)),
    ("CONTRIBUTION_VALUATION",uid(80)),("CONTRIBUTION_VALUATION",uid(81)),
    ("LEDGER_ENTRY",uid(90)),("LEDGER_ENTRY",uid(91)),("LEDGER_ENTRY",uid(92)),
    ("LEDGER_ENTRY",uid(93)),("LEDGER_ENTRY",uid(94)),("LEDGER_ENTRY",uid(95)),
}
if actual != expected:
    raise AssertionError(f"actual schema closure mismatch: missing={expected-actual}, extra={actual-expected}")

# The PT-03 anchor set also includes ContributionInputValue rows for every
# reached input. These are transient row locks, not persistent typed lock rows.
reached_inputs=[ident for kind,ident in actual if kind=="CONTRIBUTION_INPUT"]
input_value_anchors=set(db.execute(
    "SELECT contribution_input_value_id FROM contribution_input_values "
    "WHERE contribution_input_id IN ("+
    ",".join("?" for _ in reached_inputs)+")",
    reached_inputs).fetchall())
if input_value_anchors != {(uid(13),),(uid(14),)}:
    raise AssertionError("ContributionInputValue anchor set is incomplete")

# Persist exactly this closure in the real lock registry using its typed FK columns.
typed_column = {
    "CONTRIBUTION_INPUT":"contribution_input_id",
    "WORK_LOG":"work_log_id",
    "MEASUREMENT_RECORD":"measurement_record_id",
    "VERIFICATION_RECORD":"verification_record_id",
    "ACCEPTANCE":"acceptance_id",
    "CONTRIBUTION":"contribution_id",
    "CONTRIBUTION_VALUATION":"contribution_valuation_id",
    "LEDGER_ENTRY":"ledger_entry_id",
}
for n,(kind,ident) in enumerate(sorted(actual,key=lambda x:(x[0],x[1]))):
    col=typed_column[kind]
    db.execute(f"""INSERT INTO review_lock_registry
      (review_lock_id,work_log_correction_id,resource_type,resource_id,{col},acquired_at)
      VALUES (?,?,?,?,?,?)""",
      (uid(130+n),uid(120),kind,ident,ident,TS))
stored=set()
for kind,col in typed_column.items():
    stored.update((kind,row[0]) for row in db.execute(
        f"SELECT {col} FROM review_lock_registry WHERE work_log_correction_id=? AND released_at IS NULL",
        (uid(120),)).fetchall() if row[0] is not None)
if stored != expected:
    raise AssertionError("persisted typed lock set differs from actual-table closure")

# An overlapping active lock for another correction must fail at the real unique index.
db.execute("""INSERT INTO work_log_corrections
  (work_log_correction_id,project_id,source_work_log_id,replacement_work_log_id,
   correction_type,reason,corrected_by_user_id,corrected_at,downstream_review_status,
   reviewed_by_user_id,reviewed_at)
  VALUES (?,?,?,?, 'REPLACE','fixture',?,?, 'PENDING',NULL,NULL)""",
  (uid(121),uid(3),uid(22),uid(23),uid(1),TS))
try:
    db.execute("""INSERT INTO review_lock_registry
      (review_lock_id,work_log_correction_id,resource_type,resource_id,work_log_id,acquired_at)
      VALUES (?,?, 'WORK_LOG',?,?,?)""",
      (uid(250),uid(121),uid(20),uid(20),TS))
except sqlite3.IntegrityError:
    pass
else:
    raise AssertionError("overlapping lock was accepted by actual review_lock_registry")

# Business-process coverage: a linked WorkLog correction must review all six
# downstream stages. Existing current records become record-level ReviewItems;
# an absent result is represented by a stage-level NO_EXISTING_RESULT item.
review_stages = [
    ("MEASUREMENT", "source_measurement_record_id", uid(30), "measurement_records", "measurement_record_id", "status", "CURRENT"),
    ("VERIFICATION", "source_verification_record_id", uid(40), "verification_records", "verification_record_id", "record_status", "CURRENT"),
    ("ACCEPTANCE", "source_acceptance_id", uid(50), "acceptances", "acceptance_id", "record_status", "CURRENT"),
    ("CONTRIBUTION", "source_contribution_id", uid(60), "contributions", "contribution_id", "status", "ACTIVE"),
    ("VALUATION", "source_contribution_valuation_id", uid(80), "contribution_valuations", "contribution_valuation_id", "status", "ACTIVE"),
    ("LEDGER", "source_ledger_entry_id", uid(90), "contribution_ledger_entries", "ledger_entry_id", None, None),
]
for n, (stage, source_col, source_id, table, pk, status_col, current_status) in enumerate(review_stages):
    if status_col:
        row = db.execute(
            f"SELECT {status_col} FROM {table} WHERE {pk}=?", (source_id,)
        ).fetchone()
        if row != (current_status,):
            raise AssertionError(f"{stage}: fixture source is not current/effective")
    db.execute(
        f"""INSERT INTO work_log_correction_review_items
          (work_log_correction_review_item_id,work_log_correction_id,stage_code,
           {source_col},decision,rationale,reviewed_by_user_id,reviewed_at)
          VALUES (?,?,?,?, 'NO_CHANGE_REQUIRED','Reviewed; no downstream change required',?,?)""",
        (uid(160+n), uid(120), stage, source_id, uid(1), TS),
    )

record_level = db.execute(
    """SELECT stage_code, COUNT(*)
       FROM work_log_correction_review_items
       WHERE work_log_correction_id=?
       GROUP BY stage_code ORDER BY stage_code""",
    (uid(120),),
).fetchall()
if record_level != [(stage, 1) for stage in sorted(x[0] for x in review_stages)]:
    raise AssertionError(f"linked correction does not cover exactly six downstream stages: {record_level}")

for stage, source_col, source_id, *_ in review_stages:
    item = db.execute(
        f"SELECT {source_col},decision,rationale FROM work_log_correction_review_items "
        "WHERE work_log_correction_id=? AND stage_code=?",
        (uid(120), stage),
    ).fetchone()
    if item != (source_id, "NO_CHANGE_REQUIRED", "Reviewed; no downstream change required"):
        raise AssertionError(f"{stage}: current downstream result was not represented correctly")

# A linked input with no downstream results still receives six stage-level
# items, each explicitly classified NO_EXISTING_RESULT (not NOT_APPLICABLE).
db.execute("""INSERT INTO contribution_inputs
  (contribution_input_id,project_id,project_participant_id,
   agreement_contribution_rule_id,contribution_type_id,input_kind,description,
   occurred_at,submitted_at,submitted_by_user_id,status,parameters_json)
  VALUES (?,?,?,NULL,?,'WORK','no downstream fixture',NULL,?,?, 'SUBMITTED','{}')""",
  (uid(15),uid(3),uid(4),uid(5),TS,uid(1)))
db.execute("""INSERT INTO work_logs
  (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
   created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
  VALUES (?,?,NULL,?,?,?, ?,NULL,'1.0000','HOUR','no downstream fixture',?,'ACTIVE')""",
  (uid(25),uid(3),uid(4),uid(15),uid(1),TS,TS))
db.execute("""INSERT INTO work_log_corrections
  (work_log_correction_id,project_id,source_work_log_id,replacement_work_log_id,
   correction_type,reason,corrected_by_user_id,corrected_at,downstream_review_status,
   reviewed_by_user_id,reviewed_at)
  VALUES (?,?,?,NULL,'CANCEL','no downstream fixture',?,?, 'PENDING',NULL,NULL)""",
  (uid(122),uid(3),uid(25),uid(1),TS))
for n, (stage, *_rest) in enumerate(review_stages):
    db.execute("""INSERT INTO work_log_correction_review_items
      (work_log_correction_review_item_id,work_log_correction_id,stage_code,
       decision,reviewed_by_user_id,reviewed_at)
      VALUES (?,?,?,'NO_EXISTING_RESULT',?,?)""",
      (uid(170+n),uid(122),stage,uid(1),TS))
no_result = db.execute(
    """SELECT stage_code, decision,
              source_measurement_record_id,source_verification_record_id,
              source_acceptance_id,source_contribution_id,
              source_contribution_valuation_id,source_ledger_entry_id
       FROM work_log_correction_review_items
       WHERE work_log_correction_id=? ORDER BY stage_code""",
    (uid(122),),
).fetchall()
if len(no_result) != 6 or any(row[1] != "NO_EXISTING_RESULT" or any(v is not None for v in row[2:]) for row in no_result):
    raise AssertionError("missing downstream results must be six stage-level NO_EXISTING_RESULT items")

# An unlinked WorkLog has no downstream review at all: NOT_APPLICABLE is
# distinct from a linked input whose six stages have no existing result.
db.execute("""INSERT INTO work_logs
  (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
   created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
  VALUES (?,?,NULL,?,NULL,?, ?,NULL,'1.0000','HOUR','unlinked fixture',?,'ACTIVE')""",
  (uid(26),uid(3),uid(4),uid(1),TS,TS))
db.execute("""INSERT INTO work_log_corrections
  (work_log_correction_id,project_id,source_work_log_id,replacement_work_log_id,
   correction_type,reason,corrected_by_user_id,corrected_at,downstream_review_status,
   reviewed_by_user_id,reviewed_at)
  VALUES (?,?,?,NULL,'CANCEL','unlinked WorkLog',?,?, 'NOT_APPLICABLE',NULL,NULL)""",
  (uid(123),uid(3),uid(26),uid(1),TS))
if db.execute(
    "SELECT COUNT(*) FROM work_log_correction_review_items WHERE work_log_correction_id=?",
    (uid(123),),
).fetchone()[0] != 0:
    raise AssertionError("WorkLog without ContributionInput must not create downstream ReviewItems")
if db.execute(
    "SELECT COUNT(*) FROM review_lock_registry WHERE work_log_correction_id=?",
    (uid(123),),
).fetchone()[0] != 0:
    raise AssertionError("WorkLog without ContributionInput must not create downstream resource locks")

print("WORKLOG_REVIEW_SIX_STAGE_COVERAGE=PASS")
print("WORKLOG_REVIEW_RECORD_LEVEL_ITEMS=PASS")
print("WORKLOG_REVIEW_NO_EXISTING_RESULT=PASS")
print("WORKLOG_REVIEW_NOT_APPLICABLE=PASS")


# Conditional immutability: historical result payloads cannot be rewritten.
# Only lifecycle status transitions explicitly described by the physical specs pass.
def must_reject(label, sql, params):
    try:
        db.execute(sql, params)
    except sqlite3.IntegrityError:
        return
    raise AssertionError(f"{label}: mutation unexpectedly succeeded")

db.execute("UPDATE verification_records SET record_status='SUPERSEDED' WHERE verification_record_id=?",
           (uid(40),))
must_reject("Verification result payload update",
            "UPDATE verification_records SET result='NOT_VERIFIED' WHERE verification_record_id=?",
            (uid(41),))
must_reject("Verification delete",
            "DELETE FROM verification_records WHERE verification_record_id=?", (uid(42),))

db.execute("UPDATE acceptances SET record_status='SUPERSEDED' WHERE acceptance_id=?", (uid(50),))
must_reject("Acceptance decision payload update",
            "UPDATE acceptances SET decision='REJECTED' WHERE acceptance_id=?", (uid(51),))
must_reject("Acceptance delete",
            "DELETE FROM acceptances WHERE acceptance_id=?", (uid(52),))

db.execute("UPDATE contributions SET status='SUPERSEDED' WHERE contribution_id=?", (uid(60),))
db.execute("UPDATE contributions SET status='WITHDRAWN' WHERE contribution_id=?", (uid(61),))
must_reject("Contribution recognition payload update",
            "UPDATE contributions SET recognized_at='2026-02-01T00:00:00.000000Z' WHERE contribution_id=?",
            (uid(60),))
must_reject("Contribution delete",
            "DELETE FROM contributions WHERE contribution_id=?", (uid(61),))

db.execute("UPDATE contribution_valuations SET status='SUPERSEDED' WHERE contribution_valuation_id=?",
           (uid(80),))
db.execute("UPDATE contribution_valuations SET status='WITHDRAWN' WHERE contribution_valuation_id=?",
           (uid(81),))
must_reject("Valuation amount payload update",
            "UPDATE contribution_valuations SET amount='999.00' WHERE contribution_valuation_id=?",
            (uid(80),))
must_reject("Valuation delete",
            "DELETE FROM contribution_valuations WHERE contribution_valuation_id=?", (uid(81),))



# Review completion is a business predicate: all six stages must exist and
# every item must have a recorded decision. A linked Input with no prior
# downstream results is still reviewable and can complete with six
# NO_EXISTING_RESULT decisions.
REQUIRED_REVIEW_STAGES = {
    "MEASUREMENT", "VERIFICATION", "ACCEPTANCE",
    "CONTRIBUTION", "VALUATION", "LEDGER",
}

def review_completion_violations(correction_id):
    rows = db.execute(
        """SELECT stage_code, decision
           FROM work_log_correction_review_items
           WHERE work_log_correction_id=?""",
        (correction_id,),
    ).fetchall()
    present = {stage for stage, _ in rows}
    missing = REQUIRED_REVIEW_STAGES - present
    pending = [(stage, decision) for stage, decision in rows if decision is None]
    unknown = present - REQUIRED_REVIEW_STAGES
    return missing, pending, unknown

# Positive: all six stage-level NO_EXISTING_RESULT decisions satisfy the
# completion gate for the linked WorkLog correction uid(122).
missing, pending, unknown = review_completion_violations(uid(122))
if missing or pending or unknown:
    raise AssertionError(
        f"complete review unexpectedly rejected: missing={missing}, pending={pending}, unknown={unknown}"
    )
db.execute(
    """UPDATE work_log_corrections
       SET downstream_review_status='COMPLETED', reviewed_by_user_id=?, reviewed_at=?
       WHERE work_log_correction_id=?""",
    (uid(1), TS, uid(122)),
)
if db.execute(
    "SELECT downstream_review_status FROM work_log_corrections WHERE work_log_correction_id=?",
    (uid(122),),
).fetchone() != ("COMPLETED",):
    raise AssertionError("fully decided six-stage review did not close")

# Negative: a missing stage blocks completion even if all remaining items
# are decided. Restore the row after the predicate probe.
removed = db.execute(
    """DELETE FROM work_log_correction_review_items
       WHERE work_log_correction_id=? AND stage_code='LEDGER'""",
    (uid(122),),
).rowcount
if removed != 1:
    raise AssertionError("expected one LEDGER stage item to remove for negative probe")
missing, pending, unknown = review_completion_violations(uid(122))
if missing != {"LEDGER"} or pending or unknown:
    raise AssertionError("missing downstream stage was not detected by completion predicate")
db.execute(
    """INSERT INTO work_log_correction_review_items
      (work_log_correction_review_item_id,work_log_correction_id,stage_code,
       decision,reviewed_by_user_id,reviewed_at)
      VALUES (?,?,?,'NO_EXISTING_RESULT',?,?)""",
    (uid(190), uid(122), "LEDGER", uid(1), TS),
)

# Negative: an item without a decision blocks completion even when all six
# stages are present. The row is restored to its reviewed state afterwards.
ledger_item_id = uid(190)
db.execute(
    """UPDATE work_log_correction_review_items
       SET decision=NULL, reviewed_by_user_id=NULL, reviewed_at=NULL
       WHERE work_log_correction_review_item_id=?""",
    (ledger_item_id,),
)
missing, pending, unknown = review_completion_violations(uid(122))
if missing or len(pending) != 1 or pending[0][0] != "LEDGER" or unknown:
    raise AssertionError("undecided ReviewItem was not detected by completion predicate")
db.execute(
    """UPDATE work_log_correction_review_items
       SET decision='NO_EXISTING_RESULT', reviewed_by_user_id=?, reviewed_at=?
       WHERE work_log_correction_review_item_id=?""",
    (uid(1), TS, ledger_item_id),
)

print("WORKLOG_REVIEW_COMPLETION_GATE=PASS")
print("WORKLOG_REVIEW_MISSING_STAGE_BLOCK=PASS")
print("WORKLOG_REVIEW_PENDING_ITEM_BLOCK=PASS")


# A REVISED MeasurementRecord item must point to a replacement that is the
# direct successor of the declared source, in the same Project and
# ContributionInput. The FKs alone only prove that both rows exist.
# The schema allows only one CURRENT measurement per ContributionInput.
# Retire the existing current rows before inserting their direct successors.
db.execute(
    "UPDATE measurement_records SET status='SUPERSEDED' WHERE measurement_record_id IN (?, ?)",
    (uid(31), uid(32)),
)
db.execute("""INSERT INTO measurement_records
  (measurement_record_id,project_id,contribution_input_id,method_version_id,
   measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
   supersedes_measurement_record_id)
  VALUES (?,?,?,?,?,'HOUR',?,?,'CURRENT',?,?)""",
  (uid(193),uid(3),uid(11),uid(7),'1.2500',TS,TS,uid(1),uid(31)))
db.execute("""INSERT INTO measurement_records
  (measurement_record_id,project_id,contribution_input_id,method_version_id,
   measured_value,unit,measured_at,recorded_at,status,created_by_user_id,
   supersedes_measurement_record_id)
  VALUES (?,?,?,?,?,'HOUR',?,?,'CURRENT',?,NULL)""",
  (uid(194),uid(3),uid(12),uid(7),'1.5000',TS,TS,uid(1)))
db.execute("""INSERT INTO work_log_correction_review_items
  (work_log_correction_review_item_id,work_log_correction_id,stage_code,
   source_measurement_record_id,replacement_measurement_record_id,decision,
   reviewed_by_user_id,reviewed_at)
  VALUES (?,?, 'MEASUREMENT',?,?,'REVISED',?,?)""",
  (uid(195),uid(120),uid(31),uid(193),uid(1),TS))
db.execute("""INSERT INTO work_log_correction_review_items
  (work_log_correction_review_item_id,work_log_correction_id,stage_code,
   source_measurement_record_id,replacement_measurement_record_id,decision,
   reviewed_by_user_id,reviewed_at)
  VALUES (?,?, 'MEASUREMENT',?,?,'REVISED',?,?)""",
  (uid(196),uid(120),uid(32),uid(194),uid(1),TS))

def revised_measurement_lineage_is_valid(item_id):
    row = db.execute(
        """SELECT
             source.project_id = replacement.project_id
             AND source.contribution_input_id = replacement.contribution_input_id
             AND replacement.supersedes_measurement_record_id = source.measurement_record_id
           FROM work_log_correction_review_items item
           JOIN measurement_records source
             ON source.measurement_record_id = item.source_measurement_record_id
           JOIN measurement_records replacement
             ON replacement.measurement_record_id = item.replacement_measurement_record_id
           WHERE item.work_log_correction_review_item_id=?
             AND item.stage_code='MEASUREMENT'
             AND item.decision='REVISED'""",
        (item_id,),
    ).fetchone()
    return row == (1,)

if not revised_measurement_lineage_is_valid(uid(195)):
    raise AssertionError("valid MeasurementRecord successor lineage was rejected")
if revised_measurement_lineage_is_valid(uid(196)):
    raise AssertionError("REVISED item accepted a replacement without direct supersedes lineage")

print("WORKLOG_REVIEW_REVISED_MEASUREMENT_LINEAGE=PASS")
print("WORKLOG_REVIEW_REVISED_WRONG_SUCCESSOR_REJECTED=PASS")


# Five additional REVISED-stage lineage predicates. Positive and negative rows
# satisfy their individual FKs; command predicates check cross-table lineage.

# Each source is retired before a replacement becomes the one CURRENT record.
retired_verifications = db.execute(
    "UPDATE verification_records SET record_status='SUPERSEDED' "
    "WHERE contribution_input_id IN (?,?) AND record_status='CURRENT'",
    (uid(11), uid(12)),
).rowcount
if retired_verifications != 2:
    raise AssertionError(
        f"expected to retire exactly two current VerificationRecords, got {retired_verifications}"
    )

db.execute("""INSERT INTO verification_records
  (verification_record_id,contribution_input_id,result,record_status,verified_by_participant_id,verified_by_user_id,verified_at,comment,supersedes_verification_id)
  VALUES (?,?,'VERIFIED','CURRENT',?,?,?,NULL,?)""",(uid(197),uid(11),uid(4),uid(1),TS,uid(41)))
db.execute("""INSERT INTO verification_records
  (verification_record_id,contribution_input_id,result,record_status,verified_by_participant_id,verified_by_user_id,verified_at,comment,supersedes_verification_id)
  VALUES (?,?,'VERIFIED','CURRENT',?,?,?,NULL,NULL)""",(uid(198),uid(12),uid(4),uid(1),TS))
for item_id, source_id, replacement_id in ((uid(211),uid(41),uid(197)),(uid(212),uid(42),uid(198))):
    db.execute("""INSERT INTO work_log_correction_review_items
      (work_log_correction_review_item_id,work_log_correction_id,stage_code,source_verification_record_id,replacement_verification_record_id,decision,reviewed_by_user_id,reviewed_at)
      VALUES (?,?,'VERIFICATION',?,?,'REVISED',?,?)""",(item_id,uid(120),source_id,replacement_id,uid(1),TS))
def revised_verification_lineage_is_valid(item_id):
    row=db.execute("""SELECT source.contribution_input_id=replacement.contribution_input_id AND replacement.supersedes_verification_id=source.verification_record_id
      FROM work_log_correction_review_items item JOIN verification_records source ON source.verification_record_id=item.source_verification_record_id
      JOIN verification_records replacement ON replacement.verification_record_id=item.replacement_verification_record_id
      WHERE item.work_log_correction_review_item_id=? AND item.stage_code='VERIFICATION' AND item.decision='REVISED'""",(item_id,)).fetchone()
    return row==(1,)
if not revised_verification_lineage_is_valid(uid(211)) or revised_verification_lineage_is_valid(uid(212)):
    raise AssertionError("VerificationRecord direct-successor lineage predicate failed")

db.execute("UPDATE acceptances SET record_status='SUPERSEDED' WHERE acceptance_id IN (?,?)", (uid(51), uid(52)))

db.execute("""INSERT INTO acceptances
  (acceptance_id,contribution_input_id,decision,record_status,decided_by_participant_id,decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
  VALUES (?,?,'ACCEPTED','CURRENT',?,?,?,NULL,?,'{}')""",(uid(199),uid(11),uid(4),uid(1),TS,uid(51)))
db.execute("""INSERT INTO acceptances
  (acceptance_id,contribution_input_id,decision,record_status,decided_by_participant_id,decided_by_user_id,decided_at,comment,supersedes_acceptance_id,parameters_json)
  VALUES (?,?,'ACCEPTED','CURRENT',?,?,?,NULL,NULL,'{}')""",(uid(200),uid(12),uid(4),uid(1),TS))
for item_id, source_id, replacement_id in ((uid(213),uid(51),uid(199)),(uid(214),uid(52),uid(200))):
    db.execute("""INSERT INTO work_log_correction_review_items
      (work_log_correction_review_item_id,work_log_correction_id,stage_code,source_acceptance_id,replacement_acceptance_id,decision,reviewed_by_user_id,reviewed_at)
      VALUES (?,?,'ACCEPTANCE',?,?,'REVISED',?,?)""",(item_id,uid(120),source_id,replacement_id,uid(1),TS))
def revised_acceptance_lineage_is_valid(item_id):
    row=db.execute("""SELECT source.contribution_input_id=replacement.contribution_input_id AND replacement.supersedes_acceptance_id=source.acceptance_id
      FROM work_log_correction_review_items item JOIN acceptances source ON source.acceptance_id=item.source_acceptance_id
      JOIN acceptances replacement ON replacement.acceptance_id=item.replacement_acceptance_id
      WHERE item.work_log_correction_review_item_id=? AND item.stage_code='ACCEPTANCE' AND item.decision='REVISED'""",(item_id,)).fetchone()
    return row==(1,)
if not revised_acceptance_lineage_is_valid(uid(213)) or revised_acceptance_lineage_is_valid(uid(214)):
    raise AssertionError("Acceptance direct-successor lineage predicate failed")

# Fresh source Contributions avoid source IDs already used by the review fixture.
db.execute("""INSERT INTO contributions
  (contribution_id,project_id,project_participant_id,contribution_type_id,recognized_at,status,created_at,supersedes_contribution_id)
  VALUES (?,?,?,?,?,'ACTIVE',?,NULL)""",(uid(225),uid(3),uid(4),uid(5),TS,TS))
db.execute("""INSERT INTO contributions
  (contribution_id,project_id,project_participant_id,contribution_type_id,recognized_at,status,created_at,supersedes_contribution_id)
  VALUES (?,?,?,?,?,'ACTIVE',?,NULL)""",(uid(226),uid(3),uid(4),uid(5),TS,TS))

db.execute("""INSERT INTO contributions
  (contribution_id,project_id,project_participant_id,contribution_type_id,recognized_at,status,created_at,supersedes_contribution_id)
  VALUES (?,?,?,?,?,'ACTIVE',?,?)""",(uid(201),uid(3),uid(4),uid(5),TS,TS,uid(225)))
db.execute("""INSERT INTO contributions
  (contribution_id,project_id,project_participant_id,contribution_type_id,recognized_at,status,created_at,supersedes_contribution_id)
  VALUES (?,?,?,?,?,'ACTIVE',?,NULL)""",(uid(202),uid(3),uid(4),uid(5),TS,TS))
for item_id, source_id, replacement_id in ((uid(215),uid(225),uid(201)),(uid(216),uid(226),uid(202))):
    db.execute("""INSERT INTO work_log_correction_review_items
      (work_log_correction_review_item_id,work_log_correction_id,stage_code,source_contribution_id,replacement_contribution_id,decision,reviewed_by_user_id,reviewed_at)
      VALUES (?,?,'CONTRIBUTION',?,?,'REVISED',?,?)""",(item_id,uid(120),source_id,replacement_id,uid(1),TS))
def revised_contribution_lineage_is_valid(item_id):
    row=db.execute("""SELECT source.project_id=replacement.project_id AND source.project_participant_id=replacement.project_participant_id
        AND source.contribution_type_id=replacement.contribution_type_id AND replacement.supersedes_contribution_id=source.contribution_id
      FROM work_log_correction_review_items item JOIN contributions source ON source.contribution_id=item.source_contribution_id
      JOIN contributions replacement ON replacement.contribution_id=item.replacement_contribution_id
      WHERE item.work_log_correction_review_item_id=? AND item.stage_code='CONTRIBUTION' AND item.decision='REVISED'""",(item_id,)).fetchone()
    return row==(1,)
if not revised_contribution_lineage_is_valid(uid(215)) or revised_contribution_lineage_is_valid(uid(216)):
    raise AssertionError("Contribution direct-successor lineage predicate failed")

# Independent source valuation for the negative case.
db.execute("""INSERT INTO contribution_valuations
  (contribution_valuation_id,contribution_id,amount,currency_or_unit,valuation_basis,valued_at,agreement_version_id,created_by_user_id,status,supersedes_valuation_id)
  VALUES (?,?,'90.00','USD','FIXTURE',?,NULL,?,'ACTIVE',NULL)""",(uid(224),uid(61),TS,uid(1)))
db.execute("""INSERT INTO contribution_valuations
  (contribution_valuation_id,contribution_id,amount,currency_or_unit,valuation_basis,valued_at,agreement_version_id,created_by_user_id,status,supersedes_valuation_id)
  VALUES (?,?,'110.00','USD','FIXTURE',?,NULL,?,'ACTIVE',?)""",(uid(203),uid(61),TS,uid(1),uid(81)))
db.execute("""INSERT INTO contribution_valuations
  (contribution_valuation_id,contribution_id,amount,currency_or_unit,valuation_basis,valued_at,agreement_version_id,created_by_user_id,status,supersedes_valuation_id)
  VALUES (?,?,'120.00','USD','FIXTURE',?,NULL,?,'ACTIVE',NULL)""",(uid(204),uid(61),TS,uid(1)))
for item_id, source_id, replacement_id in ((uid(217),uid(81),uid(203)),(uid(218),uid(224),uid(204))):
    db.execute("""INSERT INTO work_log_correction_review_items
      (work_log_correction_review_item_id,work_log_correction_id,stage_code,source_contribution_valuation_id,replacement_contribution_valuation_id,decision,reviewed_by_user_id,reviewed_at)
      VALUES (?,?,'VALUATION',?,?,'REVISED',?,?)""",(item_id,uid(120),source_id,replacement_id,uid(1),TS))
def revised_valuation_lineage_is_valid(item_id):
    row=db.execute("""SELECT source.contribution_id=replacement.contribution_id AND replacement.supersedes_valuation_id=source.contribution_valuation_id
      FROM work_log_correction_review_items item JOIN contribution_valuations source ON source.contribution_valuation_id=item.source_contribution_valuation_id
      JOIN contribution_valuations replacement ON replacement.contribution_valuation_id=item.replacement_contribution_valuation_id
      WHERE item.work_log_correction_review_item_id=? AND item.stage_code='VALUATION' AND item.decision='REVISED'""",(item_id,)).fetchone()
    return row==(1,)
if not revised_valuation_lineage_is_valid(uid(217)) or revised_valuation_lineage_is_valid(uid(218)):
    raise AssertionError("ContributionValuation direct-successor lineage predicate failed")

# Ledger ReviewItem references a correction. Its source leg must equal the
# declared source entry; its replacement leg must exist in the same Project.
# Fresh LedgerEntry sources avoid entries already used by closure corrections.
for entry_id in (226,227,228):
    db.execute("""INSERT INTO contribution_ledger_entries
      (ledger_entry_id,project_id,project_participant_id,contribution_id,entry_type,balance_type_id,quantity,unit,amount,currency,occurred_at,recorded_at,source_reference,reason,created_by_user_id)
      VALUES (?,?,?,NULL,'ADJUSTMENT',?,NULL,NULL,'100.00','USD',?,?,?,NULL,?)""",
      (uid(entry_id),uid(3),uid(4),uid(8),TS,TS,f"review-source-{entry_id}",uid(1)))
for entry_id in (205,206,207,208):
    db.execute("""INSERT INTO contribution_ledger_entries
      (ledger_entry_id,project_id,project_participant_id,contribution_id,entry_type,balance_type_id,quantity,unit,amount,currency,occurred_at,recorded_at,source_reference,reason,created_by_user_id)
      VALUES (?,?,?,NULL,'ADJUSTMENT',?,NULL,NULL,'100.00','USD',?,?,?,NULL,?)""",
      (uid(entry_id),uid(3),uid(4),uid(8),TS,TS,f"review-lineage-{entry_id}",uid(1)))
for correction_id, source_id, reversal_id, replacement_id in ((209,226,205,206),(210,228,207,208)):
    db.execute("""INSERT INTO contribution_ledger_corrections
      (ledger_correction_id,project_id,source_entry_id,reversal_entry_id,replacement_entry_id,reason,created_by_user_id,created_at)
      VALUES (?,?,?,?,?,'review lineage fixture',?,?)""",
      (uid(correction_id),uid(3),uid(source_id),uid(reversal_id),uid(replacement_id),uid(1),TS))
for item_id, source_id, correction_id in ((uid(219),uid(226),uid(209)),(uid(220),uid(227),uid(210))):
    db.execute("""INSERT INTO work_log_correction_review_items
      (work_log_correction_review_item_id,work_log_correction_id,stage_code,source_ledger_entry_id,ledger_correction_id,decision,reviewed_by_user_id,reviewed_at)
      VALUES (?,?,'LEDGER',?,?,'REVISED',?,?)""",(item_id,uid(120),source_id,correction_id,uid(1),TS))
def revised_ledger_lineage_is_valid(item_id):
    row=db.execute("""SELECT correction.source_entry_id=source.ledger_entry_id AND correction.project_id=source.project_id AND replacement.project_id=source.project_id
      FROM work_log_correction_review_items item JOIN contribution_ledger_entries source ON source.ledger_entry_id=item.source_ledger_entry_id
      JOIN contribution_ledger_corrections correction ON correction.ledger_correction_id=item.ledger_correction_id
      JOIN contribution_ledger_entries replacement ON replacement.ledger_entry_id=correction.replacement_entry_id
      WHERE item.work_log_correction_review_item_id=? AND item.stage_code='LEDGER' AND item.decision='REVISED'""",(item_id,)).fetchone()
    return row==(1,)
if not revised_ledger_lineage_is_valid(uid(219)) or revised_ledger_lineage_is_valid(uid(220)):
    raise AssertionError("LedgerCorrection source/replacement lineage predicate failed")

print("WORKLOG_REVIEW_REVISED_VERIFICATION_LINEAGE=PASS")
print("WORKLOG_REVIEW_REVISED_VERIFICATION_WRONG_SUCCESSOR_REJECTED=PASS")
print("WORKLOG_REVIEW_REVISED_ACCEPTANCE_LINEAGE=PASS")
print("WORKLOG_REVIEW_REVISED_ACCEPTANCE_WRONG_SUCCESSOR_REJECTED=PASS")
print("WORKLOG_REVIEW_REVISED_CONTRIBUTION_LINEAGE=PASS")
print("WORKLOG_REVIEW_REVISED_CONTRIBUTION_WRONG_SUCCESSOR_REJECTED=PASS")
print("WORKLOG_REVIEW_REVISED_VALUATION_LINEAGE=PASS")
print("WORKLOG_REVIEW_REVISED_VALUATION_WRONG_SUCCESSOR_REJECTED=PASS")
print("WORKLOG_REVIEW_REVISED_LEDGER_LINEAGE=PASS")
print("WORKLOG_REVIEW_REVISED_LEDGER_WRONG_SOURCE_REJECTED=PASS")

print("REVIEW_CLOSURE_REAL_SCHEMA=PASS")
print(f"REAL_SCHEMA_RESOURCES={len(expected)}")
print("CONTRIBUTION_SOURCE_SIBLINGS=PASS")
print("INPUT_VALUE_ANCHORS=PASS")
print("WORK_LOG_MEASUREMENT_LINKS=PASS")
print("LEDGER_CORRECTION_LEGS=PASS")
print("TYPED_LOCK_REGISTRY=PASS")
print("OVERLAP_REJECTION=PASS")
print("CONDITIONAL_IMMUTABILITY=PASS")
print("LIMIT=MeasurementRecord field-level immutability remains open; SQLite does not prove InnoDB serialization or production command atomicity")
