"""Production-facing SQLite economic authorization callback.

The callback reads active ProjectParticipant and persisted role assignments from
the same command Unit of Work used by the shared Command Layer. It combines the
canonical ACL catalog with the economic candidate extension, but the resolver
activates only grants present in the canonical approved_grants register.
"""
from __future__ import annotations

from pathlib import Path

from .core import ActorContext, CommandError
from .economic_acl import build_economic_role_permission_resolver
from .sqlite_authorization_repository import SQLiteAuthorizationRepository


class SQLiteEconomicAuthorizationResolver:
    """Resolve a command fixed permission from trusted SQLite role records.

    This object implements the CommandExecutionPipeline callback contract:
    (uow, actor, project_id, permission_code) -> AuthorizationFacts | None.

    The caller supplies only a trusted ActorContext. Role, membership, scope and
    validity are read from the active SQLite Unit of Work. Candidate extension
    mappings are catalogued for validation but never become authorization grants.
    """

    def __init__(self, *, clock, base_manifest_path=None, extension_path=None):
        if not callable(clock):
            raise CommandError("INVALID_REQUEST", "authorization clock must be callable")
        root = Path(__file__).resolve().parents[2]
        self._clock = clock
        self._base_manifest_path = Path(base_manifest_path) if base_manifest_path else (
            root / "config" / "acl" / "acl-manifest.v1.json"
        )
        self._extension_path = Path(extension_path) if extension_path else (
            root / "config" / "acl" / "economic-application-acl-extension.v1.json"
        )
        self._role_permission_resolver = build_economic_role_permission_resolver(
            self._base_manifest_path, self._extension_path,
        )

    def __call__(self, uow, actor, project_id, permission_code):
        if not isinstance(actor, ActorContext):
            raise CommandError("FORBIDDEN", "trusted ActorContext is required")
        if not getattr(uow, "active", False):
            raise CommandError("STATE_CONFLICT", "economic authorization requires an active Unit of Work")
        if not isinstance(permission_code, str) or not permission_code.strip():
            raise CommandError("INVALID_REQUEST", "fixed permission code is required")
        repository = SQLiteAuthorizationRepository(
            uow, role_permission_resolver=self._role_permission_resolver,
        )
        return repository.resolve_command_facts(
            actor.actor_user_id, project_id, permission_code, now=self._clock(),
        )


def build_sqlite_economic_authorization_resolver(*, clock):
    """Build the real SQLite authorization callback for economic Core composition."""
    return SQLiteEconomicAuthorizationResolver(clock=clock)
