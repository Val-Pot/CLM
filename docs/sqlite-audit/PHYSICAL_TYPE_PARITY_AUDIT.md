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
- MySQL-specific storage and behavior still require a separate review: BINARY UUID codec/golden vectors, BOOLEAN/TINYINT mapping, unsigned integer ranges, JSON validity/type requirements, BINARY(32), BIGINT UNSIGNED full range, and MySQL collation/temporal semantics.
- The parity script currently asserts the inventory above plus source field presence, nullability, character lengths, ASCII semantics, temporal shape, DECIMAL representation, VARBINARY representation, currency-code shape, the single explicit default, and active ReviewerAssignment uniqueness.
- This is a source-to-SQLite structural parity check. It does not validate MySQL 8.4 DDL execution, exact DECIMAL arithmetic, locking, generated columns, or transaction semantics.
