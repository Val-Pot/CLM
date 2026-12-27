# Participant Matching — SQLite domain slice

**Branch:** `implementation/participant-matching-session`  
**Status:** first implementation slice; not yet a persisted application workflow.

This slice introduces deterministic domain policy for the participant matching concept:

- Requirement levels remain distinct: MANDATORY, CONTRACTUAL, PREFERRED, OPTIONAL and INFORMATIONAL.
- Value, Evidence and Negotiation states are evaluated independently.
- Mandatory mismatches and missing required VERIFIED Evidence are not compensated by preferred-property matches.
- Missing CONTRACTUAL values do not reject a candidate, but keep Agreement composition unready.
- Matching sessions pin the requirements, candidate profile and role-template version identifiers.
- A session is blocked when required Evidence is not VERIFIED; refreshing trusted Evidence facts can move it to ACTIVE.
- Delegated authority is resolved through a required trusted callback on every action. The callback must reuse the existing Delegation policy and persisted facts; this module does not create a second representation of Delegation.
- INCLUDE omits absent OPTIONAL properties and reports missing MANDATORY/CONTRACTUAL properties as blockers.

## Boundary

The module is persistence-agnostic and does not add tables, migrations, commands, MCP tools, or a second Evidence/Delegation model. The next implementation slice must connect it to SQLite repositories and the application dispatcher, using the existing Evidence, VerificationRecord and Delegation records. Until that integration is complete, this is a domain-policy layer, not an end-to-end Matching Session feature.

SQLite only. No MySQL DDL or migrations are part of this work.
