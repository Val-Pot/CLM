"""Core Auth API adapter and deterministic mock for the CLM identity pilot.

The mock follows the existing Core two-step login protocol. It is deliberately
not an OIDC/JWT implementation and does not issue CLM credentials. A successful
Core exchange returns only a verified external identity for the existing CLM
identity resolver.
"""
from __future__ import annotations

from dataclasses import dataclass
import secrets
from typing import Mapping, Protocol

from .auth import VerifiedExternalIdentity


class CoreAuthError(Exception):
    """Base class for safe Core authentication failures."""


class CoreCredentialsRejected(CoreAuthError):
    """Core rejected credentials or an invalid Core credential pair."""


class CoreAuthUnavailable(CoreAuthError):
    """Core transport or response is unavailable or malformed."""


class CoreAuthTransport(Protocol):
    """Small transport port matching the existing form-POST Core API."""

    def post_form(self, endpoint: str, data: Mapping[str, str]) -> Mapping[str, object]:
        """POST application/x-www-form-urlencoded data and return decoded JSON."""
        ...


@dataclass(frozen=True)
class CoreAuthUser:
    """Synthetic user fixture; subject is the exact stable Core user ID string."""

    user_id: str
    login: str
    password: str
    email: str | None = None
    active: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.user_id, str) or not self.user_id or len(self.user_id) > 2048:
            raise ValueError("Core user_id must be a non-empty exact string")
        if not isinstance(self.login, str) or not self.login:
            raise ValueError("Core login is required")
        if not isinstance(self.password, str) or not self.password:
            raise ValueError("Core password is required")
        if self.email is not None and (not isinstance(self.email, str) or len(self.email) > 320):
            raise ValueError("Core email is invalid")


class MockCoreAuthTransport:
    """In-memory Core API emulator used only by deterministic tests.

    It models the legacy /auth -> /token -> /user/authorized -> /logout
    sequence. It is not a deployable authentication service and stores no
    credentials outside the process.
    """

    def __init__(self, users: tuple[CoreAuthUser, ...]):
        self._users = {user.login: user for user in users}
        if len(self._users) != len(users):
            raise ValueError("mock Core logins must be unique")
        self._challenges: dict[str, CoreAuthUser] = {}
        self._tokens: dict[str, tuple[str, CoreAuthUser]] = {}
        self.calls: list[str] = []

    def post_form(self, endpoint: str, data: Mapping[str, str]) -> Mapping[str, object]:
        self.calls.append(endpoint)
        if endpoint == "/auth":
            login, password = data.get("login"), data.get("password")
            user = self._users.get(login) if isinstance(login, str) else None
            if user is None or user.password != password or not user.active:
                return {"code": "401", "status": "error", "message": "authentication rejected"}
            challenge = secrets.token_urlsafe(24)
            self._challenges[challenge] = user
            return {
                "code": "200", "status": "success", "auth_hash": challenge,
                "auth_user": {"u_id": user.user_id},
            }
        if endpoint == "/token":
            challenge = data.get("auth_hash")
            user = self._challenges.pop(challenge, None) if isinstance(challenge, str) else None
            if user is None:
                return {"code": "401", "status": "error", "message": "challenge rejected"}
            token, u_hash = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
            self._tokens[token] = (u_hash, user)
            return {
                "code": "200", "status": "success",
                "data": {"token": token, "u_hash": u_hash},
                "auth_user": {"u_id": user.user_id},
            }
        if endpoint == "/user/authorized":
            token, u_hash = data.get("token"), data.get("u_hash")
            record = self._tokens.get(token) if isinstance(token, str) else None
            if record is None or not secrets.compare_digest(record[0], str(u_hash or "")):
                return {"code": "401", "status": "error", "message": "credential pair rejected"}
            user = record[1]
            if not user.active:
                return {"code": "403", "status": "error", "message": "user disabled"}
            return {
                "code": "200", "status": "success",
                "data": {"u_id": user.user_id, "u_email": user.email},
            }
        if endpoint == "/logout":
            token = data.get("token")
            if isinstance(token, str):
                self._tokens.pop(token, None)
            return {"code": "200", "status": "success"}
        raise CoreAuthUnavailable("unsupported Core auth endpoint")


