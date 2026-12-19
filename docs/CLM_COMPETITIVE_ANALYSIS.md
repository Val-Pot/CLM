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


## 13. Slicing Pie / Pie Slicer — focused comparison

**Research status:** Official public materials reviewed on 2026-12-19. This is a focused desk review, not hands-on testing of a paid account or legal validation.

### 13.1. What the method is

Slicing Pie is primarily a dynamic equity-allocation and recovery methodology for early-stage companies. It converts qualifying, at-risk contributions into normalized units called **Slices**. A participant's provisional share is:

`Participant's Slices / Total Slices`

The calculation continues while participants contribute resources at risk and the company is not yet able to compensate them fully. The Pie is then “baked” (the allocation freezes) when the company reaches the defined funding / break-even condition. The methodology also includes a recovery framework for a participant leaving the company; the treatment depends on the circumstances of departure.

This is materially narrower than CLM's intended domain: Slicing Pie is designed to derive an equity split and related exit/buyout treatment, while CLM is intended to manage the contribution lifecycle without prescribing one economic model.

### 13.2. Contribution valuation

The official methodology distinguishes cash and non-cash contributions. Its commonly recommended default multipliers are:

- Non-cash contributions: 2x.
- Cash contributions: 4x.

Examples from the official Pie Slicer guide:

| Contribution | General calculation described by the guide |
|---|---|
| Unpaid time | Unpaid fair-market hourly rate × hours × non-cash multiplier. The guide derives the hourly rate from fair-market salary / 2,000. |
| Unreimbursed expenses | Unreimbursed amount × cash multiplier. |
| Ideas / intellectual property | Revenue entered × royalty rate, less payments, then non-cash multiplier. |
| Sales commissions | Revenue entered × commission rate, less payments, then non-cash multiplier. |
| Supplies and equipment | Treatment depends on whether the item is new, less than a year old, or older; purchase price or current fair-market value is used as applicable. |
| Facilities / other resources | Valuation and multiplier depend on the configured category and policy. |

Important nuance: the 4x rule is not simply “all money invested”. The official explanation says cash creates Slices when it is actually put at risk / consumed; money merely held in the company's account is not automatically treated as at-risk contribution. The Pie Slicer guide describes a “Well” mechanism for cash placed into a pool and allocated when spent.

The multipliers are parameters of this particular methodology. They are not universal CLM valuation rules and should not be copied into CLM's core.

### 13.3. Pie Slicer product

The official Pie Slicer guide documents:
- entry of time, ideas, commissions, expenses, supplies, equipment, sales, finder’s fees, personal-car use, facilities and other contributions;
- configurable Pie settings, including multipliers and rates;
- project categorization for viewing how time and resources are spent;
- calculations of Slices from unpaid compensation / unreimbursed amounts;
- buyout calculations and settings relevant to participant departure;
- multiple Pies and team-member management.

The guide states that changes to calculation settings affect future contributions, not past contributions. This is an important design choice: historical entries are not silently recalculated when policy parameters change.

The public pricing page reviewed lists a Kick-Start offer at $7.77/month (limited to two team members and 100 contributions), Monthly at $19.95/month, Annual at $199.95/year, and Three Years at $299.95/3 years. Prices and offers are time-sensitive and should be rechecked before commercial use.

### 13.4. Comparison with CLM

| Dimension | Slicing Pie / Pie Slicer | CLM concept |
|---|---|---|
| Primary purpose | Dynamic startup equity split and recovery / buyout | General contribution lifecycle and Contribution Ledger |
| Contribution registration | Yes | Yes |
| Contribution categories | Broad set of predefined categories | Extensible project-defined contribution types |
| Evidence as a distinct domain object | Not established by reviewed guide | Explicit Evidence object |
| Verification | Product guide describes data entry and administrative controls; a separate evidence-verification lifecycle is not established | Separate verification stage |
| Acceptance decision | Not established as a distinct lifecycle state in reviewed material | Explicit accept / reject / return decision |
| Valuation | Slicing Pie formulas, rates and multipliers | Rules selected by the project agreement |
| Ledger | Accumulated Slices and transactions supporting the Pie | General Contribution Ledger with provenance and lifecycle history |
| Economic outcome | Equity allocation and departure recovery | Defined by participants' agreement; no mandatory universal outcome |
| Historical policy changes | Guide says setting changes apply to future contributions, not past ones | Versioned agreements and traceable rule changes are a CLM design requirement to specify |
| Scope | Primarily early-stage companies / startup teams | Collaborative projects across different organizational and economic arrangements |

