# Agreement draft lifecycle — CI application

**Date:** 2026-12-20  
**Branch:** `physical/mysql-design`  
**Boundary:** SQLite CI reference only. This is not production runtime, MySQL DDL, a production API or an MCP allow-list.

## Composed commands

The module `tools/command_layer/agreement_draft_application.py` exposes four commands through the shared frozen application root:

| Command | Fixed permission | Effect |
|---|---|---|
| `agreement.create` | `agreement.create` | Creates Agreement with server-owned `DRAFT` status |
| `agreement.party.add` | `agreement.edit_draft` | Adds an active same-Project ProjectParticipant as AgreementParty |
| `agreement.party.remove` | `agreement.edit_draft` | Removes a party only while the Agreement remains draft and has no non-draft version |
| `agreement.version.create_draft` | `agreement.edit_draft` | Creates the next sequential DRAFT AgreementVersion |

All commands receive Project scope and trusted ActorContext through the existing dispatcher. Agreement mutations acquire the existing Project anchor lock. The current shared lock catalogue has no Agreement resource type, so no unsupported lock type is introduced. The handler checks that the Agreement belongs to the request Project; project-anchor serialization is the CI reference's write-order boundary.

## Invariants

- Agreement status and AgreementVersion status are server-owned; clients cannot choose them.
- AgreementParty must reference an active ProjectParticipant in the same Project.
- Parties cannot be added or removed once a non-DRAFT AgreementVersion exists.
- A draft version requires at least one AgreementParty.
- `valid_from` is required and both date fields must be valid ISO calendar dates; `valid_to` cannot precede `valid_from`.
- Both `raw_agreed_text` and `parameterized_agreed_text` are stored as supplied. SHA-256 hashes are calculated server-side.
- Version numbers are assigned server-side as max + 1 within the locked Agreement.
- AuditEvent is written in the same Unit of Work as the business mutation. Audit failure rolls back the mutation.

## Explicitly not exposed

- Agreement/AgreementVersion read queries: exact AgreementParty/project visibility and field policy remains a documented ACL gap.
- Party confirmation: current physical AgreementParty schema has no consent state fields; do not invent them.
- Version publication: requires the approved party confirmation lifecycle and validation of applicable rules/profile.
- AgreementTerm and AgreementContributionRule editing: separate typed validation and compatibility checks are required.
- Agreement close/early termination: excluded by A-01/A-02.
- ContributionType and MethodVersion catalog writes: deployment-only, not business commands.

## Tests

`tests/agreement_draft_application_contract_test.py` covers creation/audit, active same-Project party checks, draft-only removal, version text/date/hash persistence, missing-party and invalid-period rejection, non-draft-version lockout, exact permissions, Project scope, and audit rollback.
