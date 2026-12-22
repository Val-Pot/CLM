# Project Isolation Test Matrix — SQLite CI

This matrix separates evidence that exists from coverage that is still missing. A generic authorization denial is not treated as proof that a handler rejects a foreign-project object identifier when the caller is otherwise authorized in the requested Project.

## Executable coverage

The inventory includes three separate CI composition surfaces: Contribution lifecycle, Agreement draft, and ProjectDecision. The ProjectDecision surface adds one command and one query to the earlier 22-operation matrix.

| Registered operation | Project isolation evidence | Status |
|---|---|---|
| `contribution_input.create_own` | Actor targeting a Project where they have no active membership is denied before insert/audit | Tested |
| `contribution_input.verify` | Cross-Project ContributionInput and foreign `supersedes_record_id` are rejected; authenticated MCP E2E uses a persisted Project-B VerificationRecord as a supersession target for a Project-A input | Tested (Core + MCP) |
| `acceptance.decide` | Cross-Project ContributionInput and foreign `supersedes_record_id` are rejected; authenticated MCP E2E uses a persisted Project-B Acceptance as a supersession target for a Project-A input | Tested (Core + MCP) |
| `contribution.recognize` | Core contract rejects cross-Project source inputs; authenticated MCP E2E also rejects a foreign Project-B source, a foreign Project-B `contribution_input_value_id` under a Project-A input, and a persisted foreign Project-B `supersedes_contribution_id`, asserting no Contribution, LedgerEntry or audit side effects | Tested (Core + MCP) |
| `valuation.create` | Foreign Contribution identifier and persisted foreign Project-B `supersedes_valuation_id` are rejected under Project-A grants; valuation and audit row counts remain unchanged | Tested (Core + MCP) |
| `evidence.attach_own` | Cross-Project attachment cases through authenticated MCP reject both a Project-B ContributionInput with Project-A Evidence and a Project-A ContributionInput with a real Project-B Evidence object; attachment and audit row counts remain unchanged | Tested (Core + MCP) |
| `evidence.upload.register` | Upload into a Project where actor has no membership is denied; staged object is cleaned | Tested |
| `measurement.evidence.attach` | Authenticated MCP E2E rejects both a Project-B MeasurementRecord with Project-A Evidence and a Project-A MeasurementRecord with a persisted Project-B Evidence object; association and audit row counts remain unchanged | Tested (Core + MCP) |
| `measurement.record` | An actor with Project-A `measurement.create` cannot target a Project-B ContributionInput or use a persisted Project-B MeasurementRecord as the supersession target for a Project-A input | Tested (MCP) |
| `ledger.adjust` | Core contract rejects foreign LedgerEntry identifiers; authenticated MCP E2E now attempts a foreign LedgerEntry under Project-A grants and asserts no correction or audit side effects | Tested (Core + MCP) |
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
| `agreement.party.remove` | Authenticated MCP E2E rejects a foreign Project-B Agreement/Party identifier under Project-A grants and preserves AgreementParty and audit row counts | Tested (Core + MCP) |
| `agreement.version.create_draft` | Foreign Agreement identifier rejected | Tested |
| `project.decision.create` | Core contract rejects a foreign ProjectParticipant in the submitted snapshot; authenticated MCP E2E now repeats this under a valid Project-A grant and asserts no decision, participant-snapshot, or audit rows are added | Tested (Core + MCP) |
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

The authenticated MCP/real-SQLite suite exercises foreign Project-B identifiers for AgreementParty addition/removal, Agreement draft version creation, MeasurementEvidence attachment, Evidence attachment to ContributionInput, Contribution recognition, Valuation creation, and Ledger correction while the caller has the required Project-A grants. Each denied mutation is checked for unchanged domain and audit row counts. It also exercises persisted foreign supersession targets for Verification, Acceptance, MeasurementRecord, Contribution and Valuation commands, plus a foreign ContributionInputValue nested under an otherwise valid Project-A recognition source. Together with the existing Measurement/Review scenarios, direct transport-level object-boundary evidence now spans Agreement, ContributionInput, MeasurementRecord, Verification, Acceptance, Contribution, Valuation, Evidence, and LedgerEntry command families. This remains targeted coverage, not a claim that every identifier position in every command has a complete adversarial matrix.

