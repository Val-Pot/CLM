# SQLite audit — open questions

1. Does the live database valpotapov on sql.z1q.ru contain the CLM source schema intended by this repository? Repository context suggests CLM, but the live database has not been queried.
2. The user expects 51 live tables. The current MySQL Physical ER catalogue explicitly says there are 52 subject tables after adding work_log_correction_reviewer_assignments, plus supporting balance_types; Review Lock Registry is technical and balances is a VIEW. Does the live database contain the earlier 51-table version, or has the live schema already been updated to 52 subject tables?
3. Is there a full original MySQL DDL dump outside the current repository? The inspected branch contains design documents and a six-table reviewer test fixture, but no full production MySQL DDL.
4. What is the actual MySQL server version and patch release? The CA subject identifies a generated CA for MySQL Server 8.4.13, but that does not prove the live server version.
5. Can the source host be reached from the authorized execution environment? The current runtime receives TCP Connection refused at 93.123.30.209:3306; the server state and network policy are not distinguishable from this probe alone.
6. Can the provider supply a dedicated read-only database account or confirm that the supplied account has SELECT/metadata privileges only?

No SQLite generation may start while questions 1–3 remain unresolved and checkpoint A is not reviewed.
