from __future__ import annotations

import asyncio
import json
import unittest

from tools.mcp_server.auth import VerifiedExternalIdentity
from tools.mcp_server.core_auth_login import CLMHMACAccessTokenVerifier
from tools.mcp_server.auth import BearerTokenAuthMiddleware


class RegistrationScopeTransportBoundaryTests(unittest.TestCase):
    def test_registration_only_token_cannot_enter_mcp_transport(self):
        issuer = CLMHMACAccessTokenVerifier(
            secret="s" * 48,
            issuer="https://clm.example.test",
            audience="clm-agent-api",
        )
        token = issuer.issue(
            VerifiedExternalIdentity("https://core.example.test", "new-user"),
            scopes=frozenset({"clm:register"}),
        )
        reached = []

        async def protected_app(scope, receive, send):
            reached.append(True)
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b'{"ok":true}'})

        middleware = BearerTokenAuthMiddleware(
            protected_app,
            token_verifier=issuer,
            identity_resolver=_MustNotResolve(),
            required_scope="clm:mcp",
        )
        status, body = asyncio.run(_request(middleware, token))
        self.assertEqual(status, 403)
        self.assertEqual(body["error"], "insufficient_scope")
        self.assertEqual(reached, [])

    def test_mcp_scope_token_passes_scope_gate_and_resolves_identity(self):
        issuer = CLMHMACAccessTokenVerifier(
            secret="s" * 48,
            issuer="https://clm.example.test",
            audience="clm-agent-api",
        )
        token = issuer.issue(
            VerifiedExternalIdentity("https://core.example.test", "mapped-user"),
            scopes=frozenset({"clm:mcp", "clm:register"}),
        )
        reached = []

        async def protected_app(scope, receive, send):
            reached.append(scope["state"]["clm_actor"].actor_user_id)
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b'{"ok":true}'})

        middleware = BearerTokenAuthMiddleware(
            protected_app,
            token_verifier=issuer,
            identity_resolver=_Resolver(),
            required_scope="clm:mcp",
        )
        status, body = asyncio.run(_request(middleware, token))
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(len(reached), 1)


class _MustNotResolve:
    def resolve(self, identity):
        raise AssertionError("registration-only token must be rejected before identity resolution")


class _Resolver:
    def resolve(self, identity):
        from tools.command_layer.core import ActorContext
        return ActorContext(bytes.fromhex("018f0000000070008000000000000042"))


async def _request(app, token):
    messages = [{"type": "http.request", "body": b"", "more_body": False}]
    sent = []

    async def receive():
        return messages.pop(0)

    async def send(message):
        sent.append(message)

    await app(
        {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "headers": [(b"authorization", f"Bearer {token}".encode("ascii"))],
        },
        receive,
        send,
    )
    status = sent[0]["status"]
    body = json.loads(sent[1]["body"]) if sent[1].get("body") else {}
    return status, body


if __name__ == "__main__":
    unittest.main()
