#!/usr/bin/env python3
"""SQLite command-level probes for GovernanceDecision / electorate / votes / rounds.

This is an executable test harness, not a production command service. Eligibility
and quorum are supplied as explicit command inputs because the Policy JSON
evaluator and decision_type rule schema are not yet finalized. Draw selection is
injected as a test vector; this file does not claim cryptographic RNG validation.
SQLite BEGIN IMMEDIATE is not evidence of MySQL/InnoDB concurrency behavior.
"""
import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

DDL = Path("db/sqlite/schema.sql").read_text(encoding="utf-8")
T0 = "2026-01-01T00:00:00.000000Z"
T1 = "2026-01-02T00:00:00.000000Z"
T2 = "2026-01-03T00:00:00.000000Z"
T3 = "2026-01-04T00:00:00.000000Z"


class CommandError(Exception):
    pass


MAX_ROUNDS = 10


def add_duration(value, seconds):
    dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ").replace(tzinfo=timezone.utc)
    return (dt + timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def ident(n):
    return bytes([n]) * 16


def new_db():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(DDL)
    return db


def expect_reject(label, fn, *args, **kwargs):
    try:
        fn(*args, **kwargs)
    except (CommandError, sqlite3.IntegrityError, sqlite3.OperationalError):
        return
    raise AssertionError(f"{label}: command unexpectedly succeeded")


def audit(db, project_id, actor_id, action, object_type, object_id, at, workspace_id):
    db.execute(
        """INSERT INTO audit_events
        (audit_event_id,workspace_id,project_id,actor_user_id,action_code,object_type,
         object_id,occurred_at,result,denial_reason,delegation_id,context_reference)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
        (ident(audit.next_id), workspace_id, project_id, actor_id, action,
         object_type, object_id, at, "SUCCESS", None, None, None))
    audit.next_id += 1


audit.next_id = 180


def seed(n=1, option_keys=("A", "B", "C")):
    db = new_db()
    user, workspace, project, policy, decision = (
        ident(10+n), ident(30+n), ident(50+n), ident(70+n), ident(90+n))
    db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
               (user, "ACTIVE", T0))
    db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
               (workspace, f"Workspace {n}", "ACTIVE", T0))
    db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
               (project, workspace, f"Project {n}", "ACTIVE", T0))
    db.execute("""INSERT INTO governance_policies
        (governance_policy_id,project_id,version_no,status,valid_from,valid_to,
         decision_rules,created_at,created_by_user_id,approved_by_decision_id)
        VALUES(?,?,1,'PUBLISHED',?,NULL,?,?,?,NULL)""",
        (policy, project, T0, '{"schema_version":1}', T0, user))
    options = json.dumps({"schema_version": 1, "options": [
        {"key": key, "label": f"Option {key}"} for key in option_keys]})
    db.execute("""INSERT INTO governance_decisions
        (governance_decision_id,project_id,governance_policy_id,decision_type,subject,
         options,current_round_no,status,opened_at,voting_deadline,overall_voting_deadline,closed_at,result,
         close_reason,created_by_user_id,closed_by_user_id)
        VALUES(?,?,?,?,?,?,1,'DRAFT',NULL,NULL,NULL,NULL,NULL,NULL,?,NULL)""",
        (decision, project, policy, "TEST_DECISION", "Test governance decision",
         options, user))
    participants = []
    for i in range(3):
        pid, uid = ident(110+n*4+i), ident(130+n*4+i)
        db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
                   (uid, "ACTIVE", T0))
        db.execute("""INSERT INTO project_participants
            (project_participant_id,project_id,user_id,status,joined_at,left_at)
            VALUES(?,?,?,?,?,NULL)""", (pid, project, uid, "ACTIVE", T0))
        participants.append((pid, uid))
    db.commit()
    return db, {"user": user, "workspace": workspace, "project": project,
                "policy": policy, "decision": decision, "participants": participants}


def assign_weights(db, ctx, values, valid_from=T0, valid_to=None):
    for i, (participant_id, weight) in enumerate(values.items()):
        db.execute("""INSERT INTO voting_weight_assignments
            (voting_weight_assignment_id,project_participant_id,weight,valid_from,valid_to,
             assigned_by_user_id,reason,created_at)
            VALUES(?,?,?,?,?,?,?,?)""",
            (ident(170+i),participant_id,str(weight),valid_from,valid_to,
             ctx["user"],"Command smoke fixture",T0))
    db.commit()


def open_decision(db, ctx, roster, eligibility, opened_at, deadline,
                  actor_id=None, fail_audit=False):
    """Open and snapshot a caller-supplied, policy-evaluated roster atomically."""
    db.execute("BEGIN IMMEDIATE")
    try:
        d = db.execute("""SELECT project_id,status,current_round_no
            FROM governance_decisions WHERE governance_decision_id=?""",
            (ctx["decision"],)).fetchone()
        if d is None or d[0] != ctx["project"] or d[1] != "DRAFT":
            raise CommandError("decision must be a DRAFT in the same Project")
        if deadline <= opened_at:
            raise CommandError("deadline must be later than opened_at")
        roster_ids = [row[0] for row in roster]
        if len(roster_ids) != len(set(roster_ids)) or not roster_ids:
            raise CommandError("roster must be non-empty and unique")
        if set(eligibility) != set(roster_ids):
            raise CommandError("eligibility result must cover the complete roster")
        for participant_id, user_id in roster:
            state = eligibility[participant_id]
            if state not in ("ELIGIBLE", "NOT_ELIGIBLE"):
                raise CommandError("unknown eligibility state")
            effective = db.execute("""SELECT weight FROM voting_weight_assignments
                WHERE project_participant_id=? AND valid_from<=?
                  AND (valid_to IS NULL OR valid_to>?)""",
                (participant_id, opened_at, opened_at)).fetchall()
            if state == "ELIGIBLE":
                if len(effective) != 1:
                    raise CommandError("eligible participant must have exactly one effective weight assignment")
                raw_weight = Decimal(effective[0][0])
                if raw_weight <= 0:
                    raise CommandError("eligible participant requires positive frozen weight")
            else:
                raw_weight = Decimal("0")
            db.execute("""INSERT INTO governance_electorate_entries
                (governance_electorate_entry_id,project_id,governance_decision_id,
                 project_participant_id,applied_weight,eligibility_status,
                 eligibility_reason,captured_at)
                VALUES(?,?,?,?,?,?,?,?)""",
                (ident(150 + roster_ids.index(participant_id)), ctx["project"],
                 ctx["decision"], participant_id, str(raw_weight), state,
                 "Policy evaluation fixture", opened_at))
        db.execute("""UPDATE governance_decisions
            SET status='OPEN',opened_at=?,voting_deadline=?,overall_voting_deadline=?
            WHERE governance_decision_id=? AND status='DRAFT'""",
            (opened_at, deadline, add_duration(opened_at, (datetime.strptime(deadline, "%Y-%m-%dT%H:%M:%S.%fZ")-datetime.strptime(opened_at, "%Y-%m-%dT%H:%M:%S.%fZ")).total_seconds()*MAX_ROUNDS), ctx["decision"]))
        db.execute("INSERT INTO governance_decision_rounds(governance_decision_id,round_no,opened_at,voting_deadline,closed_at,round_status) VALUES(?,1,?,?,NULL,'OPEN')",(ctx["decision"],opened_at,deadline))
        actor = ident(250) if fail_audit else (actor_id or ctx["user"])
        audit(db, ctx["project"], actor, "GOVERNANCE_DECISION.OPEN",
              "GOVERNANCE_DECISION", ctx["decision"], opened_at, ctx["workspace"])
        db.commit()
    except Exception:
        db.rollback()
        raise


def active_options(db, decision_id):
    raw = db.execute("SELECT options FROM governance_decisions WHERE governance_decision_id=?",
                     (decision_id,)).fetchone()[0]
    options = [x["key"] for x in json.loads(raw)["options"]]
    removed = {r[0] for r in db.execute("""SELECT selected_candidate
        FROM governance_random_draws
        WHERE governance_decision_id=? AND draw_purpose='ELIMINATE_OPTION'""",
        (decision_id,))}
    return [key for key in options if key not in removed]


def cast_vote(db, ctx, participant_id, vote_value, at, actor_id=None):
    db.execute("BEGIN IMMEDIATE")
    try:
        decision = db.execute("""SELECT status,current_round_no,voting_deadline
            FROM governance_decisions WHERE governance_decision_id=?""",
            (ctx["decision"],)).fetchone()
        if decision is None or decision[0] != "OPEN" or at >= decision[2]:
            raise CommandError("voting is not open at this time")
        electorate = db.execute("""SELECT eligibility_status,applied_weight
            FROM governance_electorate_entries
            WHERE governance_decision_id=? AND project_participant_id=?""",
            (ctx["decision"], participant_id)).fetchone()
        if electorate is None or electorate[0] != "ELIGIBLE":
            raise CommandError("participant is not eligible")
        if vote_value != "ABSTAIN" and vote_value not in active_options(db, ctx["decision"]):
            raise CommandError("option is not available in this round")
        round_no = decision[1]
        prior = db.execute("""SELECT version_no,valid_from FROM governance_votes
            WHERE governance_decision_id=? AND round_no=? AND project_participant_id=?
              AND valid_to IS NULL""",
            (ctx["decision"], round_no, participant_id)).fetchone()
        version = 1
        if prior:
            if at <= prior[1]:
                raise CommandError("vote versions must have increasing timestamps")
            version = prior[0] + 1
            db.execute("""UPDATE governance_votes SET valid_to=?
                WHERE governance_decision_id=? AND round_no=? AND project_participant_id=?
                  AND valid_to IS NULL""",
                (at, ctx["decision"], round_no, participant_id))
        db.execute("""INSERT INTO governance_votes
            (governance_vote_id,governance_decision_id,round_no,project_participant_id,
             version_no,valid_from,valid_to,vote_status,vote_value,applied_weight,
             comment,created_by_user_id,created_at)
            VALUES(?,?,?,?,?,?,NULL,'ACTIVE',?,?,NULL,?,?)""",
            (hashlib.sha256(ctx["decision"] + round_no.to_bytes(4,"big") +
                participant_id + version.to_bytes(4,"big")).digest()[:16],
             ctx["decision"], round_no, participant_id, version, at, vote_value,
             electorate[1], actor_id or ctx["user"], at))
        audit(db, ctx["project"], actor_id or ctx["user"], "GOVERNANCE_VOTE.CAST",
              "GOVERNANCE_DECISION", ctx["decision"], at, ctx["workspace"])
        db.commit()
        return version
    except Exception:
        db.rollback()
        raise


def withdraw_vote(db, ctx, participant_id, at):
    db.execute("BEGIN IMMEDIATE")
    try:
        decision = db.execute("""SELECT status,current_round_no,voting_deadline
            FROM governance_decisions WHERE governance_decision_id=?""",
            (ctx["decision"],)).fetchone()
        if decision is None or decision[0] != "OPEN" or at >= decision[2]:
            raise CommandError("withdrawal is not allowed")
        snap = db.execute("""SELECT eligibility_status,applied_weight
            FROM governance_electorate_entries WHERE governance_decision_id=?
              AND project_participant_id=?""", (ctx["decision"], participant_id)).fetchone()
        if snap is None or snap[0] != "ELIGIBLE":
            raise CommandError("participant is not eligible")
        round_no = decision[1]
        prior = db.execute("""SELECT version_no,valid_from,vote_status FROM governance_votes
            WHERE governance_decision_id=? AND round_no=? AND project_participant_id=?
              AND valid_to IS NULL""", (ctx["decision"], round_no, participant_id)).fetchone()
        if prior is None or prior[2] != "ACTIVE" or at <= prior[1]:
            raise CommandError("no current vote to withdraw")
        db.execute("""UPDATE governance_votes SET valid_to=?
            WHERE governance_decision_id=? AND round_no=? AND project_participant_id=?
              AND valid_to IS NULL""", (at, ctx["decision"], round_no, participant_id))
        version = prior[0] + 1
        db.execute("""INSERT INTO governance_votes
            (governance_vote_id,governance_decision_id,round_no,project_participant_id,
             version_no,valid_from,valid_to,vote_status,vote_value,applied_weight,
             comment,created_by_user_id,created_at)
            VALUES(?,?,?,?,?,?,NULL,'WITHDRAWN',NULL,?,NULL,?,?)""",
            (hashlib.sha256(ctx["decision"] + round_no.to_bytes(4,"big") +
                participant_id + version.to_bytes(4,"big")).digest()[:16],
             ctx["decision"], round_no, participant_id, version, at, snap[1], ctx["user"], at))
        audit(db, ctx["project"], ctx["user"], "GOVERNANCE_VOTE.WITHDRAW",
              "GOVERNANCE_DECISION", ctx["decision"], at, ctx["workspace"])
        db.commit()
    except Exception:
        db.rollback()
        raise


def close_or_advance(db, ctx, at, quorum_weight, draw_selection=None):
    """Tally current round; each round has a bounded window and shared hard stop."""
    db.execute("BEGIN IMMEDIATE")
    try:
        d = db.execute("""SELECT status,current_round_no,voting_deadline,options,overall_voting_deadline
            FROM governance_decisions WHERE governance_decision_id=?""",
            (ctx["decision"],)).fetchone()
        if d is None or d[0] != "OPEN" or at < d[2]:
            raise CommandError("tally is allowed only at/after the common deadline")
        round_no, options, overall_deadline = d[1], [x["key"] for x in json.loads(d[3])["options"]], d[4]
        removed = {r[0] for r in db.execute("""SELECT selected_candidate
            FROM governance_random_draws WHERE governance_decision_id=?
              AND draw_purpose='ELIMINATE_OPTION'""", (ctx["decision"],))}
        options = [x for x in options if x not in removed]
        current = db.execute("""SELECT v.project_participant_id,v.vote_value,
                CAST(v.applied_weight AS TEXT)
            FROM governance_votes v
            WHERE v.governance_decision_id=? AND v.round_no=? AND v.valid_to IS NULL
              AND v.vote_status='ACTIVE'""", (ctx["decision"], round_no)).fetchall()
        # One current row per participant is enforced by the partial unique index.
        participation = sum((Decimal(r[2]) for r in current), Decimal("0"))
        if participation < Decimal(str(quorum_weight)):
            result = json.dumps({"schema_version":1,"outcome":"NO_WINNER"})
            db.execute("""UPDATE governance_decisions
                SET status='CLOSED',closed_at=?,result=?,close_reason='QUORUM_NOT_REACHED'
                WHERE governance_decision_id=?""", (at,result,ctx["decision"]))
            db.execute("UPDATE governance_decision_rounds SET round_status='CLOSED',closed_at=? WHERE governance_decision_id=? AND round_no=? AND round_status='OPEN'",(at,ctx["decision"],round_no))
            audit(db,ctx["project"],ctx["user"],"GOVERNANCE_DECISION.CLOSE",
                  "GOVERNANCE_DECISION",ctx["decision"],at,ctx["workspace"])
            db.commit()
            return "CLOSED_NO_WINNER"
        totals = {key: Decimal("0") for key in options}
        for _, value, weight in current:
            if value in totals:
                totals[value] += Decimal(weight)
        maximum = max(totals.values()) if totals else Decimal("0")
        tied = sorted([key for key,value in totals.items() if value == maximum])
        if len(tied) == 1:
            result = json.dumps({"schema_version":1,"outcome":"WINNER","option_key":tied[0]})
            db.execute("""UPDATE governance_decisions SET status='CLOSED',closed_at=?,result=?,
                close_reason='WINNER' WHERE governance_decision_id=?""",
                (at,result,ctx["decision"]))
            db.execute("UPDATE governance_decision_rounds SET round_status='CLOSED',closed_at=? WHERE governance_decision_id=? AND round_no=? AND round_status='OPEN'",(at,ctx["decision"],round_no))
            audit(db,ctx["project"],ctx["user"],"GOVERNANCE_DECISION.CLOSE",
                  "GOVERNANCE_DECISION",ctx["decision"],at,ctx["workspace"])
            db.commit()
            return "CLOSED_WINNER"
        if draw_selection is None or draw_selection not in tied:
            raise CommandError("draw selection must be one of the tied maximum candidates")
        purpose = "TIE_WINNER" if len(options) == 2 or round_no >= MAX_ROUNDS else "ELIMINATE_OPTION"
        seed = b"test-only-seed-for-command-probe"
        commitment = hashlib.sha256(b"CLM-TEST-ONLY:" + ctx["project"] +
            ctx["decision"] + round_no.to_bytes(4,"big") + seed).digest()
        db.execute("""INSERT INTO governance_random_draws
            (governance_random_draw_id,governance_decision_id,round_no,draw_purpose,
             candidates,algorithm_id,algorithm_version,seed_commitment,revealed_seed,
             selected_candidate,drawn_at)
            VALUES(?,?,?,?,?,?,?,?,NULL,?,?)""",
            (ident(240+round_no),ctx["decision"],round_no,purpose,
             json.dumps(tied,separators=(",",":")),"TEST_INJECTED","1",
             commitment,draw_selection,at))
        if purpose == "TIE_WINNER":
            result = json.dumps({"schema_version":1,"outcome":"WINNER","option_key":draw_selection})
            db.execute("""UPDATE governance_decisions SET status='CLOSED',closed_at=?,result=?,
                close_reason='TIE_WINNER_DRAW' WHERE governance_decision_id=?""",
                (at,result,ctx["decision"]))
            db.execute("UPDATE governance_decision_rounds SET round_status='CLOSED',closed_at=? WHERE governance_decision_id=? AND round_no=? AND round_status='OPEN'",(at,ctx["decision"],round_no))
            action = "GOVERNANCE_DECISION.CLOSE_BY_DRAW"
            outcome = "CLOSED_TIE_WINNER"
        else:
            current_round = db.execute("SELECT opened_at,voting_deadline FROM governance_decision_rounds WHERE governance_decision_id=? AND round_no=?",(ctx["decision"],round_no)).fetchone()
            duration = (datetime.strptime(current_round[1], "%Y-%m-%dT%H:%M:%S.%fZ")-datetime.strptime(current_round[0], "%Y-%m-%dT%H:%M:%S.%fZ")).total_seconds()
            next_deadline = min(add_duration(at,duration),overall_deadline)
            if next_deadline <= at:
                raise CommandError("overall hard deadline reached; another round cannot open")
            db.execute("UPDATE governance_decision_rounds SET round_status='CLOSED',closed_at=? WHERE governance_decision_id=? AND round_no=? AND round_status='OPEN'",(at,ctx["decision"],round_no))
            db.execute("INSERT INTO governance_decision_rounds(governance_decision_id,round_no,opened_at,voting_deadline,closed_at,round_status) VALUES(?,?,?,?,NULL,'OPEN')",(ctx["decision"],round_no+1,at,next_deadline))
            db.execute("""UPDATE governance_decisions SET current_round_no=current_round_no+1,voting_deadline=?
                WHERE governance_decision_id=? AND status='OPEN'""", (next_deadline,ctx["decision"]))
            action = "GOVERNANCE_DECISION.NEXT_ROUND"
            outcome = "ADVANCED_ROUND"
        audit(db,ctx["project"],ctx["user"],action,
              "GOVERNANCE_DECISION",ctx["decision"],at,ctx["workspace"])
        db.commit()
        return outcome
    except Exception:
        db.rollback()
        raise


def main():
    # Open/snapshot: complete roster, immutable snapshot, zero weight for NOT_ELIGIBLE.
    db, c = seed(1)
    roster = c["participants"]
    eligibility = {roster[0][0]:"ELIGIBLE",roster[1][0]:"ELIGIBLE",roster[2][0]:"NOT_ELIGIBLE"}
    weights = {roster[0][0]:"2.0",roster[1][0]:"1.0",roster[2][0]:"9.0"}
    assign_weights(db,c,{roster[0][0]:"2.0",roster[1][0]:"1.0",roster[2][0]:"9.0"})
    open_decision(db,c,roster,eligibility,T0,T2)
    rows = db.execute("""SELECT eligibility_status,applied_weight FROM governance_electorate_entries
        WHERE governance_decision_id=? ORDER BY project_participant_id""",(c["decision"],)).fetchall()
    assert len(rows)==3 and sorted((r[0],r[1]) for r in rows)==[
        ("ELIGIBLE","1.0"),("ELIGIBLE","2.0"),("NOT_ELIGIBLE","0")]
    expect_reject("snapshot cannot be updated",
        lambda: db.execute("UPDATE governance_electorate_entries SET applied_weight='99' WHERE governance_decision_id=?",
                           (c["decision"],)))
    expect_reject("snapshot cannot be deleted",
        lambda: db.execute("DELETE FROM governance_electorate_entries WHERE governance_decision_id=?",
                           (c["decision"],)))

    # Open failure after snapshot insertion rolls back both decision and snapshot.
    db2,c2=seed(2)
    assign_weights(db2,c2,{p[0]:"1.0" for p in c2["participants"]})
    expect_reject("AuditEvent failure rolls back opening",
        open_decision,db2,c2,c2["participants"],
        {p[0]:"ELIGIBLE" for p in c2["participants"]},
        {p[0]:"1.0" for p in c2["participants"]},T0,T2,None,True)
    assert db2.execute("SELECT status FROM governance_decisions WHERE governance_decision_id=?",
                       (c2["decision"],)).fetchone()[0]=="DRAFT"
    assert db2.execute("SELECT COUNT(*) FROM governance_electorate_entries WHERE governance_decision_id=?",
                       (c2["decision"],)).fetchone()[0]==0

    # Reject incomplete/duplicate roster and zero/negative eligible weights.
    db3,c3=seed(3)
    expect_reject("incomplete eligibility map",open_decision,db3,c3,c3["participants"],
        {c3["participants"][0][0]:"ELIGIBLE"},T0,T2)
    expect_reject("eligible participant without positive weight",open_decision,db3,c3,c3["participants"],
        {p[0]:"ELIGIBLE" for p in c3["participants"]},T0,T2)

    # Vote lifecycle: eligible only, frozen weight, version chain, withdrawal, deadline.
    db4,c4=seed(4)
    p0,p1,p2=c4["participants"]
    assign_weights(db4,c4,{p0[0]:"2",p1[0]:"1",p2[0]:"9"})
    open_decision(db4,c4,c4["participants"],
        {p0[0]:"ELIGIBLE",p1[0]:"ELIGIBLE",p2[0]:"NOT_ELIGIBLE"},
        T0,T2)
    # A later effective weight change must not alter the already frozen snapshot.
    db4.execute("UPDATE voting_weight_assignments SET valid_to=? WHERE project_participant_id=? AND valid_to IS NULL",
                (T1,p0[0]))
    db4.execute("""INSERT INTO voting_weight_assignments
        (voting_weight_assignment_id,project_participant_id,weight,valid_from,valid_to,
         assigned_by_user_id,reason,created_at)
        VALUES(?,?,?,?,NULL,?,?,?)""",
        (ident(190),p0[0],"7",T1,c4["user"],"Later weight change",T1))
    db4.commit()
    assert cast_vote(db4,c4,p0[0],"A",T1)==1
    frozen = db4.execute("SELECT applied_weight FROM governance_votes WHERE governance_decision_id=? AND project_participant_id=? AND version_no=1",
                         (c4["decision"],p0[0])).fetchone()[0]
    assert frozen=="2"
    expect_reject("same timestamp vote version",cast_vote,db4,c4,p0[0],"B",T1)
    assert cast_vote(db4,c4,p0[0],"B","2026-01-02T00:00:01.000000Z")==2
    cast_vote(db4,c4,p1[0],"A","2026-01-02T00:00:02.000000Z")
    expect_reject("ineligible participant cannot vote",cast_vote,db4,c4,p2[0],"A","2026-01-02T00:00:03.000000Z")
    expect_reject("unknown option cannot vote",cast_vote,db4,c4,p1[0],"UNKNOWN","2026-01-02T00:00:03.000000Z")
    withdraw_vote(db4,c4,p0[0],"2026-01-02T00:00:04.000000Z")
    current = db4.execute("""SELECT vote_status,vote_value,version_no FROM governance_votes
        WHERE governance_decision_id=? AND project_participant_id=? AND valid_to IS NULL""",
        (c4["decision"],p0[0])).fetchone()
    assert current==("WITHDRAWN",None,3)
    expect_reject("withdrawn participant cannot withdraw again",withdraw_vote,db4,c4,p0[0],"2026-01-02T00:00:05.000000Z")
    expect_reject("vote at deadline rejected",cast_vote,db4,c4,p1[0],"A",T2)

    # Unique winner and explicit no-quorum close.
    db5,c5=seed(5,("A","B"))
    q0,q1,q2=c5["participants"]
    assign_weights(db5,c5,{q0[0]:"2",q1[0]:"1",q2[0]:"9"})
    open_decision(db5,c5,c5["participants"],{q0[0]:"ELIGIBLE",q1[0]:"ELIGIBLE",q2[0]:"NOT_ELIGIBLE"},
        T0,T2)
    cast_vote(db5,c5,q0[0],"A",T1)
    cast_vote(db5,c5,q1[0],"A","2026-01-02T00:00:01.000000Z")
    assert close_or_advance(db5,c5,T2,"2")=="CLOSED_WINNER"
    result=json.loads(db5.execute("SELECT result FROM governance_decisions WHERE governance_decision_id=?",
        (c5["decision"],)).fetchone()[0])
    assert result["outcome"]=="WINNER" and result["option_key"]=="A"

    db6,c6=seed(6,("A","B"))
    z0,z1,z2=c6["participants"]
    assign_weights(db6,c6,{z0[0]:"1"})
    open_decision(db6,c6,c6["participants"],{z0[0]:"ELIGIBLE",z1[0]:"NOT_ELIGIBLE",z2[0]:"NOT_ELIGIBLE"},
        T0,T2)
    assert close_or_advance(db6,c6,T2,"1.1")=="CLOSED_NO_WINNER"
    result=json.loads(db6.execute("SELECT result FROM governance_decisions WHERE governance_decision_id=?",
        (c6["decision"],)).fetchone()[0])
    assert result=={"schema_version":1,"outcome":"NO_WINNER"}

    # Three-way maximum tie eliminates one option and advances exactly one round;
    # same snapshot and deadline are retained; next round votes use only new round.
    db7,c7=seed(7,("A","B","C"))
    x0,x1,x2=c7["participants"]
    assign_weights(db7,c7,{x0[0]:"1",x1[0]:"1",x2[0]:"1"})
    open_decision(db7,c7,c7["participants"],{x0[0]:"ELIGIBLE",x1[0]:"ELIGIBLE",x2[0]:"ELIGIBLE"},
        T0,T2)
    cast_vote(db7,c7,x0[0],"A",T1)
    cast_vote(db7,c7,x1[0],"B","2026-01-02T00:00:01.000000Z")
    cast_vote(db7,c7,x2[0],"C","2026-01-02T00:00:02.000000Z")
    assert close_or_advance(db7,c7,T2,"1","B")=="ADVANCED_ROUND"
    state=db7.execute("""SELECT status,current_round_no,voting_deadline FROM governance_decisions
        WHERE governance_decision_id=?""",(c7["decision"],)).fetchone()
    assert state==("OPEN",2,"2026-01-05T00:00:00.000000Z")
    round_history=db7.execute("SELECT round_no,opened_at,voting_deadline,round_status FROM governance_decision_rounds WHERE governance_decision_id=? ORDER BY round_no",(c7["decision"],)).fetchall()
    assert round_history==[(1,T0,T2,"CLOSED"),(2,T2,"2026-01-05T00:00:00.000000Z","OPEN")]
    assert active_options(db7,c7["decision"])==["A","C"]
    assert db7.execute("SELECT COUNT(*) FROM governance_electorate_entries WHERE governance_decision_id=?",
        (c7["decision"],)).fetchone()[0]==3
    assert "B" not in active_options(db7,c7["decision"])
    # Round 2 has its own bounded deadline and accepts votes after round 1 closes.
    assert cast_vote(db7,c7,x0[0],"A","2026-01-03T00:00:00.000000Z")==1
    expect_reject("vote at round-2 deadline rejected",cast_vote,db7,c7,x1[0],"A","2026-01-05T00:00:00.000000Z")
    expect_reject("round history deadline immutable",lambda: db7.execute("UPDATE governance_decision_rounds SET voting_deadline=? WHERE governance_decision_id=? AND round_no=1",(T3,c7["decision"])))

    # A two-way maximum tie uses TIE_WINNER draw and closes.
    db8,c8=seed(8,("A","B"))
    y0,y1,y2=c8["participants"]
    assign_weights(db8,c8,{y0[0]:"1",y1[0]:"1",y2[0]:"9"})
    open_decision(db8,c8,c8["participants"],{y0[0]:"ELIGIBLE",y1[0]:"ELIGIBLE",y2[0]:"NOT_ELIGIBLE"},
        T0,T2)
    cast_vote(db8,c8,y0[0],"A",T1)
    cast_vote(db8,c8,y1[0],"B","2026-01-02T00:00:01.000000Z")
    assert close_or_advance(db8,c8,T2,"1","B")=="CLOSED_TIE_WINNER"
    draw=db8.execute("""SELECT draw_purpose,candidates,selected_candidate,length(seed_commitment)
        FROM governance_random_draws WHERE governance_decision_id=?""",(c8["decision"],)).fetchone()
    assert draw[0]=="TIE_WINNER" and json.loads(draw[1])==["A","B"] and draw[2]=="B" and draw[3]==32

    # Audit failure during close/advance rolls back state and draw rows.
    db9,c9=seed(9,("A","B"))
    r0,r1,r2=c9["participants"]
    assign_weights(db9,c9,{r0[0]:"1",r1[0]:"1",r2[0]:"9"})
    open_decision(db9,c9,c9["participants"],{r0[0]:"ELIGIBLE",r1[0]:"ELIGIBLE",r2[0]:"NOT_ELIGIBLE"},
        T0,T2)
    cast_vote(db9,c9,r0[0],"A",T1)
    cast_vote(db9,c9,r1[0],"B","2026-01-02T00:00:01.000000Z")
    # Force the AuditEvent FK to fail by replacing the actor id in the helper's
    # project context, then restore it after the rollback probe.
    original=c9["user"]; c9["user"]=ident(251)
    expect_reject("AuditEvent failure rolls back draw and closure",
                  close_or_advance,db9,c9,T2,"1","A")
    c9["user"]=original
    state=db9.execute("SELECT status,current_round_no FROM governance_decisions WHERE governance_decision_id=?",
                       (c9["decision"],)).fetchone()
    assert state==("OPEN",1)
    assert db9.execute("SELECT COUNT(*) FROM governance_random_draws WHERE governance_decision_id=?",
                       (c9["decision"],)).fetchone()[0]==0

    print("GOVERNANCE_DECISION_COMMAND_SMOKE=PASS")
    print("SCENARIOS=OPEN_SNAPSHOT,VOTE_VERSION,WITHDRAW,ROUND_DEADLINES,ROUND_HISTORY,NO_QUORUM,WINNER,ELIMINATION_ROUND,TIE_WINNER,AUDIT_ROLLBACK")


if __name__ == "__main__":
    main()
