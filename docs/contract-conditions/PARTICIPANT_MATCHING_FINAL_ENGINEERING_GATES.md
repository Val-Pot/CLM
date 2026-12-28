# Participant Matching — final engineering gates

**Status:** implementation iteration; SQLite reference adapter only  
**Branch:** `implementation/participant-matching-session`  
**PR:** #98 (Draft; not merged)  
**Updated:** 2026-12-28

## Scope and release decision

This document records the four engineering blocks requested for one implementation iteration. It distinguishes completed CLM-side work from the cross-repository PPAM dependency that cannot be truthfully marked complete from the current repositories.

| Block | Result | Evidence / remaining boundary |
|---|---|---|
| 1. SQLite independent-connection concurrency | Implemented as targeted race tests | CandidateProfile publication sequence, duplicate MatchingSession creation, and source mutation racing session creation. This proves the SQLite adapter behavior only; it is not an InnoDB/MySQL concurrency proof. |
| 2. Matching application E2E | Implemented in the SQLite application/persistence suite | CandidateProfile draft → typed source binding → publication → exact Requirement/RoleTemplate pins → MatchingSession creation, evidence blocking, ACL denial rollback, source freshness rejection, and persisted read-back. It is not a production MCP/PPAM protocol E2E. |
| 3. PPAM disclosure freshness | **Blocked by missing authoritative PPAM implementation** | The inspected PPAM integration branch defines the domain contract, but the current PPAM source tree has no durable ProfileDisclosureGrant repository, grant-revision lifecycle, revocation persistence, or server-side resolver callable by CLM. CLM must not fabricate these records or trust a client boolean. |
| 4. Final verification and documentation | Documentation updated; CI verification pending for the current test commit | Targeted workflows must finish successfully. Full regression remains distinct and must not be described as passed when skipped by path filters. |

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

The current PPAM branch's domain model and Matching specification describe these rules, but the current implementation does not supply durable grant storage or an authoritative grant resolver. The CLM-side project-participant and ACL model is not a substitute: CLM identifiers and permissions do not prove PPAM participant consent or PPAM property scope.

Therefore the release gate remains open until PPAM supplies:
1. durable immutable grant revisions and append-only revocation history;
2. a trusted server-side resolver that validates participant/project/role/property/purpose scope and the validity interval at a server-derived evaluation instant;
3. a versioned private application DTO that returns the exact grant revisions and authorized property projection, not a caller-provided boolean;
4. tests for missing, expired, revoked, wrong-project, wrong-role, wrong-purpose, partial-property, and valid grants;
5. an end-to-end CLM-to-PPAM integration test proving the matching engine cannot inspect undisclosed values and that a grant revocation affects only future sessions/runs.

Until that dependency exists, this PR is not production-ready and must remain Draft. Do not add a local CLM disclosure table, invent a PPAM grant ID, accept a client-supplied authorization flag, or silently treat CLM ACL as PPAM consent.

## 4. Verification and deployment boundaries

- SQLite only. No MySQL DDL, migrations, or MySQL test runs.
- No PHP version matrix was added.
- Targeted CI results are reported per exact commit.
- A skipped full-regression job is not a pass.
- PR #98 remains Draft and unmerged.
- `main` is not modified.
- Production MCP exposure remains governed by the existing default-deny allow-list; this PR does not approve any new production tool.

## Normative references

- PPAM `docs/DOMAIN_MODEL.md`, §2.13 and §3: ProfileDisclosureGrant and context/disclosure resolution.
- PPAM `docs/MATCHING_SPEC.md`, §10: evidence and disclosure snapshot contract; §11: disclosure regression cases.
- PPAM `docs/P6_CLM_MCP_INTEGRATION.md`, §§3–4 and §§7–9: domain ownership, trusted bridge, CI-only proof, and production readiness gates.
