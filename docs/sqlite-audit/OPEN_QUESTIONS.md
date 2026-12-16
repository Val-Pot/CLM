# SQLite audit — open questions

1. Does the live database valpotapov on sql.z1q.ru contain the CLM source schema intended by this repository? Repository context suggests CLM, but the live database has not been queried.
2. The user expects 51 live tables. The MySQL Physical ER catalogue currently contains 53 table rows; balance_types is explicitly a supporting table, leaving 52 other catalogue entities. Which catalogue entity is outside the 51-table source set, or is the live database an earlier/later model version?
3. Is there a full original MySQL DDL dump outside the current repository? The inspected branch contains design documents and a six-table reviewer test fixture, but no full production MySQL DDL.
4. What is the actual MySQL server version and patch release? The CA subject identifies a generated CA for MySQL Server 8.4.13, but that does not prove the live server version.
5. Can the source host be reached from the authorized execution environment? The current runtime receives TCP Connection refused at 93.123.30.209:3306; the server state and network policy are not distinguishable from this probe alone.
6. Can the provider supply a dedicated read-only database account or confirm that the supplied account has SELECT/metadata privileges only?

No SQLite generation may start while questions 1–3 remain unresolved and checkpoint A is not reviewed.
