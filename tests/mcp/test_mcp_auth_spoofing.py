"""Regression tests proving client-controlled identity data cannot set CLM actors."""
import unittest

from tools.command_layer.core import ActorContext, CommandError
from tools.mcp_server.auth import (
    BearerTokenAuthMiddleware,
    VerifiedExternalIdentity,
    VerifiedPrincipal,
)


ALICE = bytes.fromhex("018f0000000070008000000000000001")


class FixedVerifier:
    def verify(self, token):
        if token != "valid":
            return None
        return VerifiedPrincipal(
            VerifiedExternalIdentity("https://issuer.example", "alice-sub"),
            frozenset({"clm:mcp"}),
        )


class FixedResolver:
    def resolve(self, identity):
        if (identity.issuer, identity.subject) != (
            "https://issuer.example", "alice-sub"
        ):
            raise CommandError("FORBIDDEN", "unmapped")
        return ActorContext(ALICE)


class MCPAuthSpoofingGuardrailTests(unittest.IsolatedAsyncioTestCase):
    async def _invoke(self, *, headers, query_string=b"", state=None):
        captured = {}

        async def app(scope, receive, send):
            captured["scope"] = scope
            await send({
                "type": "http.response.start",
                "status": 200,
                "headers": [],
            })
            await send({"type": "http.response.body", "body": b"ok"})

        middleware = BearerTokenAuthMiddleware(
            app,
            token_verifier=FixedVerifier(),
            identity_resolver=FixedResolver(),
        )
        messages = []

        async def receive():
            return {"type": "http.request", "body": b"", "more_body": False}

        async def send(message):
            messages.append(message)

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/mcp",
            "query_string": query_string,
            "headers": headers,
            "state": state or {},
        }
        await middleware(scope, receive, send)
        status = next(m["status"] for m in messages if m["type"] == "http.response.start")
        return status, captured.get("scope"), messages

    async def test_client_identity_headers_cannot_override_resolved_actor(self):
        status, request_scope, _ = await self._invoke(
            headers=[
                (b"authorization", b"Bearer valid"),
                (b"x-clm-user-id", b"attacker-user"),
                (b"x-user-id", b"attacker-user"),
                (b"x-actor-id", b"attacker-actor"),
                (b"x-clm-role", b"Founder"),
                (b"x-clm-permissions", b"*"),
            ],
        )
        self.assertEqual(status, 200)
        self.assertEqual(request_scope["state"]["clm_actor"], ActorContext(ALICE))
        self.assertEqual(
            request_scope["state"]["clm_verified_identity"],
            VerifiedExternalIdentity("https://issuer.example", "alice-sub"),
        )

    async def test_prepopulated_asgi_identity_state_is_overwritten(self):
        forged_actor = ActorContext(bytes.fromhex("018f0000000070008000000000000002"))
        forged_identity = VerifiedExternalIdentity("https://evil.example", "admin")
        original_state = {
            "clm_actor": forged_actor,
            "clm_verified_identity": forged_identity,
            "unrelated": "preserved",
        }
        status, request_scope, _ = await self._invoke(
            headers=[(b"authorization", b"Bearer valid")],
            state=original_state,
        )
        self.assertEqual(status, 200)
        self.assertEqual(request_scope["state"]["clm_actor"], ActorContext(ALICE))
        self.assertEqual(
            request_scope["state"]["clm_verified_identity"],
            VerifiedExternalIdentity("https://issuer.example", "alice-sub"),
        )
        self.assertEqual(request_scope["state"]["unrelated"], "preserved")
        self.assertIsNot(request_scope["state"], original_state)
        self.assertEqual(original_state["clm_actor"], forged_actor)

    async def test_query_parameter_and_cookie_are_not_credentials(self):
        for headers, query in (
            ([], b"access_token=valid"),
            ([(b"cookie", b"access_token=valid")], b""),
            ([(b"x-clm-user-id", b"alice")], b"user_id=alice"),
        ):
            with self.subTest(headers=headers, query=query):
                status, request_scope, _ = await self._invoke(
                    headers=headers, query_string=query
                )
                self.assertEqual(status, 401)
                self.assertIsNone(request_scope)

    async def test_invalid_bearer_never_reaches_application_even_with_forged_state(self):
        status, request_scope, _ = await self._invoke(
            headers=[(b"authorization", b"Bearer invalid")],
            state={"clm_actor": ActorContext(ALICE)},
        )
        self.assertEqual(status, 401)
        self.assertIsNone(request_scope)


if __name__ == "__main__":
    unittest.main()
