import unittest

from tools.mcp_server.auth import VerifiedPrincipal
from tools.mcp_server.local_pilot_auth import LocalPilotTokenVerifier


class LocalPilotTokenVerifierTests(unittest.TestCase):
    def setUp(self):
        self.env = {
            "CLM_PILOT_LOCAL_AUTH": "1",
            "CLM_ENV": "local",
            "CLM_PILOT_FOUNDER_TOKEN": "f" * 48,
            "CLM_PILOT_CONTRIBUTOR_TOKEN": "c" * 48,
        }

    def test_two_tokens_resolve_to_distinct_unverified_email_identities(self):
        verifier = LocalPilotTokenVerifier(environ=self.env)
        founder = verifier.verify(self.env["CLM_PILOT_FOUNDER_TOKEN"])
        contributor = verifier.verify(self.env["CLM_PILOT_CONTRIBUTOR_TOKEN"])
        self.assertIsInstance(founder, VerifiedPrincipal)
        self.assertIsInstance(contributor, VerifiedPrincipal)
        self.assertEqual(founder.identity.issuer, "clm-pilot-local")
        self.assertEqual(founder.identity.subject, "founder")
        self.assertEqual(contributor.identity.subject, "contributor")
        self.assertFalse(founder.email_verified)
        self.assertFalse(contributor.email_verified)
        self.assertIsNone(founder.email)

    def test_unknown_token_is_rejected(self):
        self.assertIsNone(LocalPilotTokenVerifier(environ=self.env).verify("unknown"))

    def test_disabled_by_default(self):
        env = dict(self.env)
        env.pop("CLM_PILOT_LOCAL_AUTH")
        with self.assertRaises(RuntimeError):
            LocalPilotTokenVerifier(environ=env)

    def test_production_mode_is_rejected(self):
        env = dict(self.env, CLM_ENV="production")
        with self.assertRaises(RuntimeError):
            LocalPilotTokenVerifier(environ=env)

    def test_weak_or_reused_tokens_are_rejected(self):
        env = dict(self.env, CLM_PILOT_FOUNDER_TOKEN="short")
        with self.assertRaises(RuntimeError):
            LocalPilotTokenVerifier(environ=env)
        env = dict(self.env, CLM_PILOT_CONTRIBUTOR_TOKEN=self.env["CLM_PILOT_FOUNDER_TOKEN"])
        with self.assertRaises(RuntimeError):
            LocalPilotTokenVerifier(environ=env)


if __name__ == "__main__":
    unittest.main()
