from __future__ import annotations

import hashlib
import hmac
import json
import os
import unittest
from unittest.mock import patch

import httpx

from tools.mcp_server.auth import VerifiedExternalIdentity
from tools.mcp_server.ppam_internal_client import (
    PPAMApplicationClient,
    PPAMClientConfig,
    PPAMClientError,
)


SECRET = b"test-identity-hmac-secret-which-is-long-enough"
TOKEN = "test-service-token-with-at-least-thirty-two-characters"


class PPAMApplicationClientTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.identity = VerifiedExternalIdentity(
            "https://identity.example/", "verified-user-123"
        )
        self.requests = []

    def client(self, handler):
        transport = httpx.MockTransport(handler)
        http = httpx.AsyncClient(transport=transport)
        return PPAMApplicationClient(
            PPAMClientConfig(
                "http://127.0.0.1:8081",
                TOKEN,
                SECRET,
            ),
            http_client=http,
        )

    def test_environment_timeouts_are_configurable_but_bounded(self):
        env = {
            "PPAM_INTERNAL_URL": "http://127.0.0.1:8081",
            "PPAM_SERVICE_TOKEN": TOKEN,
            "PPAM_IDENTITY_HMAC_SECRET": SECRET.decode("utf-8"),
            "PPAM_TIMEOUT_SECONDS": "20",
            "PPAM_CONNECT_TIMEOUT_SECONDS": "3",
        }
        with patch.dict(os.environ, env, clear=False):
            client = PPAMApplicationClient.from_environment()
        try:
            self.assertEqual(client.config.timeout_seconds, 20.0)
            self.assertEqual(client.config.connect_timeout_seconds, 3.0)
        finally:
            import asyncio
            asyncio.run(client.aclose())

        for timeout, connect in (("61", "1"), ("10", "11"), ("2", "3"), ("bad", "1")):
            with self.subTest(timeout=timeout, connect=connect):
                bad_env = {**env, "PPAM_TIMEOUT_SECONDS": timeout, "PPAM_CONNECT_TIMEOUT_SECONDS": connect}
                with patch.dict(os.environ, bad_env, clear=False):
                    with self.assertRaises(RuntimeError):
                        PPAMApplicationClient.from_environment()

    def test_allows_fixed_private_compose_endpoint(self):
        config = PPAMClientConfig("http://ppam:8080", TOKEN, SECRET)
        self.assertEqual(config.base_url, "http://ppam:8080")

    def test_rejects_non_private_plain_http_endpoints(self):
        for url in (
            "http://ppam:8081",
            "http://example.internal:8080",
            "http://localhost:8080",
            "http://ppam:8080/other",
            "http://user:pass@ppam:8080",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    PPAMClientConfig(url, TOKEN, SECRET)

    async def test_request_is_signed_and_uses_only_verified_identity(self):
        def handler(request):
            raw = request.content
            expected = hmac.new(SECRET, raw, hashlib.sha256).hexdigest()
            self.assertEqual(
                request.headers["X-CLM-Signature"], f"sha256={expected}"
            )
            self.assertEqual(request.headers["Authorization"], f"Bearer {TOKEN}")
            body = json.loads(raw)
            self.assertEqual(body["verified_identity"], {
                "issuer": self.identity.issuer,
                "subject": self.identity.subject,
            })
            self.assertNotIn("actor_id", body)
            self.assertEqual(body["idempotency_key"], "command-001")
            self.requests.append(request)
            return httpx.Response(200, json={
                "schema_version": "1",
                "request_id": body["request_id"],
                "ok": True,
                "data": {"runId": "matching-001", "eligibility": "ELIGIBLE"},
            })

        client = self.client(handler)
        try:
            result = await client.call(
                "matching/run",
                {
                    "roleAssignmentId": "role-001",
                    "requirementProfileId": "requirements-001",
                    "requirementProfileVersion": 1,
                    "evaluationInstant": "2026-12-28T10:00:00Z",
                },
                self.identity,
                idempotency_key="command-001",
                request_id="2e7e7d38-b10c-4a39-9f73-cff0b2f8e2a1",
            )
            self.assertEqual(result["runId"], "matching-001")
            self.assertEqual(len(self.requests), 1)
            self.assertEqual(
                str(self.requests[0].url),
                "http://127.0.0.1:8081/internal/v1/matching/run",
            )
        finally:
            await client.aclose()

    async def test_ranking_read_is_a_query_without_idempotency_key(self):
        def handler(request):
            body = json.loads(request.content)
            self.assertEqual(request.url.path, "/internal/v1/ranking/get")
            self.assertNotIn("idempotency_key", body)
            return httpx.Response(200, json={
                "schema_version": "1",
                "request_id": body["request_id"],
                "ok": True,
                "data": {"runId": "ranking-001", "candidates": []},
            })

        client = self.client(handler)
        try:
            result = await client.call(
                "ranking/get", {"runId": "ranking-001"}, self.identity,
            )
            self.assertEqual(result["runId"], "ranking-001")
        finally:
            await client.aclose()

    async def test_draft_inclusion_read_is_query_and_decide_is_idempotent_command(self):
        seen = []
        def handler(request):
            body = json.loads(request.content)
            seen.append((request.url.path, body))
            return httpx.Response(200, json={
                "schema_version": "1",
                "request_id": body["request_id"],
                "ok": True,
                "data": {"sessionId": "session-1", "revision": 2},
            })
        client = self.client(handler)
        try:
            await client.call(
                "drafts/inclusion/get",
                {"sessionId": "session-1", "draftVersion": 1},
                self.identity,
            )
            await client.call(
                "drafts/inclusion/decide",
                {"sessionId": "session-1", "draftVersion": 1,
                 "propertyId": "p-language", "decision": "INCLUDE",
                 "expectedRevision": 1, "reason": None},
                self.identity,
                idempotency_key="inclusion-001",
            )
            self.assertNotIn("idempotency_key", seen[0][1])
            self.assertEqual(seen[1][1]["idempotency_key"], "inclusion-001")
            self.assertEqual(seen[0][0], "/internal/v1/drafts/inclusion/get")
            self.assertEqual(seen[1][0], "/internal/v1/drafts/inclusion/decide")
        finally:
            await client.aclose()

    async def test_command_timeout_is_not_retried_and_is_outcome_unknown(self):
        calls = 0

        def handler(_request):
            nonlocal calls
            calls += 1
            raise httpx.ReadTimeout("remote may have committed")

        client = self.client(handler)
        try:
            with self.assertRaises(PPAMClientError) as caught:
                await client.call(
                    "negotiations/complete",
                    {"sessionId": "session-1", "expectedSessionRevision": 4},
                    self.identity,
                    idempotency_key="complete-001",
                )
            self.assertEqual(caught.exception.code, "OUTCOME_UNKNOWN")
            self.assertIn("ReadTimeout", str(caught.exception))
            self.assertFalse(caught.exception.retryable)
            self.assertEqual(calls, 1)
        finally:
            await client.aclose()

    async def test_rejects_unverified_identity_and_unlisted_route(self):
        client = self.client(lambda _request: httpx.Response(200))
        try:
            with self.assertRaises(PPAMClientError) as caught:
                await client.call("matching/run", {"runId": "x"}, object(),
                                  idempotency_key="x")
            self.assertEqual(caught.exception.code, "FORBIDDEN")
            with self.assertRaises(PPAMClientError) as caught:
                await client.call("admin/provision", {"actorId": "x"}, self.identity,
                                  idempotency_key="x")
            self.assertEqual(caught.exception.code, "INVALID_REQUEST")
        finally:
            await client.aclose()

    async def test_rejects_response_with_wrong_correlation_id(self):
        def handler(_request):
            return httpx.Response(200, json={
                "schema_version": "1",
                "request_id": "different-request",
                "ok": True,
                "data": {},
            })

        client = self.client(handler)
        try:
            with self.assertRaises(PPAMClientError) as caught:
                await client.call(
                    "negotiations/get",
                    {"sessionId": "session-1"},
                    self.identity,
                    request_id="2e7e7d38-b10c-4a39-9f73-cff0b2f8e2a1",
                )
            self.assertEqual(caught.exception.code, "INVALID_RESPONSE")
        finally:
            await client.aclose()

    async def test_maps_domain_errors_without_leaking_remote_text(self):
        def handler(request):
            body = json.loads(request.content)
            return httpx.Response(409, json={
                "schema_version": "1",
                "request_id": body["request_id"],
                "ok": False,
                "error": {
                    "code": "STATE_CONFLICT",
                    "message": "private SQL or stack trace must not cross boundary",
                    "retryable": False,
                },
            })

        client = self.client(handler)
        try:
            with self.assertRaises(PPAMClientError) as caught:
                await client.call(
                    "negotiations/accept",
                    {"sessionId": "session-1", "propertyId": "rate",
                     "proposalRevision": 2, "expectedPropertyRevision": 1},
                    self.identity,
                    idempotency_key="accept-001",
                )
            self.assertEqual(caught.exception.code, "STATE_CONFLICT")
            self.assertNotIn("private SQL", str(caught.exception))
        finally:
            await client.aclose()


if __name__ == "__main__":
    unittest.main()
