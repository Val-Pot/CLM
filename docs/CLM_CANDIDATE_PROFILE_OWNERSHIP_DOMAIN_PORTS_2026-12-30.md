# CandidateProfile Ownership — Domain/Persistence Separation

**Date:** 2026-12-30  
**Branch:** `architecture/candidate-profile-ownership-port`  
**Parent:** Project Onboarding read-model port extraction (PR #131).

## Scope

Complete the CandidateProfile ownership persistence boundary without changing its domain lifecycle or public command contracts.

## Changes

- Keep `CandidateProfile`, ownership status, canonical timestamp validation, and create/confirm/require-owner rules in `candidate_profile.py`.
- Move `SQLiteCandidateProfileRepository` into `sqlite_domain_repositories.py`, alongside the other SQLite CI/reference adapters.
- Keep the existing `CandidateProfileRepository` protocol and transaction-scoped write-bundle composition.
- Update persistence tests to import the adapter from the SQLite adapter module.
- Add architecture contracts proving the aggregate module has no SQL/SQLite dependency and that the bundle composes the centralized adapter.

## Invariants retained

- Only the active ProjectParticipant owner may create and confirm the profile.
- Project, participant, and user identity anchors must agree.
- Ownership confirmation remains one-time and conflict-safe within the caller's UnitOfWork.
- The ownership confirmation event and profile state update remain atomic.
- CandidateProfile versioning and matching behavior are unchanged.
- SQLite remains a CI/reference adapter; no MySQL, production persistence, or deployment work is included.

## Validation

The existing CandidateProfile/CandidateProfileVersion persistence suite remains the behavioral regression suite. The PPAM repository-bundle contract verifies port conformance and shared UnitOfWork ownership. The runtime architecture contract rejects SQL statements and raw persistence calls in the CandidateProfile aggregate module.
