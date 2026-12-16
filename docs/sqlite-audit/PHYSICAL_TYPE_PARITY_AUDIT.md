# SQLite physical specification parity audit — iteration 1

Date: 2026-12-16  
Branch: `physical/mysql-design`  
Source: five `CLM_PHYSICAL_TABLES_*_MYSQL.md` specifications

## Automated column inventory

The parity validator now parses all five column specifications and compares each declared source column with the SQLite table declaration.

| Check | Result |
|---|---:|
| Source columns found and matched | 447 / 447 |
| NULL / NOT NULL parity | 447 / 447 |
| Exact VARCHAR / CHAR maximum lengths | 87 / 87 |
| ASCII binary code fields | 75 |
| DATETIME(6) fields | 64 |
| DATE fields | 4 |
| DECIMAL fields mapped to TEXT | 13 |
| BINARY(16) UUID fields mapped to exact 16-byte BLOB | 211 / 211 |
| BINARY(32) fields mapped to exact 32-byte BLOB | 2 / 2 |
| BOOLEAN fields mapped to INTEGER 0/1 | 3 / 3 |
| INT UNSIGNED fields mapped to bounded INTEGER | 8 / 8 |
| JSON fields mapped to validated TEXT | 9 / 9 |
| LONGTEXT fields mapped to TEXT | 4 / 4 |
| TEXT fields mapped to TEXT | 35 / 35 |
| BIGINT UNSIGNED full-range field mapped to decimal TEXT | 1 / 1 |
| VARBINARY fields mapped to BLOB | 3 |

The 9 missing character-length CHECKs found in the first comparison were added. They covered currency-code fields and status/type fields whose allowlists already limited values but did not explicitly mirror the declared maximum length. Currency fields retain the stricter exact-three-uppercase-letter check.

CI run **#90**, run ID **49882174526**, commit `0bd01c0e90b42d6cf52e6478666f0ce151546f4f`: **SUCCESS**:
- `PHYSICAL_SPEC_PARITY=PASS`
- `FIELDS_FIELDS_CHECKED=447`
- `NULLABILITY_FIELDS_CHECKED=447`
- `VARCHAR_CHAR_LENGTH_FIELDS_CHECKED=87`
- `SEMANTIC_SMOKE=PASS`
- `FK_STRUCTURAL_AUDIT=PASS` (152 constraints)
- `APPEND_ONLY_AUDIT=PASS` (10 triggers)

## Defaults

Only one explicit column default is declared in the five current physical specifications: `governance_decisions.current_round_no DEFAULT 1`. It is present in SQLite and covered by the semantic smoke suite.

The Identity specification leaves `created_at` defaulting to application code or a future unified DB convention; SQLite therefore does not invent a timestamp default. Other columns have no explicit default in the source column tables.

## Type-domain boundaries still open

- All 13 DECIMAL columns are represented as TEXT to preserve decimal input without binary floating-point loss. The source specifications deliberately use symbolic precision/scale placeholders (`DECIMAL(p,s)`, `DECIMAL(p_rate,s_rate)`, `DECIMAL(p_risk,s_risk)`); no fixed precision/scale can be enforced until the numeric domain is approved. SQLite arithmetic on these TEXT values is not exact DECIMAL arithmetic.
- MySQL-specific storage and behavior still require a separate review: Production UUID codec integration (the canonical reference vector now passes), BOOLEAN/TINYINT mapping, unsigned integer ranges, JSON validity/type requirements, BINARY(32), BIGINT UNSIGNED full range, and MySQL collation/temporal semantics.
- The parity script asserts the inventory above plus source field presence, nullability, character lengths, ASCII semantics, temporal shape, BINARY/VARBINARY lengths, BOOLEAN 0/1 mapping, INT UNSIGNED lower and upper bounds, JSON validity, DECIMAL representation, BIGINT UNSIGNED full-range mapping, currency-code shape, the single explicit default, and active ReviewerAssignment uniqueness.
- This is a source-to-SQLite structural parity check. It does not validate MySQL 8.4 DDL execution, exact DECIMAL arithmetic, locking, generated columns, or transaction semantics.


## Unsigned INT range completion

All 8 `INT UNSIGNED` columns now enforce the MySQL upper bound `4,294,967,295` in addition to their source-specific positive/non-negative lower bound. The semantic smoke accepts `current_round_no=4294967295` and rejects `4294967296`.

All 3 `VARBINARY` fields are now included in the parity validator with their declared maximum byte lengths. BINARY(16), BINARY(32), BOOLEAN, JSON, TEXT/LONGTEXT and BIGINT UNSIGNED mappings are also asserted.

CI run **#105**, run ID **49883003726**, commit `2933545c3a27c39a32f6090de42ec5bd3805f30a`: **SUCCESS**. Full physical parity, DDL execution, semantic smoke, 152-FK structural audit and 10-trigger append-only audit passed.


## UUID and binary boundary follow-up

The project UUID contract is UUIDv7 in canonical RFC byte order with no time-part swapping. A deterministic reference encode/decode vector now runs in CI (#107, SUCCESS). This is not yet the production codec shared across application runtimes; MySQL BINARY(16) round-trip remains a separate engine gate.

Negative boundary coverage now includes BINARY(32) commitment/checksum and all VARBINARY families (64-byte agreement hashes, 128-byte revealed seed). CI run #109 (49883637660) passed the complete parity and semantic suites.


## Canonical unsigned BIGINT decimal-text representation

Evidence.size_bytes is represented as decimal TEXT to preserve the full MySQL BIGINT UNSIGNED range. The SQLite CHECK now rejects non-digits, empty values, leading-zero forms other than the single value "0", and values above 18446744073709551615. Semantic smoke covers zero, maximum, negative, nonnumeric, overflow, "010" and "00". This canonical representation is necessary because length-plus-lexical maximum comparison is only reliable when leading zeros are prohibited.

CI run #110 (schema guard), #111/#112 (parity and initial semantic coverage) passed; the latest negative cases are in run #113 and pending at the time of this note.
