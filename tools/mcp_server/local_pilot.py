"""Local-only MCP agent pilot composition and SQLite bootstrap.

This is a deliberately isolated test harness. It reuses the real protected
Command Layer and MCP business-tool catalogue; only identity verification and
the pilot authorization profile are local test adapters. Never deploy it.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import sqlite3
import time
import uuid

from tools.command_layer.core import (
    ActorContext, AuthorizationFacts, CommandError, LockBackend,
)
from tools.command_layer.contribution_input_application import CREATE_OWN
from tools.command_layer.pilot_guard import PILOT_COMMANDS, build_pilot_application, build_pilot_input_application
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.sqlite_adapters import (
    SQLiteReadOnlySessionFactory, SQLiteUnitOfWork, SQLiteUnitOfWorkFactory,
)
from tools.mcp_server.local_pilot_auth import LocalPilotTokenVerifier, ISSUER
from tools.mcp_server.pilot_application import build_pilot_mcp_application
from tools.mcp_server.sqlite_identity import SQLiteCLMIdentityResolver, SQLiteIdentityMappingRepository


ROOT = Path(__file__).resolve().parents[2]
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
CONTRIBUTOR_COMMANDS = frozenset({
    "work_log.record", "agreement.version.confirm", "settlement.confirm",
})
READ_QUERIES = frozenset({
    "contract.agreement.summary", "contract.work.list",
    "contract.compensation.summary", "contract.settlements.list",
})


def uuid7_bytes() -> bytes:
    """Generate an RFC 9562 UUIDv7 byte sequence (Python 3.10+ compatible)."""
    milliseconds = int(time.time() * 1000) & ((1 << 48) - 1)
    rand_a = secrets.randbits(12)
    rand_b = secrets.randbits(62)
    value = (milliseconds << 80) | (0x7 << 76) | (rand_a << 64) | (0b10 << 62) | rand_b
    return value.to_bytes(16, "big")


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
    def __init__(self, database_path: Path):
        self.database_path = database_path

    def begin(self):
        connection = sqlite3.connect(self.database_path, timeout=30)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=30000")
        return _ClosingSQLiteUnitOfWork(connection)


class _SQLitePilotLockBackend(LockBackend):
    """SQLite BEGIN IMMEDIATE serializes writes; this is not a MySQL lock proof."""
    def lock_project_anchor(self, project_id):
        return None
    def lock_resource(self, resource_type, resource_id):
        return None


class LocalPilotAuthorization:
    """Explicit two-role local test ACL; reads role only from persisted SQLite rows."""
    def __init__(self, database_path: Path):
        self.database_path = database_path

    def _role(self, actor_id: bytes, project_id: bytes):
        with sqlite3.connect(self.database_path) as db:
            row = db.execute(
                """SELECT pp.project_participant_id,u.status,p.status,pr.code
                     FROM project_participants pp
                     JOIN users u ON u.user_id=pp.user_id
                     JOIN projects p ON p.project_id=pp.project_id
                     JOIN project_role_assignments pra ON pra.project_participant_id=pp.project_participant_id
                     JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                    WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'
                      AND pp.left_at IS NULL AND pra.valid_from<=?
                      AND (pra.valid_to IS NULL OR pra.valid_to>?)
                    ORDER BY pra.valid_from DESC LIMIT 1""",
                (actor_id, project_id, utc_now(), utc_now()),
            ).fetchone()
        return row

    def __call__(self, uow, actor, project_id, permission_code):
        row = self._role(actor.actor_user_id, project_id)
        if row is None:
            return AuthorizationFacts(False, False, bytes(16), actor.actor_user_id,
                                      project_id, False, project_id, permission_code)
        participant_id, user_status, project_status, role_code = row
        allowed = False
        if user_status == "ACTIVE" and project_status == "ACTIVE":
            if role_code == "FOUNDER":
                allowed = permission_code in self.founder_permissions
            elif role_code == "CONTRIBUTOR":
                allowed = permission_code in self.contributor_permissions
        return AuthorizationFacts(
            user_active=user_status == "ACTIVE",
            participant_active=True,
            participant_id=participant_id,
            participant_user_id=actor.actor_user_id,
            participant_project_id=project_id,
            direct_grant_valid=allowed,
            grant_project_id=project_id,
            grant_permission_code=permission_code,
        )

    founder_permissions: frozenset[str] = frozenset()
    contributor_permissions = frozenset(CONTRIBUTOR_COMMANDS | {CREATE_OWN})


def initialize_pilot_database(database_path: Path) -> dict[str, str]:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    if database_path.exists():
        raise FileExistsError(
            f"{database_path} already exists. Refusing to overwrite pilot data; "
            "choose another path or move the existing database yourself."
        )
    connection = sqlite3.connect(database_path)
    try:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript((ROOT / "db/sqlite/schema.sql").read_text(encoding="utf-8"))
        founder, contributor = uuid7_bytes(), uuid7_bytes()
        workspace, project = uuid7_bytes(), uuid7_bytes()
        founder_pp, contributor_pp = uuid7_bytes(), uuid7_bytes()
        founder_role, contributor_role = uuid7_bytes(), uuid7_bytes()
        now = utc_now()
        connection.executemany(
            "INSERT INTO users(user_id,status,created_at) VALUES(?,'ACTIVE',?)",
            [(founder, now), (contributor, now)],
        )
        connection.execute(
            "INSERT INTO workspaces(workspace_id,name,status,created_at) VALUES(?,?,?,?)",
            (workspace, "CLM Local MCP Pilot", "ACTIVE", now),
        )
        connection.execute(
            "INSERT INTO projects(project_id,workspace_id,name,status,created_at) VALUES(?,?,?,?,?)",
            (project, workspace, "External Agent Acceptance Project", "ACTIVE", now),
        )
        connection.executemany(
            """INSERT INTO project_participants
               (project_participant_id,project_id,user_id,status,joined_at,left_at)
               VALUES(?,?,?,'ACTIVE',?,NULL)""",
            [(founder_pp, project, founder, now),
             (contributor_pp, project, contributor, now)],
        )
        connection.executemany(
            "INSERT INTO project_roles(project_role_id,code,name) VALUES(?,?,?)",
            [(founder_role, "FOUNDER", "Founder"),
             (contributor_role, "CONTRIBUTOR", "Contributor")],
        )
        connection.executemany(
            """INSERT INTO project_role_assignments
               (role_assignment_id,project_participant_id,project_role_id,valid_from,valid_to,assigned_by_user_id)
               VALUES(?,?,?,?,NULL,?)""",
            [(uuid7_bytes(), founder_pp, founder_role, now, founder),
             (uuid7_bytes(), contributor_pp, contributor_role, now, founder)],
        )
        connection.executemany(
            """INSERT INTO external_identity_mappings
               (identity_mapping_id,issuer,subject,user_id,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,'ACTIVE',?,?)""",
            [(uuid7_bytes(), ISSUER, "founder", founder, now, founder),
             (uuid7_bytes(), ISSUER, "contributor", contributor, now, founder)],
        )
        connection.execute(
            """INSERT INTO project_process_profile_versions
               (project_process_profile_version_id,project_id,version_no,profile_code,
                specification_revision,profile_config_json,valid_from,created_by_user_id,created_at,reason)
               VALUES(?,?,1,'BASIC','LOCAL_MCP_PILOT','{}',?,?,?,'Local MCP pilot bootstrap')""",
            (uuid7_bytes(), project, now, founder, now),
        )
        connection.execute(
            "INSERT INTO contribution_types(contribution_type_id,code,name,status) VALUES(?,?,?,'ACTIVE')",
            (uuid7_bytes(), "PILOT_WORK", "Pilot work"),
        )
        connection.commit()
        return {
            "project_id": str(uuid.UUID(bytes=project)),
            "founder_user_id": str(uuid.UUID(bytes=founder)),
            "contributor_user_id": str(uuid.UUID(bytes=contributor)),
            "founder_participant_id": str(uuid.UUID(bytes=founder_pp)),
            "contributor_participant_id": str(uuid.UUID(bytes=contributor_pp)),
            "contribution_type_id": str(uuid.UUID(bytes=connection.execute(
                "SELECT contribution_type_id FROM contribution_types WHERE code='PILOT_WORK'"
            ).fetchone()[0])),
        }
    except Exception:
        connection.rollback()
        connection.close()
        database_path.unlink(missing_ok=True)
        raise
    finally:
        try:
            connection.close()
        except Exception:
            pass


def build_local_pilot_app(database_path: Path, journal_path: Path):
    if not database_path.is_file():
        raise FileNotFoundError(f"Pilot database not found: {database_path}. Run --init first.")
    verifier = LocalPilotTokenVerifier()
    read_factory = SQLiteReadOnlySessionFactory(database_path)
    uow_factory = _ClosingUnitOfWorkFactory(database_path)
    lock_factory = lambda _uow: _SQLitePilotLockBackend()
    authorization = LocalPilotAuthorization(database_path)

    # Derive the Founder allowlist from the existing protected Core registry.
    # It remains bounded by PILOT_COMMANDS and by domain-level party/role checks.
    from tools.command_layer.contract_lifecycle_application import build_contract_lifecycle_application
    from tools.command_layer.sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory
    from tools.command_layer.core import LockPlan
    from tools.command_layer.pilot_guard import INVARIANTS
    from tools.command_layer.economic_application import build_sqlite_economic_application
    from tools.command_layer.contract_lifecycle_application import build_contract_lifecycle_application

    # Registry definitions provide canonical permission codes without accepting
    # client-selected permission values.
    from tools.command_layer.contract_lifecycle_application import build_contract_lifecycle_application
    from tools.command_layer.sqlite_adapters import SQLiteUnitOfWorkFactory
    probe = build_contract_lifecycle_application(
        unit_of_work_factory=uow_factory,
        read_only_session_factory=read_factory,
        authorization_resolver=authorization,
        lock_backend_factory=lock_factory,
        audit_event_id_factory=uuid7_bytes,
        id_factory=uuid7_bytes,
        clock=utc_now,
    )
    authorization.founder_permissions = frozenset(
        probe.command_registry.definitions[name].permission_code
        for name in PILOT_COMMANDS
    )

    shared = {
        "unit_of_work_factory": uow_factory,
        "read_only_session_factory": read_factory,
        "authorization_resolver": authorization,
        "lock_backend_factory": lock_factory,
        "clock": utc_now,
    }
    economic_kwargs = {
        **shared, "audit_event_id_factory": uuid7_bytes, "id_factory": uuid7_bytes,
    }
    input_kwargs = {
        **shared,
        "query_access_resolver": lambda actor, project_id, permission: _query_access(
            database_path, actor, project_id, permission
        ),
        "audit_event_id_factory": uuid7_bytes, "id_factory": uuid7_bytes,
    }
    return build_pilot_mcp_application(
        journal_path=journal_path,
        economic_application_kwargs=economic_kwargs,
        contribution_input_application_kwargs=input_kwargs,
        token_verifier=verifier,
        identity_resolver=SQLiteCLMIdentityResolver(SQLiteIdentityMappingRepository(read_factory)),
    )


def _query_access(database_path: Path, actor, project_id: bytes, permission: str):
    with sqlite3.connect(database_path) as db:
        row = db.execute(
            """SELECT u.status,pp.status,pp.user_id,pp.project_id,pr.code
                 FROM project_participants pp JOIN users u ON u.user_id=pp.user_id
                 JOIN project_role_assignments pra ON pra.project_participant_id=pp.project_participant_id
                 JOIN project_roles pr ON pr.project_role_id=pra.project_role_id
                WHERE pp.user_id=? AND pp.project_id=? AND pp.status='ACTIVE'
                  AND pp.left_at IS NULL AND pra.valid_from<=?
                  AND (pra.valid_to IS NULL OR pra.valid_to>?) LIMIT 1""",
            (actor.actor_user_id, project_id, utc_now(), utc_now()),
        ).fetchone()
    if row is None:
        return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
    user_status, participant_status, user_id, pid, role = row
    allowed = permission in READ_QUERIES and role in {"FOUNDER", "CONTRIBUTOR"}
    return QueryAccessFacts(user_status == "ACTIVE", participant_status == "ACTIVE",
                            user_id, pid, allowed)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Local-only CLM MCP agent pilot")
    parser.add_argument("--database", default="pilot-data/clm.sqlite")
    parser.add_argument("--journal", default="pilot-data/command-journal.sqlite")
    parser.add_argument("--init", action="store_true", help="create a fresh SQLite pilot database and identities")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if args.host not in {"127.0.0.1", "::1", "localhost"}:
        parser.error("local pilot MCP must bind to loopback only")
    database = Path(args.database).resolve()
    journal = Path(args.journal).resolve()
    if args.init:
        profile = initialize_pilot_database(database)
        print("PILOT DATABASE CREATED")
        for key, value in profile.items():
            print(f"{key}={value}")
        print("Identity subjects: founder, contributor")
        print("Set CLM_PILOT_LOCAL_AUTH=1, CLM_ENV=local and two distinct 32+ character tokens.")
        return 0

    app = build_local_pilot_app(database, journal)
    import uvicorn
    print(f"CLM MCP pilot listening on http://{args.host}:{args.port}/mcp")
    print("This is a local test harness only. Do not expose it to a network.")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
