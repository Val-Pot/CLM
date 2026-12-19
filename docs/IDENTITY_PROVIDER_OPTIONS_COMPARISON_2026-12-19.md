# CLM Identity Provider Options — Technical Comparison

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** Research / decision support only — no provider selected  
**Scope:** External authentication and OAuth authorization-server compatibility for CLM's future Streamable HTTP MCP endpoint

## 1. Executive conclusion

The provider choice is not simply “which service can issue JWTs”. CLM's MCP endpoint must participate in the MCP authorization flow: Protected Resource Metadata (RFC 9728), Authorization Server discovery, authorization-code + PKCE for user-facing clients, and resource/audience binding (RFC 8707) so a token is issued specifically for the CLM MCP server.

The current official documentation gives the following initial shortlist:

1. **Clerk** — strongest out-of-the-box MCP workflow in the reviewed options. Its current documentation describes MCP server registration, Protected Resource Metadata, client registration, consent, audience-bound tokens, and server-side token verification. Main trade-off: managed service and product-specific integration; confirm Python compatibility and account/user lifecycle before selection.
2. **Auth0** — mature managed identity platform and a plausible candidate. MCP use requires its Resource Parameter Compatibility Profile to be enabled for RFC 8707 `resource` requests; this must be verified in a real client flow rather than assumed from generic OIDC/JWT support. Paid B2B pricing may be material.
3. **Keycloak** — strongest self-hosted candidate among those reviewed. It supports OIDC/OAuth and identity brokering; its current RFC 8707 Resource Indicators support is documented as **experimental**, which is a production-readiness concern requiring a version-specific test and explicit acceptance.
4. **ZITADEL** — attractive cloud/self-hosted identity platform, but its current documentation explicitly says RFC 8707 Resource Indicators are not yet supported. It should not be selected for the MCP authorization-server role until this changes or a separately reviewed compatibility architecture is provided.

This is a candidate assessment, not a provider decision. The current production identity boundary contract remains provider-neutral.

## 2. The protocol gate

The MCP authorization baseline in the CLM transport contract is specification `2026-07-28`. The current MCP authorization specification requires the resource-server side to publish Protected Resource Metadata and requires clients to use resource indicators. The authorization server must expose supported discovery metadata. The MCP server must validate that a token was issued for its own resource; accepting a generic token from the same issuer is insufficient.

Therefore, every candidate must pass a live integration test for all of the following:

- authorization-server discovery from the MCP server's Protected Resource Metadata;
- authorization-code flow with PKCE for a public client;
- client registration mode supported by intended MCP clients (CIMD and/or DCR as required);
- `resource` parameter accepted at authorization and token endpoints;
- resulting access token contains an audience that identifies the exact canonical MCP resource URI;
- access token signature, issuer, expiry, and audience can be verified by the selected CLM server runtime;
- revocation/refresh behavior and operational failure policy are understood;
- the verified principal exposes a stable external subject for mapping to CLM User.

A generic “OIDC compatible” label is not enough to pass this gate.

## 3. Candidate comparison

| Candidate | Hosting / operations | MCP-specific evidence in current docs | Main advantages | Main concerns |
|---|---|---|---|---|
| Clerk | Managed SaaS | Dedicated MCP server registration and auth flow; Protected Resource Metadata; audience-bound tokens; PKCE; CIMD/DCR support described | Fastest documented MCP onboarding; integrated sign-in, consent, client registration and token verification | Vendor-specific integration; managed identity dependency; reviewed examples are primarily Node.js; confirm supported flows and operational controls for the eventual Python/other runtime |
| Auth0 | Managed SaaS | Official support article documents MCP audience errors and a Resource Parameter Compatibility Profile required for `resource` requests | Mature CIAM/OIDC platform; broad ecosystem; managed security operations | Resource-parameter compatibility must be explicitly enabled and tested; B2B pricing can be significant; avoid relying on Auth0-specific `audience` behavior without verifying MCP client interoperability |
| Keycloak | Self-hosted | Official docs say RFC 8707 Resource Indicators are supported as an experimental feature; feature flag and resource-server configuration are required | Infrastructure and data control; open standards; federation/brokering; no per-MAU SaaS fee for community self-hosting | CLM team operates upgrades, database, HA, backups, monitoring and security; RFC 8707 feature is documented experimental; deployment burden |
| ZITADEL | Cloud or self-hosted | Official docs currently state RFC 8707 Resource Indicators are not yet supported | Modern OIDC identity infrastructure; cloud and self-hosted choices; multi-tenant features | Current protocol gap for the MCP resource parameter; do not assume generic audience support is equivalent |

## 4. Commercial and operational notes

Pricing pages change and must be rechecked at procurement time. The figures below are only the published figures found during this review, not a quote or total-cost model.

- **Clerk:** its public site currently advertises a free allowance of 50,000 monthly retained users per application and Pro starting at $25/month (or $20/month billed annually); paid features and add-ons can change the total. Confirm whether the intended B2B/SSO requirements need add-ons.
- **Auth0:** its current FAQ lists Free up to 25,000 MAU, and paid B2B Essentials starting at $150/month; exact pricing depends on plan, MAU and features.
- **ZITADEL Cloud:** current pricing lists Free with 100 daily active users and Pro at $100/month including 25,000 daily active users. Self-hosted enterprise terms differ; open-source self-hosting still has infrastructure and operations costs.
- **Keycloak:** community self-hosting avoids a per-user SaaS subscription, but it is not zero-cost: compute, database, backups, upgrades, monitoring, incident response and engineering time remain.

Do not compare MAU and DAU allowances as if they were the same metric. Do not select on headline price alone.

