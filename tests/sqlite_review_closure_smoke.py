"""Contract probe for transitive WorkLogCorrection review dependency closure.

This test validates the fixed-point traversal and lock-set completeness contract
against a deliberately small typed graph. It does not claim that the production
domain-table edge extraction query or MySQL serialization has been implemented.
"""
import sqlite3

db = sqlite3.connect(":memory:")
db.execute("PRAGMA foreign_keys = ON")
db.executescript("""
CREATE TABLE closure_edges (
    parent_type TEXT NOT NULL,
    parent_id TEXT NOT NULL,
    child_type TEXT NOT NULL,
    child_id TEXT NOT NULL,
    relation_code TEXT NOT NULL,
    PRIMARY KEY (parent_type, parent_id, child_type, child_id, relation_code)
);
CREATE TABLE expected_resources (
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    PRIMARY KEY (resource_type, resource_id)
);
CREATE TABLE review_locks (
    correction_id TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    released_at TEXT,
    PRIMARY KEY (correction_id, resource_type, resource_id)
);
CREATE UNIQUE INDEX ux_review_locks_active_resource
ON review_locks(resource_type, resource_id)
WHERE released_at IS NULL;
""")

# Root Input fans out to WorkLog and downstream records, and to a Contribution.
# The Contribution pulls in sibling source Inputs, whose own downstream records
# and Contributions are recursively included until the graph reaches a fixed point.
edges = [
    ("CONTRIBUTION_INPUT", "I0", "WORK_LOG", "W0", "INPUT_WORK_LOG"),
    ("CONTRIBUTION_INPUT", "I0", "WORK_LOG", "W1", "INPUT_WORK_LOG"),
    ("CONTRIBUTION_INPUT", "I0", "MEASUREMENT_RECORD", "M0", "INPUT_MEASUREMENT"),
    ("CONTRIBUTION_INPUT", "I0", "VERIFICATION_RECORD", "V0", "INPUT_VERIFICATION"),
    ("CONTRIBUTION_INPUT", "I0", "ACCEPTANCE", "A0", "INPUT_ACCEPTANCE"),
    ("CONTRIBUTION_INPUT", "I0", "CONTRIBUTION", "C0", "INPUT_CONTRIBUTION_SOURCE"),
    ("WORK_LOG", "W0", "MEASUREMENT_RECORD", "M0", "WORK_LOG_MEASUREMENT"),
    ("CONTRIBUTION", "C0", "CONTRIBUTION_INPUT", "I1", "CONTRIBUTION_SOURCE_SIBLING"),
    ("CONTRIBUTION", "C0", "CONTRIBUTION_VALUATION", "CV0", "CONTRIBUTION_VALUATION"),
    ("CONTRIBUTION", "C0", "LEDGER_ENTRY", "L0", "CONTRIBUTION_LEDGER"),
    ("CONTRIBUTION_INPUT", "I1", "WORK_LOG", "W2", "INPUT_WORK_LOG"),
    ("CONTRIBUTION_INPUT", "I1", "MEASUREMENT_RECORD", "M1", "INPUT_MEASUREMENT"),
    ("CONTRIBUTION_INPUT", "I1", "VERIFICATION_RECORD", "V1", "INPUT_VERIFICATION"),
    ("CONTRIBUTION_INPUT", "I1", "ACCEPTANCE", "A1", "INPUT_ACCEPTANCE"),
    ("CONTRIBUTION_INPUT", "I1", "CONTRIBUTION", "C1", "INPUT_CONTRIBUTION_SOURCE"),
    ("WORK_LOG", "W2", "MEASUREMENT_RECORD", "M1", "WORK_LOG_MEASUREMENT"),
    ("CONTRIBUTION", "C1", "CONTRIBUTION_INPUT", "I2", "CONTRIBUTION_SOURCE_SIBLING"),
    ("CONTRIBUTION", "C1", "CONTRIBUTION_VALUATION", "CV1", "CONTRIBUTION_VALUATION"),
    ("CONTRIBUTION", "C1", "LEDGER_ENTRY", "L1", "CONTRIBUTION_LEDGER"),
    ("CONTRIBUTION_INPUT", "I2", "WORK_LOG", "W3", "INPUT_WORK_LOG"),
    ("CONTRIBUTION_INPUT", "I2", "MEASUREMENT_RECORD", "M2", "INPUT_MEASUREMENT"),
    ("CONTRIBUTION_INPUT", "I2", "VERIFICATION_RECORD", "V2", "INPUT_VERIFICATION"),
    ("CONTRIBUTION_INPUT", "I2", "ACCEPTANCE", "A2", "INPUT_ACCEPTANCE"),
    ("LEDGER_ENTRY", "L0", "LEDGER_ENTRY", "LR0", "LEDGER_CORRECTION_REVERSAL"),
    ("LEDGER_ENTRY", "L0", "LEDGER_ENTRY", "LP0", "LEDGER_CORRECTION_REPLACEMENT"),
    ("LEDGER_ENTRY", "L1", "LEDGER_ENTRY", "LR1", "LEDGER_CORRECTION_REVERSAL"),
    ("LEDGER_ENTRY", "L1", "LEDGER_ENTRY", "LP1", "LEDGER_CORRECTION_REPLACEMENT"),
]
db.executemany("INSERT INTO closure_edges VALUES (?,?,?,?,?)", edges)

