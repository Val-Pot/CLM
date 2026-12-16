# CLM — Column-level ER ↔ MySQL Physical specification crosswalk

**Status:** first static attribute pass completed; full constraint audit remains in progress.  
**Branch:** `physical/mysql-design`  
**Sources:** `CLM_ER_MODEL.md` and all five `CLM_PHYSICAL_TABLES_*_MYSQL.md` specifications.  
**Important:** this is a document comparison, not executable DDL validation.

## 1. Method

For each table with an explicit logical ER entity section, the first pass compared named logical attributes with the physical column list. The pass covers direct attribute presence only. It does not prove:
- that the physical type, NULLability or default is correct;
- that PK, candidate keys, UNIQUE and FK definitions are complete;
- that CHECK expressions are enforceable in MySQL 8.4;
- that generated columns, indexes and transaction-level invariants are correct;
- that an attribute's business meaning has not drifted.

The ER document mixes tabular entity definitions and bullet-form definitions. Several ACL/supporting entities are described in consolidated prose sections rather than dedicated entity headings; those require a separate mapping pass.

## 2. First-pass result

- Dedicated physical table sections: 53.
- Logical entities with an explicit attribute block successfully matched in this pass: 42.
- Missing logical attributes in the corresponding physical column lists: **0 detected**.
- This result is a coverage check only, not a blanket PASS for all 53 objects.

The remaining logical/ACL entities described in grouped prose and the technical supporting table structures must be reconciled separately. Do not interpret the 42 matched entities as the complete count of logical entities.

## 3. Confirmed intentional physical mappings / extensions

### 3.1 AgreementTerm.value

Logical ER has a generic `value`. Physical model replaces it with typed fields:
- `HOURLY_RATE` → `rate_amount` + `currency_code`;
- `RISK_COEFFICIENT` → `risk_coefficient`;
- CHECK is intended to prohibit mixed or partial combinations;
- JSON `parameters` is supplemental, not the source of calculation values.

This is the accepted PD-04 mapping. It is a semantic decomposition, not a missing column. Exact DECIMAL precision/range and full `term_type` catalog remain open.

### 3.2 GovernanceRandomDraw.seed

Logical ER describes a reproducible `seed`. The physical specification uses:
- `seed_commitment`;
- `revealed_seed`;
- `algorithm_id` / `algorithm_version`;
- canonical `candidates`.

This reflects the accepted PT-08 commitment/reveal protocol. The implementation must retain enough information to reproduce the result after seed reveal and must define the reveal lifecycle. The old logical wording should be synchronized to this security-preserving physical representation before DDL, without exposing a seed before the draw is complete.

### 3.3 PD-11 supporting project_id

Several association/dependent tables carry physical `project_id` even when the logical ER does not model it as a business attribute. This is an intentional integrity column used in composite FK chains to prevent cross-Project relationships. It must be populated from the parent object in the same transaction and must not become an independently editable business field.

### 3.4 Reviewer active key

`work_log_correction_reviewer_assignments.active_correction_id` is a generated physical key used with UNIQUE to enforce at most one active assignment per Correction. It is not a new logical attribute. MySQL 8.4 generated-column/UNIQUE feasibility and race tests remain pending.

### 3.5 Additional physical metadata

Columns such as `created_at`, `created_by_user_id`, `change_reason`, `captured_at`, and `source_role` may be physical audit/provenance or explicit domain refinements. Each must retain a documented origin and purpose. A physical-only column is not automatically a defect, but must not silently alter the logical contract.

## 4. Explicit unresolved synchronization items

1. **CLOSED in this pass:** synchronized the logical ER wording for GovernanceRandomDraw to the approved commitment/reveal lifecycle (`seed_commitment` + `revealed_seed`).
2. Ensure the PT-08 reveal timing, access control, retention and replay procedure are specified consistently in the Physical Model and Governance command specification.
3. Verify every PD-11 supporting `project_id` has the intended same-Project composite FK, including all association tables and all relevant parent candidate keys.
4. Review all physical-only metadata and generated columns against their stated purpose and source decision.
5. Complete the attribute comparison for ACL/supporting entities described in grouped ER prose (WorkspaceRole, WorkspaceRoleAssignment, Permission, role-permission associations, Delegation, AuditEvent) and technical structures.
6. Continue with key/FK/UNIQUE/CHECK/index and transaction-invariant comparison table by table.

## 5. Additional grouped ACL crosswalk

The grouped ACL/supporting entities in the first identity-area pass have now been compared against the Access Model and physical column specification: WorkspaceRole, WorkspaceRoleAssignment, Permission, ProjectRolePermission, WorkspaceRolePermission, Delegation and AuditEvent. Attribute presence is reconciled; key/FK and command-level findings are recorded in `docs/sqlite-audit/IDENTITY_ACL_KEY_FK_AUDIT.md`. This closes the grouped ACL attribute-presence gap only; it does not close the full physical constraint audit.

## 7. Agreement / Input / Measurement constraint crosswalk

Static key/FK and integrity review of Agreements, AgreementParty, AgreementVersion, AgreementTerm, AgreementContributionRule, ContributionInput, ContributionInputValue, MethodVersion and MeasurementRecord is recorded in `docs/sqlite-audit/AGREEMENT_INPUT_MEASUREMENT_KEY_FK_AUDIT.md`. PD-11 supporting scope links for ContributionInputProfileAssignment, ContributionInputEvidence and MeasurementEvidence were checked against their physical specification.

The review found no proven direct PK/FK contradiction. Eight open clarifications and acceptance gates AGI-01…AGI-08 are recorded. In particular, AgreementParty uniqueness wording, AgreementVersion period overlap, Rule-to-Input Project/type checks, exact MethodVersion binding, and profile-assignment conditional uniqueness must be resolved or covered by explicit transactional command tests before DDL.

## 8. Status

| Check | Status |
|---|---|
| Catalogue-to-physical-section coverage | PASS (53/53 sections) |
| Direct attribute presence, matched explicit ER blocks | PASS (0 missing detected in 42 matched entities) |
| Grouped ACL/supporting entity attribute crosswalk | PASS (7 entities); constraints tracked separately |
| Intentional physical extensions documented | PARTIAL |
| Identity/Workspace/Project PK/FK audit | STATIC PASS WITH OPEN INVARIANTS (see IDA-01…IDA-07) |\n| Agreement/Input/Measurement PK/FK audit | STATIC PASS WITH OPEN INVARIANTS (see AGI-01…AGI-08) |
| CHECK/index audit | NOT COMPLETE |
| Transaction/concurrency audit | NOT COMPLETE |
| Physical ER approval | NOT APPROVED |
| MySQL DDL | NOT CREATED |
| SQLite checkpoint A | NOT PRESENTED |

No MySQL or SQLite DDL may be generated on the basis of this partial pass.
