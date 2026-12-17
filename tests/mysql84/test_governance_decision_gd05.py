"""MySQL 8.4/InnoDB concurrency probes for the GD-05 round deadline model.

This is a command-shaped integration harness, not the production command service.
It deliberately uses separate connections and SELECT ... FOR UPDATE so the tests
exercise InnoDB row locks rather than SQLite's single-writer behavior.
"""
from __future__ import annotations

import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pymysql
from pymysql.cursors import DictCursor

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests/mysql84/fixtures/governance_decision_gd05_base.sql"
PATCH = ROOT / "db/mysql84/patches/0005_governance_decision_gd05.sql"
T0 = datetime(2026, 1, 1, 0, 0, 0)
D1 = T0 + timedelta(minutes=1)
HARD = T0 + timedelta(minutes=10)


class CommandRejected(Exception):
    pass


def connect():
    return pymysql.connect(
        host=os.environ.get("MYSQL_HOST", "127.0.0.1"),
        port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ.get("MYSQL_USER", "root"),
        password=os.environ["MYSQL_PASSWORD"],
        database=os.environ["MYSQL_DATABASE"],
        charset="utf8mb4",
        autocommit=False,
        cursorclass=DictCursor,
        connect_timeout=10,
    )


def statements_with_delimiter(sql: str):
    delimiter = ";"
    buf = []
    for line in sql.splitlines():
        stripped = line.strip()
        if stripped.upper().startswith("DELIMITER "):
            delimiter = stripped.split(None, 1)[1]
            continue
        buf.append(line)
        joined = "\n".join(buf).rstrip()
        if joined.endswith(delimiter):
            statement = joined[:-len(delimiter)].strip()
            if statement:
                yield statement
            buf = []
    tail = "\n".join(buf).strip()
    if tail:
        raise AssertionError(f"unterminated SQL statement: {tail[-120:]}")


def run_sql_file(conn, path):
    with conn.cursor() as cur:
        for statement in statements_with_delimiter(path.read_text(encoding="utf-8")):
            cur.execute(statement)
    conn.commit()


def reset_database(conn):
    with conn.cursor() as cur:
        cur.execute("SET FOREIGN_KEY_CHECKS=0")
        for table in ("governance_audit_events", "governance_votes",
                      "governance_decision_rounds", "governance_decisions"):
            cur.execute(f"DROP TABLE IF EXISTS {table}")
        for trigger in ("trg_gd_round_bu_immutable", "trg_gd_round_bd_no_delete"):
            cur.execute(f"DROP TRIGGER IF EXISTS {trigger}")
        cur.execute("SET FOREIGN_KEY_CHECKS=1")
    conn.commit()


def create_decision(conn, decision_id):
    with conn.cursor() as cur:
        cur.execute(
            """INSERT INTO governance_decisions
               (governance_decision_id,status,current_round_no)
               VALUES (%s,'DRAFT',1)""",
            (decision_id,),
        )
    conn.commit()


