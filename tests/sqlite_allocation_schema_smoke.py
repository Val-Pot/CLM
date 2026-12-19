import sqlite3
from pathlib import Path

DDL = Path("db/sqlite/schema.sql").read_text(encoding="utf-8")
db = sqlite3.connect(":memory:")
db.execute("PRAGMA foreign_keys=ON")
db.executescript(DDL)

tables = {
    row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
    )
}
if len(tables) != 60:
    raise SystemExit(f"expected 60 SQLite tables after Allocation admission, got {len(tables)}")

def columns(table):
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}

required = {
    "agreement_contribution_rules": {
        "shared_result_allocation_required", "allocation_unit_or_currency",
        "allocation_value_role", "full_allocation_required",
    },
    "shared_result_allocations": {
        "shared_result_allocation_id", "project_id", "work_item_id",
        "agreement_version_id", "agreement_contribution_rule_id",
        "allocation_version_no", "total_value", "unit_or_currency", "status",
        "created_by_user_id", "created_at", "confirmed_at", "reason",
        "supersedes_allocation_id",
    },
    "shared_result_allocation_lines": {
        "shared_result_allocation_line_id", "project_id",
        "shared_result_allocation_id", "project_participant_id",
        "contribution_input_id", "contribution_input_value_id",
        "allocated_value", "unit_or_currency", "rationale",
    },
    "contribution_sources": {"shared_result_allocation_line_id"},
}
for table, expected in required.items():
    missing = expected - columns(table)
    if missing:
        raise SystemExit(f"{table}: missing columns {sorted(missing)}")

def fk_tuples(table):
    rows = db.execute(f"PRAGMA foreign_key_list({table})").fetchall()
    grouped = {}
    for row in rows:
        grouped.setdefault(row[0], []).append((row[3], row[4], row[2]))
    return [tuple(sorted(v)) for v in grouped.values()]

for table in (
    "shared_result_allocations",
    "shared_result_allocation_lines",
    "contribution_sources",
    "project_status_transitions",
):
    if not fk_tuples(table):
        raise SystemExit(f"{table}: no foreign keys found")

indexes = {
    row[1]: row[4] for row in db.execute("PRAGMA index_list(shared_result_allocations)")
}
if "uq_shared_result_allocation_one_confirmed" not in indexes:
    raise SystemExit("missing one-confirmed Allocation partial unique index")
idx_sql = db.execute(
    "SELECT sql FROM sqlite_master WHERE type='index' AND name=?",
    ("uq_shared_result_allocation_one_confirmed",),
).fetchone()[0]
if "WHERE status='CONFIRMED'" not in idx_sql:
    raise SystemExit("Allocation active uniqueness predicate mismatch")

trigger_names = {
    row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger'"
    )
}
expected_triggers = {
    "trg_shared_result_allocation_rule_insert",
    "trg_shared_result_allocation_rule_update",
    "trg_shared_result_allocation_line_domain_insert",
    "trg_shared_result_allocation_line_domain_update",
    "trg_shared_result_allocation_confirmed_immutable",
    "trg_shared_result_allocation_no_delete",
    "trg_shared_result_allocation_line_confirmed_immutable",
    "trg_shared_result_allocation_line_no_delete",
}
missing_triggers = expected_triggers - trigger_names
if missing_triggers:
    raise SystemExit(f"missing Allocation triggers: {sorted(missing_triggers)}")

for table in ("shared_result_allocations", "shared_result_allocation_lines"):
    cols = columns(table)
    if "allocation_ratio" in cols or "remainder" in cols:
        raise SystemExit(f"{table}: derived ratio/remainder must not be stored")

fk_errors = db.execute("PRAGMA foreign_key_check").fetchall()
if fk_errors:
    raise SystemExit(f"foreign_key_check failed: {fk_errors[:10]}")

print("ALLOCATION_SCHEMA_SMOKE=PASS")
print("ALLOCATION_TABLES=2")
print("ALLOCATION_RULE_FIELDS=4")
print("CONTRIBUTION_SOURCE_LINEAGE=PASS")
print("ALLOCATION_SCOPE_AND_TRIGGER_INVENTORY=PASS")
print("FOREIGN_KEY_CHECK=PASS")
