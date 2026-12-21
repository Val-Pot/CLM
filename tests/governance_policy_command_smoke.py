import json
import sqlite3
from pathlib import Path

DDL = Path("db/sqlite/schema.sql").read_text(encoding="utf-8")


def new_db():
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    db.executescript(DDL)
    return db


def seed_project(db, n):
    uid = bytes([10+n])*16
    wid = bytes([30+n])*16
    pid = bytes([50+n])*16
    db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",
               (uid, "ACTIVE", "2026-01-01T00:00:00.000000Z"))
    db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
               (wid, f"Workspace {n}", "ACTIVE", "2026-01-01T00:00:00.000000Z"))
    db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
               (pid, wid, f"Project {n}", "ACTIVE", "2026-01-01T00:00:00.000000Z"))
    return uid, wid, pid


def insert_policy(db, policy_id, project_id, uid, version, status, valid_from, valid_to=None):
    db.execute("""INSERT INTO governance_policies
      (governance_policy_id,project_id,version_no,status,valid_from,valid_to,
       decision_rules,created_at,created_by_user_id,approved_by_decision_id)
      VALUES(?,?,?,?,?,?,?,?,?,NULL)""",
      (policy_id, project_id, version, status, valid_from, valid_to,
       '{"schema_version":1}', "2026-01-01T00:00:00.000000Z", uid))