def open_decision(conn, decision_id):
    conn.begin()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT status,current_round_no
                   FROM governance_decisions
                   WHERE governance_decision_id=%s FOR UPDATE""",
                (decision_id,),
            )
            row = cur.fetchone()
            if not row or row["status"] != "DRAFT":
                raise CommandRejected("decision is not DRAFT")
            cur.execute(
                """UPDATE governance_decisions
                   SET status='OPEN',opened_at=%s,voting_deadline=%s,
                       overall_voting_deadline=%s
                   WHERE governance_decision_id=%s""",
                (T0, D1, HARD, decision_id),
            )
            cur.execute(
                """INSERT INTO governance_decision_rounds
                   (governance_decision_id,round_no,opened_at,voting_deadline,round_status)
                   VALUES (%s,1,%s,%s,'OPEN')""",
                (decision_id, T0, D1),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def advance_round(conn, decision_id, at):
    conn.begin()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT status,current_round_no,opened_at,voting_deadline,
                          overall_voting_deadline
                   FROM governance_decisions
                   WHERE governance_decision_id=%s FOR UPDATE""",
                (decision_id,),
            )
            d = cur.fetchone()
            if not d or d["status"] != "OPEN" or at < d["voting_deadline"]:
                raise CommandRejected("current round is not due for tally")
            n = d["current_round_no"]
            cur.execute(
                """SELECT opened_at,voting_deadline,round_status
                   FROM governance_decision_rounds
                   WHERE governance_decision_id=%s AND round_no=%s FOR UPDATE""",
                (decision_id, n),
            )
            old = cur.fetchone()
            if not old or old["round_status"] != "OPEN":
                raise CommandRejected("current round is not OPEN")
            if n >= 10:
                raise CommandRejected("round limit reached; final tie must close by TIE_WINNER")
            duration = old["voting_deadline"] - old["opened_at"]
            next_deadline = min(at + duration, d["overall_voting_deadline"])
            if next_deadline <= at:
                raise CommandRejected("overall hard deadline reached")
            cur.execute(
                """UPDATE governance_decision_rounds
                   SET round_status='CLOSED',closed_at=%s
                   WHERE governance_decision_id=%s AND round_no=%s AND round_status='OPEN'""",
                (at, decision_id, n),
            )
            if cur.rowcount != 1:
                raise CommandRejected("round was already advanced")
            cur.execute(
                """INSERT INTO governance_decision_rounds
                   (governance_decision_id,round_no,opened_at,voting_deadline,round_status)
                   VALUES (%s,%s,%s,%s,'OPEN')""",
                (decision_id, n + 1, at, next_deadline),
            )
            cur.execute(
                """UPDATE governance_decisions
                   SET current_round_no=%s,voting_deadline=%s
                   WHERE governance_decision_id=%s AND status='OPEN'""",
                (n + 1, next_deadline, decision_id),
            )
            if cur.rowcount != 1:
                raise CommandRejected("decision changed while advancing")
            cur.execute(
                """INSERT INTO governance_audit_events
                   (governance_decision_id,action_code,occurred_at)
                   VALUES (%s,'GOVERNANCE_DECISION.NEXT_ROUND',%s)""",
                (decision_id, at),
            )
        conn.commit()
        return "ADVANCED"
    except Exception:
        conn.rollback()
        raise


