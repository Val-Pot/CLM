# Project Process Profile lifecycle

## Approved decisions
- New versions become effective immediately when created.
- Versions are immutable and numbered per Project.
- Supported codes are BASIC, EXTENDED and FULL; each version has a JSON configuration object.
- Existing ContributionInput assignments are not changed by profile publication.
- Explicit reassignment is permitted only for non-terminal inputs with no downstream measurement, verification, acceptance or contribution-source records.
- Reassignment preserves history by closing the previous validity interval and appending a new assignment with actor, timestamp and reason.
- FOUNDER and PROJECT_MANAGER manage profiles. FOUNDER, PROJECT_MANAGER, PROJECT_ADMIN, CONTRIBUTOR, REVIEWER and OBSERVER can view.

## CI reference API
- Query: `project.process_profile.list` — version catalogue and full assignment history.
- Command: `project.process_profile.create_version` — `profile_code`, `specification_revision`, `profile_config`, `reason`.
- Command: `project.process_profile.reassign` — `contribution_input_id`, `profile_version_id`, `reason`.

These capabilities run through the shared command pipeline, project/resource locks and transactional audit writer. They are SQLite CI reference capabilities, not production MCP publication.

## Shared Core integration
- The profile application is registered as a component of `compose_unified_core_application`; its commands and query are dispatched by the same shared Core endpoints as the other Project components.
- The real SQLite Core E2E test covers version publication, automatic assignment of new ContributionInputs, preservation of existing assignments, explicit reassignment, downstream-record rejection, read-model history and transactional audit events.
- These operations are intentionally not added to the current CI MCP business-tool catalogue or production MCP allow-list. Core integration does not imply external tool publication.
