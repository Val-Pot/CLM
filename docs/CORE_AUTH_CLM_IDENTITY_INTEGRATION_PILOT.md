# Core Auth ↔ CLM Identity Integration Pilot

**Date:** 2026-12-29  
**Status:** Architecture decision for CLM-side pilot modelling; documentation only  
**Repository:** \`Val-Pot/CLM\`

## 1. Purpose

The pilot validates authentication of a CLM client/agent using an identity owned by Core and the mapping of that identity to an internal \`CLM.user\`.

The first implementation and debugging stage must take place entirely inside CLM. No Core source changes, deployment changes, or changes to Taxi/other existing Core frontends are included.

The mock and any future live adapter must expose the same CLM-owned interface. This allows the CLM identity mapping and authorization logic to be tested before any Core API enhancement is considered.

## 2. Binding architecture decisions

### A1. Existing Core clients must remain unaffected

Any future Core enhancement must be additive and strictly backward-compatible.

- Existing Core routes, request/response formats, authentication/session behaviour and token semantics must remain unchanged.
- Existing routes such as \`/auth\`, \`/token\`, \`/user/authorized\` and \`/logout\` must not be repurposed for CLM.
- CLM integration must use a separate, isolated contract.
- Existing frontends must not need to know that CLM exists.
- A CLM integration outage or disabled integration must not degrade existing Core frontend behaviour.

This document does not authorize a Core code change.

### A2. CLM owns the cross-system mapping

The mapping from a Core identity to an internal CLM user is stored and managed only by CLM.

Core is responsible for authenticating its own user and supplying a verified stable external identity. Core must not store CLM user IDs, CLM roles, project memberships, ACL grants or CLM account-linking state.

CLM owns:
- its internal user record;
- external identity mapping;
- CLM user eligibility and status;
- project membership, roles, delegation, ACL and business authorization;
- linking, unlinking, conflict resolution and identity lifecycle.

### A3. Stable external identity key

The canonical mapping key is the exact pair \`(provider, external_subject)\`.

For the Core provider:
- \`provider\` is a stable server-configured identifier for this Core installation/issuer;
- \`external_subject\` is the stable Core user identifier, expected to be \`Core.user.id_user\`.

Email, phone, display name, login and other mutable attributes are profile/verification attributes only. They must never be the sole mapping key.

The adapter contract must define the exact representation and normalization rules for the Core user ID. Do not silently cast, trim, lowercase or otherwise rewrite it.

### A4. Authentication does not grant CLM permissions

A successful Core authentication proves identity; it does not automatically grant CLM access or permissions.

- CLM provisioning policy decides whether a CLM user may be created or activated.
- CLM ACL and project-level authorization decide what the user may do.
- Core roles are not copied into CLM roles by default.
- An MCP transport scope such as \`clm:mcp\` is separate from CLM project roles and ACL permissions.

### A5. Pilot first; Core enhancement later

The Core enhancement is first modelled in CLM through an adapter contract and mock. The pilot must not require Core code changes.

Only after the CLM-side model and tests are accepted may a separate decision authorize a minimal additive Core integration API.

## 3. Existing protocol context

The inspected Core Auth flow used by the Taxi auth frontend is not OIDC. It uses:
1. \`POST /auth\` to obtain an authentication challenge/hash;
2. \`POST /token\` to obtain the Core credential pair \`token + u_hash\`;
3. \`POST /user/authorized\` to obtain the authenticated user's profile;
4. \`POST /logout\` to clear the PHP session.

The extracted \`taxi-auth-frontend\` consumes existing Core API methods; its extraction did not introduce a new Core authentication protocol.

The current CLM server pilot has an OIDC JWT verifier and resolves verified external identity pairs to internal CLM actors. Core Auth must be an additional adapter feeding the same trusted CLM identity boundary. It must not weaken or replace OIDC.

The exact request encoding, response shape, session/cookie requirements and validation semantics of the existing Core routes must be confirmed before enabling a live adapter. This document does not assume that a browser-oriented session flow can be called statelessly without further verification.

## 4. CLM-side component design

Introduce a dedicated CLM module, **Core Auth Integration**, with these conceptual components:

1. **CoreAuthAdapter** — CLM-owned interface for validating Core credentials and returning a normalized verified identity.
2. **MockCoreAuthAdapter** — deterministic implementation of the same interface for the pilot.
3. **ExistingCoreAuthAdapter** — later CLM-side implementation using the existing Core API, without changing Core. Not required for the first mock-only stage.
4. **CoreIdentityNormalizer** — validates only fields guaranteed by the Core contract.
5. **CLM External Identity Resolver/Repository** — resolves the trusted provider/subject pair to one eligible CLM user, reusing existing CLM identity persistence where possible.
6. **CLM Provisioning/Linking Service** — applies first-login provisioning and account-linking policies.
7. **CLM Session/Token Issuer** — after Core verification and successful CLM mapping, creates a separate short-lived CLM credential accepted by the CLM MCP server.

All other CLM components must depend on the normalized verified identity and CLM actor context, not on Core token formats or Core HTTP response details.

### 4.1 Adapter contract

Input:
- Core credential pair \`token\` and \`u_hash\`, supplied only over an approved protected channel;
- no client-supplied CLM user ID, role, project membership or ACL data.

Successful result:
- \`provider\`: configured Core provider identifier;
- \`subject\`: stable Core user ID;
- \`email\`: optional profile attribute;
- \`email_verified\`: optional verified attribute, only after confirming the meaning of Core's \`email_is_verified\`;
- \`authenticated_at\`: adapter verification time;
- \`authentication_method\`: fixed server-side identifier such as \`core_token_pair\`;
- only the minimal additional profile attributes needed for CLM provisioning.

Failure result:
- invalid/unknown credentials;
- disabled or ineligible Core identity, if reliably exposed by Core;
- Core service unavailable;
- malformed/incomplete response;
- unsupported protocol response.

No identity may be returned for an ambiguous or unverifiable result. All failures are fail-closed.

### 4.2 Mock contract

The mock implements exactly the same interface and normalized result type as the future live adapter. It uses synthetic users and credentials only.

It must support deterministic scenarios:
- valid identity;
- invalid credentials and unknown user;
- disabled user, if represented by the contract;
- missing or invalid stable subject;
- unverified email;
- changed email with unchanged subject;
- timeout/unavailability;
- malformed response;
- revoked/invalidated credential, where revocation is represented by the contract.

Mock mode must be explicitly enabled in test/development configuration and impossible to enable accidentally in the server-hosted pilot composition.

## 5. Identity mapping and CLM.user lifecycle

### 5.1 Mapping model

\`\`\`text
Core user
  provider + stable subject
           |
           v
CLM external identity mapping
  (provider, external_subject) UNIQUE
  -> CLM.user_id
           |
           v
        CLM.user
           |
           +-- CLM status
           +-- CLM roles and ACL
           +-- project memberships
           +-- CLM-owned business data
\`\`\`

Logical invariant: \`UNIQUE(provider, external_subject)\`.

One active external identity resolves to at most one CLM user. A CLM user may have multiple external identities only through an explicit authorized linking process and only if supported by the current CLM identity model.

Before adding a table or migration, inspect and reuse the current CLM external identity mapping implementation. The existing OIDC mapping is based on a trusted external identity pair and should be extended through its provider-neutral boundary where appropriate. Do not create a parallel mapping store without proving that the existing one cannot represent Core.

### 5.2 First login

First-login provisioning is permitted only under an explicit CLM policy:
1. The adapter has verified the Core identity.
2. No mapping exists for the exact provider/subject pair.
3. The configured pilot provisioning rule allows this identity (for example, allow-list or approved invitation/claim flow).
4. CLM creates or selects one eligible \`CLM.user\`.
5. CLM writes the mapping atomically with the provisioning decision.
6. CLM issues its own session/access token only after the mapping transaction succeeds.

Not every Core user is automatically eligible for CLM merely because they can log in to Taxi.

### 5.3 Existing CLM user linking

If a person already has a CLM account:
- require proof of control of the existing CLM account and a freshly verified Core identity;
- perform mapping atomically;
- reject if the Core identity is already mapped to another CLM user;
- reject any silent merge of two CLM users;
- audit successful and denied linking attempts without storing credentials.

Matching email addresses alone are not proof of account ownership and must not trigger linking.

### 5.4 Repeated login

For an already mapped identity:
- resolve the exact provider/subject pair;
- verify the target CLM user is active and eligible;
- construct a fresh request-scoped CLM actor context;
- apply CLM authorization independently for every command/query.

A changed email or display name does not change the mapping.

### 5.5 Unlinking and relinking

Unlinking requires an authenticated, authorized CLM account-management operation. It must not leave the user without a permitted authentication/recovery path unless explicitly accepted.

Relinking to another CLM user requires proof of control of both sides or an approved administrative recovery procedure. Conflicts fail closed and are auditable. No automatic reassignment or merge is allowed.

## 6. Authentication and authorization sequence

\`\`\`text
CLM client / agent
       |
       | Core token pair (pilot input)
       v
CLM Core Auth Integration
       |
       | Mock adapter in first pilot stage
       | (later: Existing Core API adapter)
       v
VerifiedCoreIdentity
(provider, stable Core subject, verified attributes)
       |
       v
CLM external identity resolver
       |
       +---- no mapping ----> approved provisioning/linking policy
       |
       v
eligible CLM.user
       |
       v
CLM-owned short-lived session/access token
       |
       v
existing CLM MCP authentication boundary
       |
       v
fresh CLM ActorContext
       |
       v
existing CLM Command/Query authorization and ACL
\`\`\`

The Core token pair is not a CLM token. It must not be forwarded to CLM MCP tools, written to logs, stored in CLM business records or used as the CLM actor identifier.

The normalized identity is an input to mapping, not an authorization grant. The final actor is always resolved by CLM.

## 7. Relationship to existing CLM OIDC

The existing OIDC/JWKS verifier and external identity boundary remain supported.

Core Auth is an additional provider/adapter. Its normalized identity enters the same provider-neutral CLM identity resolution boundary. It must not:
- bypass JWT/OIDC verification for OIDC tokens;
- change OIDC issuer/audience/scope rules;
- treat Core token pairs as JWTs;
- make Core authentication equivalent to a CLM project role;
- remove existing OIDC mappings or users.

The Core provider identifier must be stable and distinct from every OIDC issuer identifier.

## 8. Security requirements

1. Core credentials are secrets. Accept them only through a protected channel; never put them in URLs, logs, traces, analytics, test snapshots or error messages.
2. Use TLS for any live network call.
3. Apply strict timeouts, response-size limits and safe error handling.
4. Fail closed on Core timeout, malformed response, ambiguous subject or inability to verify credentials.
5. Do not cache positive Core authentication beyond an explicitly approved short bound. A cache must not outlive credential validity/revocation policy.
6. CLM credentials have their own expiry, audience, issuer and scope policy. They do not inherit an unlimited lifetime from the Core token pair.
7. MCP scopes authorize only the transport/resource surface. CLM roles, memberships and ACL are resolved separately.
8. Never accept client-provided user ID, actor ID, role, permission, project membership or external subject as authoritative.
9. Enforce mapping uniqueness and provisioning transactionally.
10. Authentication, provisioning, linking and unlinking audit events must be redacted and contain no credentials.
11. Mock authentication is unavailable in production/server-hosted composition.
12. Core integration is isolated: its failure cannot affect existing Core clients, and CLM integration must not mutate Core state.

## 9. Pilot test and acceptance matrix

| ID | Scenario | Expected result |
|---|---|---|
| T01 | Valid mock Core identity, eligible for pilot | One CLM user and one mapping created |
| T02 | Repeated login by same provider/subject | Same CLM user; no duplicate |
| T03 | Same subject with changed email | Existing mapping preserved |
| T04 | Different Core subject with same email | No automatic linking |
| T05 | Invalid Core credentials | Denied; no user/mapping created |
| T06 | Missing/malformed subject | Fail closed; no user/mapping |
| T07 | Core adapter unavailable | Fail closed; no CLM token |
| T08 | Malformed or ambiguous Core response | Fail closed; no CLM token |
| T09 | Identity already mapped to another CLM user | Conflict; no reassignment |
| T10 | Link request without proof of CLM account control | Denied |
| T11 | Proof on both sides and no mapping conflict | Atomic link succeeds |
| T12 | Concurrent first logins for same identity | Exactly one mapping and target CLM user |
| T13 | Core access but not on CLM pilot allow-list | Core identity verified; CLM access denied |
| T14 | Mapped CLM user is disabled | CLM access denied |
| T15 | CLM identity but no project ACL | Authentication succeeds; protected operation denied |
| T16 | Core user role changes | No automatic CLM role/ACL change |
| T17 | Mock enabled in server-hosted composition | Startup/configuration fails |
| T18 | Existing OIDC user logs in | Existing OIDC flow and mapping continue |
| T19 | Same subject text in Core and OIDC namespaces | Distinct provider namespaces; no collision |
| T20 | Core token pair appears in logs/error output | Test fails; credentials must be redacted |

Acceptance requires automated adapter-contract, mapping-lifecycle, concurrency/idempotency, fail-closed, OIDC-regression, ACL-separation and mock-isolation tests.

The mock pilot proves CLM-side behaviour only. It does not prove that the current Core API can be called safely from the deployed CLM environment, nor does it prove the future Core integration contract.

## 10. Future Core enhancement — out of scope

Only after the CLM-side pilot is accepted may a separate Core change be considered.

The preferred future capability is a new isolated integration endpoint or token-exchange/introspection contract that:
- validates the existing Core credential pair using Core-owned logic;
- returns a stable Core subject and minimum verified attributes;
- exposes explicit credential/user validity semantics;
- does not change existing Core routes or their behaviour;
- knows nothing about CLM users, roles, projects or ACL;
- has a separately configured client/service trust boundary;
- has explicit timeout, rate-limit, audit and revocation semantics.

The exact endpoint, service authentication, request/response schema, revocation semantics and compatibility tests are not selected here. Do not implement them in Core as part of this CLM pilot.

## 11. Implementation sequence

1. Inspect the current CLM identity mapping repository/resolver and schema; confirm how the Core provider can reuse it.
2. Define typed adapter input/result/error contracts in CLM.
3. Implement MockCoreAuthAdapter behind explicit test/development configuration.
4. Implement CLM provisioning and mapping lifecycle using existing CLM identity storage where possible.
5. Add the test matrix, including concurrent first-login and OIDC regression.
6. Demonstrate the pilot with agents using mock Core identities.
7. Only after acceptance, assess a live CLM-side adapter against the existing Core API without modifying Core.
8. Prepare a separate Core API change proposal only if the existing API proves insufficient.

## 12. Scope and non-goals

Included: CLM-side architecture/model, mock Core adapter, mapping to CLM.user, CLM-owned provisioning/linking and authorization, automated tests and agent pilot acceptance.

Not included: Core source changes/deployment, Taxi or other Core frontend changes, changes to the Core token/session protocol, replacement of the CLM OIDC verifier, production IdP selection, automatic Core-role transfer, MySQL work or production deployment.

## 13. Decision summary

The pilot models Core authentication inside CLM first. Mock and future live adapters share one CLM-owned interface. CLM owns external identity mapping and all CLM user lifecycle and authorization. Any later Core enhancement must be additive, isolated and backward-compatible with every existing Core frontend.
