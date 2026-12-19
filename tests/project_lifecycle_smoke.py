import sqlite3, unittest
from pathlib import Path
from tools.project_lifecycle import LifecycleError, transition_project_status
DDL=Path("db/sqlite/schema.sql").read_text(encoding="utf-8")
TS="2026-01-01T00:00:00.000000Z"
class LifecycleTests(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(":memory:"); self.db.execute("PRAGMA foreign_keys=ON"); self.db.executescript(DDL)
  self.u=bytes([1])*16; self.w=bytes([2])*16; self.p=bytes([3])*16
  self.db.execute("INSERT INTO users VALUES(?,?,?)",(self.u,"ACTIVE",TS))
  self.db.execute("INSERT INTO workspaces VALUES(?,?,?,?)",(self.w,"W","ACTIVE",TS))
  self.db.execute("INSERT INTO projects VALUES(?,?,?,?,?,?)",(self.p,self.w,"P",None,"DRAFT",TS))
 def tearDown(self): self.db.close()
 def cmd(self,a,b,**kw):
  return transition_project_status(self.db,project_id=self.p,expected_from_status=a,to_status=b,actor_user_id=self.u,changed_at=TS,reason=kw.pop("reason","test"),**kw)
 def test_initial_and_regular_flow(self):
  self.cmd(None,"DRAFT")
  for a,b in [("DRAFT","FORMING"),("FORMING","ACTIVE"),("ACTIVE","PAUSED"),("PAUSED","ACTIVE")]: self.cmd(a,b)
  self.assertEqual(self.db.execute("SELECT COUNT(*) FROM project_status_transitions").fetchone()[0],5)
 def test_terminal_requires_authority_and_basis(self):
  self.cmd(None,"DRAFT"); self.cmd("DRAFT","ACTIVE")
  with self.assertRaises(LifecycleError): self.cmd("ACTIVE","COMPLETED")
  self.cmd("ACTIVE","COMPLETED",authorized=True,project_decision_id=bytes([9])*16)
 def test_cancel_and_no_reactivation(self):
  self.cmd(None,"DRAFT"); self.cmd("DRAFT","ACTIVE")
  self.cmd("ACTIVE","CANCELLED",authorized=True,governance_decision_id=bytes([8])*16)
  with self.assertRaises(LifecycleError): self.cmd("CANCELLED","ACTIVE",authorized=True)
 def test_stale_status(self):
  self.cmd(None,"DRAFT")
  with self.assertRaises(LifecycleError): self.cmd("FORMING","ACTIVE")
  self.assertEqual(self.db.execute("SELECT COUNT(*) FROM project_status_transitions").fetchone()[0],1)
 def test_idempotency_and_payload_conflict(self):
  x=self.cmd(None,"DRAFT",transition_request_id="r1"); y=self.cmd(None,"DRAFT",transition_request_id="r1")
  self.assertEqual(x,y)
  with self.assertRaises(LifecycleError): self.cmd(None,"DRAFT",transition_request_id="r1",reason="other")
 def test_archive_restore_preserves_history(self):
  self.cmd(None,"DRAFT"); self.cmd("DRAFT","ACTIVE"); self.cmd("ACTIVE","COMPLETED",authorized=True,project_decision_id=bytes([9])*16)
  self.cmd("COMPLETED","ARCHIVED",archive_authorized=True); self.cmd("ARCHIVED","COMPLETED",restore_authorized=True)
  rows=self.db.execute("SELECT from_status,to_status FROM project_status_transitions ORDER BY rowid").fetchall()
  self.assertEqual(rows[-2:],[("COMPLETED","ARCHIVED"),("ARCHIVED","COMPLETED")]); self.assertEqual(len(rows),5)
 def test_history_is_immutable(self):
  x=self.cmd(None,"DRAFT")
  with self.assertRaises(sqlite3.IntegrityError): self.db.execute("UPDATE project_status_transitions SET reason='x' WHERE project_status_transition_id=?",(x,))
  with self.assertRaises(sqlite3.IntegrityError): self.db.execute("DELETE FROM project_status_transitions WHERE project_status_transition_id=?",(x,))
 def test_failed_history_insert_rolls_back_status(self):
  self.cmd(None,"DRAFT")
  self.db.execute("CREATE TRIGGER fail_history BEFORE INSERT ON project_status_transitions BEGIN SELECT RAISE(ABORT,'forced'); END")
  with self.assertRaises(sqlite3.IntegrityError): self.cmd("DRAFT","FORMING")
  self.assertEqual(self.db.execute("SELECT status FROM projects WHERE project_id=?",(self.p,)).fetchone()[0],"DRAFT")
if __name__=="__main__": unittest.main(verbosity=2)
