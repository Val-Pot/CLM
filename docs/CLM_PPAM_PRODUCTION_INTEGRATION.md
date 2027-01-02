# CLM ↔ PPAM production application integration

## Status and exposure boundary

This block adds the CLM-side transport client and application gateway for the
private PPAM JSON API. It does not register PPAM methods as public MCP tools.
The production MCP tool allow-list remains unchanged and empty for PPAM.

The integration chain is:

\`CLM bearer verification → VerifiedExternalIdentity → CLM ActorContext →
PPAMApplicationGateway → PPAMApplicationClient → signed private HTTP request →
PPAM identity/membership resolution → PPAM matching/negotiation/draft services\`

The gateway reads the exact \`VerifiedExternalIdentity\` placed in request-local
ASGI scope by CLM authentication middleware. It does not accept issuer,
subject, actor ID, or principal ID from tool arguments.

## Configuration

Required deployment environment:

- \`PPAM_INTERNAL_URL\`: PPAM origin, including scheme and optional port; the
  client appends \`/internal/v1\`. HTTPS is required outside loopback tests.
- \`PPAM_SERVICE_TOKEN\`: shared CLM-to-PPAM service credential, at least
  32 characters.
- \`PPAM_IDENTITY_HMAC_SECRET\`: shared HMAC secret, at least 32 UTF-8 bytes.

Secrets must be stored in deployment secret management, not in repository
configuration or user-facing tool arguments. Both credentials must be rotated
under a coordinated deployment procedure.

## Request contract

The client serializes the version-1 JSON envelope once using deterministic
UTF-8 JSON, then signs those exact bytes with HMAC-SHA256:

- \`Authorization: Bearer <PPAM_SERVICE_TOKEN>\`
- \`X-Request-Id: <UUID>\`
- \`X-CLM-Signature: sha256=<HMAC-SHA256(raw body)>\`

The envelope contains \`schema_version\`, \`request_id\`,
\`verified_identity.issuer\`, \`verified_identity.subject\`, \`payload\`, and,
for commands, \`idempotency_key\`.

The PPAM endpoint verifies the service credential and HMAC before trusting
the identity assertion. PPAM then resolves its own identity binding and
project membership. CLM identity authentication does not itself grant PPAM
project access.

## Operations wired by the gateway

1. Create/read MatchingRun from a role assignment, requirement profile
   snapshot and evaluation instant; batch creation pins one server timestamp
   across multiple candidate runs so the RankingEngine can compare one batch.
2. Rank one or more authorized MatchingRuns against an explicit, pilot-safe
   RankingProfile; missing preferred values score zero and the run must pin
   one requirement profile version.
3. Read a persisted RankingRun through the private query boundary; the full
   cross-candidate ranking is restricted to the project principal.
4. Start a negotiation only for an eligible candidate pinned in a persisted
   RankingRun, passing both rankingRunId and matchingRunId.
5. Propose, counter-propose, accept, reject, withdraw and complete negotiation
   properties/session with expected revisions and idempotency keys.
6. Read negotiation state.
7. Compose and read the non-binding Agreement Draft.
8. Read and change the draft inclusion snapshot through the PPAM-owned project-side decision boundary.

The gateway enforces exact command-field sets. Actor/principal identity fields
cannot be added to command payloads.

## Failure and retry semantics

- PPAM response schema version and request correlation ID are checked.
- Remote error messages are not copied into CLM exceptions; only bounded error
  codes and safe messages cross the adapter.
- HTTP redirects are disabled.
- Commands are never retried automatically.
- A timeout or connection failure after sending a command is reported as
  \`OUTCOME_UNKNOWN\`, because PPAM may have committed. A caller must resolve
  state or explicitly retry with the same idempotency key.
- Queries and commands use separate route contracts.

## Test coverage in this block

- Request body HMAC and trusted identity forwarding.
- Command idempotency key placement and route allow-list.
- No automatic retry after ambiguous timeout.
- Response correlation validation and bounded error mapping.
- Gateway route/payload mapping for Matching → Negotiation → Draft.
- Fail-closed behavior when CLM request-local verified identity is absent.

The PPAM acceptance workflow now drives the real CLM MCP SDK client/server
through the CI-only tool registry, the same signed PPAM client used by the CLM
application gateway, the real `public/index.php` HTTP boundary, and durable
SQLite. The fixture seeds PPAM-owned identity/membership and domain snapshots;
matching and ranking are persisted before MCP negotiation begins. The flow
covers ranking read, ranked negotiation start, bilateral proposal/counterproposal,
revision conflicts, idempotent replay, completion and non-binding draft read-back.
The signed HTTP application suite additionally restarts the PHP process during
a persisted negotiation and resumes from SQLite. A deployment-level two-service
smoke test remains a release gate.

## Explicit non-goals

- No new public MCP tool registrations.
- No changes to the production tool allow-list.
- No MySQL work or migration.
- No automatic retries of commands.
- No merge into \`main\`.


Draft inclusion is wired through the CLM private application gateway, not the public MCP tool catalogue. The gateway exposes snapshot read and idempotent INCLUDE/EXCLUDE commands using the PPAM fixed routes. PPAM remains authoritative for project-principal authorization, policy restrictions, expected-revision concurrency, append-only snapshot persistence, and receipt replay. These operations change draft scope only; they do not alter contractual agreement or write to CLM Agreement records.
