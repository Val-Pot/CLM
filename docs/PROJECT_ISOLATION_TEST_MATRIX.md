# Project Isolation Test Matrix — SQLite CI

This matrix separates evidence that exists from coverage that is still missing. A generic authorization denial is not treated as proof that a handler rejects a foreign-project object identifier when the caller is otherwise authorized in the requested Project.

## Executable coverage

| Registered operation | Project isolation evidence | Status |
|---|---|---|
| `contribution_input.create_own` | Actor targeting a Project where they have no active membership is denied before insert/audit | Tested |
| `contribution_input.verify` | Cross-Project ContributionInput is not found by review command contract | Tested |
| `acceptance.decide` | Cross-Project ContributionInput is not found by review command contract | Tested |
| `contribution.recognize` | Recognition rejects cross-Project source inputs and mixed-participant sources | Tested |
| `valuation.create` | Foreign Contribution identifier under an otherwise authorized Project request | Pending |
| `evidence.attach_own` | Evidence from another Project cannot be attached | Tested |
| `evidence.upload.register` | Registration is project-context bound; explicit foreign-object negative case | Pending |
| `measurement.evidence.attach` | Cross-Project measurement parent and evidence are rejected | Tested |
| `ledger.adjust` | Foreign LedgerEntry identifier under an otherwise authorized Project request | Pending |
| `contribution_input.list_own` | Foreign Project request denied by query access; own visibility is actor-scoped | Tested |
| `contribution_input.list_project` | Foreign Project request denied by query access | Tested |
| `review.list_project` | Foreign-project verification and acceptance rows excluded from returned model | Tested |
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

## Test artifacts

- `tests/contribution_input_create_own_contract_test.py`
- `tests/contribution_input_query_contract_test.py`
- `tests/contribution_review_command_contract_test.py`
- `tests/contribution_recognition_command_contract_test.py`
- `tests/evidence_attach_own_contract_test.py`
- `tests/measurement_evidence_contract_test.py`
- `tests/lifecycle_queries_contract_test.py`
- `tests/agreement_draft_application_contract_test.py`

## Remaining work

The remaining command-level gaps are `valuation.create`, `evidence.upload.register`, and `ledger.adjust`. Add negative tests that invoke each operation with a foreign object identifier while keeping the command's requested Project and caller authorization valid. Do not close the gate based only on generic membership denial.

The SQLite CI reference is the only active test target in this stage. No MySQL/InnoDB conclusion is implied.
