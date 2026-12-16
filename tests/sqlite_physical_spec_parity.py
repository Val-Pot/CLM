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
          "ASCII": 0, "DATETIME": 0, "DATE": 0, "DECIMAL": 0, "VARBINARY": 0}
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
                if (source_nullable == "NO") != ddl_not_null:
                    errors.append(
                        f"{key}: source NULL={source_nullable}, SQLite NOT NULL={ddl_not_null}"
                    )

            # Exact VARCHAR/CHAR limits are checked unless the source explicitly
            # allows TEXT as an alternative representation.
            char_match = re.match(r"^(?:VARCHAR|CHAR)\\((\\d+)\\)", source_type)
            if char_match and "или TEXT" not in source_type:
                source_length = int(char_match.group(1))
                length_pattern = re.compile(
                    rf"length\\(\\s*{re.escape(column)}\\s*\\)\\s*<=\\s*(\\d+)"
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

            if source_type.startswith("DECIMAL("):
                counts["DECIMAL"] += 1
                if not declaration.startswith(column + " TEXT"):
                    errors.append(f"{key}: expected exact-decimal TEXT representation")

            if source_type.startswith("VARBINARY("):
                counts["VARBINARY"] += 1
                if not declaration.startswith(column + " BLOB"):
                    errors.append(f"{key}: expected BLOB representation")

if counts != {"FIELDS": 447, "NULLABILITY": 447, "VARCHAR_CHAR_LENGTH": 87,
               "ASCII": 75, "DATETIME": 64, "DATE": 4, "DECIMAL": 13, "VARBINARY": 3}:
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

if errors:
    raise SystemExit("\n".join(errors))

print("PHYSICAL_SPEC_PARITY=PASS")
for name, value in counts.items():
    print(f"{name}_FIELDS_CHECKED={value}")
