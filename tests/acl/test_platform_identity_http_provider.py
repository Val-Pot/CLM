import json
import ssl
import unittest
import uuid
from unittest.mock import patch, MagicMock

from tools.command_layer.platform_identity import (
    ApprovedPlatformPermission,
    ApprovedPlatformPermissionResolver,
    PlatformAuthorizationError,
    TRUSTED_ASSIGNMENT_SOURCE,
)
from tools.command_layer.platform_identity_http import HTTPSPlatformIdentityProvider

USER = uuid.UUID("019b7e00-0000-7000-8000-000000000001")
ISSUER = uuid.UUID("019b7e00-0000-7000-8000-000000000002")
NOW = "2026-12-28T12:00:00.000000Z"


def payload(**changes):
    value = {
        "user_id": str(USER),
        "user_active": True,
        "source": TRUSTED_ASSIGNMENT_SOURCE,
        "assignments": [{
            "user_id": str(USER),
            "principal_code": "CLM_CATALOG_AUTHOR",
            "scope": "PLATFORM",
            "valid_from": "2026-12-01T00:00:00.000000Z",
            "valid_to": None,
            "status": "ACTIVE",
            "revoked_at": None,
            "assigned_by_user_id": str(ISSUER),
            "source": TRUSTED_ASSIGNMENT_SOURCE,
        }],
    }
    value.update(changes)
    return value


class FakeResponse:
    status = 200

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, limit):
        return self.body[:limit]


class FakeTLSContext:
    def __init__(self):
        self.verify_mode = None
        self.check_hostname = False
        self.loaded = None

    def load_cert_chain(self, certfile, keyfile):
        self.loaded = (certfile, keyfile)


class HTTPSPlatformIdentityProviderTests(unittest.TestCase):
    def provider(self):
        with patch("tools.command_layer.platform_identity_http.ssl.create_default_context") as factory:
            context = FakeTLSContext()
            factory.return_value = context
            provider = HTTPSPlatformIdentityProvider(
                base_url="https://platform.example.internal/",
                client_certificate="/run/secrets/clm-platform.crt",
                client_private_key="/run/secrets/clm-platform.key",
                ca_bundle="/run/secrets/platform-ca.pem",
                timeout_seconds=2,
            )
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.loaded, (
            "/run/secrets/clm-platform.crt", "/run/secrets/clm-platform.key"
        ))
        return provider, context

    def test_reads_exact_user_snapshot_over_mtls(self):
        provider, context = self.provider()
        body = json.dumps(payload()).encode()
        with patch("tools.command_layer.platform_identity_http.urlopen", return_value=FakeResponse(body)) as open_url:
            snapshot = provider.load_snapshot(USER.bytes)
        self.assertEqual(snapshot.user_id, USER.bytes)
        self.assertTrue(snapshot.user_active)
        self.assertEqual(len(snapshot.assignments), 1)
        self.assertEqual(snapshot.assignments[0].principal_code, "CLM_CATALOG_AUTHOR")
        args, kwargs = open_url.call_args
        self.assertEqual(args[0].full_url,
            f"https://platform.example.internal/v1/platform-users/{USER}/snapshot")
        self.assertEqual(args[0].get_method(), "GET")
        self.assertEqual(kwargs["context"], context)
        self.assertEqual(kwargs["timeout"], 2.0)

    def test_empty_snapshot_is_valid_authoritative_absence(self):
        provider, _ = self.provider()
        with patch("tools.command_layer.platform_identity_http.urlopen",
                   return_value=FakeResponse(json.dumps(payload(assignments=[])).encode())):
            self.assertEqual(provider.load_snapshot(USER.bytes).assignments, ())

    def test_wrong_subject_fails_closed(self):
        provider, _ = self.provider()
        wrong = payload(user_id=str(ISSUER))
        with patch("tools.command_layer.platform_identity_http.urlopen",
                   return_value=FakeResponse(json.dumps(wrong).encode())):
            with self.assertRaises(PlatformAuthorizationError):
                provider.load_snapshot(USER.bytes)

    def test_unknown_or_extra_fields_fail_closed(self):
        provider, _ = self.provider()
        bad = payload(unexpected="value")
        with patch("tools.command_layer.platform_identity_http.urlopen",
                   return_value=FakeResponse(json.dumps(bad).encode())):
            with self.assertRaises(PlatformAuthorizationError):
                provider.load_snapshot(USER.bytes)

    def test_wrong_assignment_source_shape_fails_closed(self):
        provider, _ = self.provider()
        row = dict(payload()["assignments"][0])
        row["extra"] = "not allowed"
        with patch("tools.command_layer.platform_identity_http.urlopen",
                   return_value=FakeResponse(json.dumps(payload(assignments=[row])).encode())):
            with self.assertRaises(PlatformAuthorizationError):
                provider.load_snapshot(USER.bytes)

    def test_invalid_assignment_identity_fails_closed(self):
        provider, _ = self.provider()
        row = dict(payload()["assignments"][0])
        row["user_id"] = str(ISSUER)
        with patch("tools.command_layer.platform_identity_http.urlopen",
                   return_value=FakeResponse(json.dumps(payload(assignments=[row])).encode())):
            snapshot = provider.load_snapshot(USER.bytes)
        resolver = ApprovedPlatformPermissionResolver(
            type("Provider", (), {"load_snapshot": lambda self, user_id: snapshot})(),
            (ApprovedPlatformPermission("matching.catalog.author", "CLM_CATALOG_AUTHOR"),),
        )
        with self.assertRaises(PlatformAuthorizationError):
            resolver.resolve(
                user_id=USER.bytes,
                permission_code="matching.catalog.author",
                now=NOW,
            )

    def test_oversized_response_fails_closed(self):
        provider, _ = self.provider()
        with patch("tools.command_layer.platform_identity_http.urlopen",
                   return_value=FakeResponse(b" " * (64 * 1024 + 1))):
            with self.assertRaises(PlatformAuthorizationError):
                provider.load_snapshot(USER.bytes)

    def test_provider_network_failure_fails_closed(self):
        provider, _ = self.provider()
        with patch("tools.command_layer.platform_identity_http.urlopen", side_effect=TimeoutError()):
            with self.assertRaises(PlatformAuthorizationError):
                provider.load_snapshot(USER.bytes)

    def test_non_uuid7_user_id_is_rejected_before_network(self):
        provider, _ = self.provider()
        with patch("tools.command_layer.platform_identity_http.urlopen") as open_url:
            with self.assertRaises(PlatformAuthorizationError):
                provider.load_snapshot(b"x" * 16)
        open_url.assert_not_called()

    def test_insecure_or_invalid_configuration_is_rejected(self):
        for url in ("http://platform.example", "https://user@platform.example", "https://platform.example?x=1"):
            with self.assertRaises(ValueError):
                HTTPSPlatformIdentityProvider(
                    base_url=url,
                    client_certificate="cert",
                    client_private_key="key",
                )

if __name__ == "__main__":
    unittest.main()
