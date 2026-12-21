# CLM Economic ACL Approval Matrix

> Status: `FOUNDER_APPROVED_REQUIREMENTS / RUNTIME_ENABLEMENT_PENDING` — this document records the Founder's approved role boundaries. It does not by itself activate permissions or publish MCP tools.

## 1. Source of truth and safety boundary

- Candidate application matrix: `config/acl/economic-application-candidate.v1.json` (status: `CANDIDATE_NOT_APPROVED`).
- Candidate ACL extension: `config/acl/economic-application-acl-extension.v1.json` (status: `CANDIDATE_NOT_APPROVED`, `effective_authorization=false`).
- Parent ACL manifest: `config/acl/acl-manifest.v1.json` (manifest status: `candidate`).
- Existing approved grant in the parent manifest: `evidence.view/CONTRIBUTOR/OWN (CON-01)`.
- Parent manifest pending mappings: 159 (candidate base: 42; candidate explicit: 117).

**The role boundaries in Section 11 are approved requirements. Runtime grants remain disabled until each corresponding handler, object-scope guard, persisted assignment/delegation lifecycle, and SQLite proof is complete.** Do not infer runtime enablement from this approval record. Production publication remains deny-by-default.

## 2. Decision semantics

- `AUTO`: proposed automatic grant for the named role; still requires explicit governance approval in this extension.
- `EXPLICIT`: proposed permission-specific grant; requires explicit governance approval.
- `OWN`: proposed owner-scoped grant; ownership predicate must be enforced in addition to the permission.
- `CANDIDATE_NOT_APPROVED`: current status of all economic extension grants.
- Application `AUTO` / `EXPLICIT` values below describe candidate command-to-role intent; they do not override the parent manifest approval state.

## 3. Economic permission matrix

| Permission | Scope | Candidate role grants | Implementation status |
|---|---|---|---|
| `agreement.close` | PROJECT | FOUNDER (EXPLICIT) | APPROVED REQUIREMENT; IMPLEMENTATION GATED |
| `agreement.contribution_rule.add` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `agreement.version.confirm` | PROJECT | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | PENDING |
| `agreement.version.publish` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `compensation_obligation.create` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `contract.repayment_policy.configure` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `contract.work.accept` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `contract.work.recognize` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `contract.work.verify` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `project_income.record` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `repayment.allocate_and_settle` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `settlement.confirm` | PROJECT | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | PENDING |
| `work_item.complete` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `work_item.create` | PROJECT | FOUNDER (EXPLICIT) | PENDING |
| `work_log.record` | PROJECT | CONTRIBUTOR (EXPLICIT) | PENDING |

## 4. Command-to-permission mapping

| Application command | ACL permission | Candidate role intent | Decision |
|---|---|---|---|
| `agreement.create` | `agreement.create` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | PENDING |
| `agreement.party.add` | `agreement.edit_draft` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | PENDING |
| `agreement.party.remove` | `agreement.edit_draft` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | PENDING |
| `agreement.version.create_draft` | `agreement.edit_draft` | FOUNDER (AUTO), PROJECT_MANAGER (EXPLICIT) | PENDING |
| `agreement.version.confirm` | `agreement.version.confirm` | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | PENDING |
| `agreement.version.publish` | `agreement.version.publish` | FOUNDER (EXPLICIT) | PENDING |
| `contract.repayment_policy.configure` | `contract.repayment_policy.configure` | FOUNDER (EXPLICIT) | PENDING |
| `agreement.contribution_rule.add` | `agreement.contribution_rule.add` | FOUNDER (EXPLICIT) | PENDING |
| `work_item.create` | `work_item.create` | FOUNDER (EXPLICIT) | PENDING |
| `work_item.complete` | `work_item.complete` | FOUNDER (EXPLICIT) | PENDING |
| `work_log.record` | `work_log.record` | CONTRIBUTOR (EXPLICIT) | PENDING |
| `contract.work.verify` | `contract.work.verify` | FOUNDER (EXPLICIT) | PENDING |
| `contract.work.accept` | `contract.work.accept` | FOUNDER (EXPLICIT) | PENDING |
| `contract.work.recognize` | `contract.work.recognize` | FOUNDER (EXPLICIT) | PENDING |
| `compensation_obligation.create` | `compensation_obligation.create` | FOUNDER (EXPLICIT) | PENDING |
| `project_income.record` | `project_income.record` | FOUNDER (EXPLICIT) | PENDING |
| `repayment.allocate_and_settle` | `repayment.allocate_and_settle` | FOUNDER (EXPLICIT) | PENDING |
| `settlement.confirm` | `settlement.confirm` | FOUNDER (EXPLICIT), CONTRIBUTOR (EXPLICIT) | PENDING |
| `agreement.close` | `agreement.close` | FOUNDER (EXPLICIT) | PENDING |

## 5. Query access matrix

| Query | Candidate access rule | Decision |
|---|---|---|
| `contract.agreement.summary` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | PENDING |
| `contract.work.list` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | PENDING |
| `contract.compensation.summary` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | PENDING |
| `contract.settlements.list` | `ACTIVE_PROJECT_MEMBER_AND_ACTIVE_AGREEMENT_PARTY` | PENDING |

