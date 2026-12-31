"""OIDC-authenticated SQLite MCP server pilot for independent freelancer projects."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time
import uuid

from mcp.server import MCPServer
from mcp.server.transport_security import TransportSecuritySettings

from tools.command_layer.core import AuthorizationFacts, CommandError, LockBackend
from tools.command_layer.contribution_input_application import CREATE_OWN
from tools.command_layer.contract_lifecycle_application import build_contract_lifecycle_application
from tools.command_layer.onboarding import SQLiteProjectOnboardingService
from tools.command_layer.onboarding_queries import SQLiteProjectOnboardingQueries
from tools.command_layer.pilot_guard import PILOT_COMMANDS
from tools.command_layer.query import QueryAccessFacts
from tools.command_layer.role_permissions import ApprovedRolePermissionResolver, SQLiteRoleAssignmentReader
from tools.command_layer.economic_acl import load_economic_acl_manifest
from tools.command_layer.sqlite_economic_authorization import SQLiteEconomicAuthorizationResolver
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory, SQLiteUnitOfWorkFactory
from tools.mcp_server.auth import VerifiedPrincipal
from tools.mcp_server.core_auth import CoreAuthAdapter
from tools.mcp_server.core_auth_login import CLMHMACAccessTokenVerifier, CoreHTTPFormTransport, CoreAuthLoginASGI
from tools.mcp_server.oidc_auth import OIDCConfig, OIDCJWTAccessTokenVerifier
from tools.mcp_server.pilot_application import build_pilot_mcp_application
from tools.mcp_server.project_registration import SQLiteSelfServiceProjectRegistration
from tools.mcp_server.sqlite_identity import SQLiteCLMIdentityResolver, SQLiteIdentityMappingRepository

ROOT = Path(__file__).resolve().parents[2]
READ_QUERIES = frozenset({"contract.agreement.summary", "contract.work.list", "contract.compensation.summary", "contract.settlements.list"})
logger = logging.getLogger("clm.server_pilot")
_PROJECT_TYPES_PATH = re.compile(r"^/projects/([0-9a-fA-F-]{36})/contribution-types$")


def uuid7_bytes() -> bytes:
    ms = int(time.time() * 1000) & ((1 << 48) - 1)
    a, b = secrets.randbits(12), secrets.randbits(62)
    return ((ms << 80) | (0x7 << 76) | (a << 64) | (0b10 << 62) | b).to_bytes(16, "big")


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _oidc_is_configured(environ) -> bool:
    """Require OIDC settings to be either fully configured or fully absent."""
    names = ("CLM_OIDC_ISSUER", "CLM_OIDC_AUDIENCE", "CLM_OIDC_JWKS_URL")
    present = tuple(bool(environ.get(name, "").strip()) for name in names)
    if any(present) and not all(present):
        missing = [name for name, configured in zip(names, present) if not configured]
        raise ValueError(
            "OIDC configuration is incomplete; set all of "
            "CLM_OIDC_ISSUER, CLM_OIDC_AUDIENCE and CLM_OIDC_JWKS_URL "
            "or unset them. Missing: " + ", ".join(missing)
        )
    return all(present)


def _open_uow_connection(path: Path, *, synchronous_full: bool = False):
    """Open one command-scoped SQLite connection with the pilot's durability settings."""
    connection = sqlite3.connect(path, timeout=30)
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA busy_timeout=30000")
    if synchronous_full:
        connection.execute("PRAGMA synchronous=FULL")
    return connection


class _SQLiteWriteLockBackend(LockBackend):
    """SQLite BEGIN IMMEDIATE serializes writers; no row-lock semantics are claimed."""
    def lock_project_anchor(self, project_id):
        return None

    def lock_resource(self, resource_type, resource_id):
        return None


