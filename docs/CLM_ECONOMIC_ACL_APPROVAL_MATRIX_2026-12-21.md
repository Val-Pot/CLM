# CLM Economic ACL Approval Matrix

> Status: `FOUNDER_APPROVED_REQUIREMENTS / SELECTED_ACL_GRANTS_APPROVED / PRODUCTION_MCP_PUBLICATION_DISABLED` — the exact approved tuples are effective in the ACL resolver; production MCP tools remain unpublished.

## 1. Source of truth and safety boundary

- Approved role-requirement matrix: `config/acl/economic-application-candidate.v1.json` (status: `FOUNDER_APPROVED_REQUIREMENTS_RUNTIME_GATED`).
- ACL extension catalogue: `config/acl/economic-application-acl-extension.v1.json` (20 permission codes; source rows remain candidate and `effective_authorization=false`; only exact tuples in the parent approval register are activated by the merged runtime resolver).
- Parent ACL manifest: `config/acl/acl-manifest.v1.json` (manifest status: `candidate`).
- Parent approval register: 30 exact grants — 5 base-manifest grants and 25 extension grants, including Founder, Executor/Contributor, Project Manager, Reviewer, and Consultant permissions.
- Parent manifest pending base mappings: 155 (candidate base: 40; candidate explicit: 115). Extension catalogue mappings are counted separately.

**The role boundaries and exact ACL grants are approved.** The merged ACL resolver activates only the 30 exact tuples in `approved_grants`; unregistered extension rows remain candidate. Command/query allowlists and production MCP tool allowlists remain empty by default, so approval does not publish or expose tools.

## 2. Decision semantics

- `AUTO`: automatic grant for the named role, effective only when the exact tuple is in the parent approval register.
- `EXPLICIT`: permission-specific grant, effective only when the exact tuple is in the parent approval register.
- `OWN`: owner-scoped grant; the ownership predicate is enforced in addition to the permission.
- Extension source rows remain `candidate`; the loader promotes only exact permission/role/grant-type tuples matched by the parent register.
- MCP publication is a separate gate and remains disabled.

## 3. Economic permission matrix

| Permission | Scope | Candidate role grants | Implementation status |
|---|---|---|---|
| `agreement.close` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; close guard implemented |
| `agreement.contribution_rule.add` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; Founder-party guard implemented |
| `agreement.version.confirm` | PROJECT | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | APPROVED; party confirmation guard implemented |
| `agreement.version.publish` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; Founder-only publication guard implemented |
| `compensation_obligation.create` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; Founder-party guard implemented |
| `contract.repayment_policy.configure` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; Founder-party guard implemented |
| `contract.work.accept` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; Founder-only acceptance guard implemented |
| `contract.work.recognize` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; Founder-only recognition guard implemented |
| `contract.work.verify` | PROJECT | FOUNDER (EXPLICIT), REVIEWER (EXPLICIT) | APPROVED; assigned-object guard implemented |
| `project_income.record` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; active Project Founder guard implemented |
| `repayment.allocate_and_settle` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; Founder-only allocation guard implemented |
| `settlement.confirm` | PROJECT | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | APPROVED; bilateral party confirmation implemented |
| `work_item.complete` | PROJECT | FOUNDER (EXPLICIT), PROJECT_MANAGER (EXPLICIT) | APPROVED; operational completion guard implemented |
| `work_item.create` | PROJECT | FOUNDER (EXPLICIT), PROJECT_MANAGER (EXPLICIT) | APPROVED; operational creation guard implemented |
| `work_log.record` | PROJECT | CONTRIBUTOR (EXPLICIT) | APPROVED; own Executor party guard implemented |
| `contract.work.consult` | PROJECT | CONSULTANT (EXPLICIT) | APPROVED; exact delegated WorkItem query implemented |
| `contract.work.consultant.assign` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; persisted expiry/revocation implemented |
| `contract.work.consultant.revoke` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; persisted revocation implemented |
| `contract.work.reviewer.assign` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; persisted assignment implemented |
| `contract.work.reviewer.revoke` | PROJECT | FOUNDER (EXPLICIT) | APPROVED; persisted revocation implemented |

