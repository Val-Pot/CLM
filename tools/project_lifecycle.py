"""Transactional Project lifecycle command used by SQLite semantic tests."""
from __future__ import annotations
import sqlite3
import uuid

ALLOWED = {
 None: {"DRAFT"},
 "DRAFT": {"FORMING","ACTIVE","CANCELLED"},
 "FORMING": {"ACTIVE","PAUSED","CANCELLED"},
 "ACTIVE": {"PAUSED","COMPLETED","CANCELLED"},
 "PAUSED": {"ACTIVE","COMPLETED","CANCELLED"},
 "COMPLETED": {"ARCHIVED"},
 "CANCELLED": {"ARCHIVED"},
 "ARCHIVED": {"COMPLETED","CANCELLED"},
}
class LifecycleError(ValueError): pass

def transition_project_status(conn: sqlite3.Connection, *, project_id: bytes,
 expected_from_status: str|None, to_status: str, actor_user_id: bytes,
 changed_at: str, reason: str, transition_request_id: str|None=None,
 project_decision_id: bytes|None=None, governance_decision_id: bytes|None=None,
 authorized: bool=False, archive_authorized: bool=False,
 restore_authorized: bool=False) -> bytes:
 if not reason or not reason.strip(): raise LifecycleError("transition reason is mandatory")
 if to_status not in ALLOWED.get(expected_from_status,set()):
  raise LifecycleError(f"transition {expected_from_status!r} -> {to_status!r} is not allowed")
 if to_status in {"COMPLETED","CANCELLED"} and not (authorized and (project_decision_id is not None or governance_decision_id is not None)):
  raise LifecycleError("COMPLETED/CANCELLED requires authority and a decision basis")
 if to_status=="ARCHIVED" and not archive_authorized: raise LifecycleError("project.archive authority is required")
 if expected_from_status=="ARCHIVED" and not restore_authorized: raise LifecycleError("project.restore authority is required")
 if project_decision_id is not None and governance_decision_id is not None: raise LifecycleError("only one decision basis may be supplied")
 conn.execute("BEGIN IMMEDIATE")
 try:
  if transition_request_id is not None:
   prior=conn.execute("""SELECT project_status_transition_id,from_status,to_status,changed_by_user_id,reason,project_decision_id,governance_decision_id FROM project_status_transitions WHERE project_id=? AND transition_request_id=?""",(project_id,transition_request_id)).fetchone()
   if prior:
    if tuple(prior[1:])!=(expected_from_status,to_status,actor_user_id,reason,project_decision_id,governance_decision_id):
     raise LifecycleError("idempotency key was already used with a different payload")
    conn.commit(); return prior[0]
  current=conn.execute("SELECT status FROM projects WHERE project_id=?",(project_id,)).fetchone()
  if current is None: raise LifecycleError("project not found")
  initial_creation = expected_from_status is None and to_status=="DRAFT" and current[0]=="DRAFT"
  if not initial_creation and current[0]!=expected_from_status: raise LifecycleError("stale expected_from_status")
  row_id=uuid.uuid4().bytes
  if not initial_creation:
   cur=conn.execute("UPDATE projects SET status=? WHERE project_id=? AND status=?",(to_status,project_id,expected_from_status))
   if cur.rowcount!=1: raise LifecycleError("stale expected_from_status")
  conn.execute("""INSERT INTO project_status_transitions(project_status_transition_id,project_id,from_status,to_status,changed_by_user_id,changed_at,reason,project_decision_id,governance_decision_id,transition_request_id) VALUES(?,?,?,?,?,?,?,?,?,?)""",
   (row_id,project_id,expected_from_status,to_status,actor_user_id,changed_at,reason,project_decision_id,governance_decision_id,transition_request_id))
  conn.commit(); return row_id
 except Exception:
  conn.rollback(); raise
