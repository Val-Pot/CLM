"""Explicitly local-only bearer verifier for the two-person MCP pilot.

This adapter is not an identity provider and must never be used in production.
Tokens are supplied out-of-band through environment variables; the verifier
returns only fixed issuer/subject pairs and never trusts request-supplied claims.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from typing import Mapping

from .auth import VerifiedExternalIdentity, VerifiedPrincipal


ISSUER = "clm-pilot-local"
_REQUIRED_SCOPE = "clm:mcp"
_MIN_TOKEN_LENGTH = 32


@dataclass(frozen=True)
class _LocalIdentity:
    token: str
    subject: str


class LocalPilotTokenVerifier:
    """Fail-closed local verifier for Founder and Contributor bearer tokens."""

    def __init__(self, *, environ: Mapping[str, str] | None = None):
        values = os.environ if environ is None else environ
        if values.get("CLM_PILOT_LOCAL_AUTH") != "1":
            raise RuntimeError("local pilot auth is disabled; set CLM_PILOT_LOCAL_AUTH=1 explicitly")
        if values.get("CLM_ENV", "local").strip().lower() in {"prod", "production"}:
            raise RuntimeError("local pilot auth is forbidden in production")

        identities = (
            _LocalIdentity(values.get("CLM_PILOT_FOUNDER_TOKEN", ""), "founder"),
            _LocalIdentity(values.get("CLM_PILOT_CONTRIBUTOR_TOKEN", ""), "contributor"),
        )
        if any(len(item.token) < _MIN_TOKEN_LENGTH for item in identities):
            raise RuntimeError("both local pilot tokens must contain at least 32 characters")
        if secrets.compare_digest(identities[0].token, identities[1].token):
            raise RuntimeError("Founder and Contributor tokens must be different")
        self._identities = identities

    def verify(self, token: str) -> VerifiedPrincipal | None:
        if not isinstance(token, str) or not token:
            return None
        matched: _LocalIdentity | None = None
        # Compare both values to avoid making the first identity a timing oracle.
        for identity in self._identities:
            if secrets.compare_digest(token, identity.token):
                matched = identity
        if matched is None:
            return None
        return VerifiedPrincipal(
            identity=VerifiedExternalIdentity(ISSUER, matched.subject),
            scopes=frozenset({_REQUIRED_SCOPE}),
            email=None,
            email_verified=False,
        )
