# CLM schema audit — repository baseline

**Status:** repository baseline complete; static model reconciliation in progress.  
**Repository:** Val-Pot/CLM  
**Branch:** physical/mysql-design  
**HEAD before scope correction:** 8156918ec199f0c354e54d2a0f4839b02ca2f9fe

## Scope correction

There is no external/live MySQL database in this task. All source materials are in the CLM repository. Earlier notes about sql.z1q.ru, database valpotapov, CA certificate, credentials and TCP Connection refused were based on a mistaken assumption and are superseded. No further network connection or external database inventory is to be attempted.

The local read-only extractor under `tools/mysql_audit/` was prepared for that mistaken scenario. It has not been executed and is not part of the current workflow.

## Repository snapshot

The inspected branch tree contains:
- 7 SQL files;
- 4 historical SQLite migrations;
- 1 historical SQLite seed;
- 2 MySQL 8.4 Reviewer smoke-test SQL files;
- no complete executable MySQL production DDL;
- no full-schema MySQL-to-SQLite generator;
- no generated SQLite database artifact.

The MySQL Physical Model explicitly describes itself as a design specification, not executable DDL.

## SQL source file integrity

The following hashes were computed from exact UTF-8 contents returned by GitHub for branch `physical/mysql-design` at the baseline commit. Git blob SHA is recorded as an independent repository locator.

| File | Bytes | SHA-256 | Git blob SHA |
|---|---:|---|---|
| db/migrations/0001_bootstrap.sql | 3002 | f13411a9241ce14ff1538eddfad1fa022fe6e6401a2e318cc615d31bba8e6a6a | 3bf12c5246accb87008961f22426b4717fcd24cf |
| db/migrations/0002_agreements.sql | 3899 | cfe7280bf56851b9d99ad531caaf76b7013c502ae2a187c94c53fad92771c7cd | d63b6f9d9648d9a3efcdf702b73530626143f282 |
| db/migrations/0003_contribution_workflow.sql | 11194 | 1d347580e4f546032f610079df37156f0f20127df0baae459023f99c637fb273 | 71e2a4fca71b70daaeff444351487e773a5bb4b3 |
| db/migrations/0004_json_parameters.sql | 2230 | 18274fb7c66e4ce0a3fd863dfdf6d4281c967ed8d8984be3b536d8310abbd5c6 | c70d43e2367dfe22d64e57c0ba123da8281e7b4d |
| db/seeds/0001_self_pilot_bootstrap.sql | 2040 | e23ecb683b64446e2fa48b7819b1e623c57488a1a32b8221b8e7efb76840af0a | 018ef26f93e92841f757052700a8c98c61536dc7 |
| tests/mysql84/reviewer_schema_smoke_fixture.sql | 7976 | fcccd956700ad860ee92c5b38af11ddd253868a606f27f114d3da0a9befcc9fc | 59ef113f9812005ff90e2a876e3b8bcdbeffcda4 |
| tests/mysql84/reviewer_schema_smoke_seed.sql | 5684 | 5dfb78c7a22a496f436d562649782bb44708e677abd2e3711136b3a2ec3c13d8 | a6037e4f7db2fee595c565e34cd4338fbd892a14 |

These hashes describe the repository baseline, not a deployed database snapshot.

## Existing repository SQL contents

- SQLite migrations 0001–0003 define 21 tables (8 + 6 + 7), 12 triggers and 13 explicit indexes.
- Migration 0004 adds JSON parameter columns to two tables.
- The seed is bootstrap data, not a schema source.
- MySQL Reviewer smoke fixture defines six test-only tables, 13 foreign keys and two CHECK constraints; it is not the full CLM schema.
- No SQL file in the inspected branch provides complete production MySQL DDL.

## Current stage status

| Work item | Status |
|---|---|
| Repository tree and SQL inventory | PASS |
| SQL baseline hashes | PASS |
| External database inventory | OUT OF SCOPE |
| MySQL Physical ER completeness audit | IN PROGRESS |
| MySQL production DDL | NOT CREATED |
| Checkpoint A | NOT PRESENTED |
| SQLite mapping/generator/database | NOT STARTED |
| MySQL 8.4 runtime tests | NOT RUN |

No external connection, credentials, TLS or live schema metadata are required for the current stage.