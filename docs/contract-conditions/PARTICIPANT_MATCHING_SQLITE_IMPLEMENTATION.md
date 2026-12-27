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


## SQLite persistence boundary

The current SQLite slice now includes a `matching_sessions` table and repository adapters for create, read and optimistic status transition. Session version pins and origin are immutable; terminal sessions cannot be changed or deleted. `requirements_version_id` is retained as an opaque version pin. It is not constrained to `project_process_profile_versions`: a process profile version and a matching requirement version are different domain concepts, and no canonical `RequirementVersion` entity has been established yet.

This is persistence for the lifecycle envelope, not yet a complete Matching Session application. The current schema has no canonical CandidateProfileVersion or RoleTemplateVersion entity, so those two identifiers are retained as opaque version pins and are not presented as referentially verified. The current ProjectProcessProfile configuration also does not define a canonical property-to-ContributionInput mapping. Consequently, the repository does not infer Evidence verification from a free-standing Evidence row. The eventual adapter must resolve the current ContributionInput-to-profile assignment, its attached Evidence, and the current `verification_records` row (`record_status='CURRENT'`, `result='VERIFIED'`) before constructing `EvidenceState.VERIFIED`.

No new ACL permission has been introduced and no command is published by this persistence-only change. Existing Delegation remains the authorization source; end-to-end command integration must use the shared CommandDispatcher and its authorization resolver.


The repository test now installs the complete canonical `db/sqlite/schema.sql` in an in-memory SQLite database and inspects the actual Matching Session foreign keys and lifecycle triggers. This replaces schema-free confidence based solely on a hand-created test table for DDL validation; the repository round-trip test remains a separate adapter test.
