# Read-only MySQL source inventory runner

This helper is an inventory extractor, not a migration tool or converter. It reads metadata and SHOW CREATE definitions only. It never selects application rows and contains no DDL/DML statements.

## Safety properties

- Refuses to run unless MYSQL_DATABASE is exactly valpotapov.
- Requires MYSQL_USER, MYSQL_PASSWORD and MYSQL_SSL_CA from environment variables.
- TLS CA verification and server identity verification are mandatory; there is no insecure fallback.
- Opens a READ ONLY transaction.
- Reads INFORMATION_SCHEMA and SHOW CREATE metadata only.
- Writes only local JSON/CSV files in the output directory.
- Does not print the password or connection configuration.

The script does not change the source database. It does not prove that the account has no write privileges; its own SQL statements are limited to metadata reads.

## Requirements

Python 3.10+ and mysql-connector-python:

```powershell
py -m pip install mysql-connector-python
```

## PowerShell setup

Use the actual CA file path available on the machine from which the database is reachable. Do not put the password in the command itself or in a script committed to Git.

```powershell
$env:MYSQL_HOST = "sql.z1q.ru"
$env:MYSQL_PORT = "3306"
$env:MYSQL_DATABASE = "valpotapov"
$env:MYSQL_USER = "valpotapov_usr"
$env:MYSQL_PASSWORD = Read-Host "MySQL password" -AsSecureString | ConvertFrom-SecureString
```

For the password variable, the preceding SecureString conversion is Windows-encrypted text, not the plaintext expected by the Python connector. Prefer setting MYSQL_PASSWORD in the current user/session environment through your existing secure credential workflow, or use the prompt-based helper below rather than storing it in a command history.

```powershell
$env:MYSQL_SSL_CA = "C:\path\to\mysql-ca.pem"
$env:MYSQL_AUDIT_OUTPUT = ".\mysql-source-inventory"
py .\tools\mysql_audit\inventory_readonly.py
```

The host name must match the server certificate identity. If verification fails, do not disable verification; ask the provider for the correct DNS name and CA chain.

## Outputs

- source_inventory.json — server metadata, object metadata, constraints, definitions and counts.
- source_objects.csv — flat object register.
- source_inventory.sha256 — checksum of the JSON snapshot.

The files may contain schema definitions, account names and object names. Review before sharing or committing. They must not contain application row data or credentials. Do not commit them until the source owner has reviewed the contents.

## Interpretation

A successful run confirms the server identity, connection TLS cipher, authenticated account and the metadata visible to that account. It does not prove that hidden objects do not exist if the account lacks privileges. Record any access-denied errors as BLOCKED, not as absence.
