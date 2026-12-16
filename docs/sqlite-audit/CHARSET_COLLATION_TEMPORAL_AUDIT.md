# Charset, collation and temporal-type audit

Date: 2026-12-16  
Scope: five MySQL physical specifications, SQLite derivative schema and parity/smoke tests

## 1. Character set and collation

### Source findings

- The Identity specification explicitly defines status codes and business codes as `VARCHAR ... CHARACTER SET ascii COLLATE ascii_bin`; business-code uniqueness is explicitly case-sensitive.
- The other physical specifications establish the convention that code values use ASCII/binary collation and explicit code catalogues. Their individual column rows generally declare `VARCHAR(n) ASCII` without repeating a concrete collation name.
- Human-readable `name`, `subject`, `description`, `filename` and similar text columns are declared as `VARCHAR`/`TEXT` without an explicit character set/collation at the column level.
- No single database/table default character set and collation is fixed across all five source documents.

### SQLite derivative and tests

- The physical parity validator checks 75 ASCII-declared fields for printable ASCII restrictions and `COLLATE BINARY`.
- SQLite BINARY comparison preserves case distinctions. Semantic smoke includes a case-distinct permission-code uniqueness probe.
- Non-ASCII text columns use SQLite's default BINARY collation unless otherwise declared; this does not prove equivalent behavior to an unspecified MySQL default collation.
- SQLite `length()` counts Unicode code points, whereas MySQL VARCHAR length is character-based; byte limits and connection/client encoding still need engine-level verification.

### Open MySQL DDL decision

Do not rely on server/database defaults. Before MySQL DDL freeze, specify:
1. Database/table default character set for human-readable text (normally an explicit utf8mb4 choice, subject to project approval).
2. Exact binary collation for all machine codes, status/type identifiers and case-sensitive unique keys (including every ASCII column, not only the two explicitly spelled out in the Identity convention).
3. Collation semantics for human text and any future uniqueness/search behavior: case-sensitive vs insensitive and accent-sensitive vs insensitive.
4. Connection character set and normalization policy at application boundaries.

The SQLite schema was not changed to `NOCASE`; doing so would diverge from the current binary comparison behavior. No MySQL collation was invented in this audit.

## 2. Temporal types

### Source findings

- The five specifications consistently use `DATETIME(6)` for absolute instants and document UTC normalization. The Identity convention explicitly notes that MySQL DATETIME performs no timezone conversion and requires UTC normalization; session `time_zone = '+00:00'` is specified for session-dependent functions.
- The Agreement/Input/Measurement specification has four `DATE` fields: AgreementVersion.valid_from/valid_to and MethodVersion.valid_from/valid_to. These are calendar boundaries, not instants. MethodVersion.valid_to is exclusive; AgreementVersion valid_to is an explicitly agreed calendar end.
- No source field is declared as MySQL `TIMESTAMP` in the current five physical specifications.

### SQLite derivative and tests

- All 64 DATETIME(6) columns are represented as fixed-width UTC text: `YYYY-MM-DDTHH:MM:SS.ffffffZ` (27 characters). CHECK expressions enforce the shape and calendar/time validity; fixed UTC representation makes lexical comparisons chronologically valid.
- All four DATE columns are represented as canonical `YYYY-MM-DD` text with calendar validation.
- Semantic smoke checks canonical UTC DATETIME input and rejects invalid calendar dates; DATE tests cover calendar validity and interval ordering.
- The representation intentionally rejects offset-bearing or variable-width timestamps. Application code must normalize instants to UTC before persistence.

### MySQL implementation requirements

- Bind DATETIME(6) parameters as UTC values; do not expect MySQL DATETIME to convert time zones.
- Set the session time zone to `+00:00` where SQL uses session-dependent time functions, while still normalizing application-supplied instants.
- Preserve all six fractional digits end-to-end; do not truncate to milliseconds.
- Keep DATE values as calendar dates; do not convert them to midnight timestamps or timezone-shift them.
- Confirm MySQL 8.4 acceptance/rejection behavior and round-trip precision with engine tests. SQLite lexical checks are not a substitute for those tests.

## 3. Audit status

| Area | Result | Remaining work |
|---|---|---|
| ASCII field inventory | 75 fields checked by parity validator | Ensure generated MySQL DDL applies explicit ascii_bin consistently |
| SQLite binary comparison | COLLATE BINARY and case-distinct smoke pass | Confirm MySQL binary collation on every code/unique key |
| Human-text collation | Not fixed by source specifications | Approve explicit utf8mb4 defaults and per-column semantics |
| DATETIME(6) | 64 fields; canonical UTC microsecond representation checked | MySQL 8.4 round-trip and boundary tests |
| DATE | 4 fields; calendar semantics and checks present | MySQL 8.4 round-trip and boundary tests |
| TIMESTAMP | No current source columns | Re-audit if source model introduces TIMESTAMP |

No source specification or SQLite DDL was changed by this audit. The open collation decisions are recorded for the MySQL DDL gate.