A separate authenticated MCP test covers `valuation.create` with a valid Project-A Contribution and source, but a persisted Project-B `AgreementVersion` in the optional `agreement_version_id`. The command must reject the foreign version and leave valuation and audit counts unchanged. This complements the `contribution.recognize.initial_valuation` check and covers both valuation creation paths.

The authenticated MCP suite also rejects a persisted, confirmed Project-B `SharedResultAllocationLine` supplied as `sources[].shared_result_allocation_line_id` for an otherwise valid Project-A source. The fixture exercises the complete Project-B allocation → line relationship, while the command is granted in Project A; Contribution, ContributionSource, LedgerEntry, and audit counts must remain unchanged. This is targeted evidence for the nested allocation-line identifier, not an exhaustive allocation lifecycle security matrix.

The authenticated MCP suite also rejects a persisted Project-B `AgreementVersion` supplied as the nested `initial_valuation.agreement_version_id` for an otherwise valid Project-A Contribution recognition request. The test asserts that Contribution, ContributionSource, Valuation, LedgerEntry, and audit row counts remain unchanged. This extends nested-reference coverage beyond source `contribution_input_value_id` and supersession identifiers; it remains targeted rather than exhaustive.

## Authenticated MCP output projection coverage

The fixed MCP adapter now has a transport-level regression test over all 11 QueryEndpoint tools. Every route returns populated read-model records, including nested values, Evidence, review history, Contribution sources and valuations, Ledger entries/balances, and decision participants. The `contribution_input.review_process` route explicitly applies the `ReviewProcessHistoryItem` allowlist to both nested `measurement_history` and `review_history` arrays. The fixtures deliberately include private actor, storage, permission, and nested ACL sentinel fields at root and child levels; the MCP result is checked to ensure these fields are removed by the operation-specific public DTO projection. This proves adapter output allowlisting for every registered query route, including economic LedgerEntry and balance DTO families. The real SQLite Core success-path suite additionally asserts populated Contribution/Valuation and LedgerEntry outputs, and checks that the economic read models expose approved balance-type and amount fields without actor, storage, or audit internals. Core query handlers now also omit internal actor identifiers and unapproved review metadata from their read models: reviewer user IDs, review comments and raw acceptance parameters, measurement/valuation creator IDs, ContributionInput submitter IDs, and ProjectDecision recorder IDs. Contract tests assert these fields are absent before MCP DTO projection. This narrows the Core per-field visibility gap for the currently composed read models; it does not establish a universal field policy for every future query or permission.

### Core read-model field visibility matrix

The following is the current SQLite CI reference allowlist for the 11 registered MCP query operations. It describes fields emitted by Core query handlers before transport DTO projection; nested fields are listed with their owning collection.

