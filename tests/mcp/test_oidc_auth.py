from tools.mcp_server.oidc_auth import OIDCConfig, OIDCJWTAccessTokenVerifier

class _Key:
    key = object()
class _JWKS:
    def get_signing_key_from_jwt(self, token):
        if token == "valid":
            return _Key()
        raise ValueError("unknown key")

def test_oidc_config_rejects_http_and_symmetric_algorithms():
    for args in [
        ("http://issuer.example", "clm", "https://issuer.example/jwks", ("RS256",)),
        ("https://issuer.example", "clm", "https://issuer.example/jwks", ("HS256",)),
    ]:
        try:
            OIDCConfig(args[0], args[1], args[2], algorithms=args[3])
        except ValueError:
            continue
        raise AssertionError("invalid OIDC configuration was accepted")

def test_oidc_verifier_maps_only_verified_subject_and_scopes(monkeypatch):
    import tools.mcp_server.oidc_auth as module
    config = OIDCConfig("https://issuer.example", "clm-agent", "https://issuer.example/jwks")
    verifier = OIDCJWTAccessTokenVerifier(config, jwks_client=_JWKS())
    monkeypatch.setattr(module.jwt, "decode", lambda *a, **k: {
        "iss":config.issuer,"aud":config.audience,"sub":"freelancer-42",
        "scope":"clm:mcp clm:register","exp":2_000_000_000,"iat":1_900_000_000,
        "email":"agent@example.test","email_verified":True,
    })
    principal = verifier.verify("valid")
    assert principal is not None
    assert principal.identity.issuer == config.issuer
    assert principal.identity.subject == "freelancer-42"
    assert principal.scopes == frozenset({"clm:mcp","clm:register"})
    assert principal.email_verified is True

def test_oidc_verifier_fails_closed(monkeypatch):
    import tools.mcp_server.oidc_auth as module
    config = OIDCConfig("https://issuer.example", "clm-agent", "https://issuer.example/jwks")
    verifier = OIDCJWTAccessTokenVerifier(config, jwks_client=_JWKS())
    monkeypatch.setattr(module.jwt, "decode", lambda *a, **k: (_ for _ in ()).throw(ValueError()))
    assert verifier.verify("valid") is None
    assert verifier.verify("unknown") is None
    assert verifier.verify("x"*20_000) is None