def insert_decision(db, decision_id, project_id, policy_id, uid, status, outcome):
    db.execute("""INSERT INTO governance_decisions
      (governance_decision_id,project_id,governance_policy_id,decision_type,subject,
       options,current_round_no,status,opened_at,voting_deadline,overall_voting_deadline,closed_at,result,
       created_by_user_id)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
      (decision_id, project_id, policy_id, "POLICY_APPROVAL", "Approve policy v2",
       '{"schema_version":1,"options":[{"key":"APPROVE","label":"Approve"},{"key":"REJECT","label":"Reject"}]}', 1, status,
       "2026-01-02T00:00:00.000000Z", "2026-01-03T00:00:00.000000Z", "2026-01-12T00:00:00.000000Z",
       "2026-01-04T00:00:00.000000Z" if status == "CLOSED" else None,
       json.dumps({"schema_version": 1, "outcome": "WINNER", "option_key": "APPROVE" if outcome == "APPROVED" else "REJECT"}) if outcome else None, uid))


def publish_policy(db, candidate_id, decision_id, actor_id, effective_from, audit_id=None):
    """Executable SQLite command probe. MySQL locking semantics are not implied."""
    db.execute("BEGIN IMMEDIATE")
    try:
        candidate = db.execute("""SELECT project_id,version_no,status,valid_from,valid_to
          FROM governance_policies WHERE governance_policy_id=?""", (candidate_id,)).fetchone()
        if candidate is None:
            raise ValueError("candidate not found")
        project_id, version_no, status, _, candidate_to = candidate
        if status != "DRAFT":
            raise ValueError("candidate must be DRAFT")
        if not effective_from:
            raise ValueError("valid_from is required at publication")
        decision = db.execute("""SELECT project_id,governance_policy_id,status,result
          FROM governance_decisions WHERE governance_decision_id=?""", (decision_id,)).fetchone()
        if decision is None:
            raise ValueError("approval decision not found")
        decision_project, decision_policy, decision_status, result_json = decision
        if decision_project != project_id:
            raise ValueError("approval decision belongs to another Project")
        if decision_policy == candidate_id:
            raise ValueError("candidate cannot approve itself")
        if decision_status != "CLOSED":
            raise ValueError("approval decision must be CLOSED")
        result = json.loads(result_json or "{}")
        if result.get("outcome") != "WINNER" or result.get("option_key") != "APPROVE":
            raise ValueError("approval decision is not positive")
        used = db.execute("""SELECT 1 FROM governance_policies
          WHERE project_id=? AND approved_by_decision_id=?""",
          (project_id, decision_id)).fetchone()
        if used:
            raise ValueError("approval decision already consumed")
        prior = db.execute("""SELECT governance_policy_id,version_no,valid_from,valid_to
          FROM governance_policies
          WHERE project_id=? AND status='PUBLISHED'
            AND valid_from IS NOT NULL AND valid_from<=?
            AND (valid_to IS NULL OR valid_to>?)
          ORDER BY version_no DESC LIMIT 1""",
          (project_id, effective_from, effective_from)).fetchone()
        if prior is None or prior[0] != decision_policy:
            raise ValueError("approval must be under the policy effective at valid_from")
        if version_no <= prior[1]:
            raise ValueError("new policy version must be greater than effective predecessor")
        overlap = db.execute("""SELECT 1 FROM governance_policies
          WHERE project_id=? AND governance_policy_id NOT IN (?,?)
            AND status IN ('APPROVED','PUBLISHED')
            AND (? IS NULL OR valid_from<?)
            AND (valid_to IS NULL OR ?<valid_to)
          LIMIT 1""",
          (project_id, candidate_id, prior[0], candidate_to, candidate_to, effective_from)).fetchone()
        if overlap:
            raise ValueError("policy interval overlaps an approved/published version")
        if prior[3] is None:
            if effective_from <= prior[2]:
                raise ValueError("successor must start after predecessor")
            db.execute("UPDATE governance_policies SET valid_to=? WHERE governance_policy_id=?",
                       (effective_from, prior[0]))
        db.execute("""UPDATE governance_policies
          SET valid_from=?,status='APPROVED',approved_by_decision_id=?
          WHERE governance_policy_id=? AND status='DRAFT'""",
          (effective_from, decision_id, candidate_id))
        db.execute("UPDATE governance_policies SET status='PUBLISHED' WHERE governance_policy_id=?",
                   (candidate_id,))
        db.execute("""INSERT INTO audit_events
          (audit_event_id,workspace_id,project_id,actor_user_id,action_code,object_type,
           object_id,occurred_at,result)
          VALUES(?,?,?,?,?,?,?,?,?)""",
          (audit_id or bytes([220])*16,
           db.execute("SELECT workspace_id FROM projects WHERE project_id=?",
                      (project_id,)).fetchone()[0],
           project_id, actor_id, "GOVERNANCE_POLICY.PUBLISH", "GOVERNANCE_POLICY",
           candidate_id, "2026-01-05T00:00:00.000000Z", "SUCCESS"))
        db.commit()
    except Exception:
        db.rollback()
        raise


ACTIVE_DB = None

def expect_reject(label, fn):
    try:
        fn()
    except (ValueError, sqlite3.IntegrityError):
        if ACTIVE_DB is not None:
            ACTIVE_DB.rollback()
        return
    raise AssertionError(f"{label}: invalid operation was accepted")


def run():
    global ACTIVE_DB
    db = new_db()
    ACTIVE_DB = db
    uid, wid, pid = seed_project(db, 1)
    prior, candidate, decision = bytes([70])*16, bytes([71])*16, bytes([72])*16
    insert_policy(db, prior, pid, uid, 1, "PUBLISHED", "2026-01-01T00:00:00.000000Z")
    insert_policy(db, candidate, pid, uid, 2, "DRAFT", None)
    # Drafts may have no effective date; invalid statuses are rejected by the schema.
    db.execute("""INSERT INTO governance_policies
      (governance_policy_id,project_id,version_no,status,valid_from,decision_rules,
       created_at,created_by_user_id)
      VALUES(?,?,?,?,?,?,?,?)""",
      (bytes([73])*16,pid,3,"DRAFT",None,'{"schema_version":1}',
       "2026-01-01T00:00:00.000000Z",uid))
    db.commit()
    expect_reject("unknown status", lambda: db.execute("""INSERT INTO governance_policies
      (governance_policy_id,project_id,version_no,status,valid_from,decision_rules,
       created_at,created_by_user_id) VALUES(?,?,?,?,?,?,?,?)""",
      (bytes([74])*16,pid,4,"SCHEDULED",None,'{"schema_version":1}',
       "2026-01-01T00:00:00.000000Z",uid)))
    expect_reject("non-draft missing valid_from", lambda: db.execute("""INSERT INTO governance_policies
      (governance_policy_id,project_id,version_no,status,valid_from,decision_rules,
       created_at,created_by_user_id) VALUES(?,?,?,?,?,?,?,?)""",
      (bytes([75])*16,pid,5,"PUBLISHED",None,'{"schema_version":1}',
       "2026-01-01T00:00:00.000000Z",uid)))
    expect_reject("DRAFT cannot jump directly to PUBLISHED", lambda: db.execute(
        "UPDATE governance_policies SET status='PUBLISHED',valid_from=? WHERE governance_policy_id=?",
        ("2026-02-01T00:00:00.000000Z",candidate)))
    expect_reject("APPROVED requires decision reference", lambda: db.execute(
        "UPDATE governance_policies SET status='APPROVED',valid_from=? WHERE governance_policy_id=?",
        ("2026-02-01T00:00:00.000000Z",candidate)))

    db.commit()
    # OPEN and CLOSED-negative decisions cannot approve a new policy.
    open_decision, negative_decision = bytes([76])*16, bytes([77])*16
    insert_decision(db, open_decision, pid, prior, uid, "OPEN", None)
    insert_decision(db, negative_decision, pid, prior, uid, "CLOSED", "REJECTED")
    db.commit()
    expect_reject("OPEN approval decision", lambda: publish_policy(
        db,candidate,open_decision,uid,"2026-02-01T00:00:00.000000Z"))
    expect_reject("negative approval decision", lambda: publish_policy(
        db,candidate,negative_decision,uid,"2026-02-01T00:00:00.000000Z"))
    row = db.execute("SELECT status,valid_from,approved_by_decision_id FROM governance_policies WHERE governance_policy_id=?",
                     (candidate,)).fetchone()
    assert row == ("DRAFT", None, None), f"failed approval mutated candidate: {row}"

    # Positive closed decision under the previously effective policy.
    positive = bytes([78])*16
    insert_decision(db, positive, pid, prior, uid, "CLOSED", "APPROVED")
    self_approval = bytes([84])*16
    insert_decision(db, self_approval, pid, candidate, uid, "CLOSED", "APPROVED")
    db.commit()
    expect_reject("self approval", lambda: publish_policy(
        db,candidate,self_approval,uid,"2026-02-01T00:00:00.000000Z"))
    # Audit insert failure must roll back policy publication and predecessor closure.
    expect_reject("audit failure rollback", lambda: publish_policy(
        db,candidate,positive,bytes([250])*16,"2026-02-01T00:00:00.000000Z"))
    assert db.execute("SELECT status FROM governance_policies WHERE governance_policy_id=?",
                      (candidate,)).fetchone()[0] == "DRAFT"
    assert db.execute("SELECT valid_to FROM governance_policies WHERE governance_policy_id=?",
                      (prior,)).fetchone()[0] is None

    publish_policy(db,candidate,positive,uid,"2026-02-01T00:00:00.000000Z",
                   audit_id=bytes([79])*16)
    assert db.execute("SELECT status,approved_by_decision_id FROM governance_policies WHERE governance_policy_id=?",
                      (candidate,)).fetchone() == ("PUBLISHED", positive)
    assert db.execute("SELECT valid_to FROM governance_policies WHERE governance_policy_id=?",
                      (prior,)).fetchone()[0] == "2026-02-01T00:00:00.000000Z"
    assert db.execute("SELECT COUNT(*) FROM audit_events WHERE object_id=? AND action_code='GOVERNANCE_POLICY.PUBLISH'",
                      (candidate,)).fetchone()[0] == 1

    # Approved/published content is immutable; only one predecessor interval closure is allowed.
    expect_reject("published rules immutable", lambda: db.execute(
        "UPDATE governance_policies SET decision_rules=? WHERE governance_policy_id=?",
        ('{"schema_version":2}', candidate)))
    expect_reject("published row cannot be deleted", lambda: db.execute(
        "DELETE FROM governance_policies WHERE governance_policy_id=?", (candidate,)))
    expect_reject("approval decision unique per Project", lambda: db.execute(
        "UPDATE governance_policies SET approved_by_decision_id=? WHERE governance_policy_id=?",
        (positive, bytes([73])*16)))

    db.commit()
    # Same-project overlap guard and cross-project isolation.
    other_uid, other_wid, other_pid = seed_project(db, 2)
    other_prior, other_candidate, other_decision = bytes([80])*16, bytes([81])*16, bytes([82])*16
    insert_policy(db, other_prior, other_pid, other_uid, 1, "PUBLISHED", "2026-01-01T00:00:00.000000Z")
    insert_policy(db, other_candidate, other_pid, other_uid, 2, "DRAFT", None)
    insert_decision(db, other_decision, other_pid, other_prior, other_uid, "CLOSED", "APPROVED")
    db.commit()
    # Effective predecessor is project-scoped; another Project's approval cannot be substituted.
    expect_reject("cross-project approval", lambda: publish_policy(
        db,other_candidate,positive,other_uid,"2026-02-01T00:00:00.000000Z"))

    db.commit()
    # Half-open adjacency and future valid_from are accepted as one scheduled publication.
    publish_policy(db,other_candidate,other_decision,other_uid,"2027-01-01T00:00:00.000000Z",
                   audit_id=bytes([83])*16)
    assert db.execute("SELECT valid_from,status FROM governance_policies WHERE governance_policy_id=?",
                      (other_candidate,)).fetchone() == ("2027-01-01T00:00:00.000000Z","PUBLISHED")
    assert db.execute("SELECT valid_to FROM governance_policies WHERE governance_policy_id=?",
                      (other_prior,)).fetchone()[0] == "2027-01-01T00:00:00.000000Z"

    # A pre-existing future published interval blocks an overlapping publication.
    overlap_uid, overlap_wid, overlap_pid = seed_project(db, 3)
    overlap_prior, overlap_candidate = bytes([90])*16, bytes([91])*16
    overlap_future, overlap_decision = bytes([92])*16, bytes([93])*16
    insert_policy(db, overlap_prior, overlap_pid, overlap_uid, 1, "PUBLISHED",
                  "2026-01-01T00:00:00.000000Z")
    insert_policy(db, overlap_candidate, overlap_pid, overlap_uid, 2, "DRAFT", None)
    insert_policy(db, overlap_future, overlap_pid, overlap_uid, 3, "PUBLISHED",
                  "2026-03-01T00:00:00.000000Z", "2026-04-01T00:00:00.000000Z")
    insert_decision(db, overlap_decision, overlap_pid, overlap_prior, overlap_uid,
                    "CLOSED", "APPROVED")
    db.commit()
    expect_reject("overlapping future published interval", lambda: publish_policy(
        db,overlap_candidate,overlap_decision,overlap_uid,"2026-02-01T00:00:00.000000Z"))
    assert db.execute("SELECT status FROM governance_policies WHERE governance_policy_id=?",
                      (overlap_candidate,)).fetchone()[0] == "DRAFT"

    # A closed positive decision under a policy that is not effective at valid_from is invalid.
    wrong_lineage_decision = bytes([94])*16
    insert_decision(db, wrong_lineage_decision, overlap_pid, overlap_future, overlap_uid,
                    "CLOSED", "APPROVED")
    db.commit()
    expect_reject("approval must use effective predecessor", lambda: publish_policy(
        db,overlap_candidate,wrong_lineage_decision,overlap_uid,"2026-02-01T00:00:00.000000Z"))
    db.close()
    print("GOVERNANCE_POLICY_COMMAND_SMOKE=PASS")
    print("CASES=STATUS_CATALOG,DRAFT_NULL_VALID_FROM,STATUS_TRANSITION_GUARDS,APPROVAL_POSITIVE_CLOSED,APPROVAL_OPEN_REJECTED,APPROVAL_NEGATIVE_REJECTED,PROJECT_SCOPE,PREVIOUS_POLICY_LINEAGE,APPROVAL_DECISION_SINGLE_USE,SELF_APPROVAL,FUTURE_PUBLICATION,HALF_OPEN_ADJACENCY,OVERLAP_REJECTION,PREVIOUS_POLICY_LINEAGE,ATOMIC_PREDECESSOR_CLOSURE,AUDIT_ROLLBACK,APPROVED_PUBLISHED_IMMUTABILITY,TERMINAL_DELETE")


if __name__ == "__main__":
    run()