| Query operation | Core-visible fields |
|---|---|
| `contribution_input.list_own`, `contribution_input.list_project` | `items`: id, project_participant_id, contribution_type_id, input_kind, description, occurred_at, submitted_at, status; `values`: id, value, unit, value_role, currency_code; `evidence`: id, evidence_type, filename, mime_type, size_bytes, description, created_at |
| `review.list_project` | `verification_records`: id, contribution_input_id, status, reviewer_participant_id, occurred_at, supersedes_id, result; `acceptances`: same shared fields plus decision |
| `measurement.list_project` | `items`: id, contribution_input_id, method_version_id, measured_value, unit, measured_at, recorded_at, status, supersedes_id |
| `contribution.list_project` | `items`: id, project_participant_id, contribution_type_id, recognized_at, status, created_at, supersedes_id; `sources`: contribution_input_id, contribution_input_value_id, allocated_value, unit, source_role, shared_result_allocation_line_id; `valuations`: id, amount, currency_or_unit, valuation_basis, valued_at, agreement_version_id, status, supersedes_id |
| `ledger.list_own`, `ledger.list_project` | `entries`: id, project_participant_id, contribution_id, entry_type, balance_type_code, balance_type_name, quantity, unit, amount, currency, occurred_at, recorded_at, source_reference, reason |
| `ledger.balance_own`, `ledger.balance_project` | `balances`: project_participant_id, balance_type_code, balance_type_name, value_kind, unit_or_currency, total |
| `contribution_input.review_process` | `contribution_input_id`, `input_status`, `agreement_contribution_rule_id`, `measurement_required`, `acceptance_required`, `required_method_version_id`, `current_measurement_record_id`, `current_verification_record_id`, `current_verification_result`, `current_acceptance_id`, `current_acceptance_decision`, `measurement_ready`, `verification_ready`, `acceptance_ready`, `recognition_ready`, `process_state`, `next_action`; `measurement_history`: measurement_record_id, method_version_id, measured_value, unit, measured_at, recorded_at, status, supersedes_measurement_record_id; `review_history`: record_kind, record_id, result, status, recorded_at, supersedes_record_id |
| `project.decision.list` | `items`: id, title, decision_text, rationale, recorded_at, status, supersedes_decision_id; `participants`: participant_row_id, project_participant_id, participation_role, acknowledgement_status, acknowledged_at |

Explicitly excluded from these Core read models: user-level actor/creator/submitter/reviewer/recorder identifiers; raw Evidence storage locators and checksums; review comments and raw acceptance parameter JSON; audit identifiers and permission/ACL internals. The real SQLite Core E2E test now asserts exact root and nested key sets for all 10 regular query routes and the separate review-process route, including populated ProjectDecision participants. This verifies the current Core output against the allowlist before MCP DTO projection. The matrix is scoped to the current 11 CI query operations, not a policy for unregistered or future query surfaces.

## Remaining work

All 26 registered CI operations have an explicit isolation entry or authorization-gate rationale. The new Measurement and Review operations have targeted authenticated MCP cross-Project object coverage. All 14 client-callable MCP CommandEndpoint routes now have authenticated denial-before-handler checks when grants are absent. All 11 MCP QueryEndpoint routes have authenticated denial-before-handler checks for foreign Project requests and inactive membership. This does not mean the full per-operation negative matrix is complete: object-level cross-Project and output-visibility integration checks remain incomplete across the entire command and query catalogue. The matrix remains SQLite CI evidence, not production MCP transport or deployment isolation.

The SQLite CI reference is the only active test target in this stage. No MySQL/InnoDB conclusion is implied.


The fixed MCP adapter now has a transport-level regression test over all 11 QueryEndpoint tools. Every route returns populated read-model records, including nested values, Evidence, review history, Contribution sources and valuations, Ledger entries/balances, and decision participants. The `contribution_input.review_process` route explicitly applies the `ReviewProcessHistoryItem` allowlist to both nested `measurement_history` and `review_history` arrays. The fixtures deliberately include private actor, storage, permission, and nested ACL sentinel fields at root and child levels; the MCP result is checked to ensure these fields are removed by the operation-specific public DTO projection. This proves adapter output allowlisting for every registered query route, including economic LedgerEntry and balance DTO families. The real SQLite Core success-path suite additionally asserts populated Contribution/Valuation and LedgerEntry outputs, and checks that the economic read models expose approved balance-type and amount fields without actor, storage, or audit internals. Core query handlers now also omit internal actor identifiers and unapproved review metadata from their read models: reviewer user IDs, review comments and raw acceptance parameters, measurement/valuation creator IDs, ContributionInput submitter IDs, and ProjectDecision recorder IDs. Contract tests assert these fields are absent before MCP DTO projection. This narrows the Core per-field visibility gap for the currently composed read models; it does not establish a universal field policy for every future query or permission.