class ServerPilotAuthorization:
    """Resolve every command permission through the approved versioned ACL manifest."""

    def __init__(self, role_assignment_reader: SQLiteRoleAssignmentReader, uow_factory,
                 economic_authorization_resolver=None):
        self._roles = role_assignment_reader
        self._uow_factory = uow_factory
        self._economic_authorization = economic_authorization_resolver or SQLiteEconomicAuthorizationResolver(
            clock=utc_now
        )

    def __call__(self, uow, actor, project_id, permission_code):
        project = uow.execute("SELECT status FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if project is None or project[0] != "ACTIVE":
            return AuthorizationFacts(False, False, uuid.UUID("00000000-0000-7000-8000-000000000000").bytes,
                                      actor.actor_user_id, project_id, False, project_id, permission_code)
        facts = self._economic_authorization(uow, actor, project_id, permission_code)
        if facts is None:
            return AuthorizationFacts(False, False, uuid.UUID("00000000-0000-7000-8000-000000000000").bytes,
                                      actor.actor_user_id, project_id, False, project_id, permission_code)
        return facts


def query_access(path: Path, actor, project_id: bytes, permission: str,
                 role_reader: SQLiteRoleAssignmentReader, uow_factory):
    with uow_factory.begin() as uow:
        project = uow.execute("SELECT status FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if project is None or project[0] != "ACTIVE" or (permission not in READ_QUERIES and permission != CREATE_OWN):
            return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
        acl_permission = CREATE_OWN if permission == CREATE_OWN else "project.process_profile.view"
        resolved = role_reader.resolve(uow, actor, project_id, acl_permission, now=utc_now())
        if resolved is None:
            return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
        facts = resolved.facts
        return QueryAccessFacts(
            facts.user_active, facts.participant_active,
            facts.participant_user_id, facts.participant_project_id, True,
        )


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
        try:
            db.close()
        except Exception:
            pass


async def _json_response(send, status: int, payload: dict):
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    await send({"type":"http.response.start","status":status,"headers":[
        (b"content-type",b"application/json; charset=utf-8"),
        (b"content-length",str(len(body)).encode("ascii")),
        (b"cache-control",b"no-store"),
    ]})
    await send({"type":"http.response.body","body":body})


class HealthAndContributionTypesASGI:
    """Health endpoint plus authenticated, Project-scoped contribution-type catalog."""

    def __init__(self, app, path, verifier, identity_resolver, role_reader, uow_factory):
        self.app, self.path = app, path
        self.verifier, self.identity_resolver = verifier, identity_resolver
        self.role_reader, self.uow_factory = role_reader, uow_factory

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") == "/healthz":
            status = 200
            try:
                with sqlite3.connect(self.path, timeout=2) as db:
                    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        status = 503
            except sqlite3.Error:
                status = 503
            await _json_response(send, status, {"status":"ok" if status == 200 else "unavailable"})
            return
        if scope.get("type") == "http":
            match = _PROJECT_TYPES_PATH.fullmatch(scope.get("path", ""))
            if match:
                if scope.get("method", "GET").upper() != "GET":
                    await _json_response(send,405,{"error":"method_not_allowed"})
                    return
                values=[v.decode("latin-1") for k,v in scope.get("headers",[]) if k.lower()==b"authorization"]
                if len(values)!=1:
                    await _json_response(send,401,{"error":"invalid_token"})
                    return
                scheme,sep,token=values[0].partition(" ")
                if scheme.lower()!="bearer" or not sep or not token or token.strip()!=token or any(c.isspace() for c in token):
                    await _json_response(send,401,{"error":"invalid_token"})
                    return
                try:
                    principal=self.verifier.verify(token)
                    if not isinstance(principal,VerifiedPrincipal) or "clm:mcp" not in principal.scopes:
                        await _json_response(send,401,{"error":"invalid_token_or_scope"})
                        return
                    actor=self.identity_resolver.resolve(principal.identity)
                    project_id=uuid.UUID(match.group(1))
                    if project_id.version!=7:
                        raise CommandError("INVALID_REQUEST","Project ID must be UUIDv7")
                    with self.uow_factory.begin() as uow:
                        project=uow.execute("SELECT status FROM projects WHERE project_id=?",(project_id.bytes,)).fetchone()
                        if project is None or project[0]!="ACTIVE":
                            raise CommandError("NOT_FOUND","Project not found")
                        resolved=self.role_reader.resolve(
                            uow,actor,project_id.bytes,"project.process_profile.view",now=utc_now()
                        )
                        if resolved is None:
                            raise CommandError("FORBIDDEN","Project membership permission required")
                    with sqlite3.connect(self.path,timeout=5) as db:
                        rows=db.execute(
                            "SELECT contribution_type_id,code,name FROM contribution_types WHERE status='ACTIVE' ORDER BY code"
                        ).fetchall()
                    await _json_response(send,200,{"project_id":str(project_id),"items":[
                        {"contribution_type_id":str(uuid.UUID(bytes=row[0])),"code":row[1],"name":row[2]}
                        for row in rows
                    ]})
                except CommandError as error:
                    await _json_response(send,403 if error.code=="FORBIDDEN" else 404 if error.code=="NOT_FOUND" else 400,
                                         {"error":error.code.lower()})
                except Exception:
                    logger.exception("Contribution type catalog request failed")
                    await _json_response(send,401,{"error":"invalid_token"})
                return
        await self.app(scope,receive,send)


def build_server_pilot_app(database_path: Path, journal_path: Path, *,
                           token_verifier=None, allowed_host: str | None = None,
                           max_projects_per_user: int | None = None,
                           core_adapter=None):
    if not database_path.is_file():
        raise FileNotFoundError(f"Database not found: {database_path}; run --init first.")
    if os.environ.get("CLM_PILOT_LOCAL_AUTH") == "1":
        raise RuntimeError("Local Pilot Auth is forbidden in the server-hosted composition")
    core_base_url = os.environ.get("CLM_CORE_AUTH_BASE_URL", "").strip()
    oidc_configured = _oidc_is_configured(os.environ)
    if token_verifier is not None:
        oidc_verifier = token_verifier
    elif oidc_configured:
        oidc_verifier = OIDCJWTAccessTokenVerifier(OIDCConfig.from_env())
    elif core_base_url:
        # Core-only installations do not need placeholder OIDC settings.
        oidc_verifier = None
    else:
        oidc_verifier = OIDCJWTAccessTokenVerifier(OIDCConfig.from_env())
    token_issuer = None
    verifier = oidc_verifier
    if core_adapter is not None:
        # Test composition: Core credentials are authenticated by the injected
        # emulator; CLM still issues and verifies its own scoped bearer tokens.
        if (not callable(getattr(token_verifier, "issue", None))
                or not callable(getattr(token_verifier, "verify", None))):
            raise ValueError("an injectable Core emulator requires a CLM token issuer/verifier")
        token_issuer = token_verifier
        verifier = token_issuer
    elif core_base_url:
        token_issuer = CLMHMACAccessTokenVerifier.from_env()
        class _OIDCAndCLMTokenVerifier:
            def verify(self, token):
                principal = oidc_verifier.verify(token) if oidc_verifier is not None else None
                return principal if principal is not None else token_issuer.verify(token)
        verifier = _OIDCAndCLMTokenVerifier()
        core_adapter = CoreAuthAdapter(
            CoreHTTPFormTransport(
                core_base_url,
                timeout_seconds=float(os.environ.get("CLM_CORE_AUTH_TIMEOUT", "5")),
            ),
            provider=os.environ.get("CLM_CORE_AUTH_PROVIDER", core_base_url.rstrip("/")),
        )
    host = allowed_host or os.environ.get("CLM_DOMAIN", "")
    if not host or "://" in host or "/" in host or ":" in host or any(ch.isspace() for ch in host):
        raise ValueError("CLM_DOMAIN must be a bare DNS hostname without scheme, path, or port")
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host, f"{host}:*"],
        allowed_origins=[],
    )
    reader = SQLiteReadOnlySessionFactory(database_path)
    uow = SQLiteUnitOfWorkFactory(
        lambda: _open_uow_connection(database_path, synchronous_full=True),
        close_connections=True,
    )
    lock_factory = lambda _uow: _SQLiteWriteLockBackend()
    manifest_path = Path(os.environ.get("CLM_ACL_MANIFEST_PATH", str(ROOT / "config/acl/acl-manifest.v1.json")))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("manifest_id") != "clm-acl":
        raise ValueError("CLM ACL manifest identity is invalid")
    # Reuse the canonical economic ACL loader/resolver. A grant is effective only
    # when both its mapping status and the exact approved_grants registry entry agree.
    extension_path = Path(os.environ.get(
        "CLM_ECONOMIC_ACL_EXTENSION_PATH",
        str(ROOT / "config/acl/economic-application-acl-extension.v1.json"),
    ))
    runtime_acl_manifest = load_economic_acl_manifest(manifest_path, extension_path)
    approved_acl = ApprovedRolePermissionResolver(runtime_acl_manifest)
    role_reader = SQLiteRoleAssignmentReader(approved_acl)
    economic_authorization = SQLiteEconomicAuthorizationResolver(
        clock=utc_now, base_manifest_path=manifest_path, extension_path=extension_path
    )
    acl = ServerPilotAuthorization(role_reader, uow, economic_authorization)
    economic_probe = build_contract_lifecycle_application(
        unit_of_work_factory=uow, read_only_session_factory=reader,
        authorization_resolver=acl, lock_backend_factory=lock_factory,
        audit_event_id_factory=uuid7_bytes, id_factory=uuid7_bytes, clock=utc_now,
    )
    # The pilot tool registry is intentionally limited to its fixed business operations.
    shared = {"unit_of_work_factory":uow,"read_only_session_factory":reader,
              "authorization_resolver":acl,"lock_backend_factory":lock_factory,"clock":utc_now}
    economic = {**shared,"audit_event_id_factory":uuid7_bytes,"id_factory":uuid7_bytes}
    inputs = {**shared,"query_access_resolver":lambda actor,pid,permission:query_access(
        database_path,actor,pid,permission,role_reader,uow
    ),"audit_event_id_factory":uuid7_bytes,"id_factory":uuid7_bytes}
    registration = SQLiteSelfServiceProjectRegistration(
        connection_factory=lambda:sqlite3.connect(database_path,timeout=30),
        initial_project_status="ACTIVE",
        max_projects_per_user=max_projects_per_user or int(os.environ.get("CLM_MAX_PROJECTS_PER_IDENTITY","10")),
    )
    onboarding_service = SQLiteProjectOnboardingService(
        unit_of_work_factory=uow,
        role_assignment_reader=role_reader,
        acl_manifest=runtime_acl_manifest,
        clock=utc_now,
        id_factory=uuid7_bytes,
    )
    onboarding_queries = SQLiteProjectOnboardingQueries(
        session_factory=reader,acl_resolver=approved_acl,clock=utc_now
    ).build_endpoint()
    app = build_pilot_mcp_application(
        journal_path=journal_path,economic_application_kwargs=economic,
        contribution_input_application_kwargs=inputs,token_verifier=verifier,
        identity_resolver=SQLiteCLMIdentityResolver(SQLiteIdentityMappingRepository(reader)),
        project_registration_service=registration,registration_scope="clm:register",
        onboarding_service=onboarding_service,onboarding_query_endpoint=onboarding_queries,
        transport_security=transport_security,
    )
    identity_resolver = SQLiteCLMIdentityResolver(SQLiteIdentityMappingRepository(reader))
    app = HealthAndContributionTypesASGI(
        app,database_path,verifier,identity_resolver,role_reader,uow,
    )
    if core_adapter is not None:
        app = CoreAuthLoginASGI(
            app, core_adapter=core_adapter, identity_resolver=identity_resolver,
            token_issuer=token_issuer,
        )
    return app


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
