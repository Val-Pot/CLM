# Participant Matching — final engineering gates

**Status:** implementation iteration completed for CLM SQLite slice; PPAM disclosure persistence submitted separately; production cross-service release gate remains open  
**Branch:** `implementation/participant-matching-session`  
**PR:** #98 (Draft; not merged)  
**Updated:** 2026-12-28

## Scope and release decision

This document records the four engineering blocks requested for one implementation iteration. It distinguishes completed CLM-side work from the cross-repository PPAM dependency that cannot be truthfully marked complete from the current repositories.

| Block | Result | Evidence / remaining boundary |
|---|---|---|
| 1. SQLite independent-connection concurrency | Implemented as targeted race tests | CandidateProfile publication sequence, duplicate MatchingSession creation, and source mutation racing session creation. This proves the SQLite adapter behavior only; it is not an InnoDB/MySQL concurrency proof. |
| 2. Matching application E2E | Implemented in the SQLite application/persistence suite | CandidateProfile draft → typed source binding → publication → exact Requirement/RoleTemplate pins → MatchingSession creation, evidence blocking, ACL denial rollback, source freshness rejection, and persisted read-back. It is not a production MCP/PPAM protocol E2E. |
| 3. PPAM disclosure freshness | **PPAM persistence/resolver implemented in separate Draft PR #12; production bridge still open** | PPAM PR #12 adds immutable SQLite grant revisions, append-only revocation history, and a server-side DisclosureResolver with scope/expiry/revocation enforcement and projection filtering. It is not merged, CI is being completed, and there is still no production private HTTP route, provider-backed PPAM identity mapping, or trusted MatchingRun orchestration. CLM must not fabricate these records or trust a client boolean. |
| 4. Final verification and documentation | **CLM targeted CI passed on bd84ca…; full regression not run** | Command-layer contract, Windows targeted tests, SQLite reference tests, and PR smoke passed on the exact head. Full regression jobs were skipped by their workflow conditions; this is not a full-regression pass. PPAM PR #12 has its own new CI run after a test-only correction. |

## 1. SQLite concurrency coverage

The persistence suite now uses two independent SQLite connections to the same file-backed database and starts competing writers with `BEGIN IMMEDIATE`.

The new cases assert:

1. Two CandidateProfileVersion publications for one CandidateProfile receive consecutive version numbers (1 and 2), with no duplicate sequence allocation.
2. A MatchingSession creation racing a change to its exact bound ContributionInputValue has only two acceptable outcomes:
   - the source change commits first and session creation rejects the now-stale CandidateProfile snapshot; or
   - session creation commits first and the source-invalidation trigger moves the session out of ACTIVE.
   A session left ACTIVE against the changed source is a test failure.
3. Two requests racing to create the same MatchingSession ID produce one session and one CREATED event; the competing request receives a stable STATE_CONFLICT.

SQLite serializes writers differently from MySQL/InnoDB. These tests are scoped to the SQLite reference implementation and do not claim production lock equivalence.

## 2. Matching application E2E boundary

The current application-level integration path is:

`CandidateProfileVersion repository → published source-bound snapshot → published RequirementVersion + pinned RoleTemplateVersion → MatchingSession application service → SQLite lifecycle/event triggers → read-back`.

The suite also exercises evidence-policy blocking, exact source/value revalidation, active owner/participant checks, candidate-selection/source ACL denial, savepoint rollback, and persistence after connection reopen.

The ACL callback in the SQLite reference tests is an injected test boundary. This does not constitute a provider-backed identity test or a full MCP transport E2E. PPAM P6.2's companion MCP test remains a CI-only synthetic fixture and does not provide production MatchingRun/disclosure orchestration.

## 3. PPAM disclosure — authoritative dependency and fail-closed rule

PPAM is the owner of profile disclosure. The inspected PPAM domain contract defines ProfileDisclosureGrant as an immutable, revocable authorization scoped to:
- participant;
- PPAM project;
- optional RoleAssignment;
- property IDs;
- purpose (MATCHING and/or NEGOTIATION);
- validity interval;
- grantor and revocation event.

A MatchingRun must pin exact grant revisions and the authorized property projection. Hidden properties must be unavailable to the matching engine and must resolve to UNKNOWN, never MISMATCH. Revocation affects future snapshots and does not rewrite historical runs.

PPAM has now submitted a separate implementation in [CLM-PPAM PR #12](https://github.com/Val-Pot/CLM-PPAM/pull/12), branch feat/p6-disclosure-persistence, commit a30ddfe17ab74e634dbf8cf6cb9a58e0e127d68a. It adds PPAM-owned SQLite grant revision storage, append-only revocation events, and a DisclosureResolver that filters the exact authorized property projection. The PR is Draft and not merged. The production private HTTP route, provider-backed PPAM identity/authorization mapping, and trusted MatchingRun creation are not yet implemented. The CLM-side project-participant and ACL model is not a substitute: CLM identifiers and permissions do not prove PPAM participant consent or PPAM property scope.

The release gate remains open until:
1. PPAM PR #12 passes its PHP 8.2 CI and is reviewed/merged or otherwise made available as an approved dependency;
2. PPAM adds a private application route that invokes the resolver only after trusted PPAM identity and authorization checks, derives server time, and returns a versioned grant/projection DTO;
3. CLM's trusted application boundary consumes that DTO and pins exact grant revisions/projection into MatchingSession/MatchingRun creation;
4. an end-to-end CLM-to-PPAM test proves that undisclosed values never enter the matching engine and revocation affects future sessions/runs only.

Until that dependency exists, this PR is not production-ready and must remain Draft. Do not add a local CLM disclosure table, invent a PPAM grant ID, accept a client-supplied authorization flag, or silently treat CLM ACL as PPAM consent.

## 4. Verification and deployment boundaries

- SQLite only. No MySQL DDL, migrations, or MySQL test runs.
- No PHP version matrix was added.
- CLM targeted CI results are reported against exact head bd84ca694272ea934ffd60e755933b41f48fab8e: command-layer contract, Windows targeted tests, SQLite reference tests and PR smoke passed.
- Full Windows regression and the separate full-regression job were skipped; no claim of full-regression completion is made.
- PPAM disclosure CI is tracked independently in PPAM PR #12.
- PR #98 remains Draft and unmerged.
- `main` is not modified.
- Production MCP exposure remains governed by the existing default-deny allow-list; this PR does not approve any new production tool.

## Cross-repository implementation

- PPAM disclosure persistence: [CLM-PPAM PR #12](https://github.com/Val-Pot/CLM-PPAM/pull/12), branch feat/p6-disclosure-persistence. Draft; not merged.
- CLM PR #98 remains the consumer-side SQLite implementation and remains Draft.

## Normative references

- PPAM `docs/DOMAIN_MODEL.md`, §2.13 and §3: ProfileDisclosureGrant and context/disclosure resolution.
- PPAM `docs/MATCHING_SPEC.md`, §10: evidence and disclosure snapshot contract; §11: disclosure regression cases.
- PPAM `docs/P6_CLM_MCP_INTEGRATION.md`, §§3–4 and §§7–9: domain ownership, trusted bridge, CI-only proof, and production readiness gates.
