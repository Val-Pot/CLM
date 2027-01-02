"""CLM application gateway for the private PPAM API.

The gateway is not an MCP tool registrar. Application handlers may use it only
after CLM's authentication middleware has populated request-local identity.
"""
from __future__ import annotations

from typing import Any, Mapping

from .auth import VerifiedExternalIdentity
from .ppam_internal_client import PPAMApplicationClient, PPAMClientError


class PPAMApplicationGateway:
    def __init__(self, client: PPAMApplicationClient):
        self._client = client

    @staticmethod
    def verified_identity(ctx) -> VerifiedExternalIdentity:
        request_context = getattr(ctx, "request_context", None)
        request = getattr(request_context, "request", None)
        scope = getattr(request, "scope", None)
        state = scope.get("state") if isinstance(scope, dict) else None
        identity = state.get("clm_verified_identity") if isinstance(state, dict) else None
        if not isinstance(identity, VerifiedExternalIdentity):
            raise PPAMClientError("FORBIDDEN", "CLM verified identity is unavailable")
        return identity

    async def _call(
        self,
        route: str,
        payload: Mapping[str, Any],
        ctx,
        *,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        return await self._client.call(
            route,
            payload,
            self.verified_identity(ctx),
            idempotency_key=idempotency_key,
        )

    async def create_matching_run(
        self, *, role_assignment_id: str, requirement_profile_id: str,
        requirement_profile_version: int, evaluation_instant: str,
        idempotency_key: str, ctx,
    ) -> dict[str, Any]:
        return await self._call("matching/run", {
            "roleAssignmentId": role_assignment_id,
            "requirementProfileId": requirement_profile_id,
            "requirementProfileVersion": requirement_profile_version,
            "evaluationInstant": evaluation_instant,
        }, ctx, idempotency_key=idempotency_key)

    async def rank_matching_runs(
        self, *, matching_run_ids: list[str], ranking_profile: Mapping[str, Any],
        idempotency_key: str, ctx,
    ) -> dict[str, Any]:
        return await self._call("ranking/run", {
            "matchingRunIds": matching_run_ids,
            "rankingProfile": dict(ranking_profile),
        }, ctx, idempotency_key=idempotency_key)

    async def create_matching_batch(
        self, *, role_assignment_ids: list[str], requirement_profile_id: str,
        requirement_profile_version: int, evaluation_instant: str,
        idempotency_key: str, ctx,
    ) -> dict[str, Any]:
        return await self._call("matching/batch", {
            "roleAssignmentIds": role_assignment_ids,
            "requirementProfileId": requirement_profile_id,
            "requirementProfileVersion": requirement_profile_version,
            "evaluationInstant": evaluation_instant,
        }, ctx, idempotency_key=idempotency_key)

    async def get_matching_run(self, *, run_id: str, ctx) -> dict[str, Any]:
        return await self._call("matching/get", {"runId": run_id}, ctx)

    async def get_ranking_run(self, *, run_id: str, ctx) -> dict[str, Any]:
        return await self._call("ranking/get", {"runId": run_id}, ctx)

    async def start_negotiation(
        self, *, ranking_run_id: str, matching_run_id: str,
        idempotency_key: str, ctx,
    ) -> dict[str, Any]:
        return await self._call("negotiations/start", {
            "rankingRunId": ranking_run_id,
            "matchingRunId": matching_run_id,
        }, ctx, idempotency_key=idempotency_key)

    async def negotiation_command(
        self, *, action: str, session_id: str, idempotency_key: str,
        ctx, **command: Any,
    ) -> dict[str, Any]:
        allowed = {
            "propose": ("propertyId", "value", "expectedPropertyRevision"),
            "counterpropose": ("propertyId", "value", "expectedPropertyRevision"),
            "accept": ("propertyId", "proposalRevision", "expectedPropertyRevision"),
            "reject": ("propertyId", "reason", "expectedPropertyRevision"),
            "withdraw": ("propertyId", "expectedPropertyRevision"),
            "complete": ("expectedSessionRevision",),
        }
        if action not in allowed or set(command) != set(allowed[action]):
            raise PPAMClientError("INVALID_REQUEST", "Negotiation command fields do not match the operation")
        payload = {"sessionId": session_id, **command}
        return await self._call(
            f"negotiations/{action}", payload, ctx,
            idempotency_key=idempotency_key,
        )

    async def get_negotiation(self, *, session_id: str, ctx) -> dict[str, Any]:
        return await self._call("negotiations/get", {"sessionId": session_id}, ctx)

    async def compose_draft(
        self, *, session_id: str, draft_id: str, draft_version: int,
        idempotency_key: str, ctx,
    ) -> dict[str, Any]:
        return await self._call("drafts/compose", {
            "sessionId": session_id,
            "draftId": draft_id,
            "draftVersion": draft_version,
        }, ctx, idempotency_key=idempotency_key)

    async def get_draft(
        self, *, draft_id: str, draft_version: int, ctx,
    ) -> dict[str, Any]:
        return await self._call("drafts/get", {
            "draftId": draft_id,
            "draftVersion": draft_version,
        }, ctx)

    async def get_draft_inclusion(
        self, *, session_id: str, draft_version: int, ctx,
    ) -> dict[str, Any]:
        return await self._call("drafts/inclusion/get", {
            "sessionId": session_id,
            "draftVersion": draft_version,
        }, ctx)

    async def decide_draft_inclusion(
        self, *, session_id: str, draft_version: int, property_id: str,
        decision: str, expected_revision: int, idempotency_key: str,
        ctx, reason: str | None = None,
    ) -> dict[str, Any]:
        if decision not in {"INCLUDE", "EXCLUDE"}:
            raise PPAMClientError("INVALID_REQUEST", "Draft inclusion decision must be INCLUDE or EXCLUDE")
        if not isinstance(expected_revision, int) or isinstance(expected_revision, bool) or expected_revision < 1:
            raise PPAMClientError("INVALID_REQUEST", "Draft inclusion expected revision must be a positive integer")
        if reason is not None and not isinstance(reason, str):
            raise PPAMClientError("INVALID_REQUEST", "Draft inclusion reason must be text or null")
        return await self._call("drafts/inclusion/decide", {
            "sessionId": session_id,
            "draftVersion": draft_version,
            "propertyId": property_id,
            "decision": decision,
            "expectedRevision": expected_revision,
            "reason": reason,
        }, ctx, idempotency_key=idempotency_key)
