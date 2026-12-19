"""CI-only MCP SDK server and HTTP authentication boundary fixtures.

This module is test/reference code. It contains no production OAuth provider,
token-validation implementation, business tools, or production identity source.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
from typing import Annotated, Mapping, Protocol

from pydantic import BaseModel, ConfigDict, Field

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from tools.command_layer.core import ActorContext, CommandError, canonical_uuid_bytes


_UUID7_PATTERN = (
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-7[0-9a-fA-F]{3}-"
    r"[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
)


class _StrictInputModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class FixedRecordInput(_StrictInputModel):
    """Strict payload for the CI-only fixed record operation."""

    value: str = Field(min_length=1, max_length=200)


class FixedWhoamiFilters(_StrictInputModel):
    """Strict filters for the CI-only fixed whoami query."""

    marker: str | None = Field(default=None, max_length=80)


class FixedRecordResult(BaseModel):
    """Approved public result shape for the CI-only fixed record fixture."""

    model_config = ConfigDict(extra="forbid")

    actor_user_id: str = Field(pattern=r"^[0-9a-fA-F]{12}7[0-9a-fA-F]{3}[89aAbB][0-9a-fA-F]{15}$")
    value: str = Field(min_length=1, max_length=200)


class FixedWhoamiResult(BaseModel):
    """Approved minimized result shape for the CI-only fixed query fixture."""

    model_config = ConfigDict(extra="forbid")

    actor_user_id: str = Field(pattern=r"^[0-9a-fA-F]{12}7[0-9a-fA-F]{3}[89aAbB][0-9a-fA-F]{15}$")
    label: str = Field(min_length=1, max_length=120)
    marker: str | None = Field(max_length=80)





def _bounded_json_value(
    value,
    *,
    max_depth: int = 8,
    max_nodes: int = 512,
    max_string_chars: int = 4096,
    max_serialized_bytes: int = 16384,
):
    """Return a bounded JSON-safe copy; reject arbitrary Python objects and cycles."""
    nodes = 0

    def visit(item, depth: int):
        nonlocal nodes
        nodes += 1
        if nodes > max_nodes:
            raise ValueError("result exceeds the JSON node limit")
        if depth > max_depth:
            raise ValueError("result exceeds the JSON nesting limit")
        if item is None or isinstance(item, bool):
            return item
        if isinstance(item, int) and not isinstance(item, bool):
            return item
        if isinstance(item, float):
            if not math.isfinite(item):
                raise ValueError("non-finite numbers are not valid JSON results")
            return item
        if isinstance(item, str):
            if len(item) > max_string_chars:
                raise ValueError("result string exceeds the length limit")
            return item
        if isinstance(item, list):
            return [visit(child, depth + 1) for child in item]
        if isinstance(item, dict):
            normalized = {}
            for key, child in item.items():
                if not isinstance(key, str):
                    raise ValueError("JSON object keys must be strings")
                if len(key) > max_string_chars:
                    raise ValueError("result key exceeds the length limit")
                normalized[key] = visit(child, depth + 1)
            return normalized
        raise ValueError(f"unsupported JSON result type: {type(item).__name__}")

    normalized = visit(value, 0)
    encoded = json.dumps(
        normalized, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    ).encode("utf-8")
    if len(encoded) > max_serialized_bytes:
        raise ValueError("serialized result exceeds the byte limit")
    return normalized


def _bounded_json_input(value, *, field_name: str):
    """Validate and detach a bounded JSON request object before endpoint dispatch."""
    try:
        normalized = _bounded_json_value(value)
    except (TypeError, ValueError, RecursionError):
        raise CommandError(
            "INVALID_REQUEST",
            f"{field_name} exceeds the supported JSON input limits",
        ) from None
    if not isinstance(normalized, dict):
        raise CommandError("INVALID_REQUEST", f"{field_name} must be a JSON object")
    return normalized


@dataclass(frozen=True)
class VerifiedExternalIdentity:
    """Identity assertion returned by a trusted token verifier."""

    issuer: str
    subject: str


@dataclass(frozen=True)
class CITestPrincipal:
    """CI-only verified principal with transport-level scopes."""

    identity: VerifiedExternalIdentity
    scopes: frozenset[str]


class TokenVerifier(Protocol):
    """Trusted boundary expected to verify token signature, issuer, audience and time."""

    def verify(self, token: str) -> CITestPrincipal | None:
        """Return a verified principal, or None for an invalid token."""
        ...


class CIIdentityMapper:
    """CI-only issuer/subject mapper to an internal CLM ActorContext.

    This mapper does not parse or validate bearer tokens and is not production
    authentication code.
    """

    def __init__(self, identities: Mapping[tuple[str, str], bytes]):
        self.__identities = dict(identities)
        if not self.__identities:
            raise ValueError("at least one CI identity mapping is required")
        for (issuer, subject), user_id in self.__identities.items():
            if not issuer or not subject:
                raise ValueError("issuer and subject must be non-empty")
            canonical_uuid_bytes(user_id)

    def resolve(self, identity: VerifiedExternalIdentity) -> ActorContext:
        if not isinstance(identity, VerifiedExternalIdentity):
            raise CommandError("FORBIDDEN", "verified external identity is required")
        user_id = self.__identities.get((identity.issuer, identity.subject))
        if user_id is None:
            raise CommandError("FORBIDDEN", "external identity is not mapped to a CLM User")
        return ActorContext(user_id)


class CIBearerAuthMiddleware:
    """CI-only ASGI middleware enforcing bearer authentication on every HTTP request.

    The verifier is injected and must return a verified principal. This middleware
    does not implement JWT/OAuth cryptography. The authenticated ActorContext is
    stored on the individual ASGI request scope, never in shared server state.
    """

    def __init__(
        self,
        app,
        *,
        token_verifier: TokenVerifier,
        identity_mapper: CIIdentityMapper,
        required_scope: str = "clm:mcp",
    ):
        if not callable(getattr(token_verifier, "verify", None)):
            raise TypeError("token_verifier.verify is required")
        if not isinstance(identity_mapper, CIIdentityMapper):
            raise TypeError("CIIdentityMapper is required")
        if not required_scope:
            raise ValueError("required transport scope is required")
        self.app = app
        self.token_verifier = token_verifier
        self.identity_mapper = identity_mapper
        self.required_scope = required_scope

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        authorization = [
            value.decode("latin-1")
            for name, value in scope.get("headers", [])
            if name.lower() == b"authorization"
        ]
        if len(authorization) != 1:
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        scheme, separator, token = authorization[0].partition(" ")
        if scheme.lower() != "bearer" or not separator or not token.strip():
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        try:
            principal = self.token_verifier.verify(token.strip())
        except Exception:
            principal = None
        if not isinstance(principal, CITestPrincipal):
            await self._reject(send, 401, "invalid_token", "Authentication required")
            return

        if self.required_scope not in principal.scopes:
            await self._reject(send, 403, "insufficient_scope", "Insufficient transport scope")
            return

        try:
            actor = self.identity_mapper.resolve(principal.identity)
        except CommandError:
            await self._reject(send, 403, "insufficient_scope", "Identity is not mapped")
            return
        except Exception:
            await self._reject(send, 503, "server_error", "Authentication service temporarily unavailable")
            return

        # ASGI scope is per request. Copy state before adding trusted identity data.
        request_scope = dict(scope)
        request_scope["state"] = dict(scope.get("state", {}))
        request_scope["state"]["clm_verified_identity"] = principal.identity
        request_scope["state"]["clm_actor"] = actor
        await self.app(request_scope, receive, send)

    @staticmethod
    async def _reject(send, status: int, error: str, description: str):
        body = json.dumps(
            {"error": error, "error_description": description},
            separators=(",", ":"),
        ).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
            (b"cache-control", b"no-store"),
        ]
        if status == 401:
            headers.append((b"www-authenticate", b'Bearer error="invalid_token"'))
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": body})


def create_ci_mcp_server() -> MCPServer:
    """Return an official-SDK MCP server with an intentionally empty tool registry."""
    return MCPServer("CLM CI MCP Boundary")


def create_ci_streamable_http_app(server: MCPServer | None = None):
    """Build the SDK Streamable HTTP ASGI app, optionally from a supplied test server."""
    selected_server = server or create_ci_mcp_server()
    return selected_server.streamable_http_app(stateless_http=True)


def create_ci_authenticated_streamable_http_app(
    server: MCPServer,
    *,
    token_verifier: TokenVerifier,
    identity_mapper: CIIdentityMapper,
):
    """Wrap the SDK app in the CI-only per-request bearer authentication boundary."""
    protocol_app = create_ci_streamable_http_app(server)
    return CIBearerAuthMiddleware(
        protocol_app,
        token_verifier=token_verifier,
        identity_mapper=identity_mapper,
    )

def _actor_from_mcp_context(ctx) -> ActorContext:
    """Read only the authenticated actor attached to this HTTP request scope."""
    request_context = getattr(ctx, "request_context", None)
    request = getattr(request_context, "request", None)
    scope = getattr(request, "scope", None)
    state = scope.get("state") if isinstance(scope, dict) else None
    actor = state.get("clm_actor") if isinstance(state, dict) else None
    if not isinstance(actor, ActorContext):
        raise CommandError("FORBIDDEN", "authenticated request actor is unavailable")
    return actor


def _reject_transport_identity_fields(value, path: str = "payload") -> None:
    """Reject client attempts to smuggle trusted identity/ACL selectors in payloads."""
    reserved = {
        "actor", "actor_id", "actor_user_id", "user_id",
        "submitter", "submitter_id", "submitter_user_id", "submitted_by_user_id",
        "role", "role_id", "role_assignment_id",
        "permission", "permission_code", "permission_id",
        "grant", "grant_id", "grant_scope", "authorization_scope",
        "delegation", "delegation_id", "delegation_scope",
        "service_identity", "trusted_identity",
    }
    if isinstance(value, Mapping):
        for key, nested in value.items():
            if isinstance(key, str) and key.lower() in reserved:
                raise CommandError(
                    "INVALID_REQUEST",
                    f"{path} contains a reserved trusted-context field",
                )
            _reject_transport_identity_fields(nested, f"{path}.{key}")
    elif isinstance(value, (list, tuple)):
        for index, nested in enumerate(value):
            _reject_transport_identity_fields(nested, f"{path}[{index}]")


def create_ci_endpoint_test_server(*, command_endpoint, query_endpoint) -> MCPServer:
    """Create an explicit CI-only MCP server wired to real CI Command/Query endpoints.

    The registered ci_test.* tools are test fixtures, not production allow-list
    entries. The default server factory above continues to expose zero tools.
    """
    from tools.command_layer.core import CommandEndpoint, CommandRequest
    from tools.command_layer.query import QueryEndpoint, QueryRequest, ReadModel

    if not isinstance(command_endpoint, CommandEndpoint):
        raise CommandError("INVALID_REQUEST", "CI CommandEndpoint is required")
    if not isinstance(query_endpoint, QueryEndpoint):
        raise CommandError("INVALID_REQUEST", "CI QueryEndpoint is required")

    server = MCPServer("CLM CI Application Boundary")

    def invoke_command(command_name, project_id, payload, ctx):
        try:
            actor = _actor_from_mcp_context(ctx)
            payload = _bounded_json_input(payload, field_name="payload")
            _reject_transport_identity_fields(payload)
            request = CommandRequest(
                command_name=command_name,
                project_id=canonical_uuid_bytes(project_id),
                payload=payload,
            )
            result = command_endpoint.handle(request, actor)
            safe_result = _bounded_json_value(result)
            return {"ok": True, "data": safe_result}
        except CommandError as error:
            public_codes = {"FORBIDDEN", "INVALID_REQUEST", "STATE_CONFLICT"}
            code = error.code if error.code in public_codes else "INTERNAL_ERROR"
            descriptions = {
                "FORBIDDEN": "Request is not authorized",
                "INVALID_REQUEST": "Request is invalid",
                "STATE_CONFLICT": "Request conflicts with the current state",
                "INTERNAL_ERROR": "Application operation failed",
            }
            raise ToolError(f"{code}: {descriptions[code]}") from error
        except Exception as error:
            raise ToolError("INTERNAL_ERROR: Application operation failed") from error

    def invoke_query(query_name, project_id, filters, ctx):
        try:
            actor = _actor_from_mcp_context(ctx)
            filters = _bounded_json_input(filters, field_name="filters")
            _reject_transport_identity_fields(filters, "filters")
            request = QueryRequest(
                query_name=query_name,
                project_id=canonical_uuid_bytes(project_id),
                filters=filters,
            )
            result = query_endpoint.handle(request, actor)
            if not isinstance(result, ReadModel):
                raise CommandError("INTERNAL_ERROR", "query endpoint returned an invalid read model")
            safe_result = _bounded_json_value(dict(result.data))
            return {"ok": True, "data": safe_result}
        except CommandError as error:
            public_codes = {"FORBIDDEN", "INVALID_REQUEST", "STATE_CONFLICT"}
            code = error.code if error.code in public_codes else "INTERNAL_ERROR"
            descriptions = {
                "FORBIDDEN": "Request is not authorized",
                "INVALID_REQUEST": "Request is invalid",
                "STATE_CONFLICT": "Request conflicts with the current state",
                "INTERNAL_ERROR": "Application operation failed",
            }
            raise ToolError(f"{code}: {descriptions[code]}") from error
        except Exception as error:
            raise ToolError("INTERNAL_ERROR: Application operation failed") from error

    @server.tool(name="ci_test.command", description="CI-only generic command endpoint probe; not a production tool")
    def command_tool(
        command_name: str,
        project_id: str,
        payload: dict[str, object],
        ctx: Context,
    ) -> dict[str, object]:
        return invoke_command(command_name, project_id, payload, ctx)

    @server.tool(name="ci_test.query", description="CI-only generic query endpoint probe; not a production tool")
    def query_tool(
        query_name: str,
        project_id: str,
        filters: dict[str, object],
        ctx: Context,
    ) -> dict[str, object]:
        return invoke_query(query_name, project_id, filters, ctx)

    @server.tool(name="ci_test.record_fixed", description="CI-only fixed mapping to the ci_test.record command")
    def record_fixed_tool(
        project_id: Annotated[str, Field(pattern=_UUID7_PATTERN)],
        payload: FixedRecordInput,
        ctx: Context,
    ) -> FixedRecordResult:
        result = invoke_command(
            "ci_test.record",
            project_id,
            payload.model_dump(mode="json"),
            ctx,
        )
        try:
            dto = FixedRecordResult.model_validate(result["data"])
            _bounded_json_value(dto.model_dump(mode="json"))
            return dto
        except Exception as error:
            raise ToolError("INTERNAL_ERROR: command result does not match its bounded approved DTO") from error

    @server.tool(name="ci_test.whoami_fixed", description="CI-only fixed mapping to the ci_test.whoami query")
    def whoami_fixed_tool(
        project_id: Annotated[str, Field(pattern=_UUID7_PATTERN)],
        filters: FixedWhoamiFilters,
        ctx: Context,
    ) -> FixedWhoamiResult:
        result = invoke_query(
            "ci_test.whoami",
            project_id,
            filters.model_dump(mode="json", exclude_none=True),
            ctx,
        )
        try:
            dto = FixedWhoamiResult.model_validate(result["data"])
            _bounded_json_value(dto.model_dump(mode="json"))
            return dto
        except Exception as error:
            raise ToolError("INTERNAL_ERROR: query result does not match its bounded approved ReadModel DTO") from error

    return server
