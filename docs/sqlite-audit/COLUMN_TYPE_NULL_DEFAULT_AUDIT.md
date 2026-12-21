# SQLite column type / NULL / DEFAULT parity audit

Date: 2026-12-16  
Branch: `physical/mysql-design`

## Scope and method

Compared the column declarations in the five physical MySQL specifications with `db/sqlite/schema.sql`.

- 447 ordinary source columns were matched across the physical table specifications and SQLite.
- NULL / NOT NULL comparison: **0 mismatches** across those matched columns.
- SQLite affinity was compared using explicit representation rules rather than literal MySQL type names.
- One MySQL generated column is represented by a SQLite partial unique index rather than a stored generated column.
- Defaults were checked separately.

This is a source-text/schema comparison; it does not establish exact MySQL type precision, collation, unsigned arithmetic, or engine semantics.

## Representation rules

| MySQL source type | SQLite representation | Rationale |
|---|---|---|
| BINARY(16) | BLOB, CHECK length 16 | UUID bytes |
| BINARY(32) | BLOB, CHECK length 32 | SHA-256 digest bytes |
| VARBINARY(n) | BLOB, bounded by byte length | Binary hash / opaque bytes |
| VARCHAR / CHAR / TEXT / LONGTEXT | TEXT | Text values |
| DATE / DATETIME(6) | TEXT | Canonical ISO representation |
| JSON | TEXT + JSON1 validation where specified | JSON source text |
| DECIMAL(p,s) | TEXT | Avoid binary floating point; exact decimal arithmetic remains outside SQLite numeric operators |
| signed / unsigned integer types | INTEGER where safely representable; TEXT for full unsigned BIGINT domain | SQLite INTEGER is signed 64-bit |

## Findings and corrections

### 1. AgreementVersion hashes — corrected

Source specifies `raw_text_hash` and `parameterized_text_hash` as `VARBINARY(64)`. SQLite previously declared both as TEXT. They are now BLOB with a maximum length of 64 bytes.

Semantic smoke tests cover:
- valid binary hashes;
- rejection of TEXT values;
- rejection of values longer than 64 bytes.

The exact hash algorithm and encoding remain open in the source specification; the SQLite schema therefore does not require a fixed hash length.

### 2. Evidence.size_bytes — representation retained, domain constrained

Source specifies nullable `BIGINT UNSIGNED`, nonnegative. SQLite stores this as decimal TEXT to preserve the full MySQL unsigned 64-bit range (0 through 18446744073709551615), which SQLite signed INTEGER cannot represent in full.

A CHECK now accepts only digit strings within the unsigned BIGINT range. Tests cover zero, the maximum, negative values, nonnumeric values and overflow.

This is a deliberate representation difference, not a missing attribute. Application code must parse/compare it as an exact integer, not lexicographically.

### 3. GovernanceDecision.current_round_no — corrected

Source explicitly specifies `DEFAULT 1`. SQLite previously required the caller to supply a value and had no default. DDL now declares `DEFAULT 1`; a smoke test inserts a row without the column and verifies the resulting value is 1.

### 4. WorkLogCorrectionReviewerAssignment.active_correction_id — equivalent implementation

Source MySQL design specifies a STORED generated column returning `work_log_correction_id` for active assignments and NULL after revocation, with UNIQUE(active_correction_id).

SQLite does not declare this as a generated column. It implements the same uniqueness rule with a partial unique index on `work_log_correction_id WHERE revoked_at IS NULL`. This is an intentional engine-specific representation; the SQLite behavior is covered by active-assignment uniqueness and reacquisition tests. The MySQL generated-column DDL still requires a clean-install test on the target MySQL 8.4 patch.

## DEFAULT inventory

The only explicit column default found in the five physical table specifications is `governance_decisions.current_round_no DEFAULT 1`; this has been implemented.

The `created_at` convention in the identity specification permits application-provided time or a common DB convention and is intentionally not converted into a SQLite default until that convention is fixed.

## Remaining limitations

- The audit did not compare every collation, character set, precision/scale candidate, enum catalogue, or MySQL storage-engine detail.
- Several DECIMAL(p,s) values remain unresolved in the source model; TEXT preserves exact input but does not provide numeric CHECK parity automatically.
- MySQL unsigned numeric semantics, temporal parsing, generated columns, partial-index equivalents, and CHECK behavior require dedicated MySQL 8.4 tests.
- Source columns marked GENERATED are not counted among the 447 ordinary column matches.

## Result

No NULL / NOT NULL mismatches were found in the 447 matched ordinary columns. Two type representation mismatches were corrected (AgreementVersion binary hashes; Evidence unsigned size domain), one explicit default was added (GovernanceDecision round 1), and one generated-column rule was documented as an engine-specific equivalent.
