"""CI-only PPAM tools hosted by the existing CLM MCP runtime.

This module is an integration test adapter, not a production registration or
an extension of the CLM production tool catalogue.
"""
from __future__ import annotations

import logging
import os
import uuid
from typing import Any

import uvicorn
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from tools.command_layer.core import ActorContext, CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity, VerifiedPrincipal
from tools.mcp_server.ppam_internal_client import PPAMApplicationClient, PPAMClientError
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
        "ppam.matching.run", "ppam.ranking.run", "ppam.ranking.get",
        "ppam.negotiation.start", "ppam.negotiation.propose",
        "ppam.negotiation.counterpropose", "ppam.negotiation.accept", "ppam.negotiation.complete",
        "ppam.negotiation.get", "ppam.draft.compose", "ppam.draft.get",
        "ppam.draft.inclusion.get", "ppam.draft.inclusion.decide",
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
    """CI-only MCP adapter using the same signed client as the CLM application."""

    def __init__(self) -> None:
        self.client = PPAMApplicationClient.from_environment()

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
        try:
            return await self.client.call(
                path, payload, identity, idempotency_key=idempotency_key,
            )
        except PPAMClientError as error:
            logging.getLogger(__name__).warning("PPAM private transport diagnostic: %s", error)
            messages = {
                "FORBIDDEN": "Request is not authorized",
                "PPAM_IDENTITY_NOT_MAPPED": "Request is not authorized",
                "SERVICE_UNAUTHENTICATED": "Service authentication failed",
                "STATE_CONFLICT": "Request conflicts with the current state",
                "IDEMPOTENCY_CONFLICT": "Idempotency key conflicts with an earlier command",
                "DOMAIN_REJECTED": "PPAM rejected the domain operation",
                "NOT_FOUND": "Requested PPAM object was not found",
                "INVALID_REQUEST": "Request is invalid",
                "OUTCOME_UNKNOWN": "PPAM command outcome is unknown; resolve state before retrying",
            }
            raise ToolError(f"{error.code}: {messages.get(error.code, 'PPAM operation failed')}") from None


