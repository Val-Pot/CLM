# Project Isolation Test Matrix — SQLite CI

This matrix separates evidence that exists from coverage that is still missing. A generic authorization denial is not treated as proof that a handler rejects a foreign-project object identifier when the caller is otherwise authorized in the requested Project.

## Executable coverage

The registered SQLite CI inventory contains 44 operations across four composition surfaces: 30 commands and 14 queries. The official MCP catalogue exposes 43 client-callable tools; `evidence.upload.register` is the 44th CI operation but is a server-created capability registration, not a client-callable tool. This matrix covers nested-object cross-Project isolation for every registered operation, including explicit not-applicable cases where the input contains no Project-owned object reference.

The table also retains several supplemental application read paths that are not registered in the 26-operation MCP CI inventory: `agreement.get`, `contract.work.list`, `contract.work.consult`, and `contract.compensation.summary`. Their evidence is documented for their respective application query surfaces, but they are not included in the inventory count above.

| Registered operation | Project isolation evidence | Status |
|---|---|---|
| `contribution_input.create_own` | Actor targeting a Project where they have no active membership is denied before insert/audit | Tested |
| `contribution_input.verify` | Cross-Project ContributionInput, foreign `supersedes_record_id`, and a Project-A Input referencing a persisted Project-B AgreementContributionRule are rejected | Tested (Core + MCP) |
| `acceptance.decide` | Cross-Project ContributionInput, foreign `supersedes_record_id`, and a Project-A Input referencing a persisted Project-B AgreementContributionRule are rejected | Tested (Core + MCP) |
| `contribution.recognize` | Authenticated MCP E2E rejects foreign Project-B source inputs, nested `contribution_input_value_id`, `shared_result_allocation_line_id`, `initial_valuation.agreement_version_id`, and `supersedes_contribution_id`; a current Acceptance whose reviewer belongs to Project B is rejected before Contribution/Source/Valuation/Ledger/audit writes | Tested (Core + MCP + corruption injection) |
| `valuation.create` | Foreign Contribution, foreign `agreement_version_id`, foreign `supersedes_valuation_id`, and a persisted foreign-Project source Input are rejected; a same-Project AgreementVersion is accepted per physical specification | Tested (Core + MCP) |
| `evidence.attach_own` | Cross-Project attachment cases through authenticated MCP reject both a Project-B ContributionInput with Project-A Evidence and a Project-A ContributionInput with a real Project-B Evidence object; attachment and audit row counts remain unchanged | Tested (Core + MCP) |
| `evidence.upload.register` | Upload into a Project where actor has no membership is denied; staged object is cleaned | Tested |
| `measurement.evidence.attach` | Authenticated MCP E2E rejects both a Project-B MeasurementRecord with Project-A Evidence and a Project-A MeasurementRecord with a persisted Project-B Evidence object; association and audit row counts remain unchanged | Tested (Core + MCP) |
| `measurement.record` | An actor with Project-A `measurement.create` cannot target a Project-B ContributionInput, foreign supersession target, or a Project-A Input referencing a persisted Project-B AgreementContributionRule | Tested (MCP) |
| `ledger.adjust` | Core contract rejects foreign LedgerEntry identifiers; authenticated MCP E2E attempts a foreign LedgerEntry under Project-A grants and asserts no correction or audit side effects | Tested (Core + MCP) |
| Ledger posting and reversal source validation | Before initial posting and before supersession reversal, every persisted source Input, optional InputValue, effective AgreementContributionRule and owning Agreement are revalidated against the Contribution Project, participant and ContributionType; corrupt source lineage cannot trigger reversal writes | Tested (posting/supersession contract suite) |
| `contribution_input.list_own` | Foreign Project request denied by query access; own visibility is actor-scoped | Tested |
| `contribution_input.list_project` | Foreign Project request denied by query access; each returned Input's participant must resolve to the same Project | Tested (query contract) |
| `review.list_project` | Foreign-project verification and acceptance rows excluded from returned model | Tested |
| `contribution_input.review_process` | An actor with Project-A review visibility cannot read a Project-B Input or a Project-A Input whose persisted AgreementContributionRule belongs to Project B | Tested |
| `review.list_project` | A persisted Verification/Acceptance reviewer participant and reviewer user must both belong to the same Project as the referenced Input | Tested (MCP) |
| `review.list_project` / `contribution_input.review_process` | Verification and Acceptance supersession references resolve to the same Input and Project as the current review record | Tested (query contract) |
| `contribution_input.review_process` | Review history applies reviewer participant/user and same-Input supersession checks; the effective AgreementContributionRule assignment lineage remains within the same Project and Input; every historical Measurement method version and ContributionType match that Input's rule | Tested (MCP + query contract) |
| `measurement.list_project` | Every measurement's Input and method version resolve; the method version and ContributionType must match the source Input's effective AgreementContributionRule in the same Project; any supersession target belongs to the same Project and Input | Tested (query contract) |
| `evidence.list_for_input` | A Project-B ContributionInput supplied as the parent filter is rejected in Project A; returned Evidence is restricted to the same Project and exact parent Input | Tested (authenticated MCP + query contract) |
| `evidence.list_for_measurement` | A Project-B MeasurementRecord supplied as the parent filter is rejected in Project A; returned Evidence is restricted to the same Project and exact parent MeasurementRecord | Tested (authenticated MCP + query contract) |
| `project.decision.list` / acknowledgement subject | Decision supersession and every participant snapshot reference remain within the listed Project; acknowledgement lookup requires the participant row's owning decision to exist in the same Project before any response mutation | Tested (query application + command corruption injection) |
| `delegation.create` / `delegation.list` / `delegation.get` | Object-scoped `WORK_ITEM` Delegations must reference a WorkItem in the same Project; create rejects foreign/missing targets and list/detail fail closed on persisted corrupt references | Tested (handler + query contract) |
| `ledger.list_project` / `ledger.balance_project` | Ledger participant and optional Contribution references resolve to the same Project as the entry | Tested (query contract) |
| `contract.work.list` / `contract.work.consult` / `contract.compensation.summary` | WorkItem and CompensationObligation AgreementVersion links must resolve to an Agreement in the same Project; reviewer material queries also join the WorkItem and reviewer assignment through that owning Agreement; work-log counts join Inputs by Project as well as ID; WorkLog and CompensationObligation executor participants must belong to that Project, including consultant-scoped WorkLog reads and Agreement closure checks | Tested (application query + corruption injection) |
| Contract review/recognition source resolution | A WorkItem-to-AgreementVersion mapping and a ContributionInput-to-AgreementContributionRule mapping must resolve through an Agreement belonging to the same Project as the WorkItem/ContributionInput; corrupt cross-Project nested mappings are not returned as review or recognition context | Tested (repository adapter adversarial contract) |
| CompensationObligation source validation | Current Verification and accepted Acceptance actor references must resolve to a participant in the source Input Project and match the recorded actor user; active Contribution provenance, WorkLog owner and effective Agreement rule/version must also match the source Input Project and Executor before an obligation is created | Tested (application E2E corruption injection) |
| `measurement.list_project` | Foreign-project measurement rows excluded | Tested |
| `contribution.list_project` | Foreign-project Contributions excluded; persisted foreign source Inputs, AgreementVersions, or valuation supersession targets fail closed instead of exposing their identifiers | Tested |
| `contribution.list_project` | Contribution participant and supersession references stay in the Contribution Project; each source InputValue and SharedResultAllocationLine belongs to the exact source Input and Project, and the allocation header itself belongs to that Project; direct and assigned source AgreementContributionRules resolve to an Agreement in the same Project and match the Input type | Tested (query contract) |
| `agreement.get` | AgreementVersion confirmation references are checked against the owning Agreement and party role; canonical SQLite trigger rejects a cross-Agreement confirmation at write time | Tested (SQLite trigger + defensive query validation) |
| `ledger.list_own` | Foreign-project ledger rows excluded; actor participant filter retained | Tested |
| `ledger.list_project` | Foreign-project ledger rows excluded | Tested |
| `ledger.balance_own` | Foreign-project ledger rows excluded from own balance aggregation | Tested |
| `ledger.balance_project` | Foreign-project ledger rows excluded from project balance aggregation | Tested |
| `agreement.create` | Request Project membership/permission gate; no client-supplied Project field | Authorization gate covered; object case not applicable |
| `agreement.party.add` | Foreign Agreement rejected; independently, a valid Project-A draft Agreement rejects a persisted Project-B participant | Tested (authenticated MCP) |
| `agreement.party.remove` | Foreign Agreement rejected; independently, a valid Project-A draft Agreement rejects a persisted Project-B AgreementParty identifier | Tested (authenticated MCP) |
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
- `tests/mcp/test_mcp_measurement_review_security_e2e.py` (authenticated foreign-object checks for Measurement, Review, Agreement, Contribution, Valuation, Evidence, Ledger and ProjectDecision; independent AgreementParty/participant references; foreign parent filters for both Evidence query routes; supersession and nested allocation/AgreementVersion references)
- `tests/mcp/test_labor_compensation_mcp_e2e.py` (authenticated Project-B object references across Labor Compensation commands and summary filter; denied mutations preserve domain and audit row counts)
- `tests/contribution_input_create_own_contract_test.py` (foreign Project request)
- `tests/contribution_recognition_command_contract_test.py` (foreign Contribution valuation)
- `tests/evidence_registration_contract_test.py` (foreign Project upload)
- `tests/ledger_posting_correction_contract_test.py` (foreign LedgerEntry correction, posting source provenance, and fail-closed supersession reversal)
- `tests/contribution_review_command_contract_test.py` (foreign reviewer actor rejected before Acceptance)
- `tests/contribution_recognition_command_contract_test.py` (foreign reviewer actor rejected before recognition)

