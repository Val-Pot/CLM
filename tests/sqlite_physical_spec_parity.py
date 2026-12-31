import re
from pathlib import Path

SPEC_FILES = [
    "docs/CLM_PHYSICAL_TABLES_AGREEMENT_INPUT_MEASUREMENT_MYSQL.md",
    "docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md",
    "docs/CLM_PHYSICAL_TABLES_IDENTITY_ACL_MYSQL.md",
    "docs/CLM_PHYSICAL_TABLES_RECOGNITION_LEDGER_MYSQL.md",
    "docs/CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md",
]
DDL = Path("db/sqlite/schema.sql").read_text(encoding="utf-8")

tables = {}
for match in re.finditer(
    r"CREATE TABLE IF NOT EXISTS\s+(\w+)\s*\(([\s\S]*?)\n\);", DDL
):
    table, body = match.groups()
    tables[table] = {
        line.strip().split()[0]: line.strip()
        for line in body.splitlines()
        if line.strip() and not line.strip().startswith(
            ("PRIMARY ", "FOREIGN ", "UNIQUE ", "CHECK ", "CONSTRAINT ")
        )
    }

counts = {"FIELDS": 0, "NULLABILITY": 0, "VARCHAR_CHAR_LENGTH": 0,
          "ASCII": 0, "DATETIME": 0, "DATE": 0, "DECIMAL": 0, "VARBINARY": 0,
          "BINARY16": 0, "BINARY32": 0, "BOOLEAN": 0, "INT_UNSIGNED": 0,
          "JSON": 0, "LONGTEXT": 0, "TEXT": 0, "BIGINT_UNSIGNED": 0}
errors = []

