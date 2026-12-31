"""CI-only PPAM tools hosted by the existing CLM MCP runtime.

This module is an integration test adapter, not a production registration or
an extension of the CLM production tool catalogue.
"""
from __future__ import annotations

import os
import uuid
from typing import Any

import httpx
import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from tools.command_layer.core import ActorContext, CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.runtime import create_authenticated_streamable_http_app


CI_ISSUER = "https://ci.ppam.test/"
TOKEN_IDENTITIES = {
    "project-token": ("project-owner", frozenset({"clm:mcp"})),
    "candidate-token": ("candidate", frozenset({"clm:mcp"})),
    # Authenticated by CLM for the negative PPAM-domain authorization case.
    "unmapped-ppam-token": ("unmapped-user", frozenset({"clm:mcp"})),
    "no-scope-token": ("project-owner", frozenset()),
}
ACTOR_IDS = {
    "project-owner": uuid.UUID("018f0000-0000-7000-8000-000000000001").bytes,
    "candidate": uuid.UUID("018f0000-0000-7000-8000-000000000002").bytes,
    "unmapped-user": uuid.UUID("018f0000-0000-7000-8000-000000000003").bytes,
}


class CITokenVerifier:
    """Deterministic CI token fixture; never use as production authentication."""

    def verify(self, token: str) -> VerifiedPrincipal | None:
        record = TOKEN_IDENTITIES.get(token)
        if record is None:
            return None
        subject, scopes = record
        return VerifiedPrincipal(
            identity=VerifiedExternalIdentity(CI_ISSUER, subject),
            scopes=scopes,
        )


class CIIdentityResolver:
    """Resolve CI identities to distinct request-local CLM ActorContexts."""

    def resolve(self, identity: VerifiedExternalIdentity) -> ActorContext:
        if identity.issuer != CI_ISSUER or identity.subject not in ACTOR_IDS:
            raise CommandError("FORBIDDEN", "CI identity is not mapped")
        return ActorContext(ACTOR_IDS[identity.subject])


def _reject_unknown_arguments(ctx: Context, allowed: set[str]) -> None:
    """Reject typos before the MCP SDK can silently discard extra arguments."""
    request_context = getattr(ctx, "request_context", None)
    params = getattr(request_context, "params", None)
    if isinstance(params, dict):
        arguments = params.get("arguments", {})
    else:
        arguments = getattr(params, "arguments", {})
    if not isinstance(arguments, dict):
        raise ToolError("INVALID_REQUEST: tool arguments must be an object")
    unknown = set(arguments) - allowed
    if unknown:
        names = ", ".join(sorted(str(name) for name in unknown))
        raise ToolError(f"INVALID_REQUEST: unknown tool argument(s): {names}")


def _strict_tool_schemas(server: MCPServer) -> None:
    """Publish and validate closed input objects for every CI-only PPAM tool."""
    names = (
        "ppam.negotiation.start", "ppam.negotiation.propose",
        "ppam.negotiation.counterpropose", "ppam.negotiation.accept", "ppam.negotiation.complete",
        "ppam.negotiation.get", "ppam.draft.compose", "ppam.draft.get",
    )
    for name in names:
        tool = server._tool_manager.get_tool(name)
        if tool is None:
            raise RuntimeError(f"CI PPAM tool was not registered: {name}")
        model = tool.fn_metadata.arg_model
        model.model_config["extra"] = "forbid"
        model.model_rebuild(force=True)
        tool.parameters["additionalProperties"] = False