def cast_vote(conn, decision_id, participant_id, at):
    conn.begin()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT status,current_round_no,voting_deadline
                   FROM governance_decisions
                   WHERE governance_decision_id=%s FOR UPDATE""",
                (decision_id,),
            )
            d = cur.fetchone()
            if not d or d["status"] != "OPEN" or at >= d["voting_deadline"]:
                raise CommandRejected("voting is closed")
            n = d["current_round_no"]
            cur.execute(
                """SELECT version_no,valid_from,governance_vote_id
                   FROM governance_votes
                   WHERE governance_decision_id=%s AND round_no=%s
                     AND participant_id=%s AND valid_to IS NULL
                   FOR UPDATE""",
                (decision_id, n, participant_id),
            )
            prior = cur.fetchone()
            version = 1 if not prior else prior["version_no"] + 1
            stamp = at if not prior else max(at, prior["valid_from"] + timedelta(microseconds=1))
            if prior:
                cur.execute(
                    """UPDATE governance_votes SET valid_to=%s
                       WHERE governance_vote_id=%s AND valid_to IS NULL""",
                    (stamp, prior["governance_vote_id"]),
                )
                if cur.rowcount != 1:
                    raise CommandRejected("active vote version changed")
            cur.execute(
                """INSERT INTO governance_votes
                   (governance_vote_id,governance_decision_id,round_no,participant_id,
                    version_no,valid_from,valid_to,vote_value)
                   VALUES (%s,%s,%s,%s,%s,%s,NULL,'OPTION_A')""",
                (uuid.uuid4().bytes, decision_id, n, participant_id, version, stamp),
            )
            cur.execute(
                """INSERT INTO governance_audit_events
                   (governance_decision_id,action_code,occurred_at)
                   VALUES (%s,'GOVERNANCE_VOTE.CAST',%s)""",
                (decision_id, stamp),
            )
        conn.commit()
        return version
    except Exception:
        conn.rollback()
        raise


def close_decision(conn, decision_id, at):
    conn.begin()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT status,current_round_no,voting_deadline
                   FROM governance_decisions
                   WHERE governance_decision_id=%s FOR UPDATE""",
                (decision_id,),
            )
            d = cur.fetchone()
            if not d or d["status"] != "OPEN" or at < d["voting_deadline"]:
                raise CommandRejected("decision cannot close before current deadline")
            cur.execute(
                """UPDATE governance_decision_rounds
                   SET round_status='CLOSED',closed_at=%s
                   WHERE governance_decision_id=%s AND round_no=%s AND round_status='OPEN'""",
                (at, decision_id, d["current_round_no"]),
            )
            if cur.rowcount != 1:
                raise CommandRejected("current round is not OPEN")
            cur.execute(
                """UPDATE governance_decisions
                   SET status='CLOSED',closed_at=%s,
                       result=JSON_OBJECT('schema_version',1,'outcome','NO_WINNER')
                   WHERE governance_decision_id=%s AND status='OPEN'""",
                (at, decision_id),
            )
            if cur.rowcount != 1:
                raise CommandRejected("decision already closed")
            cur.execute(
                """INSERT INTO governance_audit_events
                   (governance_decision_id,action_code,occurred_at)
                   VALUES (%s,'GOVERNANCE_DECISION.CLOSE',%s)""",
                (decision_id, at),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def concurrent_advance_test(conn_factory):
    decision_id = uuid.uuid4().bytes
    setup = conn_factory()
    create_decision(setup, decision_id)
    open_decision(setup, decision_id)
    setup.close()
    barrier = threading.Barrier(2)

    def worker():
        c = conn_factory()
        try:
            barrier.wait(timeout=10)
            return advance_round(c, decision_id, D1)
        except CommandRejected:
            return "REJECTED"
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: worker(), range(2)))
    assert sorted(results) == ["ADVANCED", "REJECTED"], results
    check = conn_factory()
    with check.cursor() as cur:
        cur.execute(
            """SELECT current_round_no,voting_deadline
               FROM governance_decisions WHERE governance_decision_id=%s""",
            (decision_id,),
        )
        d = cur.fetchone()
        cur.execute(
            """SELECT round_no,round_status FROM governance_decision_rounds
               WHERE governance_decision_id=%s ORDER BY round_no""",
            (decision_id,),
        )
        rounds = cur.fetchall()
    assert d["current_round_no"] == 2
    assert d["voting_deadline"] == D1 + timedelta(minutes=1)
    assert rounds == [
        {"round_no": 1, "round_status": "CLOSED"},
        {"round_no": 2, "round_status": "OPEN"},
    ], rounds
    # Round history must be born OPEN; callers cannot forge a closed history row.
    with check.cursor() as cur:
        try:
            cur.execute(
                """INSERT INTO governance_decision_rounds
                   (governance_decision_id,round_no,opened_at,voting_deadline,closed_at,round_status)
                   VALUES (%s,3,%s,%s,%s,'CLOSED')""",
                (decision_id, D1 + timedelta(minutes=1), D1 + timedelta(minutes=2),
                 D1 + timedelta(minutes=2)),
            )
            raise AssertionError("a CLOSED round was inserted directly")
        except pymysql.err.OperationalError:
            check.rollback()
    # MySQL generated unique key permits at most one OPEN round per decision.
    with check.cursor() as cur:
        try:
            cur.execute(
                """INSERT INTO governance_decision_rounds
                   (governance_decision_id,round_no,opened_at,voting_deadline,round_status)
                   VALUES (%s,3,%s,%s,'OPEN')""",
                (decision_id, D1 + timedelta(minutes=1), D1 + timedelta(minutes=2)),
            )
            raise AssertionError("second OPEN round was accepted")
        except pymysql.err.IntegrityError:
            check.rollback()
        try:
            cur.execute(
                """UPDATE governance_decision_rounds SET voting_deadline=%s
                   WHERE governance_decision_id=%s AND round_no=1""",
                (D1 + timedelta(seconds=1), decision_id),
            )
            raise AssertionError("historical round deadline mutation was accepted")
        except pymysql.err.OperationalError:
            check.rollback()
        try:
            cur.execute(
                """DELETE FROM governance_decision_rounds
                   WHERE governance_decision_id=%s AND round_no=1""",
                (decision_id,),
            )
            raise AssertionError("historical round deletion was accepted")
        except pymysql.err.OperationalError:
            check.rollback()
    check.close()
    return decision_id


