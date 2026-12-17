# CLM Competitive Analysis — Preliminary Desk Research

**Status:** Preliminary / not yet validated through hands-on product testing or customer interviews  
**Prepared:** 2026-12-17  
**Scope:** CLM as a product module within a common SaaS platform that also includes AW.

## 1. Purpose and status

This document records the first-pass competitive scan. It is intended to preserve the current findings, not to establish a final market position or claim that CLM has a unique, uncontested niche.

The scan is based on publicly available product descriptions and pages. Feature classifications below are provisional. A feature not found in reviewed public materials is marked as “not established”, not as proof that the competitor does not support it.

Detailed competitor teardown is intentionally deferred.

## 2. Product and platform framing

The working platform concept is:

- One SaaS platform under a common product umbrella.
- Two independently usable functional blocks:
  - **AW** — work-activity tracking and analytics.
  - **CLM** — contribution registration, evidence, review, acceptance, evaluation and Contribution Ledger.
- The customer chooses **AW**, **CLM**, or **AW + CLM**.
- Neither block requires the customer to buy or use the other.
- The blocks may exchange data. AW may be one source of activity evidence for CLM, but activity data does not automatically become an accepted contribution.
- Pricing should support standalone AW and CLM subscriptions and a combined offer.

This is a modular platform, not two unrelated SaaS products and not one indivisible product.

## 3. CLM problem definition used for comparison

The competitive scan distinguishes the following stages:

1. Registration of a contribution.
2. Description / measurement of the contribution.
3. Submission and attachment of Evidence.
4. Review or verification.
5. Acceptance, rejection or return for clarification.
6. Evaluation under rules agreed by the participants.
7. Recording in the Contribution Ledger, preserving provenance and history.
8. Use of the recorded information under the participants’ agreements.

CLM does not prescribe a universal economic allocation model. Economic participation and reward rules are established by agreement between project participants; CLM records and supports the agreed process.

A key methodological distinction is maintained between:
- activity or work observed;
- a contribution claimed by a participant;
- evidence submitted for that claim;
- a contribution reviewed and accepted;
- an evaluated contribution recorded in the Ledger.

## 4. Competitor landscape

### 4.1. Closest products identified

| Product | Public positioning / overlap with CLM | Initial relevance |
|---|---|---|
| **Tillio** — https://www.tillio.ai/ | Contribution tracking, contribution evaluation, agreements / allocation and a ledger-oriented approach. Public materials describe AI-assisted evaluation and participant review. | Very high; closest direct competitor identified in this first scan. |
| **FounderSync** — https://foundersync.io/ | Founder agreements, tracking work and contributions, fairness discussions and cap-table-related workflows. | High; close in founder-team contribution accounting, but apparently narrower in target use case. |
| **Sabi** — https://sabiapp.co/ | Project/program management, participant contributions, supporting materials, budgets and reporting. | Medium; adjacent in project transparency and documenting activity / results. |

### 4.2. Adjacent products and alternative approaches

| Product | Public positioning / relevant idea | Relationship to CLM |
|---|---|---|
| **SourceCred** — https://sourcecred.io/ | Graph-based reputation / contribution-credit approach for communities. | Alternative contribution-credit and weighting model. |
| **Coordinape** — https://coordinape.com/ | Peer allocation of recognition / reward units among contributors. | Alternative collective recognition and reward allocation mechanism. |
| **Open Collective** — https://opencollective.com/ | Transparent finances, expenses, budgets and payouts for collectives. | Relevant to financial transparency and payment records, not a complete contribution lifecycle equivalent. |
| **Gitcoin** — https://www.gitcoin.co/ | Grants and funding mechanisms for open-source and public-good projects. | Adjacent funding ecosystem; not a direct CLM substitute. |

## 5. Initial competitive observations

### Tillio

Why it matters:
- Its public positioning overlaps directly with contribution registration and tracking.
- It describes contribution categories, evaluation, review / discussion and ledger-related functionality.
- It is therefore the first product to examine in depth if and when detailed research resumes.

Caveats:
- Public materials and product maturity/status need independent verification.
- Pricing and feature availability should not be treated as confirmed without checking the current product and terms.
- Do not assume every described feature is generally available.

### FounderSync

Why it matters:
- It connects founder agreements with contribution tracking and fairness / ownership discussions.
- It is relevant to the problem of making founder contributions visible and discussing their relationship to ownership.

Potential distinction to test:
- Its focus appears centered on startup co-founders and equity / cap-table questions, while CLM is intended to support broader collaborative projects and participant-defined agreements.

### Sabi

Why it matters:
- It demonstrates demand for traceability of project activity, evidence, budgets and reporting.
- It may compete for organizations that need project-level transparency rather than a dedicated contribution ledger.

Potential distinction to test:
- Whether it supports the complete contribution lifecycle as separate states and decisions, rather than primarily project/program monitoring and reporting.

### SourceCred and Coordinape

These products illustrate two alternative approaches:
- algorithmic / graph-based contribution credit;
- peer-based distribution of recognition or reward units.

They are useful comparators for CLM's evaluation and economic-model boundaries, but they should not be described as equivalent to CLM without further evidence.

### Open Collective and Gitcoin

These products are relevant to financial transparency and funding. Their presence means CLM should clearly distinguish contribution accounting from financial accounting and grant distribution.

## 6. Preliminary comparison against CLM

The following is a research checklist, not a verified feature-score matrix.

