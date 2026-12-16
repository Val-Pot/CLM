#!/usr/bin/env python3
"""Read-only MySQL schema inventory. Never reads application rows or executes DDL/DML."""

from __future__ import annotations

import csv
import hashlib
import json
import os
import re
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

try:
    import mysql.connector
except ImportError:
    print("Missing dependency. Install with: py -m pip install mysql-connector-python", file=sys.stderr)
    raise SystemExit(2)


EXPECTED_DATABASE = "valpotapov"
DEFAULT_HOST = "sql.z1q.ru"
DEFAULT_PORT = 3306


def json_default(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return value.hex()
    return str(value)


def rows(cursor, sql: str, params: tuple = ()) -> list[dict[str, Any]]:
    cursor.execute(sql, params)
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def show_create(cursor, statement: str) -> dict[str, Any]:
    cursor.execute(statement)
    result = cursor.fetchone()
    names = [column[0] for column in cursor.description]
    return dict(zip(names, result)) if result else {}


def ident(value: str) -> str:
    return "`" + value.replace("`", "``") + "`"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def main() -> int:
    host = os.getenv("MYSQL_HOST", DEFAULT_HOST)
    port = int(os.getenv("MYSQL_PORT", str(DEFAULT_PORT)))
    database = os.getenv("MYSQL_DATABASE", EXPECTED_DATABASE)
    user = os.getenv("MYSQL_USER", "")
    password = os.getenv("MYSQL_PASSWORD", "")
    ca_file = os.getenv("MYSQL_SSL_CA", "")

    if database != EXPECTED_DATABASE:
        raise SystemExit(f"Refusing unexpected database name: expected {EXPECTED_DATABASE!r}.")
    if not user or not password or not ca_file:
        raise SystemExit("Set MYSQL_USER, MYSQL_PASSWORD and MYSQL_SSL_CA in the environment.")
    if not Path(ca_file).is_file():
        raise SystemExit("MYSQL_SSL_CA does not point to an existing CA certificate file.")

    output = Path(os.getenv("MYSQL_AUDIT_OUTPUT", "mysql-source-inventory"))
    output.mkdir(parents=True, exist_ok=True)

    config = {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": database,
        "charset": "utf8mb4",
        "use_unicode": True,
        "autocommit": False,
        "connection_timeout": 10,
        "ssl_ca": ca_file,
        "ssl_verify_cert": True,
        "ssl_verify_identity": True,
    }

    connection = None
    try:
        connection = mysql.connector.connect(**config)
        cursor = connection.cursor()
        cursor.execute("START TRANSACTION READ ONLY")

        meta = rows(cursor, """
            SELECT
              VERSION() AS server_version,
              @@version_comment AS version_comment,
              @@hostname AS server_hostname,
              @@port AS server_port,
              DATABASE() AS current_database,
              CURRENT_USER() AS authenticated_account,
              @@sql_mode AS sql_mode,
              @@character_set_server AS character_set_server,
              @@collation_server AS collation_server,
              @@character_set_connection AS character_set_connection,
              @@collation_connection AS collation_connection,
              @@time_zone AS session_time_zone,
              @@system_time_zone AS system_time_zone,
              @@foreign_key_checks AS foreign_key_checks
        """)[0]
        meta["ssl_cipher"] = rows(cursor, "SHOW STATUS LIKE 'Ssl_cipher'")[0].get("Value")

        grants = rows(cursor, "SHOW GRANTS")
        tables = rows(cursor, """
            SELECT TABLE_NAME, TABLE_TYPE, ENGINE, VERSION, ROW_FORMAT,
                   TABLE_COLLATION, CREATE_OPTIONS, TABLE_COMMENT
            FROM INFORMATION_SCHEMA.TABLES
            WHERE TABLE_SCHEMA = %s
            ORDER BY TABLE_TYPE, TABLE_NAME
        """, (database,))
        columns = rows(cursor, """
            SELECT TABLE_NAME, ORDINAL_POSITION, COLUMN_NAME, COLUMN_TYPE,
                   DATA_TYPE, CHARACTER_MAXIMUM_LENGTH, NUMERIC_PRECISION,
                   NUMERIC_SCALE, DATETIME_PRECISION, IS_NULLABLE, COLUMN_DEFAULT,
                   EXTRA, GENERATION_EXPRESSION, CHARACTER_SET_NAME, COLLATION_NAME,
                   COLUMN_COMMENT
            FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_SCHEMA = %s
            ORDER BY TABLE_NAME, ORDINAL_POSITION
        """, (database,))
        statistics = rows(cursor, """
            SELECT TABLE_NAME, NON_UNIQUE, INDEX_NAME, SEQ_IN_INDEX, COLUMN_NAME,
                   COLLATION, CARDINALITY, SUB_PART, PACKED, NULLABLE, INDEX_TYPE,
                   COMMENT, INDEX_COMMENT, IS_VISIBLE, EXPRESSION
            FROM INFORMATION_SCHEMA.STATISTICS
            WHERE TABLE_SCHEMA = %s
            ORDER BY TABLE_NAME, INDEX_NAME, SEQ_IN_INDEX
        """, (database,))
        table_constraints = rows(cursor, """
            SELECT TABLE_NAME, CONSTRAINT_NAME, CONSTRAINT_TYPE
            FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
            WHERE CONSTRAINT_SCHEMA = %s
            ORDER BY TABLE_NAME, CONSTRAINT_TYPE, CONSTRAINT_NAME
        """, (database,))
        key_column_usage = rows(cursor, """
            SELECT TABLE_NAME, CONSTRAINT_NAME, COLUMN_NAME, ORDINAL_POSITION,
                   POSITION_IN_UNIQUE_CONSTRAINT, REFERENCED_TABLE_SCHEMA,
                   REFERENCED_TABLE_NAME, REFERENCED_COLUMN_NAME
            FROM INFORMATION_SCHEMA.KEY_COLUMN_USAGE
            WHERE CONSTRAINT_SCHEMA = %s
            ORDER BY TABLE_NAME, CONSTRAINT_NAME, ORDINAL_POSITION
        """, (database,))
        referential_constraints = rows(cursor, """
            SELECT CONSTRAINT_NAME, TABLE_NAME, REFERENCED_TABLE_NAME,
                   UNIQUE_CONSTRAINT_NAME, MATCH_OPTION, UPDATE_RULE, DELETE_RULE
            FROM INFORMATION_SCHEMA.REFERENTIAL_CONSTRAINTS
            WHERE CONSTRAINT_SCHEMA = %s
            ORDER BY TABLE_NAME, CONSTRAINT_NAME
        """, (database,))
        check_constraints = rows(cursor, """
            SELECT tc.TABLE_NAME, tc.CONSTRAINT_NAME, cc.CHECK_CLAUSE, cc.ENFORCED
            FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS tc
            JOIN INFORMATION_SCHEMA.CHECK_CONSTRAINTS cc
              ON cc.CONSTRAINT_SCHEMA = tc.CONSTRAINT_SCHEMA
             AND cc.CONSTRAINT_NAME = tc.CONSTRAINT_NAME
            WHERE tc.CONSTRAINT_SCHEMA = %s AND tc.CONSTRAINT_TYPE = 'CHECK'
            ORDER BY tc.TABLE_NAME, tc.CONSTRAINT_NAME
        """, (database,))
        triggers = rows(cursor, """
            SELECT TRIGGER_NAME, EVENT_MANIPULATION, EVENT_OBJECT_TABLE,
                   ACTION_ORDER, ACTION_CONDITION, ACTION_STATEMENT, ACTION_ORIENTATION,
                   ACTION_TIMING, ACTION_REFERENCE_OLD_TABLE, ACTION_REFERENCE_NEW_TABLE,
                   SQL_MODE, DEFINER, CHARACTER_SET_CLIENT, COLLATION_CONNECTION,
                   DATABASE_COLLATION, CREATED
            FROM INFORMATION_SCHEMA.TRIGGERS
            WHERE TRIGGER_SCHEMA = %s
            ORDER BY EVENT_OBJECT_TABLE, ACTION_TIMING, EVENT_MANIPULATION, ACTION_ORDER
        """, (database,))
        routines = rows(cursor, """
            SELECT ROUTINE_NAME, ROUTINE_TYPE, DATA_TYPE, DTD_IDENTIFIER,
                   ROUTINE_BODY, ROUTINE_DEFINITION, EXTERNAL_NAME, EXTERNAL_LANGUAGE,
                   PARAMETER_STYLE, IS_DETERMINISTIC, SQL_DATA_ACCESS, SQL_PATH,
                   SECURITY_TYPE, SQL_MODE, DEFINER, CHARACTER_SET_CLIENT,
                   COLLATION_CONNECTION, DATABASE_COLLATION, CREATED, LAST_ALTERED
            FROM INFORMATION_SCHEMA.ROUTINES
            WHERE ROUTINE_SCHEMA = %s
            ORDER BY ROUTINE_TYPE, ROUTINE_NAME
        """, (database,))
        parameters = rows(cursor, """
            SELECT SPECIFIC_NAME, ORDINAL_POSITION, PARAMETER_MODE, PARAMETER_NAME,
                   DATA_TYPE, DTD_IDENTIFIER, CHARACTER_MAXIMUM_LENGTH,
                   NUMERIC_PRECISION, NUMERIC_SCALE, DATETIME_PRECISION
            FROM INFORMATION_SCHEMA.PARAMETERS
            WHERE SPECIFIC_SCHEMA = %s
            ORDER BY SPECIFIC_NAME, ORDINAL_POSITION
        """, (database,))
        events = rows(cursor, """
            SELECT EVENT_NAME, DEFINER, TIME_ZONE, EVENT_BODY, EVENT_DEFINITION,
                   EVENT_TYPE, EXECUTE_AT, INTERVAL_VALUE, INTERVAL_FIELD,
                   STARTS, ENDS, STATUS, ON_COMPLETION, SQL_MODE, CREATED, LAST_ALTERED
            FROM INFORMATION_SCHEMA.EVENTS
            WHERE EVENT_SCHEMA = %s
            ORDER BY EVENT_NAME
        """, (database,))
        partitions = rows(cursor, """
            SELECT TABLE_NAME, PARTITION_NAME, SUBPARTITION_NAME, PARTITION_ORDINAL_POSITION,
                   SUBPARTITION_ORDINAL_POSITION, PARTITION_METHOD, SUBPARTITION_METHOD,
                   PARTITION_EXPRESSION, SUBPARTITION_EXPRESSION, PARTITION_DESCRIPTION,
                   TABLE_ROWS, DATA_LENGTH, INDEX_LENGTH
            FROM INFORMATION_SCHEMA.PARTITIONS
            WHERE TABLE_SCHEMA = %s AND PARTITION_NAME IS NOT NULL
            ORDER BY TABLE_NAME, PARTITION_ORDINAL_POSITION, SUBPARTITION_ORDINAL_POSITION
        """, (database,))

        create_statements: list[dict[str, Any]] = []
        for obj in tables:
            name = ident(obj["TABLE_NAME"])
            if obj["TABLE_TYPE"] == "VIEW":
                create_statements.append(show_create(cursor, f"SHOW CREATE VIEW {name}"))
            else:
                create_statements.append(show_create(cursor, f"SHOW CREATE TABLE {name}"))
        for obj in triggers:
            create_statements.append(show_create(cursor, f"SHOW CREATE TRIGGER {ident(obj['TRIGGER_NAME'])}"))
        for obj in routines:
            kind = "PROCEDURE" if obj["ROUTINE_TYPE"] == "PROCEDURE" else "FUNCTION"
            create_statements.append(show_create(cursor, f"SHOW CREATE {kind} {ident(obj['ROUTINE_NAME'])}"))
        for obj in events:
            create_statements.append(show_create(cursor, f"SHOW CREATE EVENT {ident(obj['EVENT_NAME'])}"))

        inventory = {
            "metadata": meta,
            "grants": grants,
            "tables_and_views": tables,
            "columns": columns,
            "indexes": statistics,
            "table_constraints": table_constraints,
            "key_column_usage": key_column_usage,
            "referential_constraints": referential_constraints,
            "check_constraints": check_constraints,
            "triggers": triggers,
            "routines": routines,
            "routine_parameters": parameters,
            "events": events,
            "partitions": partitions,
            "show_create": create_statements,
        }

        counts = {
            "base_tables": sum(1 for x in tables if x["TABLE_TYPE"] == "BASE TABLE"),
            "views": sum(1 for x in tables if x["TABLE_TYPE"] == "VIEW"),
            "columns": len(columns),
            "index_rows": len(statistics),
            "indexes": len({(x["TABLE_NAME"], x["INDEX_NAME"]) for x in statistics}),
            "foreign_keys": sum(1 for x in table_constraints if x["CONSTRAINT_TYPE"] == "FOREIGN KEY"),
            "primary_keys": sum(1 for x in table_constraints if x["CONSTRAINT_TYPE"] == "PRIMARY KEY"),
            "unique_constraints": sum(1 for x in table_constraints if x["CONSTRAINT_TYPE"] == "UNIQUE"),
            "check_constraints": len(check_constraints),
            "triggers": len(triggers),
            "routines": len(routines),
            "events": len(events),
            "partition_rows": len(partitions),
        }
        inventory["counts"] = counts

        json_path = output / "source_inventory.json"
        json_text = json.dumps(inventory, ensure_ascii=False, indent=2, default=json_default) + "\n"
        json_path.write_text(json_text, encoding="utf-8")
        (output / "source_inventory.sha256").write_text(digest(json_text) + "  source_inventory.json\n", encoding="ascii")

        csv_path = output / "source_objects.csv"
        with csv_path.open("w", encoding="utf-8-sig", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["object_type", "object_name", "table_type", "status"])
            for obj in tables:
                writer.writerow(["TABLE_OR_VIEW", obj["TABLE_NAME"], obj["TABLE_TYPE"], "MYSQL_LIVE"])
            for obj in triggers:
                writer.writerow(["TRIGGER", obj["TRIGGER_NAME"], "", "MYSQL_LIVE"])
            for obj in routines:
                writer.writerow([obj["ROUTINE_TYPE"], obj["ROUTINE_NAME"], "", "MYSQL_LIVE"])
            for obj in events:
                writer.writerow(["EVENT", obj["EVENT_NAME"], "", "MYSQL_LIVE"])

        connection.rollback()
        print(json.dumps({"status": "SUCCESS_READ_ONLY_INVENTORY", "server": meta, "counts": counts,
                          "output_directory": str(output.resolve())}, ensure_ascii=False, indent=2, default=json_default))
        return 0
    except Exception as exc:
        if connection is not None:
            try:
                connection.rollback()
            except Exception:
                pass
        # Avoid dumping connection config or secrets.
        print(f"Inventory failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    finally:
        if connection is not None:
            connection.close()


if __name__ == "__main__":
    raise SystemExit(main())
