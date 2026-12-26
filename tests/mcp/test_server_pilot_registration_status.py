from __future__ import annotations
import sqlite3, tempfile, unittest, uuid, secrets, time
from pathlib import Path
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.project_registration import SQLiteSelfServiceProjectRegistration
from tools.mcp_server.server_pilot import initialize_database
def uuid7_text():
    ms=int(time.time()*1000)&((1<<48)-1)
    return str(uuid.UUID(int=(ms<<80)|(0x7<<76)|(secrets.randbits(12)<<64)|(0b10<<62)|secrets.randbits(62)))
class InitialServerProjectStatusTests(unittest.TestCase):
    def test_server_can_bootstrap_active_projects_without_changing_default_registration(self):
        temp=tempfile.TemporaryDirectory(); path=Path(temp.name)/"db.sqlite"
        try:
            initialize_database(path)
            principal=VerifiedPrincipal(VerifiedExternalIdentity("https://id.example","subject-1"),frozenset({"clm:register"}))
            active=SQLiteSelfServiceProjectRegistration(connection_factory=lambda:sqlite3.connect(path),initial_project_status="ACTIVE")
            created=active.create_project(principal=principal,idempotency_key=uuid7_text(),project_name="Active")
            self.assertEqual(created["project_status"],"ACTIVE")
            with sqlite3.connect(path) as db:
                row=db.execute("SELECT status FROM projects WHERE project_id=?",(created["project_id"],)).fetchone()
                transition=db.execute("SELECT to_status FROM project_status_transitions WHERE project_id=?",(created["project_id"],)).fetchone()
            self.assertEqual(row[0],"ACTIVE"); self.assertEqual(transition[0],"ACTIVE")
        finally: temp.cleanup()
if __name__=="__main__": unittest.main()
