"""Read-only pilot readiness checks and verified SQLite backup operations.

This module is operational tooling for the protected SQLite pilot only. It
never provisions users, identity mappings, participants, roles or ACL grants,
and it never starts an MCP server.
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
from urllib.parse import quote
import uuid

from tools.command_layer.core import ActorContext
from tools.command_layer.economic_acl import load_economic_acl_manifest
from tools.command_layer.role_permissions import (
    ApprovedRolePermissionResolver,
    SQLiteRoleAssignmentReader,
)


_REQUIRED_SCHEMA_TABLES = frozenset({
    "users", "external_identity_mappings", "workspaces", "projects",
    "project_participants", "project_roles", "project_role_assignments",
    "project_process_profile_versions",
})
_REQUIRED_JOURNAL_TABLES = frozenset({"command_journal"})
_ROOT = Path(__file__).resolve().parents[2]


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _uuid_bytes(value: str, field: str) -> bytes:
    try:
        parsed = uuid.UUID(value)
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f"{field} must be a UUID") from exc
    return parsed.bytes


def _readonly_connection(path: Path) -> sqlite3.Connection:
    if not path.is_file():
        raise FileNotFoundError(f"SQLite file does not exist: {path}")
    uri = f"file:{quote(str(path.resolve()))}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=5)
    connection.row_factory = sqlite3.Row
    return connection


def _database_health(path: Path, required_tables: frozenset[str]) -> list[str]:
    problems: list[str] = []
    try:
        connection = _readonly_connection(path)
    except (OSError, sqlite3.Error) as exc:
        return [f"cannot open SQLite file ({type(exc).__name__})"]
    try:
        integrity = [row[0] for row in connection.execute("PRAGMA integrity_check")]
        if integrity != ["ok"]:
            problems.append("PRAGMA integrity_check failed")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            problems.append("PRAGMA foreign_key_check found violations")
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        missing = sorted(required_tables - tables)
        if missing:
            problems.append("missing required tables: " + ", ".join(missing))
    except sqlite3.Error as exc:
        problems.append(f"SQLite health query failed ({type(exc).__name__})")
    finally:
        connection.close()
    return problems


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class _ReadOnlyUnitOfWorkView:
    """Minimal execute/fetch facade expected by the existing ACL reader."""

    active = True

    def __init__(self, connection: sqlite3.Connection):
        self._connection = connection

    def execute(self, sql, parameters=()):
        return _Rows(self._connection.execute(sql, parameters).fetchall())


def _approved_role_reader() -> SQLiteRoleAssignmentReader:
    base = _ROOT / "config" / "acl" / "acl-manifest.v1.json"
    extension = _ROOT / "config" / "acl" / "economic-application-acl-extension.v1.json"
    manifest = load_economic_acl_manifest(base, extension)
    return SQLiteRoleAssignmentReader(ApprovedRolePermissionResolver(manifest))


def check_pilot_readiness(
    *,
    database_path: str | Path,
    journal_path: str | Path,
    project_id: str,
    founder_user_id: str,
    contributor_user_id: str,
    now: str | None = None,
) -> dict[str, object]:
    """Validate pilot prerequisites without modifying either SQLite file."""
    database = Path(database_path)
    journal = Path(journal_path)
    instant = now or _utc_now()
    project_key = _uuid_bytes(project_id, "project_id")
    founder_key = _uuid_bytes(founder_user_id, "founder_user_id")
    contributor_key = _uuid_bytes(contributor_user_id, "contributor_user_id")
    if founder_key == contributor_key:
        raise ValueError("Founder and Contributor must be different users")

    checks: list[dict[str, str]] = []

    def record(name: str, ok: bool, detail: str) -> None:
        checks.append({"name": name, "status": "PASS" if ok else "BLOCKED", "detail": detail})

    db_problems = _database_health(database, _REQUIRED_SCHEMA_TABLES)
    record("business_database_integrity", not db_problems, "; ".join(db_problems) or "integrity, foreign keys and required schema are valid")
    journal_problems = _database_health(journal, _REQUIRED_JOURNAL_TABLES)
    record("command_journal_integrity", not journal_problems, "; ".join(journal_problems) or "journal is readable and structurally valid")

    if db_problems:
        record("project_and_access_readiness", False, "business database checks failed; dependent checks were not run")
        return {"ready": False, "checked_at": instant, "checks": checks}

    connection = _readonly_connection(database)
    try:
        project = connection.execute(
            """SELECT p.project_id,p.workspace_id,p.status,w.status
                 FROM projects p JOIN workspaces w ON w.workspace_id=p.workspace_id
                WHERE p.project_id=?""",
            (project_key,),
        ).fetchone()
        record(
            "project_workspace",
            project is not None and project[2] not in {"ARCHIVED", "CANCELLED"} and project[3] == "ACTIVE",
            "Project exists, is not terminal, and its Workspace is ACTIVE" if project is not None else "Project or parent Workspace is missing",
        )
        if project is None:
            return {"ready": False, "checked_at": instant, "checks": checks}
        profile = connection.execute(
            """SELECT COUNT(*) FROM project_process_profile_versions
                WHERE project_id=? AND valid_from<=?""",
            (project_key, instant),
        ).fetchone()[0]
        record("process_profile", profile > 0, f"{profile} effective profile version(s) found")

        identity_counts = {}
        for label, user_key in (("Founder", founder_key), ("Contributor", contributor_key)):
            row = connection.execute(
                """SELECT COUNT(*) FROM external_identity_mappings m
                     JOIN users u ON u.user_id=m.user_id
                    WHERE m.user_id=? AND m.status='ACTIVE' AND u.status='ACTIVE'""",
                (user_key,),
            ).fetchone()
            identity_counts[label] = int(row[0])
        identity_ok = all(identity_counts.values())
        record(
            "external_identity_mappings",
            identity_ok,
            "active provider identity mapping exists for Founder and Contributor" if identity_ok else "each pilot user needs an ACTIVE external identity mapping and ACTIVE User record",
        )

        role_reader = _approved_role_reader()
        view = _ReadOnlyUnitOfWorkView(connection)
        permission_requirements = (
            ("Founder", founder_key, "agreement.create", "FOUNDER"),
            ("Founder", founder_key, "project.process_profile.manage", "FOUNDER"),
            ("Contributor", contributor_key, "contribution_input.create_own", "CONTRIBUTOR"),
            ("Contributor", contributor_key, "project.process_profile.view", "CONTRIBUTOR"),
        )
        permission_results = []
        for label, user_key, permission, required_role in permission_requirements:
            resolved = role_reader.resolve(
                view, ActorContext(user_key), project_key, permission, now=instant,
            )
            ok = resolved is not None and required_role in resolved.source_role_codes
            permission_results.append(ok)
            record(
                f"acl_{label.lower()}_{permission}",
                ok,
                f"approved {permission} grant through {required_role}" if ok else f"missing effective approved {permission} grant through {required_role}",
            )
        access_ok = all(permission_results)

        participants = {}
        for label, user_key in (("Founder", founder_key), ("Contributor", contributor_key)):
            row = connection.execute(
                """SELECT COUNT(*) FROM project_participants pp
                     JOIN users u ON u.user_id=pp.user_id
                    WHERE pp.project_id=? AND pp.user_id=?
                      AND pp.status='ACTIVE' AND pp.left_at IS NULL
                      AND u.status='ACTIVE'""",
                (project_key, user_key),
            ).fetchone()
            participants[label] = int(row[0])
        participant_ok = all(count == 1 for count in participants.values())
        record(
            "active_project_participants",
            participant_ok,
            "one ACTIVE ProjectParticipant exists for each pilot user" if participant_ok else "Founder and Contributor must each have exactly one ACTIVE ProjectParticipant",
        )
        record(
            "pilot_acl_bundle",
            access_ok,
            "all four required Founder/Contributor permissions resolve from approved ACL grants" if access_ok else "one or more required role grants are absent, inactive or unapproved",
        )
    except (sqlite3.Error, ValueError) as exc:
        record("project_and_access_readiness", False, f"readiness query failed ({type(exc).__name__})")
    finally:
        connection.close()

    ready = all(item["status"] == "PASS" for item in checks)
    return {"ready": ready, "checked_at": instant, "checks": checks}


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _backup_one(source: Path, destination: Path, required_tables: frozenset[str]) -> dict[str, object]:
    source_connection = _readonly_connection(source)
    target_connection = sqlite3.connect(destination)
    try:
        source_connection.backup(target_connection)
        target_connection.commit()
    finally:
        target_connection.close()
        source_connection.close()
    problems = _database_health(destination, required_tables)
    if problems:
        raise RuntimeError("backup verification failed: " + "; ".join(problems))
    return {
        "backup_name": destination.name,
        "size_bytes": destination.stat().st_size,
        "sha256": _file_sha256(destination),
    }


def create_pilot_backup(
    *,
    database_path: str | Path,
    journal_path: str | Path,
    destination_parent: str | Path,
    quiesced: bool,
) -> Path:
    """Back up business DB and command journal; requires caller-confirmed quiescence."""
    if not quiesced:
        raise ValueError("backup requires --quiesced: stop pilot writes before taking the two-file snapshot")
    database, journal = Path(database_path), Path(journal_path)
    if database.resolve() == journal.resolve():
        raise ValueError("business database and command journal must be separate files")
    parent = Path(destination_parent)
    parent.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    output = parent / f"clm-pilot-backup-{stamp}"
    output.mkdir()
    try:
        db_meta = _backup_one(database, output / "business.sqlite", _REQUIRED_SCHEMA_TABLES)
        journal_meta = _backup_one(journal, output / "command-journal.sqlite", _REQUIRED_JOURNAL_TABLES)
        manifest = {
            "format": "clm-sqlite-pilot-backup",
            "version": 1,
            "created_at": _utc_now(),
            "consistency": "two-file snapshot; source writes must be stopped for the entire operation",
            "files": {"business_database": db_meta, "command_journal": journal_meta},
        }
        temp_manifest = output / "manifest.json.tmp"
        temp_manifest.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(temp_manifest, output / "manifest.json")
        return output / "manifest.json"
    except Exception:
        shutil.rmtree(output, ignore_errors=True)
        raise


def verify_pilot_backup(manifest_path: str | Path) -> dict[str, object]:
    """Verify hashes and perform an isolated restore rehearsal without touching live files."""
    manifest_file = Path(manifest_path).resolve()
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
    if manifest.get("format") != "clm-sqlite-pilot-backup" or manifest.get("version") != 1:
        raise ValueError("unsupported pilot backup manifest")
    files = manifest.get("files")
    if not isinstance(files, dict) or set(files) != {"business_database", "command_journal"}:
        raise ValueError("backup manifest must describe both SQLite files")

    verified = {}
    with tempfile.TemporaryDirectory(prefix="clm-pilot-restore-check-") as temporary:
        staging = Path(temporary)
        for key, required in (
            ("business_database", _REQUIRED_SCHEMA_TABLES),
            ("command_journal", _REQUIRED_JOURNAL_TABLES),
        ):
            metadata = files[key]
            name = metadata.get("backup_name")
            if not isinstance(name, str) or Path(name).name != name or name in {"", ".", ".."}:
                raise ValueError(f"unsafe backup filename for {key}")
            backup_file = manifest_file.parent / name
            if not backup_file.is_file():
                raise FileNotFoundError(f"backup file is missing: {name}")
            actual_hash = _file_sha256(backup_file)
            if actual_hash != metadata.get("sha256") or backup_file.stat().st_size != metadata.get("size_bytes"):
                raise ValueError(f"backup checksum or size mismatch: {name}")
            staged = staging / name
            shutil.copy2(backup_file, staged)
            problems = _database_health(staged, required)
            if problems:
                raise ValueError(f"isolated restore check failed for {name}: " + "; ".join(problems))
            verified[key] = {"status": "PASS", "size_bytes": staged.stat().st_size, "sha256": actual_hash}
    return {"verified": True, "manifest": str(manifest_file), "files": verified, "restore_rehearsal": "PASS (isolated temporary copies; live files untouched)"}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CLM protected SQLite pilot operations")
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="read-only check of project, users, profile, roles, ACL and journal")
    check.add_argument("--database", required=True)
    check.add_argument("--journal", required=True)
    check.add_argument("--project-id", required=True)
    check.add_argument("--founder-user-id", required=True)
    check.add_argument("--contributor-user-id", required=True)

    backup = sub.add_parser("backup", help="verified backup of both SQLite files")
    backup.add_argument("--database", required=True)
    backup.add_argument("--journal", required=True)
    backup.add_argument("--destination", required=True, help="parent directory for a new timestamped backup directory")
    backup.add_argument("--quiesced", action="store_true", help="confirm all pilot writes are stopped")

    verify = sub.add_parser("verify-backup", help="verify hashes and perform an isolated restore rehearsal")
    verify.add_argument("--manifest", required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "check":
            result = check_pilot_readiness(
                database_path=args.database, journal_path=args.journal,
                project_id=args.project_id, founder_user_id=args.founder_user_id,
                contributor_user_id=args.contributor_user_id,
            )
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["ready"] else 2
        if args.command == "backup":
            manifest = create_pilot_backup(
                database_path=args.database, journal_path=args.journal,
                destination_parent=args.destination, quiesced=args.quiesced,
            )
            print(str(manifest))
            return 0
        result = verify_pilot_backup(args.manifest)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