“Not established” means the reviewed public material did not demonstrate the capability as a separate feature; it is not proof that the product cannot support it.

### 13.5. What CLM can learn from Slicing Pie

1. **A concrete valuation method can be a separate layer.** Slicing Pie demonstrates one complete model that consumes contribution records and produces a specific economic result.
2. **Keep valuation parameters explicit.** Rates, multipliers and categories should be visible and governed by rules rather than hidden in application code.
3. **Preserve historical calculation context.** A rule change should not silently rewrite past contribution values. CLM should retain the agreement / rule version used for each evaluation.
4. **Model partial compensation.** The amount already paid or reimbursed matters; the at-risk remainder is what the Slicing Pie method uses in its calculations.
5. **Handle departure and settlement explicitly.** A contribution ledger may need to support exit scenarios, buyout or other settlement rules, while keeping those rules optional and agreement-specific.
6. **Support multiple valuation models.** Slicing Pie could be one optional evaluation / economic model implemented above the CLM contribution lifecycle, not the CLM domain model itself.

### 13.6. What should not be imported into CLM core

- The mandatory conversion of every contribution into Slices.
- The 2x / 4x multipliers as universal constants.
- The assumption that every contribution ultimately determines company equity.
- Slicing Pie's specific “Pie baking” and recovery rules as mandatory CLM workflow.
- The assumption that a valuation entry is equivalent to verified and accepted contribution.

### 13.7. Updated competitive assessment

Slicing Pie should be recorded as a **close methodological and functional analogue in the startup-contribution / equity-allocation segment**, and Pie Slicer as a directly relevant software comparator. It is not evidence that CLM's broader contribution-lifecycle concept is already fully commoditized, nor evidence that CLM has an uncontested market position.

The most useful architectural distinction is:

**CLM core:** contribution claim → Evidence → verification → acceptance → evaluation under project rules → Contribution Ledger.

**Optional Slicing Pie-like model:** consume eligible, accepted contribution records → apply the project's selected valuation rules → calculate provisional allocation / settlement outputs.

This preserves the CLM principle that participants choose their economic agreement and prevents one equity methodology from becoming mandatory platform behavior.

### 13.8. Official sources reviewed

- Slicing Pie — Learn the Model: https://slicingpie.com/learn-slicing-pie-model/
- Slicing Pie — How Do I Divide Equity in My Startup?: https://slicingpie.com/how-do-i-divide-equity-in-my-startup/
- Pie Slicer User Guide: https://slicingpie.com/pie-slicer-user-guide/
- Pie Slicer Pricing: https://slicingpie.com/equity-calculator-pricing/
- Slicing Pie — Pie Policies: https://slicingpie.com/pie-policies/

### 13.9. Status

- [x] Slicing Pie added as a named competitor / methodological analogue.
- [x] Core method and common valuation categories reviewed against official materials.
- [x] Pie Slicer product capabilities and public pricing page reviewed.
- [x] Implications for CLM architecture recorded.
- [ ] Hands-on product test and validation of current feature availability.
- [ ] Legal / jurisdictional review of using a Slicing Pie-like equity arrangement.
- [ ] Detailed comparison with CLM domain model and process specification.

**Decision:** record Slicing Pie as a relevant comparator and possible optional valuation model. Do not change CLM's core concept or adopt Slicing Pie rules as platform defaults.