### Core read-model field visibility matrix

The following is the current SQLite CI reference allowlist for the 11 registered MCP query operations. It describes fields emitted by Core query handlers before transport DTO projection; nested fields are listed with their owning collection.

| Query operation | Core-visible fields |
|---|---|
| `contribution_input.list_own`, `contribution_input.list_project` | `items`: id, project_participant_id, contribution_type_id, input_kind, description, occurred_at, submitted_at, status; `values`: id, value, unit, value_role, currency_code; `evidence`: id, evidence_type, filename, mime_type, size_bytes, description, created_at |
| `review.list_project` | `verification_records`: id, contribution_input_id, status, reviewer_participant_id, occurred_at, supersedes_id, result; `acceptances`: same shared fields plus decision |
| `measurement.list_project` | `items`: id, contribution_input_id, method_version_id, measured_value, unit, measured_at, recorded_at, status, supersedes_id |
| `contribution.list_project` | `items`: id, project_participant_id, contribution_type_id, recognized_at, status, created_at, supersedes_id; `sources`: contribution_input_id, contribution_input_value_id, allocated_value, unit, source_role, shared_result_allocation_line_id; `valuations`: id, amount, currency_or_unit, valuation_basis, valued_at, agreement_version_id, status, supersedes_id |
| `ledger.list_own`, `ledger.list_project` | `entries`: id, project_participant_id, contribution_id, entry_type, balance_type_code, balance_type_name, quantity, unit, amount, currency, occurred_at, recorded_at, source_reference, reason |
| `ledger.balance_own`, `ledger.balance_project` | `balances`: project_participant_id, balance_type_code, balance_type_name, value_kind, unit_or_currency, total |
| `contribution_input.review_process` | `contribution_input_id`, `input_status`, `agreement_contribution_rule_id`, `measurement_required`, `acceptance_required`, `required_method_version_id`, `current_measurement_record_id`, `current_verification_record_id`, `current_verification_result`, `current_acceptance_id`, `current_acceptance_decision`, `measurement_ready`, `verification_ready`, `acceptance_ready`, `recognition_ready`, `process_state`, `next_action`; `measurement_history`: measurement_record_id, method_version_id, measured_value, unit, measured_at, recorded_at, status, supersedes_measurement_record_id; `review_history`: record_kind, record_id, result, status, recorded_at, supersedes_record_id |
| `project.decision.list` | `items`: id, title, decision_text, rationale, recorded_at, status, supersedes_decision_id; `participants`: participant_row_id, project_participant_id, participation_role, acknowledgement_status, acknowledged_at |

Explicitly excluded from these Core read models: user-level actor/creator/submitter/reviewer/recorder identifiers; raw Evidence storage locators and checksums; review comments and raw acceptance parameter JSON; audit identifiers and permission/ACL internals. The real SQLite Core E2E test now asserts exact root and nested key sets for all 10 regular query routes and the separate review-process route, including populated ProjectDecision participants. This verifies the current Core output against the allowlist before MCP DTO projection. The matrix is scoped to the current 11 CI query operations, not a policy for unregistered or future query surfaces.

## Remaining work

All 26 registered CI operations have an explicit isolation entry or authorization-gate rationale. The new Measurement and Review operations have targeted authenticated MCP cross-Project object coverage. All 14 client-callable MCP CommandEndpoint routes now have authenticated denial-before-handler checks when grants are absent. All 11 MCP QueryEndpoint routes have authenticated denial-before-handler checks for foreign Project requests and inactive membership. This does not mean the full per-operation negative matrix is complete: object-level cross-Project and output-visibility integration checks remain incomplete across the entire command and query catalogue. The matrix remains SQLite CI evidence, not production MCP transport or deployment isolation.

The SQLite CI reference is the only active test target in this stage. No MySQL/InnoDB conclusion is implied.
