# CLM Pilot Operations — Readiness, Backup and Restore

## Purpose

This operational block prepares the protected SQLite pilot for a later real-participant rehearsal. It does not provision or change business records, identity mappings, roles, ACL grants, or provider credentials. It does not start an MCP server and does not enable production MCP.

The implementation is `tools.pilot.operations`.

## 1. Read-only readiness check

Run:

```bash
PYTHONPATH=. python -m tools.pilot.operations check \
  --database /secure/path/clm.sqlite \
  --journal /secure/path/clm-command-journal.sqlite \
  --project-id <project-uuid> \
  --founder-user-id <founder-user-uuid> \
  --contributor-user-id <contributor-user-uuid>
```

The check does not mutate either database. It verifies:

- SQLite integrity, foreign-key consistency and required schema tables in both files;
- Project and active parent Workspace exist; Project is not terminal;
- at least one effective ProjectProcessProfile version exists;
- Founder and Contributor each have one active ProjectParticipant and an active User;
- each pilot user has an ACTIVE external identity mapping;
- actual role assignments resolve the approved ACL permissions required for the pilot:
  - Founder: `agreement.create`, `project.process_profile.manage`;
  - Contributor: `contribution_input.create_own`, `project.process_profile.view`;
- the separate command journal exists and has the expected structure.

The ACL check uses the canonical approved-grant register and the same SQLite role-assignment reader used by the command-layer reference authorization path. Candidate mappings do not pass.

Exit codes: 0 = ready; 2 = blocked or invalid input. A PASS report is a preflight result, not approval to expose the MCP endpoint.

## 2. Backup

Stop all pilot writes first, including MCP requests and any administrative scripts. Then:

```bash
PYTHONPATH=. python -m tools.pilot.operations backup \
  --database /secure/path/clm.sqlite \
  --journal /secure/path/clm-command-journal.sqlite \
  --destination /secure/backups \
  --quiesced
```

The command requires the explicit `--quiesced` confirmation. It creates a new timestamped directory containing:

- `business.sqlite`;
- `command-journal.sqlite`;
- `manifest.json` with SHA-256 hashes and byte sizes.

SQLite's online backup API is used for each file, so committed WAL contents are included. Both files are backed up sequentially, not as one atomic cross-file transaction; keeping writes stopped for the entire operation is mandatory. The source files are never modified.

Keep the backup directory outside the repository and restrict filesystem access. The command journal may contain operational metadata even though payload fields are redacted.

## 3. Restore verification

Run:

```bash
PYTHONPATH=. python -m tools.pilot.operations verify-backup \
  --manifest /secure/backups/clm-pilot-backup-<timestamp>/manifest.json
```

This verifies manifest format, safe filenames, sizes, SHA-256 checksums, SQLite integrity, foreign-key consistency and required tables. It then copies both files into an isolated temporary directory and opens them there as a restore rehearsal. It never overwrites or replaces the live database or journal.

A successful verification proves that the stored files are readable and structurally consistent. Before a real recovery, restore both files together to a separate target location, run the read-only readiness check against those restored copies, and only then plan a controlled cutover.

## 4. Identity provider boundary

The code deliberately keeps provider integration unconfigured. Before a real participant is connected, the operator must select and configure a provider-specific verifier that validates signature/introspection, issuer, audience, expiry, not-before, token type and the required `clm:mcp` scope. The verified exact `issuer + subject` must already map to an ACTIVE internal User through `external_identity_mappings`.

The existing `SQLiteCLMIdentityResolver` is read-only. Unknown or disabled mappings are denied; no just-in-time user creation or mapping creation occurs. Provider secrets must be supplied by a deployment secret manager or protected environment, never committed to Git or written to the backup manifest.

## 5. Not included / go-live blockers

- No real project, user, participant, role assignment, Agreement party or identity mapping was created.
- No provider was selected and no token verifier was implemented.
- No database or journal was backed up from a real environment.
- No MCP server was started or exposed to a real participant.
- Production MCP allow-lists, MySQL DDL/migrations and MySQL workflows are unchanged.

A real participant must not be invited until the operator has run readiness against the actual pilot files, completed a backup and isolated restore verification, configured provider-backed token verification, and separately approved the deployment/cutover.
