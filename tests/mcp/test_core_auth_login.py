from __future__ import annotations

import asyncio
import json
import unittest

from tools.command_layer.core import ActorContext, CommandError
from tools.mcp_server.auth import VerifiedExternalIdentity
from tools.mcp_server.core_auth import CoreAuthUser, MockCoreAuthAdapter, MockCoreAuthTransport
from tools.mcp_server.core_auth_login import CLMHMACAccessTokenVerifier, CoreAuthLoginASGI


class Resolver:
    def __init__(self, allowed=True):
        self.allowed = allowed
        self.calls = []

    def resolve(self, identity):
        self.calls.append(identity)
        if not self.allowed:
            raise CommandError("FORBIDDEN", "unmapped")
        return ActorContext(bytes.fromhex("018f0000000070008000000000000042"))


class CoreAuthLoginTests(unittest.TestCase):
    def setUp(self):
        self.issuer = CLMHMACAccessTokenVerifier(
            secret="x" * 48, issuer="https://clm.example.test",
            audience="clm-agent-api", lifetime_seconds=600,
        )
        self.transport = MockCoreAuthTransport((
            CoreAuthUser("core-42", "agent@example.test", "secret"),
        ))
        self.adapter = MockCoreAuthAdapter(self.transport, provider="https://core.example.test")

    def test_clm_token_is_separate_and_resolves_exact_identity(self):
        identity = VerifiedExternalIdentity("https://core.example.test", "core-42")
        token = self.issuer.issue(identity)
        principal = self.issuer.verify(token)
        self.assertEqual(principal.identity, identity)
        self.assertEqual(principal.scopes, frozenset({"clm:mcp", "clm:register"}))
        self.assertIsNone(self.issuer.verify(token + "x"))

    def test_login_returns_only_clm_token_after_mapping(self):
        resolver = Resolver()
        app = CoreAuthLoginASGI(_unused_app, core_adapter=self.adapter,
                                identity_resolver=resolver, token_issuer=self.issuer)
        status, payload = asyncio.run(_request(app, {
            "login": "agent@example.test", "password": "secret", "type": "e-mail"
        }))
        self.assertEqual(status, 200)
        self.assertEqual(payload["token_type"], "Bearer")
        self.assertEqual(payload["scope"], "clm:mcp clm:onboarding clm:register")
        self.assertNotIn("u_hash", payload)
        self.assertNotIn("core", json.dumps(payload).lower())
        self.assertEqual(resolver.calls, [VerifiedExternalIdentity("https://core.example.test", "core-42")])

    def test_unmapped_identity_receives_registration_only_token(self):
        resolver = Resolver(allowed=False)
        app = CoreAuthLoginASGI(_unused_app, core_adapter=self.adapter,
                                identity_resolver=resolver, token_issuer=self.issuer)
        status, payload = asyncio.run(_request(app, {
            "login": "agent@example.test", "password": "secret"
        }))
        self.assertEqual(status, 200)
        self.assertEqual(payload["scope"], "clm:register")
        principal = self.issuer.verify(payload["access_token"])
        self.assertEqual(principal.scopes, frozenset({"clm:register"}))

    def test_wrong_core_password_never_receives_clm_token(self):
        resolver = Resolver()
        app = CoreAuthLoginASGI(_unused_app, core_adapter=self.adapter,
                                identity_resolver=resolver, token_issuer=self.issuer)
        status, payload = asyncio.run(_request(app, {
            "login": "agent@example.test", "password": "wrong"
        }))
        self.assertEqual(status, 401)
        self.assertEqual(payload, {"error": "authentication_failed"})
        self.assertEqual(resolver.calls, [])


async def _unused_app(scope, receive, send):
    raise AssertionError("login path must be handled by CoreAuthLoginASGI")


async def _request(app, payload):
    body = json.dumps(payload).encode()
    messages = [
        {"type": "http.request", "body": body, "more_body": False},
    ]
    sent = []
    async def receive():
        return messages.pop(0)
    async def send(message):
        sent.append(message)
    await app(
        {"type": "http", "path": "/auth/core/login", "method": "POST",
         "headers": [(b"content-type", b"application/json")]},
        receive, send,
    )
    status = sent[0]["status"]
    response = json.loads(sent[1]["body"])
    return status, response


if __name__ == "__main__":
    unittest.main()
