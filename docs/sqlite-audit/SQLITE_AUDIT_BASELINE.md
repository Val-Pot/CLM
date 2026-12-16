# SQLite audit — baseline

**Status:** Stage 0 partially complete; live MySQL inventory BLOCKED.  
**Repository:** Val-Pot/CLM  
**Branch:** physical/mysql-design  
**HEAD at baseline:** 09bcbdf0f729fc7a3753efcde153cc8b395345cc  
**Specification:** docs/CLM_MYSQL_SOURCE_SQLITE_AUDIT_TZ.md

## Purpose and safety boundary

The source MySQL database remains read-only. No DDL/DML, migration, seed, lock, schema change, or test write was executed. No SQLite database, generator, or fixtures for the 51-table copy were created. The only repository addition so far is the audit specification and the read-only audit documents.

## Repository snapshot

The recursive Git tree at the baseline contains:
- 7 SQL files;
- 4 historical SQLite migrations;
- 1 historical SQLite seed;
- 2 isolated MySQL 8.4 Reviewer smoke-test SQL files;
- no full MySQL production DDL file;
- no existing full-schema MySQL-to-SQLite generator;
- no SQLite test database artifact.

The repository has an explicit MySQL Physical Model document stating that it is a design specification, not executable DDL. The historical SQLite migrations are explicitly SQLite-specific and are not MySQL migrations.

## SQL source file integrity

SHA-256 values below were computed from the exact UTF-8 contents returned by GitHub for branch physical/mysql-design. Git blob SHA is also recorded as an independent repository locator.

| File | Bytes | SHA-256 | Git blob SHA |
|---|---:|---|---|
| db/migrations/0001_bootstrap.sql | 3002 | f13411a9241ce14ff1538eddfad1fa022fe6e6401a2e318cc615d31bba8e6a6a | 3bf12c5246accb87008961f22426b4717fcd24cf |
| db/migrations/0002_agreements.sql | 3899 | cfe7280bf56851b9d99ad531caaf76b7013c502ae2a187c94c53fad92771c7cd | d63b6f9d9648d9a3efcdf702b73530626143f282 |
| db/migrations/0003_contribution_workflow.sql | 11194 | 1d347580e4f546032f610079df37156f0f20127df0baae459023f99c637fb273 | 71e2a4fca71b70daaeff444351487e773a5bb4b3 |
| db/migrations/0004_json_parameters.sql | 2230 | 18274fb7c66e4ce0a3fd863dfdf6d4281c967ed8d8984be3b536d8310abbd5c6 | c70d43e2367dfe22d64e57c0ba123da8281e7b4d |
| db/seeds/0001_self_pilot_bootstrap.sql | 2040 | e23ecb683b64446e2fa48b7819b1e623c57488a1a32b8221b8e7efb76840af0a | 018ef26f93e92841f757052700a8c98c61536dc7 |
| tests/mysql84/reviewer_schema_smoke_fixture.sql | 7976 | fcccd956700ad860ee92c5b38af11ddd253868a606f27f114d3da0a9befcc9fc | 59ef113f9812005ff90e2a876e3b8bcdbeffcda4 |
| tests/mysql84/reviewer_schema_smoke_seed.sql | 5684 | 5dfb78c7a22a496f436d562649782bb44708e677abd2e3711136b3a2ec3c13d8 | a6037e4f7db2fee595c565e34cd4338fbd892a14 |

## Existing repository SQL contents

- SQLite migrations 0001–0003 define 21 tables in total (8 + 6 + 7), 12 triggers and 13 explicit indexes. Migration 0004 adds JSON parameter columns to contribution_input and acceptance.
- The seed file inserts bootstrap data; it is not a schema source.
- MySQL Reviewer smoke fixture defines six narrowly scoped test tables, 13 foreign keys and two CHECK constraints. It is not the full CLM schema or a source schema snapshot.
- No SQL file in the repository currently provides the complete production MySQL DDL.

## Source database connectivity attempt

The provided CA file exists at /mnt/data/mysql-ca.pem. Its certificate subject and issuer are both CN=MySQL_Server_8.4.13_Auto_Generated_CA_Certificate. Its validity is 2026-12-16 10:01:16 GMT through 2036-12-13 10:01:16 GMT. SHA-256 fingerprint:

32:1D:14:75:30:F2:13:EE:0A:63:D1:6A:92:38:95:05:55:12:13:FC:BD:F3:53:64:75:F3:0F:34:10:D1:E3:81

A TCP probe from the current execution environment to 93.123.30.209:3306 returned Connection refused. The TLS handshake did not start. This does not prove that the MySQL service is down; it only proves that this execution environment did not establish TCP connectivity. No MySQL client or Python MySQL driver is installed in this environment, and no MySQL connector tool is exposed to this chat. Therefore VERSION(), TLS cipher, grants and INFORMATION_SCHEMA have NOT BEEN READ.

## Stage 0 result

- Repository baseline: PASS.
- SQL source file SHA-256 inventory: PASS.
- Read-only source DB connection: BLOCKED.
- Live MySQL 8.4 version/TLS verification: NOT RUN.
- Full live schema inventory: BLOCKED.
- SQLite copy/generator: NOT CREATED, as required before checkpoint A.

No source database changes were made.


## Follow-up after baseline: read-only extractor prepared

A guarded local runner is now stored in:
- tools/mysql_audit/inventory_readonly.py
- tools/mysql_audit/README.md

It requires a matching CA file and TLS certificate identity verification, refuses any database name other than valpotapov, starts a READ ONLY transaction, and reads INFORMATION_SCHEMA plus SHOW CREATE definitions. It does not query application rows and contains no DDL/DML. Credentials are read from process environment; the README gives an interactive PowerShell password prompt and removes the environment variable after execution.

The runner has **not** been executed against the source database because the current runtime still receives TCP Connection refused at 93.123.30.209:3306. Its execution on the Windows machine with network access is pending. Do not treat the script's existence as a successful inventory.
