"""OIDC-authenticated SQLite MCP server pilot for independent freelancer projects."""
from __future__ import annotations
import argparse
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import secrets
import sqlite3
import time
import uuid
from mcp.server import MCPServer
from tools.command_layer.core import AuthorizationFacts, LockBackend
from tools.command_layer.contribution_input_application import CREATE_OWN
from tools.command_layer.contract_lifecycle_application import build_contract_lifecycle_application
from tools.command_layer.pilot_guard import PILOT_COMMANDS
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWork, SQLiteUnitOfWorkFactory
from tools.mcp_server.oidc_auth import OIDCConfig, OIDCJWTAccessTokenVerifier
from tools.mcp_server.pilot_application import build_pilot_mcp_application
from tools.mcp_server.project_registration import SQLiteSelfServiceProjectRegistration
from tools.mcp_server.sqlite_identity import SQLiteCLMIdentityResolver, SQLiteIdentityMappingRepository

ROOT = Path(__file__).resolve().parents[2]
CONTRIBUTOR_COMMANDS = frozenset({"work_log.record", "agreement.version.confirm", "settlement.confirm"})
READ_QUERIES = frozenset({"contract.agreement.summary", "contract.work.list", "contract.compensation.summary", "contract.settlements.list"})
logger = logging.getLogger("clm.server_pilot")

def uuid7_bytes() -> bytes:
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    a, b = secrets.randbits(12), secrets.randbits(62)
    return ((ms << 80) | (0x7 << 76) | (a << 64) | (0b10 << 62) | b).to_bytes(16, "big")

def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")

class _ClosingSQLiteUnitOfWork(SQLiteUnitOfWork):
    def __init__(self, connection):
        super().__init__(connection)
        self._connection_to_close = connection
    def __exit__(self, exc_type, exc, traceback):
        try:
            return super().__exit__(exc_type, exc, traceback)
        finally:
            self._connection_to_close.close()

class _ClosingUnitOfWorkFactory(SQLiteUnitOfWorkFactory):
    def __init__(self, path: Path):
        self.path = path
    def begin(self):
        connection = sqlite3.connect(self.path, timeout=30)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=30000")
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=FULL")
        return _ClosingSQLiteUnitOfWork(connection)

class _SQLiteWriteLockBackend(LockBackend):
    """SQLite BEGIN IMMEDIATE serializes writers; no row-lock semantics are claimed."""
    def lock_project_anchor(self, project_id):
        return None
    def lock_resource(self, resource_type, resource_id):
        return None

class ServerPilotAuthorization:
    """Active membership and exact Project scope plus bounded command permissions."""
    founder_permissions: frozenset[str] = frozenset()
    contributor_permissions = frozenset(CONTRIBUTOR_COMMANDS | {CREATE_OWN})
    def __init__(self, path: Path):
        self.path = path
    def _membership(self, user_id, project_id):
        with sqlite3.connect(self.path, timeout=5) as db:
            return db.execute(
                """SELECT pp.project_participant_id,u.status,p.status,pr.code
                     FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                     JOIN projects p ON p.project_id=pp.project_id
                     JOIN project_role_assignments pra ON pra.project_participant_id=pp.project_participant_id
                     JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                    WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'
                      AND pp.left_at IS NULL AND pra.valid_from<=?
                      AND (pra.valid_to IS NULL OR pra.valid_to>?)
                    ORDER BY pra.valid_from DESC LIMIT 1""",
                (user_id, project_id, utc_now(), utc_now()),
            ).fetchone()
    def __call__(self, uow, actor, project_id, permission_code):
        row = self._membership(actor.actor_user_id, project_id)
        if row is None:
            missing_participant_id = uuid.UUID("00000000-0000-7000-8000-000000000000").bytes
            return AuthorizationFacts(False, False, missing_participant_id, actor.actor_user_id, project_id, False, project_id, permission_code)
        participant_id, user_status, project_status, role = row
        allowed = user_status == "ACTIVE" and project_status == "ACTIVE" and (
            (role == "FOUNDER" and permission_code in self.founder_permissions)
            or (role == "CONTRIBUTOR" and permission_code in self.contributor_permissions)
        )
        return AuthorizationFacts(user_status == "ACTIVE", True, participant_id, actor.actor_user_id,
                                  project_id, allowed, project_id, permission_code)

def query_access(path: Path, actor, project_id: bytes, permission: str):
    with sqlite3.connect(path, timeout=5) as db:
        row = db.execute(
            """SELECT u.status,pp.status,pp.user_id,pp.project_id,pr.code,p.status
                 FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                 JOIN projects p ON p.project_id=pp.project_id
                 JOIN project_role_assignments pra ON pra.project_participant_id=pp.project_participant_id
                 JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'
                  AND pp.left_at IS NULL AND pra.valid_from<=?
                  AND (pra.valid_to IS NULL OR pra.valid_to>?) LIMIT 1""",
            (actor.actor_user_id, project_id, utc_now(), utc_now()),
        ).fetchone()
    if row is None:
        return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
    user_status, participant_status, user_id, pid, role, project_status = row
    allowed = user_status == "ACTIVE" and participant_status == "ACTIVE" and project_status == "ACTIVE" and permission in READ_QUERIES and role in {"FOUNDER", "CONTRIBUTOR"}
    return QueryAccessFacts(user_status == "ACTIVE", participant_status == "ACTIVE", user_id, pid, allowed)