## 4. Command-to-permission mapping

| Application command | ACL permission | Candidate role intent | Decision |
|---|---|---|---|
| `agreement.create` | `agreement.create` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | APPROVED |
| `agreement.party.add` | `agreement.edit_draft` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | APPROVED |
| `agreement.party.remove` | `agreement.edit_draft` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | APPROVED |
| `agreement.version.create_draft` | `agreement.edit_draft` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | APPROVED |
| `agreement.version.confirm` | `agreement.version.confirm` | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | APPROVED |
| `agreement.version.publish` | `agreement.version.publish` | FOUNDER (EXPLICIT) | APPROVED |
| `contract.repayment_policy.configure` | `contract.repayment_policy.configure` | FOUNDER (EXPLICIT) | APPROVED |
| `agreement.contribution_rule.add` | `agreement.contribution_rule.add` | FOUNDER (EXPLICIT) | APPROVED |
| `work_item.create` | `work_item.create` | FOUNDER (EXPLICIT), PROJECT_MANAGER (EXPLICIT) | APPROVED |
| `work_item.complete` | `work_item.complete` | FOUNDER (EXPLICIT), PROJECT_MANAGER (EXPLICIT) | APPROVED |
| `work_log.record` | `work_log.record` | CONTRIBUTOR (EXPLICIT) | APPROVED |
| `contract.work.verify` | `contract.work.verify` | FOUNDER (EXPLICIT), assigned REVIEWER (EXPLICIT) | APPROVED |
| `contract.work.accept` | `contract.work.accept` | FOUNDER (EXPLICIT) | APPROVED |
| `contract.work.recognize` | `contract.work.recognize` | FOUNDER (EXPLICIT) | APPROVED |
| `compensation_obligation.create` | `compensation_obligation.create` | FOUNDER (EXPLICIT) | APPROVED |
| `project_income.record` | `project_income.record` | FOUNDER (EXPLICIT) | APPROVED |
| `repayment.allocate_and_settle` | `repayment.allocate_and_settle` | FOUNDER (EXPLICIT) | APPROVED |
| `settlement.confirm` | `settlement.confirm` | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | APPROVED |
| `agreement.close` | `agreement.close` | FOUNDER (EXPLICIT) | APPROVED |
| `contract.work.reviewer.assign` | `contract.work.reviewer.assign` | FOUNDER (EXPLICIT) | APPROVED |
| `contract.work.reviewer.revoke` | `contract.work.reviewer.revoke` | FOUNDER (EXPLICIT) | APPROVED |
| `contract.work.consultant.assign` | `contract.work.consultant.assign` | FOUNDER (EXPLICIT) | APPROVED |
| `contract.work.consultant.revoke` | `contract.work.consultant.revoke` | FOUNDER (EXPLICIT) | APPROVED |

## 5. Query access matrix

| Query | Candidate access rule | Decision |
|---|---|---|
| `contract.agreement.summary` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | APPROVED; role-specific filters implemented |
| `contract.work.list` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | APPROVED; role-specific filters implemented |
| `contract.compensation.summary` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | APPROVED; role-specific filters implemented |
| `contract.settlements.list` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | APPROVED; own-party scope |
| `contract.work.consult` | `ACTIVE_CONSULTANT_AND_EXACT_OBJECT_DELEGATION` | APPROVED; exact WorkItem assignment scope |

Agreement, WorkItem, compensation, and Settlement queries require active project membership and Agreement-party scope, with Executor data filtered to the Executor participant. Reviewer materials are restricted to assigned ContributionInputs. Consultant query access requires the exact persisted WorkItem assignment. Query allowlist remains empty by default.

## 6. Role-centric review

### FOUNDER

- [x] agreement.close [EXPLICIT]
- [ ] agreement.contribution_rule.add [EXPLICIT]
- [ ] agreement.version.confirm [EXPLICIT]
- [ ] agreement.version.publish [EXPLICIT]
- [ ] compensation_obligation.create [EXPLICIT]
- [ ] contract.repayment_policy.configure [EXPLICIT]
- [ ] contract.work.accept [EXPLICIT]
- [ ] contract.work.recognize [EXPLICIT]
- [ ] contract.work.verify [EXPLICIT]
- [ ] project_income.record [EXPLICIT]
- [ ] repayment.allocate_and_settle [EXPLICIT]
- [ ] settlement.confirm [EXPLICIT]
- [ ] work_item.complete [EXPLICIT]
- [ ] work_item.create [EXPLICIT]

