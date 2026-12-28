"""mTLS HTTP adapter for the trusted platform-identity control plane.

The control plane is external to project-local persistence. This adapter has a
read-only snapshot capability; it has no assignment-write operations and never
falls back to project SQLite or user bearer-token claims.
"""
from __future__ import annotations

import json
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit, urlunsplit
from urllib.request import Request, urlopen
import uuid

from .platform_identity import (
    PlatformAuthorizationError,
    TRUSTED_ASSIGNMENT_SOURCE,
    TrustedPlatformAssignment,
    TrustedPlatformIdentitySnapshot,
)

_MAX_RESPONSE_BYTES = 64 * 1024
_ENDPOINT_PREFIX = "/v1/platform-users/"


def _required_string(value, field: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 2048:
        raise PlatformAuthorizationError(f"control-plane {field} is invalid")
    return value


def _user_id(value, field: str) -> bytes:
    try:
        parsed = uuid.UUID(_required_string(value, field))
    except (ValueError, AttributeError) as exc:
        raise PlatformAuthorizationError(f"control-plane {field} is invalid") from exc
    if parsed.version != 7:
        raise PlatformAuthorizationError(f"control-plane {field} must be UUIDv7")
    return parsed.bytes


class HTTPSPlatformIdentityProvider:
    """Read one authoritative User snapshot over mutually authenticated HTTPS.

    Required runtime configuration:
      - HTTPS base URL of the trusted control plane;
      - client certificate and private key mounted as runtime secrets;
      - optional private CA bundle for the control-plane server certificate.

    The client certificate must be authorized by the control plane for the
    snapshot-read operation only. It must not carry assignment-write rights.
    """

    def __init__(
        self,
        *,
        base_url: str,
        client_certificate: str,
        client_private_key: str,
        ca_bundle: str | None = None,
        timeout_seconds: float = 3.0,
    ):
        if not isinstance(base_url, str) or not base_url or len(base_url) > 2048:
            raise ValueError("platform control-plane HTTPS base URL is required")
        parsed = urlsplit(base_url)
        if (
            parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.query or parsed.fragment
        ):
            raise ValueError("platform control-plane URL must be HTTPS without userinfo/query/fragment")
        if not isinstance(client_certificate, str) or not client_certificate:
            raise ValueError("platform control-plane client certificate is required")
        if not isinstance(client_private_key, str) or not client_private_key:
            raise ValueError("platform control-plane client private key is required")
        if ca_bundle is not None and (not isinstance(ca_bundle, str) or not ca_bundle):
            raise ValueError("platform control-plane CA bundle path is invalid")
        if type(timeout_seconds) not in (int, float) or not 0.5 <= timeout_seconds <= 10:
            raise ValueError("platform control-plane timeout must be between 0.5 and 10 seconds")

        self._base_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path.rstrip("/"), "", ""))
        self._timeout = float(timeout_seconds)
        try:
            context = ssl.create_default_context(cafile=ca_bundle)
            context.verify_mode = ssl.CERT_REQUIRED
            context.check_hostname = True
            context.load_cert_chain(
                certfile=client_certificate,
                keyfile=client_private_key,
            )
        except Exception as exc:
            raise ValueError("platform control-plane TLS identity configuration is invalid") from exc
        self._ssl_context = context

    def load_snapshot(self, user_id: bytes) -> TrustedPlatformIdentitySnapshot:
        if not isinstance(user_id, bytes) or len(user_id) != 16:
            raise PlatformAuthorizationError("registered User identity is required")
        requested = uuid.UUID(bytes=user_id)
        if requested.version != 7:
            raise PlatformAuthorizationError("registered User identity must be UUIDv7")

        url = (
            self._base_url + _ENDPOINT_PREFIX
            + quote(str(requested), safe="") + "/snapshot"
        )
        request = Request(
            url,
            headers={
                "Accept": "application/json",
                "Cache-Control": "no-cache",
            },
            method="GET",
        )
        try:
            with urlopen(
                request,
                timeout=self._timeout,
                context=self._ssl_context,
            ) as response:
                status = getattr(response, "status", None)
                if status != 200:
                    raise PlatformAuthorizationError("platform control plane returned an unexpected status")
                raw = response.read(_MAX_RESPONSE_BYTES + 1)
        except PlatformAuthorizationError:
            raise
        except (HTTPError, URLError, TimeoutError, OSError, ssl.SSLError) as exc:
            raise PlatformAuthorizationError("trusted platform identity provider is unavailable") from exc
        except Exception as exc:
            raise PlatformAuthorizationError("trusted platform identity provider request failed") from exc

        if not isinstance(raw, bytes) or not raw or len(raw) > _MAX_RESPONSE_BYTES:
            raise PlatformAuthorizationError("platform control-plane response size is invalid")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise PlatformAuthorizationError("platform control-plane response is not valid JSON") from exc

        if not isinstance(payload, dict) or set(payload) != {
            "user_id", "user_active", "source", "assignments"
        }:
            raise PlatformAuthorizationError("platform control-plane snapshot shape is invalid")
        response_user_id = _user_id(payload["user_id"], "snapshot user_id")
        if response_user_id != user_id:
            raise PlatformAuthorizationError("platform control-plane snapshot subject mismatch")
        if type(payload["user_active"]) is not bool:
            raise PlatformAuthorizationError("platform control-plane user_active is invalid")
        if payload["source"] != TRUSTED_ASSIGNMENT_SOURCE:
            raise PlatformAuthorizationError("platform control-plane snapshot source is untrusted")
        rows = payload["assignments"]
        if not isinstance(rows, list) or len(rows) > 2:
            raise PlatformAuthorizationError("platform control-plane assignments are invalid")

        assignments = []
        for row in rows:
            if not isinstance(row, dict) or set(row) != {
                "user_id", "principal_code", "scope", "valid_from", "valid_to",
                "status", "revoked_at", "assigned_by_user_id", "source"
            }:
                raise PlatformAuthorizationError("platform control-plane assignment shape is invalid")
            assignments.append(TrustedPlatformAssignment(
                user_id=_user_id(row["user_id"], "assignment user_id"),
                principal_code=_required_string(row["principal_code"], "principal_code"),
                scope=_required_string(row["scope"], "scope"),
                valid_from=_required_string(row["valid_from"], "valid_from"),
                valid_to=row["valid_to"],
                status=_required_string(row["status"], "status"),
                revoked_at=row["revoked_at"],
                assigned_by_user_id=_user_id(row["assigned_by_user_id"], "assigned_by_user_id"),
                source=_required_string(row["source"], "assignment source"),
            ))

        return TrustedPlatformIdentitySnapshot(
            user_id=response_user_id,
            user_active=payload["user_active"],
            source=payload["source"],
            assignments=tuple(assignments),
        )
