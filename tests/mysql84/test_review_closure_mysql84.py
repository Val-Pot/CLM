"""MySQL 8.4 recursive dependency-closure probe.

Uses an explicitly TEST-ONLY relational fixture, not the canonical production schema.
Validates that MySQL 8.4 evaluates the same fixed-point dependency edges as the
SQLite real-schema probe. Does not test Project-anchor serialization or commands.
"""
from __future__ import annotations
import os
from pathlib import Path
import pymysql
from pymysql.cursors import DictCursor

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/mysql84/fixtures/review_closure_test_only.sql"

def uid(n: int) -> bytes:
    return bytes([n]) * 16

def connect():
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ.get("MYSQL_USER", "root"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ["MYSQL_DATABASE"],
        charset="utf8mb4", autocommit=False, cursorclass=DictCursor,
    )

def setup(conn):
    tables = ["work_log_measurements","contribution_ledger_corrections",
      "contribution_ledger_entries","contribution_valuations","contribution_sources",
      "contributions","acceptances","verification_records","measurement_records",
      "work_logs","contribution_input_values","contribution_inputs"]
    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS=0")
        for table in tables:
            cur.execute(f"DROP TABLE IF EXISTS {table}")
        cur.execute("SET FOREIGN_KEY_CHECKS=1")
        for statement in FIXTURE.read_text(encoding="utf-8").split(";"):
            if statement.strip():
                cur.execute(statement)
        for n in (10,11,12):
            cur.execute("INSERT INTO contribution_inputs VALUES (%s)", (uid(n),))
        for n, inp in ((13,10),(14,11)):
            cur.execute("INSERT INTO contribution_input_values VALUES (%s,%s)", (uid(n),uid(inp)))
        for n, inp in ((20,10),(21,10),(22,11),(23,11)):
            cur.execute("INSERT INTO work_logs VALUES (%s,%s)", (uid(n),uid(inp)))
        for n, inp in ((30,10),(31,11),(32,12)):
            cur.execute("INSERT INTO measurement_records VALUES (%s,%s)", (uid(n),uid(inp)))
        for n, inp in ((40,10),(41,11),(42,12)):
            cur.execute("INSERT INTO verification_records VALUES (%s,%s)", (uid(n),uid(inp)))
        for n, inp in ((50,10),(51,11),(52,12)):
            cur.execute("INSERT INTO acceptances VALUES (%s,%s)", (uid(n),uid(inp)))
        for n in (60,61):
            cur.execute("INSERT INTO contributions VALUES (%s)", (uid(n),))
        for n,c,inp in ((70,60,10),(71,60,11),(72,61,11),(73,61,12)):
            cur.execute("INSERT INTO contribution_sources VALUES (%s,%s,%s)", (uid(n),uid(c),uid(inp)))
        for n,c in ((80,60),(81,61)):
            cur.execute("INSERT INTO contribution_valuations VALUES (%s,%s)", (uid(n),uid(c)))
        for n,c in ((90,60),(91,61),(92,None),(93,None),(94,None),(95,None)):
            cur.execute("INSERT INTO contribution_ledger_entries VALUES (%s,%s)", (uid(n),uid(c)))
        for n,src,rev,repl in ((110,90,92,93),(111,91,94,95)):
            cur.execute("INSERT INTO contribution_ledger_corrections VALUES (%s,%s,%s,%s)",
                        (uid(n),uid(src),uid(rev),uid(repl)))
        for n,w,m in ((120,20,30),(121,22,31)):
            cur.execute("INSERT INTO work_log_measurements VALUES (%s,%s,%s)", (uid(n),uid(w),uid(m)))
    conn.commit()