**Decision:** approved and present in the exact parent approval register; persisted domain guards remain mandatory.

### PROJECT_MANAGER

Project Manager has approved operational grants for draft Agreement creation/editing and WorkItem create/complete. These do not grant Agreement Founder status or economic authority.

- [ ] agreement.create [EXPLICIT]
- [ ] agreement.edit_draft [EXPLICIT]

**Decision:** approved exact tuples; command handlers independently enforce operational-only boundaries.

### CONTRIBUTOR

- [ ] agreement.version.confirm [EXPLICIT]
- [ ] settlement.confirm [EXPLICIT]
- [ ] work_log.record [EXPLICIT]

**Decision:** approved exact tuples; Executor remains scoped to its own Agreement party and work.

### REVIEWER

- [x] contract.work.verify [EXPLICIT; assigned ContributionInput only]

**Decision:** approved; Reviewer cannot accept or recognize work.

### OBSERVER

- No command permissions.

**Decision:** approved; summary-only project visibility.

### CONSULTANT

- [x] contract.work.consult [EXPLICIT; exact delegated WorkItem only]

**Decision:** approved; no Ledger, compensation, or Settlement access.

## 7. MCP publication gate

Every MCP tool requires all of the following, independently:

1. Trusted token verification and CLM identity resolution; caller-supplied actor/party role is forbidden.
2. Tool is explicitly listed in the MCP tool allowlist.
3. Mapped command/query is explicitly listed in the application allowlist.
4. Persisted project role grant is approved and active.
5. Domain guard succeeds: Founder/Executor authority is independently derived from persisted `AgreementParty` rows; project role alone is insufficient.
6. Cross-project and Agreement scoping checks pass.

The application policy specifies empty command, query, and MCP tool allowlists and `deny_by_default=true`.

## 8. Domain constraints that remain mandatory

- `CONTRIBUTOR` is only an outer ACL gate for Executor operations; it does not establish Agreement Executor identity.
- `FOUNDER` is only an outer ACL gate; actor must match the persisted Agreement Founder.
- Settlement requires independent persisted Founder and Executor confirmations for the same Settlement.
- Cross-project records and queries are rejected.
- Approved grants must not bypass idempotency, audit, atomicity, or SQLite persistence constraints.

## 9. Governance decision register

| Decision item | Proposed disposition | Approval status |
|---|---|---|
| Economic extension permissions listed above | Implement only the Founder-approved role boundaries in Section 11 | APPROVED REQUIREMENT; RUNTIME GATED |
| Query access rules | Implement the query visibility rules in Section 11 with object-level isolation | APPROVED REQUIREMENT; RUNTIME GATED |
| MCP tool publication | Keep empty until separate publication decision and production identity validation | APPROVED GATE; ALLOWLISTS REMAIN EMPTY |
| Project Manager grants | Implement draft/operational rights only; deny all economic actions | APPROVED REQUIREMENT; RUNTIME GATED |
| Contributor grants | Implement own-work and bilateral Agreement-party actions only | APPROVED REQUIREMENT; RUNTIME GATED |
| Reviewer / Observer / Consultant access | Reviewer assigned-object review only; Observer general information only; Consultant narrow task delegation only | APPROVED REQUIREMENT; RUNTIME GATED |

## 10. Approval procedure

The parent manifest records 30 exact approved tuples with decision `FOUNDER-ACL-APPROVAL-2026-12-21` (plus the pre-existing `CON-01` grant). The ACL loader checks permission code, role code, and grant type before materializing an approved runtime grant. Candidate extension rows without a matching register entry remain inert. Each handler still enforces its persisted domain/object boundary.

**This approval does not publish MCP operations.** Production command, query, and MCP tool allowlists remain empty pending a separate publication decision and production identity-provider validation.

## 11. Founder approval record — exact selected options