## Additional authenticated MCP object-boundary coverage

The authenticated MCP/real-SQLite suite exercises foreign Project-B identifiers for AgreementParty addition/removal, Agreement draft version creation, MeasurementEvidence attachment, Evidence attachment to ContributionInput, Contribution recognition, Valuation creation, and Ledger correction while the caller has the required Project-A grants. Each denied mutation is checked for unchanged domain and audit row counts. It also exercises persisted foreign supersession targets for Verification, Acceptance, MeasurementRecord, Contribution and Valuation commands, plus a foreign ContributionInputValue nested under an otherwise valid Project-A recognition source. Together with the existing Measurement/Review scenarios, direct transport-level object-boundary evidence now spans Agreement, ContributionInput, MeasurementRecord, Verification, Acceptance, Contribution, Valuation, Evidence, and LedgerEntry command families. This remains targeted coverage, not a claim that every identifier position in every command has a complete adversarial matrix.

A separate authenticated MCP test covers `valuation.create` with a valid Project-A Contribution and source, but a persisted Project-B `AgreementVersion` in the optional `agreement_version_id`. The command must reject the foreign version and leave valuation and audit counts unchanged. This complements the `contribution.recognize.initial_valuation` check and covers both valuation creation paths.

The physical specification for `ContributionValuation.agreement_version_id` requires a supplied AgreementVersion to belong to the same Project as the Contribution; it does not require equality with the source rules' AgreementVersion. The Core contract test therefore asserts that a second persisted AgreementVersion in the same Project is accepted. This is deliberately distinct from `contribution.recognize.initial_valuation`, which requires the single common AgreementVersion of its source rules.