| Capability / question | Tillio | FounderSync | Sabi | SourceCred / Coordinape | CLM concept |
|---|---|---|---|---|---|
| Participant agreements | Publicly described | Publicly described | Not established as core | Not core | Foundational |
| Contribution registration | Publicly described | Publicly described | Publicly described | Yes, in their own models | Foundational |
| Multiple contribution types | Publicly described | To verify | To verify | Model-dependent | Required |
| Evidence attachment / provenance | To verify in detail | To verify | Publicly described in project context | Source / activity dependent | Required |
| Review / verification | Publicly described; details to verify | To verify | Approval / confirmation elements; details to verify | Not equivalent to CLM review | Separate lifecycle stage |
| Explicit acceptance decision | To verify | To verify | To verify | Not established as equivalent | Separate lifecycle stage |
| Evaluation | Publicly described, including AI-assisted aspects | Fairness / contribution comparison | Not established as equivalent | Algorithmic or peer-based | Agreement- and rule-based |
| Contribution Ledger | Publicly described | To verify exact semantics | Not established as equivalent | Cred / GIVE-like mechanisms | Core record |
| Audit trail / change history | To verify | To verify | To verify | Model-dependent | Required |
| Disputes / objections | Publicly described; details to verify | Discussion / fairness workflows | To verify | Community-dependent | To be specified |
| Participant-defined economic model | To verify boundaries | Strong equity orientation | Budget / payout orientation | Token / reward model | Required principle |
| Independent of activity-tracking software | To verify | Integrations are described | Not central | Not central | Required |
| Can use AW as optional evidence source | Not established | Not established | Not established | Not established | Optional integration |

## 7. Potential differentiation hypotheses to validate

These are hypotheses, not established competitive advantages.

1. **Explicit separation of stages.** Registration, evidence submission, verification, acceptance, evaluation and ledger posting are distinct operations with distinct actors, permissions and history.
2. **Agreement-governed process.** The project agreement defines applicable contribution types, evidence requirements, review roles, acceptance rules and evaluation approach.
3. **Broad contribution model.** The system is not limited to hours, code commits, founder equity or financial transactions.
4. **Evidence-source independence.** Contributions can be supported by AW, GitHub, documents, manual records or other sources without making any one source mandatory.
5. **Traceable history.** The system preserves agreement versions, submitted claims, evidence, review outcomes, acceptance decisions and ledger changes.
6. **Separation of contribution accounting and economic settlement.** CLM records the agreed contribution process; it does not impose one universal formula for ownership, payment or reward.

## 8. Main competitive risks

- Tillio may already cover much of the proposed CLM workflow.
- FounderSync may be sufficient for the startup-founder segment.
- Project-management and community-finance platforms may satisfy simpler customer needs without a dedicated CLM.
- Customers may not perceive the difference between activity tracking, contribution claims and accepted contributions unless the product communicates it clearly.
- A more rigorous lifecycle may increase process overhead; the MVP must avoid unnecessary bureaucracy.
- Public feature descriptions may overstate maturity or availability; claims must be validated before being used in positioning.

## 9. Initial positioning direction to test

Do not position CLM merely as “time tracking”, “task management”, “employee productivity monitoring”, “equity split software” or “project accounting”.

A candidate description for testing:

> **CLM is a contribution-management system for collaborative projects. It helps participants record contributions, attach evidence, review and accept claims under agreed rules, and maintain a transparent Contribution Ledger.**

This wording is a working hypothesis and is not yet approved as final marketing copy.

For the overall SaaS platform, test the modular proposition separately:

> **One platform, two independently usable modules: AW for work-activity tracking and CLM for contribution management. Customers can use AW, CLM or both.**

## 10. Deferred research plan

Detailed research is intentionally postponed. When resumed, proceed in this order:

1. **Tillio:** validate the actual product workflow, agreement model, contribution object, Evidence, review, acceptance, evaluation, Ledger, disputes, integrations, pricing and product maturity.
2. **FounderSync:** validate founder agreement lifecycle, contribution records, integrations, fairness workflow, cap-table boundaries, target customer and pricing.
3. **Sabi:** validate project model, evidence, approvals, reporting, budget and financial records.
4. Compare findings against CLM's domain model and process specification.
5. Conduct customer interviews to test problem severity, alternatives currently used, willingness to pay and language customers use.
6. Only then finalize the positioning and competitive claims.

## 11. Source register and verification notes

Primary product pages identified in the first scan:

- Tillio: https://www.tillio.ai/
- FounderSync: https://foundersync.io/
- Sabi: https://sabiapp.co/
- SourceCred: https://sourcecred.io/
- Coordinape: https://coordinape.com/
- Open Collective: https://opencollective.com/
- Gitcoin: https://www.gitcoin.co/

The initial chat research also referenced product feature and pricing pages for Tillio and FounderSync and public descriptions of SourceCred, Coordinape, Open Collective and Gitcoin. These details require rechecking against current official documentation before external publication or commercial decisions.

## 12. Research status

- [x] First-pass competitor set assembled.
- [x] Initial competitor categories and relevance recorded.
- [x] Preliminary differentiation hypotheses recorded.
- [x] Key risks and questions recorded.
- [ ] Hands-on product validation.
- [ ] Detailed pricing and packaging comparison.
- [ ] Customer interviews / win-loss research.
- [ ] Final competitive positioning.

**Current decision:** preserve the preliminary scan; do not start detailed competitor teardowns yet.
