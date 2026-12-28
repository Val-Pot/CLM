# PropertyDefinition catalogue — SQLite implementation slice

**Status:** implemented in the Participant Matching branch; candidate ACL remains inert.  
**Database:** SQLite only.

## Authority

| Operation | Global catalogue | Project extension |
|---|---|---|
| Create draft | trusted CLM_CATALOG_AUTHOR | Project Founder or current project-scoped delegate |
| Edit draft | original draft author with current author permission | original draft author with current Founder/delegation permission |
| Publish | trusted CLM_ADMIN, different User from draft author | Project Founder or current project-scoped delegate |
| Retire stable definition | trusted CLM_ADMIN | Project Founder or current project-scoped delegate |

Global author and publisher are separate registered User principals. Project Manager, Project Admin, Workspace Administrator, and Platform Operator do not inherit catalogue authority. Project extensions cannot shadow a global property code.

Project delegation uses the exact permission matching.property_definition.manage_project at whole-Project scope (object_type=NULL, object_id=NULL). The delegator must hold the permission directly. Self-delegation, subdelegation, and scope widening are prohibited; validity is checked on every use. CandidateProfile Delegation remains a separate object-scoped permission and is not activated by this work.

## Persisted model

- property_definitions stores stable GLOBAL or PROJECT identity, namespace, code, lifecycle status, and creator.
- property_definition_versions stores display name, description, semantic meaning, and typed immutable semantic snapshots. DRAFT rows are editable only by their creator while current authority remains valid. PUBLISHED rows receive the next sequential version number and are immutable and undeletable.
- Published global versions require distinct author and publisher. Both domain validation and SQLite trigger enforce this separation.
- Property code, scope, and owner are immutable. Retirement is one-way ACTIVE → RETIRED; no new versions may be added after retirement.
- ENUM values are stored as canonical sorted JSON arrays and SQLite rejects empty, duplicate, or non-text ENUM codes. Other types have an empty enum array. Type, cardinality, unit, empty-collection policy, candidate declaration permission, and ContributionInput source permission are explicit columns. Display name, description, and semantic meaning are versioned metadata. MVP string comparison is exact; no implicit normalization is performed.
- Reads through get_version return published versions only. Draft reads require the original author and current authorization. Project operations require an active Project.

## Authorization integration boundary

SQLitePropertyDefinitionCatalog requires an active UnitOfWork and trusted resolver dependencies:
- global permissions are resolved by ApprovedPlatformPermissionResolver using the trusted platform identity provisioning source;
- project authority is resolved by the application authorization adapter into AuthorizationFacts, then checked by the shared AuthorizationGuard, including current project delegation facts.

No platform principal assignments are stored in SQLite. No permission grants are activated. The ACL extension remains CANDIDATE_NOT_APPROVED, with approved_grants=[] and seed generation disabled. Runtime command/dispatcher integration is a separate gate.

## Tests

tests/property_catalog_domain_test.py covers global author/admin separation, same-user dual-principal rejection, Founder and project-delegate authority, Project Manager denial, wrong-scope delegation denial, global-code shadowing, draft ownership, sequential versions, published immutability, and retirement.

## Not yet implemented

- RoleTemplate and RoleTemplateVersion catalogue and property links.
- RequirementVersion and requirement-item publication.
- CandidateProfileVersion persistence and atomic source resolution.
- MatchingSession composite references to published version rows.
- Source-change invalidation and STALE transitions.
- Production command dispatcher and MCP routes.
- Canonical ACL approval/activation and production platform identity provisioning.

No MySQL DDL or migrations. No changes to main. No merge.