The authenticated MCP suite also rejects a persisted, confirmed Project-B `SharedResultAllocationLine` supplied as `sources[].shared_result_allocation_line_id` for an otherwise valid Project-A source. The fixture exercises the complete Project-B allocation → line relationship, while the command is granted in Project A; Contribution, ContributionSource, LedgerEntry, and audit counts must remain unchanged. This is targeted evidence for the nested allocation-line identifier, not an exhaustive allocation lifecycle security matrix.

The authenticated MCP suite also rejects a persisted Project-B `AgreementVersion` supplied as the nested `initial_valuation.agreement_version_id` for an otherwise valid Project-A Contribution recognition request. The test asserts that Contribution, ContributionSource, Valuation, LedgerEntry, and audit row counts remain unchanged. This extends nested-reference coverage beyond source `contribution_input_value_id` and supersession identifiers; it remains targeted rather than exhaustive.

The Core `valuation.create` contract now independently validates persisted ContributionSource ancestry instead of assuming that earlier recognition is the only possible writer. A regression fixture inserts a Project-B ContributionInput as an additional source of a Project-A Contribution (a relation the current SQLite single-column foreign keys permit) and verifies that valuation is rejected before any valuation row is written. The same validation checks source participant/type, rule project/type, and historical profile-version project consistency.

The authenticated MCP suite also exercises `evidence.list_for_input` with a persisted Project-B ContributionInput and `evidence.list_for_measurement` with a persisted Project-B MeasurementRecord as the parent filter. Both queries reject the foreign parent under Project-A query grants; the audit row count remains unchanged. AgreementParty coverage independently supplies a Project-B participant to a valid Project-A draft Agreement and a Project-B AgreementParty to a valid Project-A draft Agreement, so each nested identifier is tested without a foreign Agreement masking the result.

The authenticated `tests/mcp/test_labor_compensation_mcp_e2e.py` negative matrix now seeds real Project-B objects and exercises foreign references through Project-A MCP requests across all nested-reference positions in the Labor Compensation command family: AgreementVersion, participant and participant-share IDs; WorkGroup and ParticipationType targets and members; CashContribution, CompensationScope and nested CashBaseAllocation; Contribution; LaborAccrual; and PayoutRequest. It also rejects a Project-B participant filter on the Project-A summary query. Rejected mutations are checked against before/after counts for all affected domain tables and `audit_events`. The two classification-create commands have no pre-existing object references. This closes the targeted Labor Compensation matrix only; other domains still have targeted, non-exhaustive nested-object coverage.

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

