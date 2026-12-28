# Participant Matching — Evidence Read Boundary

**Status:** repository-grounded read-boundary finding; normative evidence policy approved in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md)  
**Scope:** SQLite read-side integration for Participant Matching  
**Branch:** `implementation/participant-matching-session`

## 1. Purpose

This note records what the current repository can establish about Evidence and verification, and the minimum safe read boundary for a future Matching Session integration. It does not introduce a property-binding model and does not claim that persisted Evidence resolution is implemented.

## 2. Confirmed persisted model

- `evidence` stores an asset and its metadata. It has no verification status.
- `contribution_input_evidence` attaches an Evidence asset to a ContributionInput and carries the project scope.
- `verification_records` stores the review result. Its result domain is `VERIFIED`, `NOT_VERIFIED`, or `NEEDS_CLARIFICATION`; its record lifecycle is `CURRENT` or `SUPERSEDED`.
- A verification record references a ContributionInput. It does not reference an Evidence row directly.
- The verification chain is scoped to its ContributionInput through the composite self-reference on `(contribution_input_id, supersedes_verification_id)`.
- The current schema has a unique successor constraint on `supersedes_verification_id`, but the Evidence-to-input attachment and verification chain remain separate facts.

Consequently, “Evidence attached” and “ContributionInput currently verified” are distinct predicates. A Matching property cannot be marked verified merely because an attachment exists.

## 3. Existing adapter boundary

- `EvidenceReadRepository` already exposes project-scoped Evidence attachment reads.
- `SQLiteReadReviewRepository` is the read-side review adapter, but currently exposes review listing/process facts and does not expose `get_current_verification_result`.
- `SQLiteReviewRepository.get_current_verification_result(input_id)` is a write-bundle adapter method. Its current query is keyed only by input ID and is not a suitable read-side contract for Matching Session.
- `ReadRepositoryBundle.reviews` is currently typed as `ReviewRepository`, a protocol that also includes mutation methods. This is an existing type-boundary weakness; adding Matching reads should not deepen it.

## 4. Minimum read contract proposed

Add a dedicated read protocol (or extract a properly read-only review protocol) with a project-scoped method equivalent to:

```python
get_current_verification_result(project_id: bytes, input_id: bytes) -> Any
```

The SQLite implementation must:

1. Join `verification_records` to `contribution_inputs` using the input primary key.
2. Require `contribution_inputs.project_id = project_id` in the query itself.
3. Select only `record_status = 'CURRENT'`.
4. Return the verification result and verifier identity facts needed for policy checks; never return an Evidence status because none exists.
5. Treat no current row as “not verified / unresolved”, not as success.
6. Keep the method read-only and expose it only through the read bundle.
7. Add tests for project isolation, VERIFIED, NOT_VERIFIED, NEEDS_CLARIFICATION, superseded history, and no current record.

A batch method may later be preferable for Matching a set of inputs, but its cardinality and ordering contract should be specified before it is added.

## 5. Property binding remains a separate prerequisite

There is currently no canonical, versioned mapping from a candidate profile property to one or more ContributionInputs. `profile_config_json` is only constrained to be JSON object data; the lifecycle tests establish immutability and assignment constraints, not a property schema.

Do not infer bindings from:

- `contribution_type_id`;
- `input_kind`;
- free-text `description`;
- whichever process profile happens to be currently assigned.

The approved domain contract now requires the following to be explicit and versioned:

- the property definition and its stable code;
- the candidate profile version and its explicit bindings;
- whether a property maps to one input, many inputs, or typed InputValues;
- how duplicate, missing, rejected, and superseded inputs are handled;
- whether verification is sufficient by itself or whether attached Evidence is also mandatory;
- participant ownership and project authorization scope.

The distinction remains material: verification is recorded against a ContributionInput, while attached Evidence is a separate asset. RequirementVersion selects NONE, ATTACHED, VERIFIED_INPUT, or ATTACHED_AND_VERIFIED. A current VERIFIED record does not establish file-specific review.

## 6. Authorization and command integration

This read adapter is not an authorization mechanism. Matching Session commands must continue to enter through the shared CommandDispatcher and its canonical authorization resolver, including delegation validity checks, audit, and the established lock plan. A local callback or direct repository invocation must not become an alternate command path.

## 7. Decision status

The product-level evidence policy and source-binding semantics are approved and specified in [PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md](PARTICIPANT_MATCHING_DOMAIN_CONTRACT.md). This note remains a repository finding about the existing Evidence/VerificationRecord read boundary. It does not authorize new permission codes or schema tables. The read-only verification method must be integrated into the Matching resolver only after the table-level design and query contract are reviewed.

SQLite remains the only database target in this workstream. No MySQL DDL or migrations are in scope.
