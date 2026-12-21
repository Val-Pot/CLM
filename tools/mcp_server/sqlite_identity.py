"""SQLite-backed read-only CLM external identity resolver.

This adapter is a CI/reference implementation. It never provisions or mutates
identity mappings and deliberately uses a fresh read-only session per lookup.
"""
from __future__ import annotations

from typing import Protocol

from tools.command_layer.core import ActorContext, CommandError
from tools.command_layer.sqlite_adapters import SQLiteReadOnlySessionFactory
from .auth import VerifiedExternalIdentity


class IdentityMappingReader(Protocol):
    """Read port for exact external identity → eligible CLM User resolution."""

    def find_identity_mapping(self, issuer: str, subject: str):
        """Return zero or more (user_id, mapping_status, user_status) rows."""
        ...


class SQLiteIdentityMappingRepository:
    """Read-only SQLite adapter; mapping lifecycle writes are intentionally absent."""

    def __init__(self, session_factory: SQLiteReadOnlySessionFactory):
        if not callable(getattr(session_factory, "open", None)):
            raise CommandError("INVALID_REQUEST", "read-only identity session factory is required")
        self._session_factory = session_factory

    def find_identity_mapping(self, issuer: str, subject: str):
        if not isinstance(issuer, str) or not issuer or len(issuer) > 2048:
            raise CommandError("INVALID_REQUEST", "verified issuer is invalid")
        if not isinstance(subject, str) or not subject or len(subject) > 2048:
            raise CommandError("INVALID_REQUEST", "verified subject is invalid")
        with self._session_factory.open() as session:
            return session.fetch_all(
                """SELECT m.user_id, m.status, u.status
                     FROM external_identity_mappings m
                     JOIN users u ON u.user_id=m.user_id
                    WHERE m.issuer=? COLLATE BINARY
                      AND m.subject=? COLLATE BINARY
                    LIMIT 2""",
                (issuer, subject),
            )


class SQLiteCLMIdentityResolver:
    """Resolve a verified exact issuer/subject pair to a fresh ActorContext."""

    def __init__(self, mapping_reader: IdentityMappingReader):
        if not callable(getattr(mapping_reader, "find_identity_mapping", None)):
            raise CommandError("INVALID_REQUEST", "identity mapping reader is required")
        self._mapping_reader = mapping_reader

    def resolve(self, identity: VerifiedExternalIdentity) -> ActorContext:
        if not isinstance(identity, VerifiedExternalIdentity):
            raise CommandError("INVALID_REQUEST", "verified external identity is required")
        rows = self._mapping_reader.find_identity_mapping(identity.issuer, identity.subject)
        if len(rows) > 1:
            raise CommandError("INTERNAL_ERROR", "identity mapping uniqueness invariant failed")
        if not rows:
            raise CommandError("FORBIDDEN", "external identity is not mapped")
        user_id, mapping_status, user_status = rows[0]
        if mapping_status != "ACTIVE" or user_status != "ACTIVE":
            raise CommandError("FORBIDDEN", "external identity is not eligible")
        if not isinstance(user_id, bytes) or len(user_id) != 16:
            raise CommandError("INTERNAL_ERROR", "identity mapping contains an invalid user identifier")
        return ActorContext(bytes(user_id))
