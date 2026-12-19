# ProjectDecision acknowledgement and supersession — contract gap register

**Date:** 2026-12-19  
**Branch:** `physical/mysql-design`  
**Status:** CLOSED — all listed domain decisions approved by the project owner on 2026-12-19.  
**Purpose:** Preserve the original evidence/gap register and point to the approved domain contract.

## 1. Resolution

All acknowledgement questions ACK-01…ACK-09 and supersession questions SUP-01…SUP-06 have been resolved by explicit owner acceptance of the recommendations.

The normative approved decisions are recorded in:

`docs/sqlite-audit/PROJECT_DECISION_ACKNOWLEDGEMENT_SUPERSESSION_APPROVED_CONTRACT_2026-12-19.md`

That document is authoritative for transition semantics, comments, timestamps, audit, idempotency, successor cardinality, current-decision derivation, participant snapshots, chain integrity and CI boundaries.

## 2. Approved decisions summary

### Acknowledgement

- First response: `PENDING → ACKNOWLEDGED` or `PENDING → DISAGREED`.
- `NOT_REQUIRED` is terminal and non-actionable.
- A later change to the opposite outcome is permitted only as a new historical action; previous history is preserved.
- Same-outcome retry is idempotent and creates no duplicate AuditEvent.
- Comment is mandatory for `DISAGREED`, optional for `ACKNOWLEDGED`; comments belong to individual response actions.
- `acknowledged_at` records the first terminal response time and is not reset by later changes.
- Outcome-specific AuditEvent codes are used.
- Request-level idempotency key is required and scoped to actor, command and target participant row. Retention duration/storage remain implementation details to define before a real runtime.

### Supersession

- One immediate successor per ProjectDecision; linear chain only.
- Current decision is the terminal node with no successor.
- Only the current decision may be superseded.
- Successor gets a fresh snapshot of active Project participants at creation time.
- Self-links, cycles, cross-Project links and multiple successors are prohibited.
- Successor creation AuditEvent includes predecessor context; predecessor itself is not mutated.

## 3. CI and physical-design boundary

- Acknowledgement mutation and supersession may now be implemented as Python CI reference contracts.
- SQLite tests may verify deterministic functional behavior, but not InnoDB concurrency.
- MySQL 8.4 multi-session tests remain required for concurrent successor uniqueness and other lock-sensitive guarantees.
- The accepted single-successor rule supports a future unique-successor physical constraint, but no DDL/migration is authorized by this decision.
- No production adapters, role seed changes or production runtime claims are authorized.

## 4. Original evidence references

The original open questions were:
- ACK-01…ACK-09: status transitions, NOT_REQUIRED, position changes, retries, comments, timestamps, audit and idempotency.
- SUP-01…SUP-06: successor cardinality, current-decision rule, predecessor eligibility, participant snapshot, cycle prevention and audit.

Source documents:
- `docs/CLM_ACL_COMMAND_MATRIX_MVP.md`, sections 2.15–2.16.
- `docs/CLM_MVP_COMMAND_QUERY_CATALOG_CI_2026-12-19.md`, §5.3 and CI progress notes.
- `docs/CLM_PHYSICAL_TABLES_DECISIONS_EVIDENCE_GOVERNANCE_MYSQL.md`, §§2–3 and §16.
- `db/sqlite/schema.sql`, ProjectDecision, ProjectDecisionParticipant and AuditEvent tables.

This file is retained as the historical gap register. The approved contract above supersedes its former “decisions still required” status.
