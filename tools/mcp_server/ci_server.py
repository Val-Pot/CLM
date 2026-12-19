"""CI-only MCP SDK server scaffold for CLM.

This module is a protocol integration test fixture. It deliberately registers no
business tools and contains no HTTP authentication or production identity provider.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping

from mcp.server import MCPServer

from tools.command_layer.core import ActorContext, CommandError, canonical_uuid_bytes


@dataclass(frozen=True)
class VerifiedExternalIdentity:
    """Identity assertion produced by a test verifier, not by client tool input."""

    issuer: str
    subject: str


class CIIdentityMapper:
    """CI-only issuer/subject mapper to an internal CLM ActorContext.

    The mapper accepts only a VerifiedExternalIdentity object supplied by a trusted
    test verifier. It does not parse or validate bearer tokens and is not production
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


def create_ci_mcp_server() -> MCPServer:
    """Return an official-SDK MCP server with an intentionally empty tool registry."""
    return MCPServer("CLM CI MCP Boundary")


def create_ci_streamable_http_app():
    """Build the SDK's Streamable HTTP ASGI app; no auth or business tools are attached."""
    server = create_ci_mcp_server()
    return server.streamable_http_app(stateless_http=True)
