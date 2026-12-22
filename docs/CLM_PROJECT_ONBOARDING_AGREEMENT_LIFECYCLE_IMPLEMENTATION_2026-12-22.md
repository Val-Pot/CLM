# CLM — Project Onboarding and Agreement Lifecycle Implementation

**Status:** IMPLEMENTATION — SQLite branch, CI pending  
**Date:** 2026-12-22  
**Base:** `main` after PR #57, `eb7d2e52149fbccf3a5e5df0c978ce92785fbaa9`  
**Branch:** `sqlite/agreement-lifecycle-implementation`

## Scope

This block extends the existing Agreement Command Layer and SQLite schema. It does not replay the historical PR #52–#55 branch lineage and does not change `main`.

## Persistence added

- `project_candidates`: Candidate is a distinct record; linking to an internal User is explicit and requires an already active Project participant.
- `onboarding_cases`: Project-scoped process record with optional explicit expiry, Agreement link, current version and lifecycle status.
- `onboarding_case_events`: append-only transition history.
- `execution_handoffs`: exact Agreement ID and accepted AgreementVersion ID; unique per version.
- SQLite triggers prevent mutation/deletion of confirmed AgreementVersion terms and mutation/deletion of onboarding event history.

## Commands added

- `onboarding.case.create`
- `onboarding.candidate.link_user`
- `onboarding.case.link_agreement`
- `onboarding.case.submit_version`
- `onboarding.case.activate`
- `onboarding.case.expire`
- `onboarding.case.withdraw`
- `onboarding.case.reject`
- `onboarding.case.cancel`
- `onboarding.case.request_termination`
- `onboarding.case.confirm_termination`
- `onboarding.case.closeout`

Existing `agreement.version.create_draft`, `agreement.version.confirm` and `agreement.version.publish` commands are extended to support one pending amendment draft on an active Agreement. Both parties must confirm the exact immutable version. Publication supersedes the previous published version in the same Unit of Work and creates a new exact-version execution handoff.

## Lifecycle guarantees

- Candidate linking is explicit; first login does not create or bind a Candidate.
- Project Manager may administer onboarding but cannot accept/publish an Agreement for the Founder or counterparty.
- Activation requires the linked Candidate User to match the Agreement Executor party.
- Activation reuses existing bilateral hash confirmation and repayment-policy gates.
- Agreement publication, case activation, handoff creation and audit writes share the Command Layer Unit of Work.
- Termination requires a request by one Agreement party and confirmation by the other; it does not itself close the Agreement or settle obligations.
- Closeout delegates to the existing economic closure guard, which rejects unresolved work, unpaid settlements and unresolved allocations.
- Expiry is never implicit: a case expires only when an explicit deadline was supplied and has elapsed.

## Verification

The SQLite E2E suite has been extended to cover initial bilateral activation, exact-version handoff, amendment supersession, amendment handoff, termination confirmation, explicit expiry and Candidate withdrawal. The Python Command Layer workflow now runs this suite. CI results are pending until the implementation branch is opened as a pull request.

## Explicit exclusions

No MCP tool catalog publication, production ACL expansion, OAuth provider choice, production identity assurance claim, MySQL DDL, MySQL migration or MySQL engine test is included in this block.
