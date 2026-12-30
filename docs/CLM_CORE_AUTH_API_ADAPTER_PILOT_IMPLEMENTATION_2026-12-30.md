# Core Auth API Adapter — CLM Pilot Implementation

**Date:** 2026-12-30  
**Status:** implemented as deterministic CLM-side protocol mock; live Core adapter and deployment remain out of scope  
**Decision basis:** `docs/CORE_AUTH_CLM_IDENTITY_INTEGRATION_PILOT.md`

## Implemented boundary

Added `tools/mcp_server/core_auth.py` with:
- a narrow `CoreAuthTransport.post_form` port matching the existing form-POST Core API;
- `MockCoreAuthTransport`, an in-memory deterministic Core protocol emulator;
- `MockCoreAuthAdapter`, which performs the existing `/auth` → `/token` → `/user/authorized` sequence and cleanup via `/logout`;
- typed fail-closed errors and an exact stable Core provider/subject result using the existing `VerifiedExternalIdentity` value.

The mock returns only a verified external identity. It does not provision a CLM user, create an identity mapping, copy Core roles, issue a CLM credential, or authorize a project operation. The existing `SQLiteCLMIdentityResolver` remains responsible for resolving a pre-approved exact mapping to an active CLM User.

## Protocol mapping

| Core operation | Request fields | Required response evidence | CLM-side handling |
|---|---|---|---|
| `POST /auth` | `login`, `password`, `type` | `code=200`, `auth_hash`, `auth_user.u_id` | retain challenge only for immediate next call |
| `POST /token` | `auth_hash` | `code=200`, `data.token`, `data.u_hash` | hold credential pair only for profile verification and logout |
| `POST /user/authorized` | `token`, `u_hash` | `code=200`, `data.u_id` | require exact subject match with `/auth` identity |
| `POST /logout` | `token`, `u_hash` | best-effort cleanup | never expose credentials in errors or logs |

The endpoint names and response fields follow the repository's Core Auth pilot decision and the inspected Core client flow evidence. The mock does not claim to prove cookie/session transport compatibility with a deployed Core instance.

## Security and lifecycle rules

- No Core password, `auth_hash`, `token`, or `u_hash` is logged or returned.
- No client-supplied CLM user ID, role, project membership, or ACL data is accepted.
- Stable Core subject is treated as an exact string; no trim, case-folding, or numeric coercion occurs.
- Any malformed response, identity mismatch, invalid credential, or unavailable transport fails closed.
- The mock is a test fixture, not a production service. It must not be wired into server-hosted composition.
- Existing OIDC verification and the provider-neutral MCP bearer boundary are unchanged.

## Tests

`tests/mcp/test_core_auth.py` covers:
1. complete Core route sequence and exact identity extraction;
2. invalid password rejection;
3. disabled Core user rejection;
4. provider namespace separation;
5. malformed response rejection;
6. identity mismatch between Core protocol steps.

## Explicitly not implemented

- live HTTP Core adapter, cookie jar/PHP session transport, endpoint base URL or credentials;
- CLM provisioning, account linking, mapping writes, or first-login allow-list policy;
- CLM session/token issuance;
- production runtime wiring, Core changes, MySQL, migrations, or deployment.

These remain separate gates under the architecture decision. In particular, the live adapter must first validate actual Core session/cookie behavior and exact `/user/authorized` response contract against the deployed Core snapshot.
