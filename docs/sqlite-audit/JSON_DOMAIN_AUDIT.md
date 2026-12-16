# JSON physical-domain audit

Date: 2026-12-16  
Scope: five MySQL physical column specifications versus db/sqlite/schema.sql

## Fields and SQLite root checks

| Table.column | Source declaration | Source shape statement | SQLite derivative |
|---|---|---|---|
| agreement_terms.parameters | JSON nullable | General JSON object/version rule | valid JSON object |
| agreement_contribution_rules.rule_parameters | JSON nullable | General JSON object/version rule | valid JSON object |
| contribution_inputs.parameters_json | JSON NOT NULL | Explicit object root; empty object when absent | valid JSON object |
| work_log_revisions.previous_values | JSON NOT NULL | Snapshot object | valid JSON object |
| governance_policies.decision_rules | JSON NOT NULL | Object root; schema/version mandatory | valid JSON object |
| governance_decisions.options | JSON NOT NULL | Full option set; object or array according to schema | valid JSON object |
| governance_decisions.result | JSON nullable | Structured result; schema/version | valid JSON object |
| governance_random_draws.candidates | JSON NOT NULL | Canonically ordered list | valid JSON array |
| acceptances.parameters_json | JSON NOT NULL | Explicit object root; empty object when absent | valid JSON object |

The current SQLite DDL applies JSON validity and root-type checks to all nine declared JSON columns. The parity validator asserts the JSON-to-TEXT mapping; semantic smoke currently exercises object-vs-array rejection on AgreementTerm.parameters and array shape on GovernanceRandomDraw.candidates.

## Application-level obligations (not expressible as simple SQLite JSON CHECKs)

- Validate schema_version and required keys/types/enums for each versioned object before publication or acceptance.
- Preserve historical JSON bytes/meaning; do not rewrite old records when a schema version changes.
- Validate governance decision options against the decision-type-specific schema and preserve their canonical representation for audit.
- Validate result schema/version before closing a decision.
- Validate the canonical candidate ordering and draw-specific contents before recording the random draw.
- Ensure WorkLogRevision.previous_values contains all fields required to reconstruct the prior WorkLog state.

## Open specification inconsistency: GovernanceDecision.options

The column row permits an object or array according to schema, while the general JSON convention elsewhere says JSON roots are objects with schema_version. The SQLite derivative currently accepts only an object. Do not silently broaden or tighten this constraint until the domain contract is reconciled.

Recommended resolution to consider: always store an object root with schema_version and a typed choices member (array), so the top-level contract remains uniform. Alternative: explicitly allow top-level arrays for specific decision types and document their schema/version mechanism. This is a product/domain decision, not a mechanical type-parity correction.

## Open representation question: MethodVersion.definition

The source type is JSON or LONGTEXT: structured definitions are JSON objects with schema_version; formula/instruction definitions are documented DSL/text. SQLite stores the value as TEXT without a JSON CHECK, which permits both forms but does not distinguish or validate them. Before freezing MySQL DDL, decide whether the representation kind is inferred from a stable method-type catalogue or stored explicitly, and define parser/validator/versioning rules. No extra column has been added in this audit.

## Status

- Nine JSON fields mapped to SQLite TEXT: PASS.
- Eight object-root fields and one array-root field are represented in the current DDL.
- GovernanceDecision.options root-shape wording: OPEN; current object-only SQLite check retained pending specification reconciliation.
- MethodVersion.definition JSON-vs-DSL discrimination: OPEN; application-level validation required.
- JSON schema registry, version compatibility and canonical serialization: not implemented by this SQLite pass.
- MySQL JSON storage/parser behavior and cross-version validation: NOT EXECUTED.