# Fixed-point traversal: follow every typed dependency edge until no new resource
# can be reached. UNION (not UNION ALL) deduplicates cycles/repeated relationships.
rows = db.execute("""
WITH RECURSIVE closure(resource_type, resource_id) AS (
    VALUES ('CONTRIBUTION_INPUT', 'I0')
    UNION
    SELECT e.child_type, e.child_id
    FROM closure c
    JOIN closure_edges e
      ON e.parent_type = c.resource_type
     AND e.parent_id = c.resource_id
)
SELECT resource_type, resource_id FROM closure
ORDER BY resource_type, resource_id
""").fetchall()
actual = set(rows)
expected = {
    ("CONTRIBUTION_INPUT", "I0"), ("WORK_LOG", "W0"), ("WORK_LOG", "W1"),
    ("MEASUREMENT_RECORD", "M0"), ("VERIFICATION_RECORD", "V0"),
    ("ACCEPTANCE", "A0"), ("CONTRIBUTION", "C0"),
    ("CONTRIBUTION_INPUT", "I1"), ("WORK_LOG", "W2"),
    ("MEASUREMENT_RECORD", "M1"), ("VERIFICATION_RECORD", "V1"),
    ("ACCEPTANCE", "A1"), ("CONTRIBUTION", "C1"),
    ("CONTRIBUTION_VALUATION", "CV0"), ("LEDGER_ENTRY", "L0"),
    ("CONTRIBUTION_INPUT", "I2"), ("WORK_LOG", "W3"),
    ("MEASUREMENT_RECORD", "M2"), ("VERIFICATION_RECORD", "V2"),
    ("ACCEPTANCE", "A2"), ("CONTRIBUTION_VALUATION", "CV1"),
    ("LEDGER_ENTRY", "L1"), ("LEDGER_ENTRY", "LR0"),
    ("LEDGER_ENTRY", "LP0"), ("LEDGER_ENTRY", "LR1"),
    ("LEDGER_ENTRY", "LP1"),
}
if actual != expected:
    raise AssertionError(
        f"closure mismatch; missing={sorted(expected-actual)}, "
        f"unexpected={sorted(actual-expected)}"
    )

# The generated lock set must equal the closure exactly, with no omissions or extras.
db.executemany(
    "INSERT INTO expected_resources VALUES (?,?)",
    sorted(expected),
)
correction_id = "CORR-1"
db.executemany(
    "INSERT INTO review_locks(correction_id,resource_type,resource_id,released_at) "
    "VALUES (?,?,?,NULL)",
    [(correction_id, kind, ident) for kind, ident in sorted(actual)],
)
locked = set(db.execute("""
    SELECT resource_type, resource_id FROM review_locks
    WHERE correction_id=? AND released_at IS NULL
""", (correction_id,)).fetchall())
if locked != expected:
    raise AssertionError("active lock set does not exactly match dependency closure")

# A second review cannot lock any overlapping resource while the first is active.
try:
    db.execute(
        "INSERT INTO review_locks VALUES (?,?,?,NULL)",
        ("CORR-2", "WORK_LOG", "W0",),
    )
except sqlite3.IntegrityError:
    pass
else:
    raise AssertionError("overlapping active review lock was not rejected")

# Once released, a new review may acquire the same resource; history remains.
db.execute(
    "UPDATE review_locks SET released_at='2026-12-17T00:00:00.000000Z' "
    "WHERE correction_id=?",
    (correction_id,),
)
db.executemany(
    "INSERT INTO review_locks(correction_id,resource_type,resource_id,released_at) "
    "VALUES (?,?,?,NULL)",
    [("CORR-2", kind, ident) for kind, ident in sorted(actual)],
)
if db.execute("SELECT COUNT(*) FROM review_locks WHERE resource_type='WORK_LOG' "
              "AND resource_id='W0'").fetchone()[0] != 2:
    raise AssertionError("released lock history was not retained")

# A missing lock is detectable before commit; do not silently accept partial closure.
db.execute(
    "DELETE FROM review_locks WHERE correction_id=? AND resource_type='WORK_LOG' "
    "AND resource_id='W1'",
    ("CORR-2",),
)
current = set(db.execute("""
    SELECT resource_type, resource_id FROM review_locks
    WHERE correction_id=? AND released_at IS NULL
""", ("CORR-2",)).fetchall())
if expected - current != {("WORK_LOG", "W1")}:
    raise AssertionError("partial lock-set detector failed to identify omitted resource")

print("REVIEW_CLOSURE_GRAPH=PASS")
print(f"CLOSURE_RESOURCES={len(expected)}")
print("LOCK_SET_COMPLETENESS=PASS")
print("OVERLAP_REJECTION=PASS")
print("RELEASE_AND_REACQUIRE=PASS")
print("PARTIAL_LOCK_SET_DETECTION=PASS")
print("LIMIT=typed graph contract only; production edge extraction and InnoDB serialization remain open")