All 44 registered CI operations are represented in the new project-anchor audit. The test enumerates the 43 client-callable MCP tool names, then invokes the corresponding 29 CommandEndpoint and 14 QueryEndpoint operations directly with Project B for a trusted actor who is an active participant only in Project A. For commands, a project-only lock plan isolates the authorization check from operation-specific payload preparation. Every registered Core handler must remain uncalled and the audit row count must remain unchanged. `evidence.upload.register` is the 44th CI operation but is a server-created capability registration, not a client-callable MCP tool; it has no MCP route. This closes the Core project-anchor denial-before-handler gap for all 43 catalogued operation names. It does not claim that all 43 MCP transport calls were individually exercised with foreign Project requests, nor does it close the exhaustive nested-object cross-Project matrix or all output-visibility integration cases. Existing targeted nested-object tests cover selected foreign identifiers, including Agreement, Contribution, Measurement, Review, Evidence, Ledger, ProjectDecision and Compensation cash allocation. The matrix remains SQLite CI evidence, not production MCP transport or deployment isolation. A new authenticated Labor Compensation negative matrix now covers its nested Project references (AgreementVersion, participant/share, work-group and participation-type membership, cash contribution and refund allocation, compensation scope, Contribution, labor accrual, payout request, and summary participant filter). This closes the targeted Labor Compensation reference matrix only; nested-object coverage across all other domains remains targeted rather than exhaustive.

The SQLite CI reference is the only active test target in this stage. No MySQL/InnoDB conclusion is implied.


## All-operation Core Project-anchor denial

- `tests/mcp/test_all_operation_project_anchor_isolation.py` reads the 44-operation inventory, enumerates the 43 fixed MCP tool names through the official SDK, and verifies that they map to all 29 registered command and 14 query operations.
- Each corresponding Core endpoint is invoked with Project B for a trusted actor who is active in Project A only. All operation permission codes are enabled in the fixture; the missing Project-B membership is the denial condition.
- Command lock plans are replaced temporarily with a Project-only plan so operation-specific payload preparation cannot mask the authorization result. Each real registered handler is spied and must remain uncalled; audit row count must remain unchanged.
- `evidence.upload.register` is not an MCP tool because it requires a server-created upload capability. It is counted in the 44 CI operations but has no client-callable tool route.
- This is Core endpoint project-anchor evidence, not 43 separate MCP transport invocations. It does not replace targeted negative tests for nested foreign identifiers or exhaustive output-visibility tests.

## Labor Compensation Lifecycle MCP operation coverage

The following CI-only operations are registered through the fixed catalog and tested through the authenticated MCP-to-SQLite path. Their presence here records coverage scope only; it does not approve production exposure.

- `labor_compensation.terms.configure` — authenticated lifecycle plus foreign AgreementVersion, participant and nested participant-share rejection.
- `labor_compensation.work_group.create` — creates a new classification; no pre-existing nested object reference.
- `labor_compensation.work_group.member.join` — foreign WorkGroup and foreign ProjectParticipant references are rejected.
- `labor_compensation.work_group.member.leave` — foreign WorkGroup and foreign ProjectParticipant references are rejected.
- `labor_compensation.participation_type.create` — creates a new classification; no pre-existing nested object reference.
- `labor_compensation.participation_type.member.join` — foreign ParticipationType and foreign ProjectParticipant references are rejected.
- `labor_compensation.participation_type.member.leave` — foreign ParticipationType and foreign ProjectParticipant references are rejected.
- `labor_compensation.cash.record` — a foreign ProjectParticipant cannot be used as the recording target.
- `labor_compensation.cash.allocate` — foreign CashContribution and foreign CompensationScope references are rejected.
- `labor_compensation.cash.refund` — foreign CashContribution and nested CashBaseAllocation references are rejected.
- `labor_compensation.labor.accrue` — foreign Contribution and foreign CompensationScope references are rejected.
- `labor_compensation.payout.request` — foreign LaborAccrual references are rejected.
- `labor_compensation.payout.execute` — foreign PayoutRequest references are rejected.
- `labor_compensation.payout.cancel` — foreign PayoutRequest references are rejected.
- `labor_compensation.reinvestment.record` — foreign LaborAccrual references are rejected.
- `labor_compensation.summary` — a Project-B participant filter is denied in the Project-A query context.

## CLM-74 collective compensation share integrity

- `labor_compensation.terms.configure` snapshots participant shares for `WORK_GROUP` and `PARTICIPATION_TYPE` scopes. Shares must be unique, belong to active members at configuration time, and total exactly 100%; `PARTICIPANT` scopes use an implicit 100% share.
- Payout requests and executions enforce both the aggregate scope cash ceiling and the participant's immutable share ceiling.
- Refunds are rejected when they would reduce the aggregate pool or any participant share below already-paid plus reserved cash.
- `tests/mcp/test_labor_compensation_mcp_e2e.py` exercises two participants, 60/40 shares, separate accruals and payouts, rejection above an individual share, and refund protection after payment.
- These guarantees are SQLite CI reference behavior only. Production MCP allow-lists remain empty; MySQL/InnoDB concurrency is not covered.
