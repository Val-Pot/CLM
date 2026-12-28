# Participant Matching — final engineering gates

**Status:** CLM SQLite implementation, full SQLite regression, SQLite reference suite, PR smoke, Command Layer contracts, and Windows targeted tests passed on current PR head; PPAM disclosure persistence implemented in a separate Draft PR; production cross-service release gate remains open.  
**Branch:** `implementation/participant-matching-session`  
**CLM PR:** [#98](https://github.com/Val-Pot/CLM/pull/98) — Draft, not merged  
**PPAM PR:** [#12](https://github.com/Val-Pot/CLM-PPAM/pull/12) — Draft, not merged  
**Updated:** 2026-12-28

## Four engineering blocks

| Block | Result | Evidence / remaining boundary |
|---|---|---|
| 1. SQLite independent-connection concurrency | Implemented and passed | CandidateProfile publication sequencing, duplicate MatchingSession creation, and source mutation racing session creation. This proves SQLite adapter behavior only, not MySQL/InnoDB lock equivalence. |
| 2. Matching application E2E | Implemented and passed | Source-bound CandidateProfile draft → publication → exact Requirement/RoleTemplate pins → MatchingSession creation, evidence blocking, ACL denial rollback, freshness rejection, and persisted read-back. It is an application-level SQLite E2E, not a production PPAM protocol E2E. |
| 3. PPAM disclosure freshness | PPAM-owned persistence and resolver implemented; production bridge remains open | PPAM PR #12 provides immutable SQLite grant revisions, append-only revocation history, and a server-side resolver that filters the authorized property projection. PHP 8.2 acceptance tests and CI MCP E2E pass. There is still no production private HTTP route, provider-backed identity mapping, or trusted MatchingRun orchestration. |
| 4. Final verification and documentation | Full SQLite regression, SQLite reference suite, PR smoke, Command Layer contracts, and Windows targeted tests passed | Current CLM PR head `62bf1db334bd64496a1a72b80f3f2c904ca7dbfb`: full regression run `52318621228` passed (72 successful steps), SQLite reference run `52318621045` passed, PR schema smoke run `52318635236` passed, and Command Layer + Windows targeted run `52318635288` passed. Windows full regression was skipped by workflow conditions and is not claimed as passed. |

## 1. SQLite concurrency coverage

The persistence suite uses two independent SQLite connections to the same file-backed database and starts competing writers with `BEGIN IMMEDIATE`.

The cases assert:
1. Two CandidateProfileVersion publications for one CandidateProfile receive consecutive version numbers (1 and 2).
2. A MatchingSession creation racing a change to its exact bound ContributionInputValue has only two acceptable outcomes: the source change wins and session creation rejects the stale snapshot, or session creation wins and the invalidation trigger moves the session out of ACTIVE.
3. Two requests racing to create the same MatchingSession ID produce one session and one CREATED event; the competing request receives STATE_CONFLICT.

These tests are SQLite-specific and do not claim production MySQL lock equivalence.

## 2. Matching application E2E boundary

The application-level integration path is:

`CandidateProfileVersion repository → published source-bound snapshot → published RequirementVersion + pinned RoleTemplateVersion → MatchingSession application service → SQLite lifecycle/event triggers → read-back`.

The suite also exercises evidence-policy blocking, exact source/value revalidation, active owner/participant checks, candidate-selection/source ACL denial, savepoint rollback, and persistence after connection reopen.

The ACL callback is an injected test boundary. This does not constitute a provider-backed identity test or a production MCP/PPAM transport E2E.

## 3. PPAM disclosure — authoritative dependency and fail-closed rule

PPAM owns profile disclosure. The separate [CLM-PPAM PR #12](https://github.com/Val-Pot/CLM-PPAM/pull/12), branch `feat/p6-disclosure-persistence`, commit `c7ee188d95b917d8227244f88463efa910c98eb0`, implements:

- immutable SQLite ProfileDisclosureGrant revisions scoped to participant, project, optional role assignment, exact property IDs, purpose, and validity interval;
- append-only revocation events with database-enforced immutability;
- server-side DisclosureResolver and exact authorized property projection;
- tests for participant/project/role/property/purpose scope, expiry, revocation, historical replay, latest revision selection, hidden-value exclusion, and immutable history.

PPAM PHP 8.2 tests and its CI-only MCP E2E both pass. However, PR #12 remains Draft and unmerged. It does not yet include a production private HTTP route, provider-backed PPAM identity/authorization mapping, or trusted MatchingRun orchestration.

A MatchingRun must pin exact grant revisions and the authorized property projection. Hidden properties must not enter the matching engine and must resolve to UNKNOWN, never MISMATCH. Revocation affects future snapshots and does not rewrite historical runs.

The production release gate remains open until:
1. PPAM's private application route invokes the resolver only after trusted PPAM identity and authorization checks, derives server time, and returns a versioned grant/projection DTO;
2. CLM's trusted application boundary consumes that DTO and pins exact grant revisions/projection into MatchingSession/MatchingRun creation;
3. a real end-to-end CLM-to-PPAM test proves undisclosed values never enter the matching engine and revocation affects future sessions/runs only.

Do not add a local CLM disclosure table, invent a PPAM grant ID, accept a client-supplied authorization flag, or treat CLM ACL as PPAM consent.

## 4. Verification and deployment boundaries

- Full SQLite schema/Command Layer/MCP regression passed on current CLM PR head `62bf1db334bd64496a1a72b80f3f2c904ca7dbfb`: run `52318621228` (72 successful steps).
- SQLite reference suite passed on the same head: run `52318621045`.
- PR-triggered SQLite schema smoke passed: run `52318635236`.
- Command Layer contracts and Windows targeted tests passed: run `52318635288`.
- Windows MCP full regression was skipped by workflow conditions; it is not marked passed.
- The full regression caught a stale VerificationRecord test fixture that attempted a second CURRENT row for one ContributionInput. The fixture now supersedes the existing CURRENT rows for both test inputs before inserting their successor rows; the corrected full regression passed.
- PPAM PHP tests and MCP E2E passed on head `c7ee188d95b917d8227244f88463efa910c98eb0`.
- SQLite only. No MySQL DDL, migrations, or MySQL test runs.
- No PHP version matrix was added.
- PR #98 and PR #12 remain Draft and unmerged. Neither repository's `main` branch was modified.
- Production MCP exposure remains default-deny; no new production tool is approved by these PRs.

## Cross-repository implementation

- PPAM disclosure persistence: [CLM-PPAM PR #12](https://github.com/Val-Pot/CLM-PPAM/pull/12).
- CLM Matching implementation: [CLM PR #98](https://github.com/Val-Pot/CLM/pull/98).

## Normative references

- PPAM `docs/DOMAIN_MODEL.md`, §2.13 and §3: ProfileDisclosureGrant and context/disclosure resolution.
- PPAM `docs/MATCHING_SPEC.md`, §10: disclosure snapshots and matching projection.
- PPAM `docs/P6_CLM_MCP_INTEGRATION.md`: domain ownership, trusted bridge, CI-only proof, and production readiness gates.