def initialize_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite existing database: {path}")
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        now = utc_now()
        db.executemany("INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
                       [(uuid7_bytes(), "FOUNDER", "Founder"), (uuid7_bytes(), "CONTRIBUTOR", "Contributor")])
        db.execute("INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
                   (uuid7_bytes(), "CLM_WORK", "CLM work"))
        db.commit()
        db.execute("PRAGMA journal_mode=WAL")
    except Exception:
        db.rollback()
        db.close()
        path.unlink(missing_ok=True)
        raise
    finally:
        try: db.close()
        except Exception: pass

class HealthASGI:
    def __init__(self, app, path: Path):
        self.app, self.path = app, path
    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") == "/healthz":
            status = 200
            try:
                with sqlite3.connect(self.path, timeout=2) as db:
                    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        status = 503
            except sqlite3.Error:
                status = 503
            body = b'{"status":"ok"}' if status == 200 else b'{"status":"unavailable"}'
            await send({"type":"http.response.start","status":status,"headers":[(b"content-type",b"application/json"),(b"content-length",str(len(body)).encode()),(b"cache-control",b"no-store")]})
            await send({"type":"http.response.body","body":body})
            return
        await self.app(scope, receive, send)

def build_server_pilot_app(database_path: Path, journal_path: Path):
    if not database_path.is_file():
        raise FileNotFoundError(f"Database not found: {database_path}; run --init first.")
    if os.environ.get("CLM_PILOT_LOCAL_AUTH") == "1":
        raise RuntimeError("Local Pilot Auth is forbidden in the server-hosted composition")
    verifier = OIDCJWTAccessTokenVerifier(OIDCConfig.from_env())
    reader = SQLiteReadOnlySessionFactory(database_path)
    uow = _ClosingUnitOfWorkFactory(database_path)
    lock_factory = lambda _uow: _SQLiteWriteLockBackend()
    acl = ServerPilotAuthorization(database_path)
    probe = build_contract_lifecycle_application(
        unit_of_work_factory=uow, read_only_session_factory=reader,
        authorization_resolver=acl, lock_backend_factory=lock_factory,
        audit_event_id_factory=uuid7_bytes, id_factory=uuid7_bytes, clock=utc_now,
    )
    acl.founder_permissions = frozenset(probe.command_registry.definitions[name].permission_code for name in PILOT_COMMANDS)
    shared = {"unit_of_work_factory":uow,"read_only_session_factory":reader,
              "authorization_resolver":acl,"lock_backend_factory":lock_factory,"clock":utc_now}
    economic = {**shared,"audit_event_id_factory":uuid7_bytes,"id_factory":uuid7_bytes}
    inputs = {**shared,"query_access_resolver":lambda actor,pid,permission:query_access(database_path,actor,pid,permission),
              "audit_event_id_factory":uuid7_bytes,"id_factory":uuid7_bytes}
    registration = SQLiteSelfServiceProjectRegistration(\n        connection_factory=lambda:sqlite3.connect(database_path,timeout=30),\n        initial_project_status="ACTIVE",\n    )
    app = build_pilot_mcp_application(
        journal_path=journal_path,economic_application_kwargs=economic,
        contribution_input_application_kwargs=inputs,token_verifier=verifier,
        identity_resolver=SQLiteCLMIdentityResolver(SQLiteIdentityMappingRepository(reader)),
        project_registration_service=registration,registration_scope="clm:register",
    )
    return HealthASGI(app,database_path)

def main(argv=None):
    parser=argparse.ArgumentParser(description="CLM OIDC SQLite MCP server pilot")
    parser.add_argument("--database",default=os.environ.get("CLM_DATABASE_PATH","/data/clm.sqlite"))
    parser.add_argument("--journal",default=os.environ.get("CLM_JOURNAL_PATH","/data/command-journal.sqlite"))
    parser.add_argument("--init",action="store_true")
    parser.add_argument("--host",default=os.environ.get("CLM_BIND_HOST","0.0.0.0"))
    parser.add_argument("--port",type=int,default=int(os.environ.get("CLM_MCP_PORT","8765")))
    args=parser.parse_args(argv)
    db_path,journal=Path(args.database),Path(args.journal)
    if args.init:
        initialize_database(db_path)
        print(f"Initialized SQLite database: {db_path}")
        return
    if not db_path.is_file():
        parser.error("database is missing; initialize it explicitly with --init")
    if args.host not in {"0.0.0.0","127.0.0.1"}:
        parser.error("host must be 0.0.0.0 (container) or 127.0.0.1")
    import uvicorn
    uvicorn.run(build_server_pilot_app(db_path,journal),host=args.host,port=args.port,
                log_level="info",access_log=False,proxy_headers=False)

if __name__ == "__main__":
    main()
