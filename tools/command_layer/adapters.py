"""CI-only Web and MCP adapter fixtures for the CLM application boundary.

These adapters are in-process contract fixtures. They are not HTTP/MCP servers,
authentication implementations, or production security boundaries.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping
import uuid

from .core import ActorContext, CommandError, CommandEndpoint, CommandRequest
from .query import QueryEndpoint, QueryRequest, ReadModel


@dataclass(frozen=True)
class ResolvedPrincipal:
    """Principal result supplied by a trusted adapter-side resolver."""

    actor: ActorContext
    service_identity: str


class PrincipalResolver:
    """Adapter contract: resolve trusted identity from an out-of-band credential."""

    def __init__(self, resolve: Callable[[object], ResolvedPrincipal]):
        if not callable(resolve):
            raise ValueError("principal resolver callback is required")
        self.__resolve = resolve

    def resolve(self, credential: object) -> ResolvedPrincipal:
        try:
            principal = self.__resolve(credential)
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError("FORBIDDEN", "trusted principal resolution failed") from exc
        if not isinstance(principal, ResolvedPrincipal):
            raise CommandError("FORBIDDEN", "trusted principal resolution failed")
        if not isinstance(principal.actor, ActorContext):
            raise CommandError("FORBIDDEN", "resolved CLM actor is invalid")
        if not isinstance(principal.service_identity, str) or not principal.service_identity.strip():
            raise CommandError("FORBIDDEN", "resolved service identity is invalid")
        return principal


def _required_mapping(value: object, label: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise CommandError("INVALID_REQUEST", f"{label} must be an object")
    return value


def _uuid7_bytes(value: object, label: str) -> bytes:
    if not isinstance(value, str):
        raise CommandError("INVALID_REQUEST", f"{label} must be a UUID string")
    try:
        parsed = uuid.UUID(value)
    except (ValueError, AttributeError) as exc:
        raise CommandError("INVALID_REQUEST", f"{label} is invalid") from exc
    if parsed.version != 7:
        raise CommandError("INVALID_REQUEST", f"{label} must be UUIDv7")
    return parsed.bytes


def _envelope(payload: object, expected: set[str], label: str) -> Mapping[str, object]:
    data = _required_mapping(payload, label)
    if set(data) != expected:
        raise CommandError("INVALID_REQUEST", f"{label} fields do not match the adapter contract")
    return data


def _application_error(error: CommandError) -> dict[str, object]:
    """Map application failures to stable, non-sensitive adapter responses."""
    # Collapse NOT_FOUND into FORBIDDEN to prevent object-existence probing.
    public_codes = {
        "FORBIDDEN": ("FORBIDDEN", "Request is not authorized"),
        "NOT_FOUND": ("FORBIDDEN", "Request is not authorized"),
        "INVALID_REQUEST": ("INVALID_REQUEST", "Request is invalid"),
        "STATE_CONFLICT": ("STATE_CONFLICT", "Request conflicts with the current state"),
        "DOMAIN_INVARIANT": ("STATE_CONFLICT", "Request conflicts with the current state"),
        "REVIEW_LOCKED": ("STATE_CONFLICT", "Request conflicts with the current state"),
        "CONCURRENCY_RETRY_EXHAUSTED": (
            "STATE_CONFLICT", "Request conflicts with the current state"
        ),
        "INTERNAL_ERROR": ("INTERNAL_ERROR", "Application operation failed"),
    }
    code, message = public_codes.get(
        error.code, ("INTERNAL_ERROR", "Application operation failed")
    )
    return {"ok": False, "error": {"code": code, "message": message}}


class _AdapterBase:
    def __init__(
        self,
        principal_resolver: PrincipalResolver,
        command_endpoint: CommandEndpoint,
        query_endpoint: QueryEndpoint,
    ):
        if not isinstance(principal_resolver, PrincipalResolver):
            raise CommandError("INVALID_REQUEST", "PrincipalResolver is required")
        if not isinstance(command_endpoint, CommandEndpoint):
            raise CommandError("INVALID_REQUEST", "CommandEndpoint is required")
        if not isinstance(query_endpoint, QueryEndpoint):
            raise CommandError("INVALID_REQUEST", "QueryEndpoint is required")
        self.__principal_resolver = principal_resolver
        self.__command_endpoint = command_endpoint
        self.__query_endpoint = query_endpoint

    def _principal(self, credential: object) -> ResolvedPrincipal:
        return self.__principal_resolver.resolve(credential)

    def _command(self, envelope: object, credential: object) -> dict[str, object]:
        try:
            data = _envelope(
                envelope, {"command_name", "project_id", "payload"}, "command envelope"
            )
            if not isinstance(data["command_name"], str):
                raise CommandError("INVALID_REQUEST", "command_name must be a string")
            payload = _required_mapping(data["payload"], "command payload")
            principal = self._principal(credential)
            request = CommandRequest(
                data["command_name"], _uuid7_bytes(data["project_id"], "project_id"), payload
            )
            result = self.__command_endpoint.handle(request, principal.actor)
            return {"ok": True, "data": result}
        except CommandError as exc:
            return _application_error(exc)
        except Exception:
            return _application_error(CommandError("INTERNAL_ERROR", "adapter command handling failed"))

    def _query(self, envelope: object, credential: object) -> dict[str, object]:
        try:
            data = _envelope(
                envelope, {"query_name", "project_id", "filters"}, "query envelope"
            )
            if not isinstance(data["query_name"], str):
                raise CommandError("INVALID_REQUEST", "query_name must be a string")
            filters = _required_mapping(data["filters"], "query filters")
            principal = self._principal(credential)
            request = QueryRequest(
                data["query_name"], _uuid7_bytes(data["project_id"], "project_id"), filters
            )
            result = self.__query_endpoint.handle(request, principal.actor)
            if not isinstance(result, ReadModel):
                raise CommandError("INTERNAL_ERROR", "query endpoint returned an invalid read model")
            return {"ok": True, "data": dict(result.data)}
        except CommandError as exc:
            return _application_error(exc)
        except Exception:
            return _application_error(CommandError("INTERNAL_ERROR", "adapter query handling failed"))


class WebAdapterFixture(_AdapterBase):
    """In-process fixture representing Web delivery without HTTP implementation."""

    def handle_command(self, envelope: object, session_credential: object) -> dict[str, object]:
        return self._command(envelope, session_credential)

    def handle_query(self, envelope: object, session_credential: object) -> dict[str, object]:
        return self._query(envelope, session_credential)


class MCPAdapterFixture(_AdapterBase):
    """In-process fixture representing MCP delivery without MCP protocol implementation."""

    def handle_command(self, envelope: object, client_credential: object) -> dict[str, object]:
        return self._command(envelope, client_credential)

    def handle_query(self, envelope: object, client_credential: object) -> dict[str, object]:
        return self._query(envelope, client_credential)
