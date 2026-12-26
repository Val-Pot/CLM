from __future__ import annotations
import unittest
from unittest.mock import patch
from tools.mcp_server.oidc_auth import OIDCConfig, OIDCJWTAccessTokenVerifier
class _Key: key = object()
class _JWKS:
    def get_signing_key_from_jwt(self, token):
        if token == "valid": return _Key()
        raise ValueError("unknown key")
class OIDCVerifierTests(unittest.TestCase):
    def test_config_rejects_http_and_symmetric_algorithms(self):
        with self.assertRaises(ValueError): OIDCConfig("http://issuer.example","clm","https://issuer.example/jwks")
        with self.assertRaises(ValueError): OIDCConfig("https://issuer.example","clm","https://issuer.example/jwks",algorithms=("HS256",))
    def test_maps_verified_subject_and_scopes(self):
        import tools.mcp_server.oidc_auth as module
        config=OIDCConfig("https://issuer.example","clm-agent","https://issuer.example/jwks")
        verifier=OIDCJWTAccessTokenVerifier(config,jwks_client=_JWKS())
        claims={"iss":config.issuer,"aud":config.audience,"sub":"freelancer-42","scope":"clm:mcp clm:register","exp":2_000_000_000,"iat":1_900_000_000,"email":"agent@example.test","email_verified":True}
        with patch.object(module.jwt,"decode",return_value=claims): principal=verifier.verify("valid")
        self.assertIsNotNone(principal)
        self.assertEqual(principal.identity.issuer,config.issuer)
        self.assertEqual(principal.identity.subject,"freelancer-42")
        self.assertEqual(principal.scopes,frozenset({"clm:mcp","clm:register"}))
        self.assertTrue(principal.email_verified)
    def test_invalid_tokens_fail_closed(self):
        import tools.mcp_server.oidc_auth as module
        config=OIDCConfig("https://issuer.example","clm-agent","https://issuer.example/jwks")
        verifier=OIDCJWTAccessTokenVerifier(config,jwks_client=_JWKS())
        with patch.object(module.jwt,"decode",side_effect=ValueError): self.assertIsNone(verifier.verify("valid"))
        self.assertIsNone(verifier.verify("unknown"))
        self.assertIsNone(verifier.verify("x"*20_000))
if __name__=="__main__": unittest.main()
