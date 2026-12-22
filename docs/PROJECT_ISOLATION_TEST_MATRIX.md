# Project Isolation Test Matrix — SQLite CI

This matrix separates evidence that exists from coverage that is still missing. A generic authorization denial is not treated as proof that a handler rejects a foreign-project object identifier when the caller is otherwise authorized in the requested Project.

## Executable coverage

The inventory includes three separate CI composition surfaces: Contribution lifecycle, Agreement draft, and ProjectDecision. The ProjectDecision surface adds one command and one query to the earlier 22-operation matrix.

| Registered operation | Project isolation evidence | Status |
|---|---|---|
| `contribution_input.create_own` | Actor targeting a Project where they have no active membership is denied before insert/audit | Tested |
| `contribution_input.verify` | Cross-Project ContributionInput is not found by review command contract | Tested |
| `acceptance.decide` | Cross-Project ContributionInput is not found by review command contract; MCP transport test also exercises a foreign-project input under a valid Project-A grant | Tested |
| `contribution.recognize` | Recognition rejects cross-Project source inputs and mixed-participant sources | Tested |
| `valuation.create` | Foreign Contribution identifier under an otherwise authorized Project request is rejected as NOT_FOUND | Tested |
| `evidence.attach_own` | Evidence from another Project cannot be attached | Tested |
| `evidence.upload.register` | Upload into a Project where actor has no membership is denied; staged object is cleaned | Tested |
| `measurement.evidence.attach` | Cross-Project measurement parent and evidence are rejected | Tested |
| `measurement.record` | An actor with Project-A `measurement.create` cannot record a Measurement against a ContributionInput belonging to Project B through MCP | Tested |
| `ledger.adjust` | Foreign LedgerEntry identifier under an otherwise authorized Project request is rejected as NOT_FOUND | Tested |
| `contribution_input.list_own` | Foreign Project request denied by query access; own visibility is actor-scoped | Tested |
| `contribution_input.list_project` | Foreign Project request denied by query access | Tested |
| `review.list_project` | Foreign-project verification and acceptance rows excluded from returned model | Tested |
| `contribution_input.review_process` | An actor with Project-A review visibility cannot read the process model for a Project-B ContributionInput through MCP | Tested |
| `measurement.list_project` | Foreign-project measurement rows excluded | Tested |
| `contribution.list_project` | Foreign-project contributions, sources and valuations excluded | Tested |
| `ledger.list_own` | Foreign-project ledger rows excluded; actor participant filter retained | Tested |
| `ledger.list_project` | Foreign-project ledger rows excluded | Tested |
| `ledger.balance_own` | Foreign-project ledger rows excluded from own balance aggregation | Tested |
| `ledger.balance_project` | Foreign-project ledger rows excluded from project balance aggregation | Tested |
| `agreement.create` | Request Project membership/permission gate; no client-supplied Project field | Authorization gate covered; object case not applicable |
| `agreement.party.add` | Foreign Agreement identifier rejected; foreign participant rejected | Tested |
| `agreement.party.remove` | Foreign Agreement and Party identifiers rejected | Tested |
| `agreement.version.create_draft` | Foreign Agreement identifier rejected | Tested |
| `project.decision.create` | Foreign ProjectParticipant in the submitted snapshot is rejected and decision/audit rows roll back | Tested |
| `project.decision.list` | Foreign ProjectDecision and participant snapshot rows are excluded; request Project mismatch is denied | Tested |

## Test artifacts

- `tests/contribution_input_create_own_contract_test.py`
- `tests/contribution_input_query_contract_test.py`
- `tests/contribution_review_command_contract_test.py`
- `tests/contribution_recognition_command_contract_test.py`
- `tests/evidence_attach_own_contract_test.py`
- `tests/measurement_evidence_contract_test.py`
- `tests/lifecycle_queries_contract_test.py`
- `tests/agreement_draft_application_contract_test.py`
- `tests/project_decision_application_contract_test.py`
- `tests/project_decision_command_query_contract_test.py`
- `tests/mcp/test_mcp_measurement_review_security_e2e.py` (foreign-project Measurement/Review object checks, bounded process output, and all 11 MCP QueryEndpoint routes denied before handlers for foreign Project and inactive membership)
- `tests/contribution_input_create_own_contract_test.py` (foreign Project request)
- `tests/contribution_recognition_command_contract_test.py` (foreign Contribution valuation)
- `tests/evidence_registration_contract_test.py` (foreign Project upload)
- `tests/ledger_posting_correction_contract_test.py` (foreign LedgerEntry correction)

## Additional authenticated MCP object-boundary coverage

The authenticated MCP/real-SQLite suite also exercises foreign Project-B identifiers for AgreementParty addition, Agreement draft version creation, and MeasurementEvidence attachment while the caller is an active, authorized Project-A Founder. The tests assert denial and unchanged Agreement, MeasurementEvidence-link, and audit row counts. Together with the existing Measurement/Review test, this gives direct MCP object-boundary evidence for Agreement, ContributionInput, MeasurementRecord, Verification, Acceptance, and review-process query paths. Other command families retain their domain-level contract tests; they are not represented as having full MCP object-level coverage.

## Authenticated MCP output projection coverage

The fixed MCP adapter now has a transport-level regression test over all 11 QueryEndpoint tools. Fake Core read models deliberately include private actor, storage, permission, and nested ACL sentinel fields; the MCP result is checked to ensure these fields are removed by the operation-specific public DTO projection. This proves adapter output allowlisting for every registered query route, including economic LedgerEntry and balance DTO families. It does not replace real-Core data-shape tests or establish authorization/visibility policy for each field; those remain separate responsibilities of Core query handlers and ACL.

## Remaining work

All 26 registered CI operations have an explicit isolation entry or authorization-gate rationale. The new Measurement and Review operations have targeted authenticated MCP cross-Project object coverage. All 14 client-callable MCP CommandEndpoint routes now have authenticated denial-before-handler checks when grants are absent. All 11 MCP QueryEndpoint routes have authenticated denial-before-handler checks for foreign Project requests and inactive membership. This does not mean the full per-operation negative matrix is complete: object-level cross-Project and output-visibility integration checks remain incomplete across the entire command and query catalogue. The matrix remains SQLite CI evidence, not production MCP transport or deployment isolation.

The SQLite CI reference is the only active test target in this stage. No MySQL/InnoDB conclusion is implied.
