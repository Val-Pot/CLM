"""SQLite CI contract tests for the domain AuthorizationRepository adapter."""
import sqlite3, tempfile, unittest
from pathlib import Path
from tools.command_layer.core import CommandError
from tools.command_layer.sqlite_adapters import SQLiteUnitOfWork, SQLiteReadOnlySession
from tools.command_layer.sqlite_authorization_repository import SQLiteAuthorizationRepository, SQLiteDelegationRepository
from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
ROOT=Path(__file__).resolve().parents[1]
DDL=(ROOT/"db/sqlite/schema.sql").read_text(encoding="utf-8")
NOW="2026-12-20T09:00:00.000000Z"
START="2026-12-01T00:00:00.000000Z"
def uid(n):
    raw=bytearray(n.to_bytes(16,"big")); raw[6]=(raw[6]&15)|112; raw[8]=(raw[8]&63)|128
    return bytes(raw)
class SQLiteAuthorizationRepositoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.path=Path(self.temp.name)/"acl.sqlite"
        self.db=sqlite3.connect(self.path); self.db.execute("PRAGMA foreign_keys=ON"); self.db.executescript(DDL)
        self.workspace,self.project,self.user,self.participant,self.role,self.assignment=[uid(i) for i in range(1,7)]
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",(self.user,"ACTIVE",NOW))
        self.db.execute("INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",(self.workspace,"ACL","ACTIVE",NOW))
        self.db.execute("INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",(self.project,self.workspace,"ACL","ACTIVE",NOW))
        self.db.execute("INSERT INTO project_participants(project_participant_id,project_id,user_id,status,joined_at) VALUES(?,?,?,?,?)",(self.participant,self.project,self.user,"ACTIVE",NOW))
        self.db.execute("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",(self.role,"CONTRIBUTOR","Contributor"))
        self.db.execute("""INSERT INTO project_role_assignments(role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
                           VALUES(?,?,?,?,?,?)""",(self.assignment,self.participant,self.role,START,None,self.user))
        self.db.commit()
    def tearDown(self):
        self.db.close(); self.temp.cleanup()
    def test_write_bundle_resolves_only_approved_grant(self):
        with SQLiteUnitOfWork(self.db) as uow:
            repo=SQLiteDomainRepositoryBundleFactory().for_write(uow).authorization
            self.assertIsInstance(repo,SQLiteAuthorizationRepository)
            self.assertIsNotNone(repo.resolve_command_facts(self.user,self.project,"evidence.view",now=NOW))
            self.assertIsNone(repo.resolve_command_facts(self.user,self.project,"project.view",now=NOW))
            self.assertIsNone(repo.resolve_query_facts(self.user,self.project,"project.view",now=NOW))
    def test_expired_assignment_is_denied(self):
        self.db.execute("UPDATE project_role_assignments SET valid_to=? WHERE role_assignment_id=?",(NOW,self.assignment)); self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            self.assertIsNone(SQLiteAuthorizationRepository(uow).resolve_command_facts(self.user,self.project,"evidence.view",now=NOW))
    def test_read_bundle_resolves_query_facts_read_only(self):
        with SQLiteReadOnlySession.open(self.path) as session:
            repo=SQLiteDomainRepositoryBundleFactory().for_read(session).authorization
            self.assertIsInstance(repo,SQLiteAuthorizationRepository)
            self.assertIsNotNone(repo.resolve_query_facts(self.user,self.project,"evidence.view",now=NOW))
    def test_delegation_fails_closed_without_approved_source_grant(self):
        delegate,delegation=uid(7),uid(8)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",(delegate,"ACTIVE",NOW))
        self.db.execute("INSERT INTO permissions(permission_id,code,description,scope_type) VALUES(?,?,?,?)",(uid(9),"contribution_input.create_for_other","test","PROJECT"))
        self.db.execute("""INSERT INTO delegations(delegation_id,project_id,delegator_participant_id,delegate_user_id,permission_code,object_type,object_id,valid_from,valid_to,status,created_at,revoked_at,reason,created_by_user_id)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(delegation,self.project,self.participant,delegate,"contribution_input.create_for_other",None,None,START,"2027-01-01T00:00:00.000000Z","ACTIVE",NOW,None,"test",self.user))
        self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            with self.assertRaises(CommandError) as denied:
                SQLiteAuthorizationRepository(uow).resolve_delegation(delegate,self.project,"contribution_input.create_for_other",delegation,self.participant,None,None,now=NOW)
            self.assertEqual(denied.exception.code,"FORBIDDEN")
    def test_write_bundle_exposes_transaction_bound_delegation_repository(self):
        delegate,delegation=uid(7),uid(8)
        self.db.execute("INSERT INTO users(user_id,status,created_at) VALUES(?,?,?)",(delegate,"ACTIVE",NOW))
        self.db.execute("INSERT INTO permissions(permission_id,code,description,scope_type) VALUES(?,?,?,?)",(uid(9),"contribution_input.create_for_other","test","PROJECT"))
        self.db.execute("""INSERT INTO delegations(delegation_id,project_id,delegator_participant_id,delegate_user_id,permission_code,object_type,object_id,valid_from,valid_to,status,created_at,revoked_at,reason,created_by_user_id)
                           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",(delegation,self.project,self.participant,delegate,"contribution_input.create_for_other",None,None,START,"2027-01-01T00:00:00.000000Z","ACTIVE",NOW,None,"test",self.user))
        self.db.commit()
        with SQLiteUnitOfWork(self.db) as uow:
            bundle=SQLiteDomainRepositoryBundleFactory().for_write(uow)
            self.assertIsInstance(bundle.delegations,SQLiteDelegationRepository)
            row=bundle.delegations.get_delegation_use_facts(delegation)
            self.assertEqual(row[0],delegation)
            self.assertEqual(row[3],delegate)
            self.assertEqual(row[12],self.user)
            self.assertTrue(uow.active)

if __name__=="__main__": unittest.main()
