"""OIDC JWT access-token verification for the SQLite multi-tenant agent pilot."""
from __future__ import annotations
import os
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import urlparse
import jwt
from jwt import PyJWKClient
from .auth import VerifiedExternalIdentity, VerifiedPrincipal

_ALLOWED_ALGORITHMS = frozenset({"RS256", "RS384", "RS512", "ES256", "ES384"})
_MAX_TOKEN_LENGTH = 16_384

@dataclass(frozen=True)
class OIDCConfig:
    issuer: str
    audience: str
    jwks_url: str
    algorithms: tuple[str, ...] = ("RS256",)
    timeout_seconds: float = 5.0

    def __post_init__(self) -> None:
        for name, value in (("issuer", self.issuer), ("audience", self.audience), ("jwks_url", self.jwks_url)):
            if not isinstance(value, str) or not value or len(value) > 2048:
                raise ValueError(f"{name} is required")
        issuer_url, jwks_url = urlparse(self.issuer), urlparse(self.jwks_url)
        if issuer_url.scheme != "https" or not issuer_url.netloc:
            raise ValueError("OIDC issuer must be an absolute HTTPS URL")
        if jwks_url.scheme != "https" or not jwks_url.netloc:
            raise ValueError("OIDC JWKS URL must be an absolute HTTPS URL")
        if not self.algorithms or any(a not in _ALLOWED_ALGORITHMS for a in self.algorithms):
            raise ValueError("OIDC algorithms must be selected from the asymmetric allow-list")
        if not 1 <= self.timeout_seconds <= 30:
            raise ValueError("OIDC JWKS timeout must be between 1 and 30 seconds")

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "OIDCConfig":
        values = os.environ if environ is None else environ
        return cls(
            issuer=values.get("CLM_OIDC_ISSUER", ""),
            audience=values.get("CLM_OIDC_AUDIENCE", ""),
            jwks_url=values.get("CLM_OIDC_JWKS_URL", ""),
            algorithms=tuple(x.strip() for x in values.get("CLM_OIDC_ALGORITHMS", "RS256").split(",") if x.strip()),
            timeout_seconds=float(values.get("CLM_OIDC_JWKS_TIMEOUT", "5")),
        )

class OIDCJWTAccessTokenVerifier:
    """Verify JWT signature, issuer, audience, time claims and required identity."""

    def __init__(self, config: OIDCConfig, *, jwks_client=None):
        if not isinstance(config, OIDCConfig):
            raise TypeError("OIDCConfig is required")
        self.config = config
        self._jwks = jwks_client or PyJWKClient(
            config.jwks_url, cache_jwk_set=True, lifespan=300, timeout=config.timeout_seconds
        )

    def verify(self, token: str) -> VerifiedPrincipal | None:
        if not isinstance(token, str) or not token or len(token) > _MAX_TOKEN_LENGTH:
            return None
        try:
            key = self._jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token, key.key, algorithms=list(self.config.algorithms),
                audience=self.config.audience, issuer=self.config.issuer,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]}, leeway=30,
            )
            subject = claims.get("sub")
            if not isinstance(subject, str) or not subject or len(subject) > 2048:
                return None
            scope_claim = claims.get("scope", claims.get("scp", ""))
            if isinstance(scope_claim, str):
                scopes = frozenset(x for x in scope_claim.split() if x)
            elif isinstance(scope_claim, list) and all(isinstance(x, str) for x in scope_claim):
                scopes = frozenset(scope_claim)
            else:
                return None
            if any(not x or len(x) > 128 for x in scopes):
                return None
            email, email_verified = claims.get("email"), claims.get("email_verified", False)
            if email is not None and (not isinstance(email, str) or len(email) > 320):
                return None
            if not isinstance(email_verified, bool) or (email_verified and not email):
                return None
            return VerifiedPrincipal(
                identity=VerifiedExternalIdentity(self.config.issuer, subject),
                scopes=scopes, email=email, email_verified=email_verified,
            )
        except Exception:
            return None