class CoreAuthAdapter:
    """Authenticate against the Core API protocol and return a verified identity.

    The adapter intentionally does not map users, provision CLM accounts, infer
    CLM roles, or issue a CLM token. Those responsibilities remain in CLM.
    """

    def __init__(self, transport: CoreAuthTransport, *, provider: str):
        if not callable(getattr(transport, "post_form", None)):
            raise TypeError("Core auth transport is required")
        if not isinstance(provider, str) or not provider or len(provider) > 2048:
            raise ValueError("stable Core provider identifier is required")
        self._transport = transport
        self._provider = provider

    @staticmethod
    def _success(response: Mapping[str, object], step: str) -> None:
        if not isinstance(response, Mapping):
            raise CoreAuthUnavailable(f"Core {step} response is malformed")
        if response.get("status") == "error" or str(response.get("code", "")).startswith("4"):
            raise CoreCredentialsRejected(f"Core {step} was rejected")
        if str(response.get("code")) != "200":
            raise CoreAuthUnavailable(f"Core {step} response is incomplete")

    def authenticate(self, *, login: str, password: str, login_type: str = "e-mail") -> VerifiedExternalIdentity:
        if not all(isinstance(value, str) and value for value in (login, password, login_type)):
            raise CoreCredentialsRejected("Core credentials are required")
        token: str | None = None
        u_hash: str | None = None
        reset_transport = getattr(self._transport, "reset", None)
        if callable(reset_transport):
            reset_transport()
        try:
            first = self._transport.post_form(
                "/auth", {"login": login, "password": password, "type": login_type}
            )
            self._success(first, "auth")
            auth_hash = first.get("auth_hash")
            auth_user = first.get("auth_user")
            first_user_id = auth_user.get("u_id") if isinstance(auth_user, Mapping) else None
            if not isinstance(auth_hash, str) or not auth_hash or not isinstance(first_user_id, str) or not first_user_id:
                raise CoreAuthUnavailable("Core auth response has no stable user identity")
            second = self._transport.post_form("/token", {"auth_hash": auth_hash})
            self._success(second, "token")
            token_data = second.get("data")
            token = token_data.get("token") if isinstance(token_data, Mapping) else None
            u_hash = token_data.get("u_hash") if isinstance(token_data, Mapping) else None
            second_user = second.get("auth_user")
            second_user_id = second_user.get("u_id") if isinstance(second_user, Mapping) else first_user_id
            if not isinstance(token, str) or not token or not isinstance(u_hash, str) or not u_hash:
                raise CoreAuthUnavailable("Core token response is incomplete")
            if second_user_id != first_user_id:
                raise CoreAuthUnavailable("Core identity changed during authentication")
            third = self._transport.post_form(
                "/user/authorized", {"token": token, "u_hash": u_hash}
            )
            self._success(third, "user/authorized")
            profile = third.get("data")
            subject = profile.get("u_id") if isinstance(profile, Mapping) else None
            if not isinstance(subject, str) or not subject or subject != first_user_id:
                raise CoreAuthUnavailable("Core authorized-user response has no matching stable identity")
            return VerifiedExternalIdentity(self._provider, subject)
        except CoreAuthError:
            raise
        except Exception as exc:
            raise CoreAuthUnavailable("Core authentication exchange failed") from exc
        finally:
            if token is not None:
                try:
                    self._transport.post_form("/logout", {"token": token, "u_hash": u_hash or ""})
                except Exception:
                    # Logout cleanup must not turn a successful identity proof into
                    # an ambiguous result; production adapter must report cleanup
                    # failures to its operational telemetry without exposing secrets.
                    pass
            if callable(reset_transport):
                reset_transport()


class MockCoreAuthAdapter(CoreAuthAdapter):
    """Named test fixture adapter; production uses CoreAuthAdapter with HTTPS transport."""

