from __future__ import annotations

import unittest

from tools.mcp_server.server_pilot import _oidc_is_configured


class OIDCConfigurationCompletenessTests(unittest.TestCase):
    def test_all_oidc_settings_absent_is_valid_for_core_only_deployment(self):
        self.assertFalse(_oidc_is_configured({}))

    def test_all_oidc_settings_present_enables_oidc(self):
        values = {
            "CLM_OIDC_ISSUER": "https://identity.example.test/",
            "CLM_OIDC_AUDIENCE": "clm-agent-api",
            "CLM_OIDC_JWKS_URL": "https://identity.example.test/.well-known/jwks.json",
        }
        self.assertTrue(_oidc_is_configured(values))

    def test_each_partial_oidc_configuration_fails_closed(self):
        settings = {
            "CLM_OIDC_ISSUER": "https://identity.example.test/",
            "CLM_OIDC_AUDIENCE": "clm-agent-api",
            "CLM_OIDC_JWKS_URL": "https://identity.example.test/.well-known/jwks.json",
        }
        for omitted in settings:
            with self.subTest(omitted=omitted):
                partial = {key: value for key, value in settings.items() if key != omitted}
                with self.assertRaisesRegex(ValueError, "OIDC configuration is incomplete"):
                    _oidc_is_configured(partial)

    def test_whitespace_only_value_counts_as_unset_and_partial_fails(self):
        with self.assertRaisesRegex(ValueError, "OIDC configuration is incomplete"):
            _oidc_is_configured({
                "CLM_OIDC_ISSUER": "https://identity.example.test/",
                "CLM_OIDC_AUDIENCE": "   ",
                "CLM_OIDC_JWKS_URL": "https://identity.example.test/.well-known/jwks.json",
            })


if __name__ == "__main__":
    unittest.main()