for spec_path in SPEC_FILES:
    current_table = None
    lines = Path(spec_path).read_text(encoding="utf-8").splitlines()
    for line_index, line in enumerate(lines):
        heading = re.match(
            r"^##\s+\d+(?:\.\d+)?\.?\s+([A-Z][A-Z0-9_ ]+?)(?:\s+[—–-].*)?$",
            line,
        )
        if heading:
            candidate = heading.group(1).strip().lower().replace(" ", "_")
            current_table = candidate if candidate in tables else None

        if not current_table or not line.startswith("|") or "Колонка" not in line:
            continue

        # Read the field rows immediately following the Markdown table header.
        for row in lines[line_index + 2:]:
            if not row.startswith("|"):
                break
            cells = [cell.strip() for cell in row.split("|")[1:-1]]
            if len(cells) < 3:
                continue
            column, source_type = cells[0].replace("`", ""), cells[1]
            declaration = tables[current_table].get(column)
            if not declaration:
                continue

            key = f"{current_table}.{column}"
            counts["FIELDS"] += 1

            # Column nullability is part of the physical specification.
            source_nullable = cells[2]
            ddl_not_null = "NOT NULL" in declaration
            if source_nullable not in ("NO", "YES"):
                errors.append(f"{key}: unrecognized source nullability {source_nullable!r}")
            else:
                counts["NULLABILITY"] += 1
                # PD-12 decision: ContributionInputValue.unit is nullable because
                # currency-valued roles use currency_code instead of unit in SQLite.
                # This is an intentional representation override, not a parity defect.
                intentional_nullable_overrides = {
                    "contribution_input_values.unit": "PD-12 VALUE_ROLE / UNIT canonical representation"
                }
                if key not in intentional_nullable_overrides and (source_nullable == "NO") != ddl_not_null:
                    errors.append(
                        f"{key}: source NULL={source_nullable}, SQLite NOT NULL={ddl_not_null}"
                    )

            # Exact VARCHAR/CHAR limits are checked unless the source explicitly
            # allows TEXT as an alternative representation.
            char_match = re.match(r"^(?:VARCHAR|CHAR)\((\d+)\)", source_type)
            if char_match and "или TEXT" not in source_type:
                source_length = int(char_match.group(1))
                length_pattern = re.compile(
                    rf"length\(\s*{re.escape(column)}\s*\)\s*<=\s*(\d+)"
                )
                ddl_length = length_pattern.search(declaration)
                counts["VARCHAR_CHAR_LENGTH"] += 1
                if not ddl_length or int(ddl_length.group(1)) != source_length:
                    actual = ddl_length.group(1) if ddl_length else "missing"
                    errors.append(
                        f"{key}: source length {source_length}, SQLite length {actual}"
                    )

            if "ASCII" in source_type and "или TEXT" not in source_type:
                counts["ASCII"] += 1
                if "COLLATE BINARY" not in declaration:
                    errors.append(f"{key}: missing COLLATE BINARY")
                if "NOT GLOB '*[^ -~]*'" not in declaration:
                    errors.append(f"{key}: missing printable-ASCII CHECK")

            if source_type.startswith("DATETIME(6)"):
                counts["DATETIME"] += 1
                if "length(" + column + ")=27" not in declaration or "strftime(" not in declaration:
                    errors.append(f"{key}: missing canonical UTC DATETIME(6) CHECK")
            elif source_type.startswith("DATE"):
                counts["DATE"] += 1
                if "length(" + column + ")=10" not in declaration or "date(" not in declaration:
                    errors.append(f"{key}: missing calendar DATE CHECK")

            if source_type.startswith("BINARY(16)"):
                counts["BINARY16"] += 1
                if not declaration.startswith(column + " BLOB") or f"length({column})=16" not in declaration:
                    errors.append(f"{key}: expected 16-byte BLOB mapping")
            elif source_type.startswith("BINARY(32)"):
                counts["BINARY32"] += 1
                if not declaration.startswith(column + " BLOB") or f"length({column})=32" not in declaration:
                    errors.append(f"{key}: expected 32-byte BLOB mapping")

            if source_type == "BOOLEAN":
                counts["BOOLEAN"] += 1
                if not declaration.startswith(column + " INTEGER") or f"{column} IN (0,1)" not in declaration:
                    errors.append(f"{key}: expected INTEGER 0/1 mapping")

            if source_type == "INT UNSIGNED":
                counts["INT_UNSIGNED"] += 1
                if (not declaration.startswith(column + " INTEGER")
                    or not re.search(
                        rf"CHECK\s*\(\s*{re.escape(column)}\s*(?:>\s*0|>=\s*[01])",
                        declaration,
                    )
                    or f"{column}<=4294967295" not in declaration):
                    errors.append(f"{key}: expected non-negative/positive INTEGER mapping")

            if source_type == "BIGINT UNSIGNED":
                counts["BIGINT_UNSIGNED"] += 1
                if (not declaration.startswith(column + " TEXT")
                    or "18446744073709551615" not in declaration
                    or "substr(size_bytes,1,1)" not in declaration
                    or "size_bytes='0'" not in declaration):
                    errors.append(f"{key}: expected full-range unsigned BIGINT decimal-text mapping")

            if source_type == "JSON":
                counts["JSON"] += 1
                if not declaration.startswith(column + " TEXT") or "json_valid(" not in declaration:
                    errors.append(f"{key}: expected validated JSON TEXT mapping")

            if source_type == "LONGTEXT":
                counts["LONGTEXT"] += 1
                if not declaration.startswith(column + " TEXT"):
                    errors.append(f"{key}: expected TEXT mapping for LONGTEXT")

            if source_type == "TEXT":
                counts["TEXT"] += 1
                if not declaration.startswith(column + " TEXT"):
                    errors.append(f"{key}: expected TEXT mapping")

            if source_type.startswith("DECIMAL("):
                counts["DECIMAL"] += 1
                if not declaration.startswith(column + " TEXT"):
                    errors.append(f"{key}: expected exact-decimal TEXT representation")

            if source_type.startswith("VARBINARY("):
                counts["VARBINARY"] += 1
                if not declaration.startswith(column + " BLOB"):
                    errors.append(f"{key}: expected BLOB representation")
                varbinary_length = int(re.search(r"VARBINARY\((\d+)\)", source_type).group(1))
                if f"length({column})<={varbinary_length}" not in declaration:
                    errors.append(f"{key}: expected VARBINARY maximum length {varbinary_length}")