def concurrent_vote_test(conn_factory, decision_id):
    participant = uuid.uuid4().bytes
    barrier = threading.Barrier(2)

    def worker():
        c = conn_factory()
        try:
            barrier.wait(timeout=10)
            return cast_vote(c, decision_id, participant, D1 + timedelta(seconds=1))
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        versions = list(pool.map(lambda _: worker(), range(2)))
    assert sorted(versions) == [1, 2], versions
    check = conn_factory()
    with check.cursor() as cur:
        cur.execute(
            """SELECT version_no,valid_to FROM governance_votes
               WHERE governance_decision_id=%s AND round_no=2
                 AND participant_id=%s ORDER BY version_no""",
            (decision_id, participant),
        )
        rows = cur.fetchall()
    assert len(rows) == 2 and rows[0]["valid_to"] is not None and rows[1]["valid_to"] is None, rows
    check.close()


def close_at_deadline_test(conn_factory, decision_id):
    # Concurrent close and vote at the exact deadline: close must win or the
    # vote command must reject on the deadline check; no post-deadline vote survives.
    at = D1 + timedelta(minutes=1)
    participant = uuid.uuid4().bytes
    barrier = threading.Barrier(2)

    def closer():
        c = conn_factory()
        try:
            barrier.wait(timeout=10)
            close_decision(c, decision_id, at)
            return "CLOSED"
        except CommandRejected:
            return "REJECTED"
        finally:
            c.close()

    def voter():
        c = conn_factory()
        try:
            barrier.wait(timeout=10)
            cast_vote(c, decision_id, participant, at)
            return "VOTED"
        except CommandRejected:
            return "REJECTED"
        finally:
            c.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(closer)
        f2 = pool.submit(voter)
        outcomes = [f1.result(), f2.result()]
    assert "CLOSED" in outcomes and "VOTED" not in outcomes, outcomes
    check = conn_factory()
    with check.cursor() as cur:
        cur.execute(
            """SELECT status,current_round_no FROM governance_decisions
               WHERE governance_decision_id=%s""",
            (decision_id,),
        )
        d = cur.fetchone()
        cur.execute(
            """SELECT round_status FROM governance_decision_rounds
               WHERE governance_decision_id=%s AND round_no=2""",
            (decision_id,),
        )
        round2 = cur.fetchone()
        cur.execute(
            """SELECT COUNT(*) AS n FROM governance_votes
               WHERE governance_decision_id=%s AND round_no=2 AND valid_from >= %s""",
            (decision_id, at),
        )
        post_deadline = cur.fetchone()["n"]
    assert d["status"] == "CLOSED" and round2["round_status"] == "CLOSED"
    assert post_deadline == 0
    check.close()


def main():
    admin = connect()
    reset_database(admin)
    run_sql_file(admin, FIXTURE)
    run_sql_file(admin, PATCH)
    create_decision(admin, uuid.uuid4().bytes)
    admin.close()

    decision_id = concurrent_advance_test(connect)
    concurrent_vote_test(connect, decision_id)
    close_at_deadline_test(connect, decision_id)
    print("MYSQL84_GD05_DDL=PASS")
    print("MYSQL84_GD05_CONCURRENT_ADVANCE=PASS")
    print("MYSQL84_GD05_CONCURRENT_VOTE_VERSIONING=PASS")
    print("MYSQL84_GD05_CLOSE_VS_POST_DEADLINE_VOTE=PASS")


if __name__ == "__main__":
    main()