class PPAMInternalClient:
    def __init__(self) -> None:
        self.base_url = os.environ.get(
            "PPAM_INTERNAL_URL", "http://127.0.0.1:8081/internal/v1"
        ).rstrip("/")
        self.service_token = os.environ.get("PPAM_CI_SERVICE_TOKEN", "")
        if not self.service_token:
            raise RuntimeError("PPAM_CI_SERVICE_TOKEN is required")
        self.http = httpx.AsyncClient(
            timeout=httpx.Timeout(3.0, connect=1.0),
            limits=httpx.Limits(max_connections=10, max_keepalive_connections=5),
        )

    async def call(
        self,
        path: str,
        payload: dict[str, Any],
        ctx: Context,
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        request = getattr(ctx, "request_context", None)
        http_request = getattr(request, "request", None)
        scope = getattr(http_request, "scope", None)
        state = scope.get("state") if isinstance(scope, dict) else None
        identity = state.get("clm_verified_identity") if isinstance(state, dict) else None
        if not isinstance(identity, VerifiedExternalIdentity):
            raise ToolError("FORBIDDEN: authenticated identity is unavailable")

        envelope: dict[str, Any] = {
            "schema_version": "1",
            "request_id": str(uuid.uuid4()),
            "verified_identity": {
                "issuer": identity.issuer,
                "subject": identity.subject,
            },
            "payload": payload,
        }
        if idempotency_key is not None:
            if not idempotency_key or len(idempotency_key) > 128:
                raise ToolError("INVALID_REQUEST: invalid idempotency key")
            envelope["idempotency_key"] = idempotency_key

        try:
            response = await self.http.post(
                f"{self.base_url}/{path.lstrip('/')}",
                json=envelope,
                headers={
                    "Authorization": f"Bearer {self.service_token}",
                    "Content-Type": "application/json",
                    "X-Request-ID": envelope["request_id"],
                },
            )
        except httpx.TimeoutException:
            raise ToolError("SERVICE_UNAVAILABLE: PPAM request timed out") from None
        except httpx.HTTPError:
            raise ToolError("SERVICE_UNAVAILABLE: PPAM service unavailable") from None

        try:
            body = response.json()
        except ValueError:
            raise ToolError("INTERNAL_ERROR: PPAM returned an invalid response") from None
        if not isinstance(body, dict) or body.get("schema_version") != "1":
            raise ToolError("INTERNAL_ERROR: PPAM response contract mismatch")
        if response.status_code >= 400 or body.get("ok") is not True:
            error = body.get("error", {})
            code = error.get("code", "INTERNAL_ERROR") if isinstance(error, dict) else "INTERNAL_ERROR"
            messages = {
                "FORBIDDEN": "Request is not authorized",
                "PPAM_IDENTITY_NOT_MAPPED": "Request is not authorized",
                "SERVICE_UNAUTHENTICATED": "Service authentication failed",
                "STATE_CONFLICT": "Request conflicts with the current state",
                "DOMAIN_REJECTED": "PPAM rejected the domain operation",
                "NOT_FOUND": "Requested PPAM object was not found",
                "INVALID_REQUEST": "Request is invalid",
            }
            raise ToolError(f"{code}: {messages.get(code, 'PPAM operation failed')}")
        data = body.get("data")
        if not isinstance(data, dict):
            raise ToolError("INTERNAL_ERROR: PPAM response data is invalid")
        return data


def create_ppam_ci_mcp_server(client: PPAMInternalClient | None = None) -> MCPServer:
    """Register only the fixed CI PPAM tools on the shared CLM MCP SDK server."""
    internal = client or PPAMInternalClient()
    server = MCPServer("CLM MCP — PPAM CI Integration")

    @server.tool(name="ppam.negotiation.start", description="CI-only PPAM negotiation start")
    async def negotiation_start(idempotency_key: str, ctx: Context) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"idempotency_key"})
        return await internal.call(
            "negotiations/start", {}, ctx, idempotency_key=idempotency_key
        )

    @server.tool(name="ppam.negotiation.propose", description="CI-only PPAM contractual proposal")
    async def negotiation_propose(
        property_id: str,
        value: int | float,
        expected_property_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"property_id", "value", "expected_property_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/propose",
            {
                "propertyId": property_id,
                "value": value,
                "expectedPropertyRevision": expected_property_revision,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.counterpropose", description="CI-only PPAM contractual counterproposal")
    async def negotiation_counterpropose(
        property_id: str,
        value: int | float,
        expected_property_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"property_id", "value", "expected_property_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/counterpropose",
            {
                "propertyId": property_id,
                "value": value,
                "expectedPropertyRevision": expected_property_revision,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.accept", description="CI-only PPAM proposal acceptance")
    async def negotiation_accept(
        property_id: str,
        proposal_revision: int,
        expected_property_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"property_id", "proposal_revision", "expected_property_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/accept",
            {
                "propertyId": property_id,
                "proposalRevision": proposal_revision,
                "expectedPropertyRevision": expected_property_revision,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.complete", description="CI-only PPAM negotiation completion")
    async def negotiation_complete(
        expected_session_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"expected_session_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/complete",
            {"expectedSessionRevision": expected_session_revision},
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.get", description="CI-only PPAM negotiation state query")
    async def negotiation_get(ctx: Context) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, set())
        return await internal.call("negotiations/get", {}, ctx)

    @server.tool(name="ppam.draft.compose", description="CI-only PPAM non-binding draft composition")
    async def draft_compose(
        draft_id: str,
        draft_version: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"draft_id", "draft_version", "idempotency_key"})
        return await internal.call(
            "drafts/compose",
            {"draftId": draft_id, "draftVersion": draft_version},
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.draft.get", description="CI-only PPAM draft query")
    async def draft_get(ctx: Context) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, set())
        return await internal.call("drafts/get", {}, ctx)

    _strict_tool_schemas(server)
    return server


def create_app():
    server = create_ppam_ci_mcp_server()
    return create_authenticated_streamable_http_app(
        token_verifier=CITokenVerifier(),
        identity_resolver=CIIdentityResolver(),
        server=server,
        required_scope="clm:mcp",
    )


def main() -> None:
    port = int(os.environ.get("CLM_PPAM_MCP_PORT", "8765"))
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