All four queries require both active project membership and active Agreement-party status; they must remain project- and Agreement-scoped. Query allowlist is empty by default.

## 6. Role-centric review

### FOUNDER

- [ ] agreement.close [EXPLICIT]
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

**Decision:** approved role requirement; runtime grant remains gated by implementation and SQLite proof.

### PROJECT_MANAGER

The candidate application map proposes these base ACL permissions for Project Manager. They are not part of the 15-permission economic extension table above and remain pending under the parent manifest's approval policy.

- [ ] agreement.create [EXPLICIT]
- [ ] agreement.edit_draft [EXPLICIT]

**Decision:** pending; no grant activated.

### CONTRIBUTOR

- [ ] agreement.version.confirm [EXPLICIT]
- [ ] settlement.confirm [EXPLICIT]
- [ ] work_log.record [EXPLICIT]

**Decision:** pending; no grant activated.

## 7. MCP publication gate

Every MCP tool requires all of the following, independently:

1. Trusted token verification and CLM identity resolution; caller-supplied actor/party role is forbidden.
2. Tool is explicitly listed in the MCP tool allowlist.
3. Mapped command/query is explicitly listed in the application allowlist.
4. Persisted project role grant is approved and active.
5. Domain guard succeeds: Founder/Executor authority is independently derived from persisted `AgreementParty` rows; project role alone is insufficient.
6. Cross-project and Agreement scoping checks pass.

Current candidate file specifies empty command, query, and MCP tool allowlists and `deny_by_default=true`.

## 8. Domain constraints that remain mandatory

- `CONTRIBUTOR` is only an outer ACL gate for Executor operations; it does not establish Agreement Executor identity.
- `FOUNDER` is only an outer ACL gate; actor must match the persisted Agreement Founder.
- Settlement requires independent persisted Founder and Executor confirmations for the same Settlement.
- Cross-project records and queries are rejected.
- Candidate grants must not bypass idempotency, audit, atomicity, or SQLite persistence constraints.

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

For each runtime grant, record: decision ID, permission code, role code, scope, grant type, ownership/domain predicate, approver, approval date, rationale, and any expiry/review date. Founder approval is already recorded in Section 11. A grant becomes effective only after the canonical approval mechanism records it and the corresponding handler, persisted scope checks, SQLite tests, and separate runtime publication gates are complete.

**This PR does not publish MCP operations or bypass runtime authorization.** It records approved requirements and the implementation gates that must be met before any corresponding capability is enabled.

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

These decisions are binding governance requirements for this implementation. They do not imply that a capability is enabled merely because its role/permission mapping has been recorded.

## 12. Implementation state and remaining proof gates

1. **Reviewer assignment workflow — implemented, CI verification pending:** persisted assignment/revocation is scoped to a specific contract ContributionInput and active Reviewer participant. Verification is allowed only for the assigned object; Founder-only acceptance and recognition remain unchanged. Reviewer query results contain only assigned review materials. Cross-project assignment, wrong-object verification, revocation, and audit are covered by SQLite E2E tests.
2. **Per-query visibility — implemented, CI verification pending:** Founder/Executor access remains Agreement-party scoped; Project Manager sees operational summary and WorkItems only; Observer sees general Agreement summary only; Reviewer sees assigned review materials only; Consultant uses the exact delegated WorkItem query. Compensation and Settlement queries remain unavailable to non-parties.
3. **Consultant delegation — implemented, CI verification pending:** a separate persisted Founder-assigned grant is bound to one project, Agreement, WorkItem, and active Consultant participant. It expires, can be revoked, rejects duplicate active assignment, supports reassignment after expiry, and has audit coverage. It does not grant Ledger, compensation, Settlement, or Agreement-wide WorkItem access.
4. **Project Manager command guards — implemented, CI verification pending:** PM may create/edit draft Agreements and manage WorkItems without being assigned a Founder AgreementParty. PM cannot assign or remove the Founder AgreementParty. Candidate permissions allow operational WorkItem create/complete, while economic commands, verification/acceptance/recognition, Reviewer/Consultant delegation, Agreement publication/confirmation, income, repayment, and Settlement remain denied.
5. **ACL grant activation — not yet performed:** role grants remain candidate-only until the complete all-role SQLite E2E audit and both CI workflows succeed. The canonical base ACL manifest remains unchanged.
6. **MCP publication — intentionally disabled:** production command, query, and MCP tool allowlists remain empty. Production identity-provider validation and a separate publication decision are still required. This work does not create or change MySQL artifacts.

## 13. Final enablement order

1. Complete CI proof for Reviewer assignment, scoped review visibility, revocation, and audit.
2. Complete CI proof for Consultant's expiring, revocable, exact-WorkItem delegation and financial-data denial.
3. Complete CI proof for Project Manager draft and operational task permissions plus all economic-command denials.
4. Activate only Founder-approved ACL grants whose handlers, persisted scope checks, and SQLite tests are proven.
5. Run the final all-role SQLite E2E audit, fix defects within this package, and confirm both CI workflows.
6. Keep production MCP allowlists empty until a separate publication decision and production identity-provider validation.

No capability is considered enabled merely because its role/permission mapping appears in the candidate extension.