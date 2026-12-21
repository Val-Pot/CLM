# SQLite ↔ MySQL Physical Specifications — column and nullability audit

Date: 2026-12-16  
Branch: `physical/mysql-design`  
Scope: static comparison of `db/sqlite/schema.sql` with the five current `CLM_PHYSICAL_TABLES_*_MYSQL.md` column specifications.

## Method

- Parsed all `CREATE TABLE IF NOT EXISTS` declarations in the SQLite schema.
- Parsed the column-definition tables (the tables headed by `Колонка / Тип-кандидат / NULL / Ключ / правило`) in all five physical specifications.
- Compared table inventory, ordinary column names, and declared NULL/NOT NULL requirements.
- This is a source-text audit, not execution against MySQL. SQLite storage classes are deliberately different from MySQL physical types (for example BINARY(16) → BLOB, DATETIME(6)/DATE → TEXT, DECIMAL → TEXT); type equivalence requires semantic and boundary tests and is not inferred from matching names.

## Results

| Check | Result |
|---|---:|
| SQLite tables parsed | 54 |
| Specification column tables parsed | 54 |
| Specification tables missing from SQLite | 0 |
| Ordinary specification columns missing from SQLite | 0 |
| SQLite columns unexpectedly absent from specification column tables | 0 |
| NULL / NOT NULL mismatches among ordinary columns | 0 |
| Generated-column representation differences | 1 |

All 54 specification table names map to a SQLite table. All ordinary columns listed in the five column inventories are present. All explicit NO/YES nullability declarations match SQLite NOT NULL/nullability.

## Representation difference: ReviewerAssignment active key

Source: `CLM_PHYSICAL_TABLES_WORKLOG_REVIEW_MYSQL.md`, section 6.3, lines 194–215.

The MySQL candidate design declares generated `active_correction_id`, equal to the Correction ID while `revoked_at IS NULL`, otherwise NULL, with UNIQUE on that generated value.

SQLite does not declare the generated column. It instead declares:

```sql
CREATE UNIQUE INDEX ux_reviewer_assignment_active_correction
ON work_log_correction_reviewer_assignments (work_log_correction_id)
WHERE revoked_at IS NULL;
```

This enforces the same relevant invariant: at most one active assignment per Correction, while permitting multiple historical revoked assignments. The SQLite implementation is an intentional partial-index representation, not a missing business uniqueness rule. The two engine mechanisms are not physically interchangeable and must be tested independently on MySQL 8.4.

## Important limits

This pass does **not** yet certify:
- exact MySQL ↔ SQLite type domains, precision, scale, unsigned ranges, character sets/collations, timestamp/date canonicalization, or UUIDv7 byte encoding;
- exact DEFAULT parity;
- full PK / UNIQUE / candidate-key equivalence;
- full FK column order, target key, and ON DELETE / ON UPDATE parity;
- CHECK semantic parity;
- generated-column and partial-index engine behavior;
- command-level, transaction, or concurrency invariants.

Some source types are explicitly unresolved candidates (for example DECIMAL(p,s), JSON-or-LONGTEXT, or VARCHAR/TEXT alternatives). These must remain OPEN until the relevant design decision is finalized; this audit does not choose values.

## Next audit pass

1. Compare every PK and UNIQUE/candidate key, including ordered composite columns.
2. Compare every FK by ordered source and target columns, including delete/update actions.
3. Compare explicit CHECK rules and identify where SQLite has a stricter, weaker, or merely different expression.
4. Then perform a separate type/default/domain audit, preserving unresolved precision and catalog decisions as OPEN.

No schema changes were made in this audit pass.
