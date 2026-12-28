# CandidateProfileVersion — immutable domain snapshot

**Status:** persistence-agnostic domain slice implemented and covered by targeted tests.  
**Branch:** \`implementation/participant-matching-session\`.  
**Database target:** SQLite only.

## Implemented contract

\`tools/command_layer/candidate_profile_version.py\` introduces an immutable published-version model built on a confirmed CandidateProfile root.

- Publication rechecks the authenticated owner against current ProjectParticipant and User facts. The owner must still be active, and the actor must be the exact profile owner. Version creation cannot predate the profile's ownership confirmation.
- Version identity, profile, Project, ProjectParticipant, owner, positive version number, creator, publisher, timestamps, and property snapshots are immutable.
- One version contains at most one value entry per exact PropertyDefinitionVersion ID.
- Each entry is either NOT_PROVIDED or DECLARED. DECLARED values are validated against the pinned typed definition: scalar type, enum domain, cardinality, collection uniqueness, canonical decimal/date forms, and units.
- DIRECT_DECLARATION carries a typed value and no value-supplying source binding.
- CONTRIBUTION_INPUT carries exact source bindings and a normalized immutable value snapshot equal to those bound values.
- DECLARATION binds one exact ContributionInputValue. MEASURED_FACT binds one exact CURRENT MeasurementRecord and its exact MethodVersion. SUPPORTING_RECORD is provenance only and cannot supply a value.
- SINGLE properties accept exactly one value-supplying binding. COLLECTION properties accept distinct values as an order-independent set.
- Every binding is checked against the same Project, ProjectParticipant, and exact property-definition version as its owning snapshot.

The model rejects cross-participant/project bindings, stale measured facts, mismatched units, invalid typed values, duplicate bindings, source/value mismatches, and attempts to publish an unconfirmed or inactive owner's profile.

## Explicit implementation boundary

This is a domain constructor, not yet a persistence or application feature:

- No CandidateProfileVersion, CandidateProfileValue, or source-binding SQLite tables have been added.
- No draft repository, atomic sequential version allocator, publication command, dispatcher route, or MCP tool exists.
- The typed property definition is supplied to this domain constructor as a resolved snapshot. The canonical PropertyDefinition/PropertyDefinitionVersion catalogue is now persisted by the separate SQLite property-catalogue repository; this module is not yet wired to load only published versions from that repository.
- The source-binding values/statuses are trusted facts supplied by a future repository adapter. This module does not query ContributionInputValue or MeasurementRecord itself, nor verify the referenced PropertyDefinitionVersion row and status in the same transaction.
- CandidateProfileVersion is not yet referenced by MatchingSession through a composite same-Project/same-ProjectParticipant foreign key.
- Source mutations do not yet mark sessions STALE atomically; MatchingSession still does not consume this version.
- CandidateProfile Delegation, Matching ACL activation, and RequirementVersion/RoleTemplateVersion persistence remain disabled.

No opaque version ID is evidence of ownership or source validity. A future SQLite adapter must resolve exact source rows and the exact published property definition in the same transaction, allocate version numbers atomically, persist the immutable snapshot, and only then expose the published version to Matching.

## Tests

The Participant Matching domain test suite covers owner-only publication, confirmed ownership, immutable snapshots, exact ContributionInputValue and CURRENT MeasurementRecord bindings, typed and unit validation, exact MethodVersion pinning, same-participant/project constraints, SINGLE/COLLECTION binding cardinality, set normalization, and supporting-record provenance.

SQLite only. No MySQL DDL or migrations. No main changes or merge.
