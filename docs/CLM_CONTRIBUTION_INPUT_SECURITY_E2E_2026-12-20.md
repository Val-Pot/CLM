# ContributionInput composed security E2E coverage — 2026-12-20

## Scope

The tests in `tests/contribution_input_composition_e2e_test.py` exercise the
ContributionInput CI application through its composed command and query
endpoints. They use the SQLite reference adapter and fixture data.

## Covered boundaries

| Boundary | Expected result |
| --- | --- |
| Active user, active own ProjectParticipant, exact create-own grant | Command succeeds |
| Inactive User | `FORBIDDEN`; no ContributionInput, profile assignment, value, or audit row |
| Inactive own ProjectParticipant | `FORBIDDEN`; no ContributionInput or audit row |
| Actor targets a Project without membership | `FORBIDDEN`; no ContributionInput or audit row |
| Own/project query targets a Project without active membership | `FORBIDDEN` |
| Project query lacks its exact view-project permission | `FORBIDDEN` |
| Audit append fails after domain writes | Transaction rollback removes all writes |

## Interpretation

These tests verify the behavior of the composed SQLite CI/reference application
and the injected trusted-resolver contracts. They do not implement or certify a
production authentication provider, production ACL resolver, transport identity
mapping, or production persistence adapter.

The SQLite reference suite is not a concurrency or production lock guarantee.
