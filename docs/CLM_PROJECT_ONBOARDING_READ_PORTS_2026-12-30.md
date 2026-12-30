# Project Onboarding Read Models — domain repository boundary

**Date:** 2026-12-30  
**Branch:** `architecture/project-onboarding-read-ports`  
**Scope:** complete read-side extraction for the nine Project onboarding and Agreement QueryEndpoint operations.

## Operations covered

- Project invitation list and detail;
- Project participant list with effective-role filtering;
- join-request list;
- Candidate list;
- OnboardingCase list and detail with immutable event history;
- Agreement list and detail, including parties, immutable versions, confirmations and ExecutionHandoff projections.

## Architecture

`SQLiteProjectOnboardingQueries` now contains query validation, authorization orchestration and read-model mapping only. It no longer contains SQL statements or calls `fetch_one` / `fetch_all`.

All persistence reads are declared by `OnboardingReadRepository` and implemented by `SQLiteReadOnboardingRepository`. The adapter is composed into `SQLiteReadRepositoryBundle.onboarding`; QueryDispatcher receives the normal read bundle through its repository-bundle factory.

Authorization facts are resolved through the same port: membership status, project role assignments, workspace membership and workspace role assignments. Founder-only join-request visibility remains an explicit additional check. Query handlers continue to use the approved `project.view` ACL resolver.

## Preserved invariants

- Every business read is constrained by the requested Project.
- Agreement versions and confirmations are reconciled against the requested Agreement and its parties.
- Invitation secrets and token hashes are never projected.
- Query sessions remain read-only; no write methods are exposed by the read adapter.
- Pagination remains bounded (1–100 rows) and deterministic.
- Query names, response shapes, access rules and MCP publication boundaries are unchanged.
- SQLite remains the CI/reference adapter. No MySQL DDL, migration, production deployment or concurrency claim is introduced.

## Acceptance

Architecture contracts assert that the QueryEndpoint implementation contains no SQL and that the read port declaration, SQLite adapter and read-bundle composition cover the complete method catalogue. Existing onboarding query E2E tests remain the behavioral regression suite.
