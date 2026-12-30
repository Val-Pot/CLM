from __future__ import annotations

import unittest

from tools.mcp_server.auth import VerifiedExternalIdentity
from tools.mcp_server.core_auth import (
    CoreAuthUser,
    CoreCredentialsRejected,
    CoreAuthUnavailable,
    MockCoreAuthAdapter,
    MockCoreAuthTransport,
)


class MockCoreAuthAdapterTests(unittest.TestCase):
    def setUp(self):
        self.transport = MockCoreAuthTransport((
            CoreAuthUser("core-user-42", "alice@example.test", "correct-horse", "alice@example.test"),
            CoreAuthUser("core-disabled", "disabled@example.test", "password", active=False),
        ))
        self.adapter = MockCoreAuthAdapter(
            self.transport, provider="https://core.example.test"
        )

    def test_runs_existing_core_auth_sequence_and_returns_exact_subject(self):
        identity = self.adapter.authenticate(
            login="alice@example.test", password="correct-horse", login_type="e-mail"
        )
        self.assertEqual(
            identity, VerifiedExternalIdentity("https://core.example.test", "core-user-42")
        )
        self.assertEqual(
            self.transport.calls,
            ["/auth", "/token", "/user/authorized", "/logout"],
        )

    def test_wrong_password_fails_closed_without_token_or_profile_lookup(self):
        with self.assertRaises(CoreCredentialsRejected):
            self.adapter.authenticate(login="alice@example.test", password="wrong")
        self.assertEqual(self.transport.calls, ["/auth"])

    def test_disabled_core_user_is_rejected(self):
        with self.assertRaises(CoreCredentialsRejected):
            self.adapter.authenticate(login="disabled@example.test", password="password")
        self.assertEqual(self.transport.calls, ["/auth"])

    def test_provider_is_a_separate_stable_namespace(self):
        other = MockCoreAuthAdapter(self.transport, provider="https://other-core.example.test")
        identity = other.authenticate(login="alice@example.test", password="correct-horse")
        self.assertEqual(identity.issuer, "https://other-core.example.test")

    def test_malformed_transport_fails_closed(self):
        class BrokenTransport:
            def post_form(self, endpoint, data):
                return {"code": "200", "status": "success"}

        adapter = MockCoreAuthAdapter(BrokenTransport(), provider="core-test")
        with self.assertRaises(CoreAuthUnavailable):
            adapter.authenticate(login="alice", password="secret")

    def test_identity_mismatch_between_core_steps_fails_closed(self):
        class MismatchedTransport:
            def post_form(self, endpoint, data):
                if endpoint == "/auth":
                    return {"code": "200", "status": "success", "auth_hash": "h",
                            "auth_user": {"u_id": "user-a"}}
                if endpoint == "/token":
                    return {"code": "200", "status": "success",
                            "data": {"token": "t", "u_hash": "u"},
                            "auth_user": {"u_id": "user-b"}}
                if endpoint == "/logout":
                    return {"code": "200", "status": "success"}
                raise AssertionError("profile lookup must not occur after mismatch")

        adapter = MockCoreAuthAdapter(MismatchedTransport(), provider="core-test")
        with self.assertRaises(CoreAuthUnavailable):
            adapter.authenticate(login="alice", password="secret")


if __name__ == "__main__":
    unittest.main()