CLOSURE_SQL = """
WITH RECURSIVE
edges(parent_type,parent_id,child_type,child_id) AS (
 SELECT 'CONTRIBUTION_INPUT',contribution_input_id,'WORK_LOG',work_log_id FROM work_logs WHERE contribution_input_id IS NOT NULL
 UNION ALL SELECT 'CONTRIBUTION_INPUT',contribution_input_id,'MEASUREMENT_RECORD',measurement_record_id FROM measurement_records
 UNION ALL SELECT 'CONTRIBUTION_INPUT',contribution_input_id,'VERIFICATION_RECORD',verification_record_id FROM verification_records
 UNION ALL SELECT 'CONTRIBUTION_INPUT',contribution_input_id,'ACCEPTANCE',acceptance_id FROM acceptances
 UNION ALL SELECT 'CONTRIBUTION_INPUT',contribution_input_id,'CONTRIBUTION',contribution_id FROM contribution_sources
 UNION ALL SELECT 'CONTRIBUTION',contribution_id,'CONTRIBUTION_INPUT',contribution_input_id FROM contribution_sources
 UNION ALL SELECT 'CONTRIBUTION',contribution_id,'CONTRIBUTION_VALUATION',contribution_valuation_id FROM contribution_valuations
 UNION ALL SELECT 'CONTRIBUTION',contribution_id,'LEDGER_ENTRY',ledger_entry_id FROM contribution_ledger_entries WHERE contribution_id IS NOT NULL
 UNION ALL SELECT 'WORK_LOG',work_log_id,'MEASUREMENT_RECORD',measurement_record_id FROM work_log_measurements
 UNION ALL SELECT 'MEASUREMENT_RECORD',measurement_record_id,'WORK_LOG',work_log_id FROM work_log_measurements
 UNION ALL SELECT 'LEDGER_ENTRY',source_entry_id,'LEDGER_ENTRY',reversal_entry_id FROM contribution_ledger_corrections
 UNION ALL SELECT 'LEDGER_ENTRY',source_entry_id,'LEDGER_ENTRY',replacement_entry_id FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
 UNION ALL SELECT 'LEDGER_ENTRY',reversal_entry_id,'LEDGER_ENTRY',source_entry_id FROM contribution_ledger_corrections
 UNION ALL SELECT 'LEDGER_ENTRY',reversal_entry_id,'LEDGER_ENTRY',replacement_entry_id FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
 UNION ALL SELECT 'LEDGER_ENTRY',replacement_entry_id,'LEDGER_ENTRY',source_entry_id FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
 UNION ALL SELECT 'LEDGER_ENTRY',replacement_entry_id,'LEDGER_ENTRY',reversal_entry_id FROM contribution_ledger_corrections WHERE replacement_entry_id IS NOT NULL
),
closure(resource_type,resource_id) AS (
 SELECT CAST('CONTRIBUTION_INPUT' AS CHAR(32)), CAST(%s AS BINARY(16))
 UNION DISTINCT
 SELECT e.child_type,e.child_id FROM closure c
 JOIN edges e ON e.parent_type=c.resource_type AND e.parent_id=c.resource_id
)
SELECT resource_type,resource_id FROM closure
"""

def main():
    conn=connect()
    try:
        setup(conn)
        with conn.cursor() as cur:
            cur.execute(CLOSURE_SQL,(uid(10),))
            actual={(r["resource_type"],bytes(r["resource_id"])) for r in cur.fetchall()}
            cur.execute("SELECT contribution_input_value_id FROM contribution_input_values WHERE contribution_input_id IN (%s,%s,%s)",(uid(10),uid(11),uid(12)))
            anchors={bytes(r["contribution_input_value_id"]) for r in cur.fetchall()}
        expected=set()
        for n in (10,11,12): expected.add(("CONTRIBUTION_INPUT",uid(n)))
        for n in (20,21,22,23): expected.add(("WORK_LOG",uid(n)))
        for n in (30,31,32): expected.add(("MEASUREMENT_RECORD",uid(n)))
        for n in (40,41,42): expected.add(("VERIFICATION_RECORD",uid(n)))
        for n in (50,51,52): expected.add(("ACCEPTANCE",uid(n)))
        for n in (60,61): expected.add(("CONTRIBUTION",uid(n)))
        for n in (80,81): expected.add(("CONTRIBUTION_VALUATION",uid(n)))
        for n in (90,91,92,93,94,95): expected.add(("LEDGER_ENTRY",uid(n)))
        assert actual == expected, f"closure mismatch: missing={expected-actual}, extra={actual-expected}"
        assert anchors == {uid(13),uid(14)}, anchors
        print("MYSQL84_REVIEW_CLOSURE_CTE=PASS")
        print(f"MYSQL84_CLOSURE_RESOURCES={len(actual)}")
        print("CONTRIBUTION_SOURCE_SIBLINGS=PASS")
        print("WORK_LOG_MEASUREMENT_LINKS=PASS")
        print("LEDGER_CORRECTION_LEGS=PASS")
        print("INPUT_VALUE_TRANSIENT_ANCHORS=PASS")
        print("LIMIT=TEST_ONLY_FIXTURE; PROJECT_ANCHOR_AND_COMMAND_TRANSACTION_NOT_TESTED")
    finally:
        conn.close()

if __name__ == "__main__":
    main()

# Workflow trigger commit: keep the test file within the dedicated path filter.