def create_ppam_ci_mcp_server(client: PPAMInternalClient | None = None) -> MCPServer:
    """Register only the fixed CI PPAM tools on the shared CLM MCP SDK server."""
    internal = client or PPAMInternalClient()
    server = MCPServer("CLM MCP — PPAM CI Integration")

    @server.tool(name="ppam.matching.run", description="CI-only PPAM matching from persisted source snapshots")
    async def matching_run(
        role_assignment_id: str,
        requirement_profile_id: str,
        requirement_profile_version: int,
        evaluation_instant: str,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {
            "role_assignment_id", "requirement_profile_id",
            "requirement_profile_version", "evaluation_instant", "idempotency_key",
        })
        return await internal.call(
            "matching/run",
            {
                "roleAssignmentId": role_assignment_id,
                "requirementProfileId": requirement_profile_id,
                "requirementProfileVersion": requirement_profile_version,
                "evaluationInstant": evaluation_instant,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.ranking.run", description="CI-only PPAM ranking from persisted MatchingRuns")
    async def ranking_run(
        matching_run_ids: list[str],
        ranking_profile: dict[str, Any],
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {
            "matching_run_ids", "ranking_profile", "idempotency_key",
        })
        return await internal.call(
            "ranking/run",
            {"matchingRunIds": matching_run_ids, "rankingProfile": ranking_profile},
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.ranking.get", description="CI-only persisted PPAM ranking read")
    async def ranking_get(run_id: str, ctx: Context) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"run_id"})
        return await internal.call("ranking/get", {"runId": run_id}, ctx)

    @server.tool(name="ppam.negotiation.start", description="CI-only ranked PPAM negotiation start")
    async def negotiation_start(
        ranking_run_id: str, matching_run_id: str,
        idempotency_key: str, ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"ranking_run_id", "matching_run_id", "idempotency_key"})
        return await internal.call(
            "negotiations/start",
            {"rankingRunId": ranking_run_id, "matchingRunId": matching_run_id},
            ctx, idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.propose", description="CI-only PPAM contractual proposal")
    async def negotiation_propose(
        session_id: str,
        property_id: str,
        value: int | float,
        expected_property_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"session_id", "property_id", "value", "expected_property_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/propose",
            {
                "sessionId": session_id,
                "propertyId": property_id,
                "value": value,
                "expectedPropertyRevision": expected_property_revision,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.counterpropose", description="CI-only PPAM contractual counterproposal")
    async def negotiation_counterpropose(
        session_id: str,
        property_id: str,
        value: int | float,
        expected_property_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"session_id", "property_id", "value", "expected_property_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/counterpropose",
            {
                "sessionId": session_id,
                "propertyId": property_id,
                "value": value,
                "expectedPropertyRevision": expected_property_revision,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.accept", description="CI-only PPAM proposal acceptance")
    async def negotiation_accept(
        session_id: str,
        property_id: str,
        proposal_revision: int,
        expected_property_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"session_id", "property_id", "proposal_revision", "expected_property_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/accept",
            {
                "sessionId": session_id,
                "propertyId": property_id,
                "proposalRevision": proposal_revision,
                "expectedPropertyRevision": expected_property_revision,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.complete", description="CI-only PPAM negotiation completion")
    async def negotiation_complete(
        session_id: str,
        expected_session_revision: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"session_id", "expected_session_revision", "idempotency_key"})
        return await internal.call(
            "negotiations/complete",
            {"sessionId": session_id, "expectedSessionRevision": expected_session_revision},
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.negotiation.get", description="CI-only PPAM negotiation state query")
    async def negotiation_get(session_id: str, ctx: Context) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"session_id"})
        return await internal.call("negotiations/get", {"sessionId": session_id}, ctx)

    @server.tool(name="ppam.draft.compose", description="CI-only PPAM non-binding draft composition")
    async def draft_compose(
        session_id: str,
        draft_id: str,
        draft_version: int,
        idempotency_key: str,
        ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"session_id", "draft_id", "draft_version", "idempotency_key"})
        return await internal.call(
            "drafts/compose",
            {"sessionId": session_id, "draftId": draft_id, "draftVersion": draft_version},
            ctx,
            idempotency_key=idempotency_key,
        )

    @server.tool(name="ppam.draft.get", description="CI-only PPAM draft query")
    async def draft_get(draft_id: str, draft_version: int, ctx: Context) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"draft_id", "draft_version"})
        return await internal.call("drafts/get", {"draftId": draft_id, "draftVersion": draft_version}, ctx)

    @server.tool(name="ppam.draft.inclusion.get", description="CI-only durable PPAM draft inclusion snapshot query")
    async def draft_inclusion_get(
        session_id: str, draft_version: int, ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {"session_id", "draft_version"})
        return await internal.call(
            "drafts/inclusion/get",
            {"sessionId": session_id, "draftVersion": draft_version},
            ctx,
        )

    @server.tool(name="ppam.draft.inclusion.decide", description="CI-only project-side PPAM draft inclusion decision")
    async def draft_inclusion_decide(
        session_id: str, draft_version: int, property_id: str,
        decision: str, expected_revision: int, reason: str | None,
        idempotency_key: str, ctx: Context,
    ) -> dict[str, Any]:
        _reject_unknown_arguments(ctx, {
            "session_id", "draft_version", "property_id", "decision",
            "expected_revision", "reason", "idempotency_key",
        })
        return await internal.call(
            "drafts/inclusion/decide",
            {
                "sessionId": session_id,
                "draftVersion": draft_version,
                "propertyId": property_id,
                "decision": decision,
                "expectedRevision": expected_revision,
                "reason": reason,
            },
            ctx,
            idempotency_key=idempotency_key,
        )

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