if counts != {"FIELDS": 459, "NULLABILITY": 459, "VARCHAR_CHAR_LENGTH": 90,
               "ASCII": 78, "DATETIME": 68, "DATE": 4, "DECIMAL": 13, "VARBINARY": 3,
               "BINARY16": 213, "BINARY32": 2, "BOOLEAN": 5, "INT_UNSIGNED": 7,
               "JSON": 9, "LONGTEXT": 4, "TEXT": 35, "BIGINT_UNSIGNED": 1}:
    errors.append(f"Unexpected physical-spec inventory: {counts}")

for key in ("agreement_terms.currency_code", "contribution_input_values.currency_code",
            "contribution_ledger_entries.currency"):
    table, column = key.split(".")
    declaration = tables[table][column]
    if "GLOB '[A-Z][A-Z][A-Z]'" not in declaration:
        errors.append(f"{key}: missing three-uppercase-letter currency shape CHECK")

if "current_round_no INTEGER NOT NULL DEFAULT 1" not in tables["governance_decisions"].get("current_round_no", ""):
    errors.append("governance_decisions.current_round_no: DEFAULT 1 missing")

if not re.search(
    r"CREATE UNIQUE INDEX IF NOT EXISTS ux_reviewer_assignment_active_correction "
    r"ON work_log_correction_reviewer_assignments \(work_log_correction_id\) "
    r"WHERE revoked_at IS NULL",
    DDL,
):
    errors.append("ReviewerAssignment active-correction uniqueness equivalent missing")


# Expanded admitted-scope checks (the 454 legacy source-spec rows above remain
# a historical baseline; these fields are checked explicitly until the
# lifecycle candidate spec is normalized into the primary five-spec inventory).
required_columns = {
    "agreement_contribution_rules": {
        "shared_result_allocation_required",
        "allocation_unit_or_currency",
        "allocation_value_role",
        "full_allocation_required",
    },
    "contribution_sources": {"shared_result_allocation_line_id"},
    "shared_result_allocations": {
        "shared_result_allocation_id", "project_id", "work_item_id",
        "agreement_version_id", "agreement_contribution_rule_id",
        "allocation_version_no", "total_value", "unit_or_currency",
        "status", "created_by_user_id", "created_at", "confirmed_at",
        "reason", "supersedes_allocation_id",
    },
    "shared_result_allocation_lines": {
        "shared_result_allocation_line_id", "project_id",
        "shared_result_allocation_id", "project_participant_id",
        "contribution_input_id", "contribution_input_value_id",
        "allocated_value", "unit_or_currency", "rationale",
    },
}
for table, columns in required_columns.items():
    missing = columns - set(tables.get(table, {}))
    if missing:
        errors.append(f"{table}: missing admitted-scope columns {sorted(missing)}")

if "project_status_transitions" not in tables:
    errors.append("admitted ProjectStatusTransition table missing")

if not re.search(
    r"CREATE UNIQUE INDEX IF NOT EXISTS uq_shared_result_allocation_one_confirmed_per_rule\\s+"
    r"ON shared_result_allocations\\(project_id,work_item_id,agreement_contribution_rule_id\\)\\s+"
    r"WHERE status='CONFIRMED'",
    DDL,
):
    errors.append("Allocation one-confirmed-per-WorkItem-and-rule uniqueness missing")

if not re.search(
    r"UNIQUE\\s*\\(project_id,\\s*work_item_id,\\s*agreement_contribution_rule_id,\\s*allocation_version_no\\)",
    DDL,
):
    errors.append("Allocation version sequence uniqueness per WorkItem and rule missing")

if errors:
    raise SystemExit("\n".join(errors))

print("PHYSICAL_SPEC_PARITY=PASS")
for name, value in counts.items():
    print(f"{name}_FIELDS_CHECKED={value}")