The Founder approved the recommended package on 2026-12-21: **1B, 2B, 3B, 4B, 5D, 6A/A/B, 7C**.

| Choice | Approved rule |
|---|---|
| **1B — Founder** | Full economic lifecycle authority. The Founder may perform the economic operations but cannot confirm on behalf of the Executor. |
| **2B — Executor** | May register own work, confirm the Agreement version as its party, inspect own calculation, and confirm receipt of own Settlement. |
| **3B — Project Manager** | May manage project tasks and participants and create/edit draft Agreements. No economic operations, acceptance, recognition, income, repayment, or settlement confirmation. |
| **4B — Reviewer** | May verify only work items explicitly assigned to that Reviewer. Founder alone accepts work and recognizes contributions. |
| **5D — Query access** | Founder: full Agreement view. Executor: own Agreement, own work, own calculations and own Settlements. Project Manager: operational data only, no financial details. Reviewer: assigned review materials only. Observer: general project information only. |
| **6A/A/B — Role boundaries** | Reviewer: assigned checks only. Observer: no economic access. Consultant: only narrow, explicitly delegated rights for a specific task; no automatic Ledger or Settlement access. |
| **7C — Settlement** | Two independent confirmations are mandatory: Founder confirms payment; Executor confirms receipt. Neither confirmation can be supplied by the other party or by a Project Manager, Reviewer, Observer, or Consultant. |

These decisions are binding governance requirements. Exact approved ACL tuples are effective in the resolver; actual commands remain behind closed-by-default application/MCP allowlists and their domain guards.

## 12. Implementation state and remaining proof gates

1. **Reviewer assignment workflow — implemented, CI verification pending:** persisted assignment/revocation is scoped to a specific contract ContributionInput and active Reviewer participant. Verification is allowed only for the assigned object; Founder-only acceptance and recognition remain unchanged. Reviewer query results contain only assigned review materials. Cross-project assignment, wrong-object verification, revocation, and audit are covered by SQLite E2E tests.
2. **Per-query visibility — implemented, CI verification pending:** Founder/Executor access remains Agreement-party scoped; Project Manager sees operational summary and WorkItems only; Observer sees general Agreement summary only; Reviewer sees assigned review materials only; Consultant uses the exact delegated WorkItem query. Compensation and Settlement queries remain unavailable to non-parties.
3. **Consultant delegation — implemented, CI verification pending:** a separate persisted Founder-assigned grant is bound to one project, Agreement, WorkItem, and active Consultant participant. It expires, can be revoked, rejects duplicate active assignment, supports reassignment after expiry, and has audit coverage. It does not grant Ledger, compensation, Settlement, or Agreement-wide WorkItem access.
4. **Project Manager command guards — implemented, CI verification pending:** PM may create/edit draft Agreements and manage WorkItems without being assigned a Founder AgreementParty. PM cannot assign or remove the Founder AgreementParty. Candidate permissions allow operational WorkItem create/complete, while economic commands, verification/acceptance/recognition, Reviewer/Consultant delegation, Agreement publication/confirmation, income, repayment, and Settlement remain denied.
5. **ACL grant activation — implemented:** the parent approval register contains 30 exact approved grants; the resolver materializes only those tuples. Reviewer assignment/revocation and Consultant assignment/revocation have explicit Founder grants and MCP operation mappings. Remaining proof is the final all-role SQLite E2E audit and CI confirmation.
6. **MCP publication — intentionally disabled:** production command, query, and MCP tool allowlists remain empty. Production identity-provider validation and a separate publication decision are still required. This work does not create or change MySQL artifacts.

## 13. Final enablement order

1. Reviewer assignment, exact-object verification, revocation, and audit are implemented.
2. Consultant exact-WorkItem assignment, expiry, revocation, and financial-data denial are implemented.
3. Project Manager draft/operational command guards are implemented; economic operations remain denied.
4. The 30 Founder-approved ACL tuples are registered; only exact tuples resolve.
5. Run the final all-role SQLite E2E audit, fix defects within this package, and confirm both CI workflows.
6. Keep production MCP allowlists empty until a separate publication decision and production identity-provider validation.

No capability is considered enabled merely because its role/permission mapping appears in the candidate extension.