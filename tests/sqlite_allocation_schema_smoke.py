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
if len(tables) != 118:
    raise SystemExit(f"expected 118 SQLite tables including Matching versioned aggregates, candidate snapshots and session events, settlement cancellation audit, self-service registration, labor-compensation lifecycle, group/type/source-evidence, immutable compensation participant-share snapshots, onboarding Candidate/Case/events/handoffs, external identity mappings, ContributionInput rule assignment, ProjectDecision response/idempotency, contract economics, repayment policy snapshots, and contract-work Reviewer/Consultant assignments; got {len(tables)}")

def columns(table):
    return {row[1] for row in db.execute(f"PRAGMA table_info({table})")}

required = {
    "project_work_groups": {"work_group_id","project_id","group_key","display_name","status","created_at","created_by_user_id"},
    "project_participation_types": {"participation_type_id","project_id","type_key","display_name","status","created_at","created_by_user_id"},
    "project_work_group_membership_events": {"membership_event_id","project_id","work_group_id","project_participant_id","event_type","occurred_at","recorded_at","recorded_by_user_id"},
    "project_participation_type_membership_events": {"membership_event_id","project_id","participation_type_id","project_participant_id","event_type","occurred_at","recorded_at","recorded_by_user_id"},
    "labor_accrual_sources": {"labor_accrual_source_id","project_id","labor_accrual_id","contribution_input_id","measurement_record_id","acceptance_id","accepted_norm_hours","recorded_at"},
    "compensation_scope_participant_shares": {"project_id","compensation_scope_id","project_participant_id","share_percent","created_at","created_by_user_id"},
    "project_invitations": {
        "invitation_id", "project_id", "token_hash", "target_role_code", "status",
        "expires_at", "created_at", "created_by_user_id", "claimed_at",
        "claimed_by_user_id", "revoked_at", "revoked_by_user_id",
    },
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

def has_fk(table, parent, pairs):
    expected_pairs = set(pairs)
    rows = db.execute(f"PRAGMA foreign_key_list({table})").fetchall()
    grouped = {}
    for row in rows:
        grouped.setdefault(row[0], {"parent": row[2], "pairs": set()})
        grouped[row[0]]["pairs"].add((row[3], row[4]))
    return any(
        item["parent"] == parent and item["pairs"] == expected_pairs
        for item in grouped.values()
    )

required_fks = [
    ("compensation_scope_participant_shares", "compensation_scope_terms", {
        ("project_id", "project_id"), ("compensation_scope_id", "compensation_scope_id")
    }),
    ("compensation_scope_participant_shares", "project_participants", {
        ("project_id", "project_id"), ("project_participant_id", "project_participant_id")
    }),
    ("shared_result_allocations", "work_items", {
        ("project_id", "project_id"), ("work_item_id", "work_item_id")
    }),
    ("shared_result_allocations", "agreement_contribution_rules", {
        ("agreement_version_id", "agreement_version_id"),
        ("agreement_contribution_rule_id", "agreement_contribution_rule_id")
    }),
    ("shared_result_allocation_lines", "shared_result_allocations", {
        ("project_id", "project_id"),
        ("shared_result_allocation_id", "shared_result_allocation_id")
    }),
    ("shared_result_allocation_lines", "contribution_inputs", {
        ("project_id", "project_id"),
        ("contribution_input_id", "contribution_input_id"),
        ("project_participant_id", "project_participant_id")
    }),
    ("shared_result_allocation_lines", "contribution_input_values", {
        ("contribution_input_id", "contribution_input_id"),
        ("contribution_input_value_id", "contribution_input_value_id")
    }),
    ("contribution_sources", "shared_result_allocation_lines", {
        ("contribution_input_id", "contribution_input_id"),
        ("shared_result_allocation_line_id", "shared_result_allocation_line_id")
    }),
    ("project_status_transitions", "project_decisions", {
        ("project_id", "project_id"),
        ("project_decision_id", "project_decision_id")
    }),
    ("project_status_transitions", "governance_decisions", {
        ("project_id", "project_id"),
        ("governance_decision_id", "governance_decision_id")
    }),
]
for table, parent, pairs in required_fks:
    if not has_fk(table, parent, pairs):
        raise SystemExit(f"{table}: missing scoped FK to {parent}: {sorted(pairs)}")

indexes = {
    row[1]: row[4] for row in db.execute("PRAGMA index_list(shared_result_allocations)")
}
if "uq_shared_result_allocation_one_confirmed_per_rule" not in indexes:
    raise SystemExit("missing one-confirmed Allocation partial unique index")
idx_sql = db.execute(
    "SELECT sql FROM sqlite_master WHERE type='index' AND name=?",
    ("uq_shared_result_allocation_one_confirmed_per_rule",),
).fetchone()[0]
if "WHERE status='CONFIRMED'" not in idx_sql:
    raise SystemExit("Allocation active uniqueness predicate mismatch")

version_indexes = {
    row[1]: row[4] for row in db.execute("PRAGMA index_list(shared_result_allocations)")
}
version_index_sql = db.execute(
    "SELECT sql FROM sqlite_master WHERE type='index' AND name=?",
    ("sqlite_autoindex_shared_result_allocations_2",),
).fetchone()
# SQLite reports table-declared UNIQUE constraints as autoindexes; inspect index columns
# rather than depending on an implementation-generated autoindex name.
version_unique_found = False
for row in db.execute("PRAGMA index_list(shared_result_allocations)"):
    if row[2]:
        index_name = row[1]
        index_columns = [item[2] for item in db.execute(f"PRAGMA index_info({index_name})")]
        if index_columns == [
            "project_id", "work_item_id", "agreement_contribution_rule_id", "allocation_version_no"
        ]:
            version_unique_found = True
            break
if not version_unique_found:
    raise SystemExit("missing per-WorkItem/per-rule allocation version uniqueness")

trigger_names = {
    row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type='trigger'"
    )
}
expected_triggers = {
    "trg_compensation_scope_shares_immutable_update",
    "trg_compensation_scope_shares_immutable_delete",
    "trg_project_invitations_no_delete",
    "trg_project_invitations_immutable_fields",
    "trg_project_invitations_one_way_lifecycle",
    "trg_shared_result_allocation_rule_insert",
    "trg_shared_result_allocation_rule_update",
    "trg_shared_result_allocation_line_domain_insert",
    "trg_shared_result_allocation_line_domain_update",
    "trg_shared_result_allocation_status_transition",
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