## 5. Fit with CLM architecture

Regardless of provider, CLM should retain its own internal identity and authorization boundary:

1. Provider authenticates the external principal and issues an access token for the exact CLM MCP resource.
2. CLM verifies issuer, signature/profile, expiry, audience/resource, required transport scopes and any required token status.
3. CLM maps the exact `(issuer, subject)` pair to one internal CLM User.
4. CLM creates a fresh request-scoped `ActorContext`.
5. CommandEndpoint / QueryEndpoint independently resolve Project membership, approved role assignment, ownership/scope and the exact CLM ACL permission from server-side records.

Provider organization IDs, provider roles, email, or profile metadata MUST NOT become CLM Project membership or ACL grants. Clerk Organizations or provider-side groups may be useful for login/workspace UX, but are not a replacement for CLM's ProjectParticipant, ProjectRoleAssignment, and approved ACL model.

The provider's user ID is an external subject only. CLM's internal User ID remains canonical inside the application.

## 6. Preliminary evaluation by CLM priorities

The following is a qualitative fit assessment, not a weighted score:

- If the priority is **quickest route to an MCP client-compatible hosted login/consent flow**, test Clerk first.
- If the priority is **managed enterprise identity with a broad established ecosystem**, test Auth0, paying special attention to the RFC 8707 compatibility profile and B2B cost.
- If the priority is **self-hosting and infrastructure control**, test Keycloak, but treat its experimental Resource Indicators support as a blocking risk until proven acceptable for the chosen release.
- Do not advance ZITADEL as the MCP Authorization Server until its documented RFC 8707 gap is resolved or an alternative protocol-compatible authorization-server layer is separately designed and tested.

No candidate has yet passed a CLM end-to-end integration test. None is approved.

## 7. Required proof-of-concept before selection

A small isolated PoC should be run against the same acceptance suite for each viable candidate:

1. Register a disposable MCP resource with a canonical HTTPS URL.
2. Connect at least two real intended MCP clients, including one public client.
3. Exercise discovery, PKCE, consent and client registration.
4. Verify the `resource` parameter reaches both authorization and token requests.
5. Confirm the issued access token's `iss`, `sub`, `aud`, `exp`, token type and scopes.
6. Verify tokens in the proposed CLM runtime without trusting provider SDK user-session state.
7. Test wrong audience, wrong issuer, expired token, revoked/rotated key, missing scope, unknown subject, disabled CLM User, duplicate mapping, and cross-request actor isolation.
8. Verify that an authenticated user without CLM Project membership is still denied by the application ACL.
9. Confirm operational controls, data residency, backup/restore, support, pricing and account deletion/export requirements.

The PoC MUST use disposable resources and test identities. It MUST NOT connect to production CLM data, change the ACL manifest, create production users, or expose business tools.

## 8. Decisions still required

Before choosing a provider, CLM must decide:

- Is managed SaaS acceptable, or is self-hosting a hard requirement?
- Which MCP clients must be supported at launch?
- Is the same provider intended for the CLM web application login, MCP authorization, or only one of those roles?
- What is the expected user volume and B2B/SSO requirement?
- Which runtime will host the production MCP server, and what token-verification libraries can be maintained there?
- Who owns identity operations, support, incident response and account lifecycle?

Until these are answered and the PoC passes, provider selection remains OPEN.

## 9. Sources reviewed

- MCP authorization specification (2026-07-28): https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization
- MCP authorization security considerations: https://modelcontextprotocol.org/specification/2026-07-28/basic/authorization/security-considerations
- Clerk — build and authenticate an MCP server: https://clerk.com/docs/guides/ai/mcp/build-mcp-server
- Clerk — token verification: https://clerk.com/docs/guides/configure/auth-strategies/oauth/verify-oauth-tokens
- Clerk — pricing: https://clerk.com/
- Auth0 — MCP audience compatibility note: https://support.auth0.com/center/s/article/mcp-audience-error-with-auth0
- Auth0 — pricing FAQ: https://auth0.com/faq
- Keycloak — MCP authorization server integration: https://www.keycloak.org/securing-apps/mcp-authz-server
- Keycloak — server administration guide: https://www.keycloak.org/docs/latest/server_admin/
- ZITADEL — RFC 8707 token exchange/resource indicator note: https://zitadel.com/docs/guides/integrate/token-exchange
- ZITADEL — pricing: https://zitadel.com/pricing

## 10. Non-authorization

This document does not select a provider or authorize implementation. It does not change the production identity contract, CLM identity schema, ACL, DDL, migrations, application runtime, MCP allow-list, or production deployment. The candidate descriptions are a dated research snapshot and must be revalidated during the PoC.


## 11. Controlled PoC plan

The comparable Clerk-vs-Auth0 test protocol, acceptance criteria, evidence rules and external prerequisites are specified in `docs/CLM_MCP_IDENTITY_PROVIDER_POC_PLAN_2026-12-19.md`.

The PoC has not yet been executed. In particular, the Clerk CLI's `mcp check` validates registration/settings and Protected Resource Metadata; it does not itself perform sign-in, consent, token issuance, or a tool call. Use disposable development instances because some Clerk OAuth settings are instance-wide. Clerk's verifier must enforce the exact resource audience; token verification alone is insufficient.

Current source references for these details:
- https://clerk.com/docs/guides/ai/mcp/register-with-cli
- https://clerk.com/docs/guides/configure/auth-strategies/oauth/verify-oauth-tokens
- https://clerk.com/docs/expressjs/guides/ai/mcp/build-mcp-server
- https://support.auth0.com/center/s/article/mcp-audience-error-with-auth0
