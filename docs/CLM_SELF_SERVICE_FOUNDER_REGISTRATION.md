# CLM Self-service Founder Registration and Project Creation

## Purpose

This block adds the missing backend registration path for a person who arrives
at CLM without an existing CLM User mapping and wants to create a Project as
its Founder. It is a SQLite reference implementation; it does not select an
identity provider or expose a public deployment by itself.

## Flow

1. The person authenticates with the configured external identity provider.
2. A trusted `AccessTokenVerifier` validates the token and returns a
   `VerifiedPrincipal`. The issuer and subject are taken only from that
   verifier result, never from request JSON.
3. The person submits a Project name and optionally a Workspace name and
   description to `POST /registration/project`.
4. The service runs one SQLite `BEGIN IMMEDIATE` transaction:
   - reuses an existing ACTIVE CLM User mapping, or creates an ACTIVE User and
     exact issuer/subject mapping;
   - creates a Workspace;
   - creates a DRAFT Project in that Workspace;
   - creates one ACTIVE ProjectParticipant for the authenticated User;
   - creates the Project-scoped FOUNDER role assignment;
   - records the initial DRAFT status transition;
   - creates the initial BASIC process-profile version;
   - writes a Project creation audit event and an idempotency result.
5. The service returns the User, Workspace, Project and participant identifiers.

Workspace membership remains independent from Project participation; this
bootstrap creates no WorkspaceMember or Workspace role assignment. The
FOUNDER catalogue row is a Project role definition. No platform-level Founder
role is created. The creation-time
assignment is the only path that grants the creator Founder on the new Project;
ordinary role-assignment commands retain their prohibition on Founder
self-assignment.

An already registered User may use a new idempotency key to create another
Project. Repeating the same request with the same key returns the original
result. Reusing the key with a different payload is rejected.

## HTTP contract

The route is mounted only when `project_registration_service` is supplied to
`create_authenticated_streamable_http_app` (or the protected pilot composition).

- Method/path: `POST /registration/project`
- Authentication: `Authorization: Bearer <provider token>`
- Required verified scope: `clm:register`
- Required header: `Idempotency-Key: <UUIDv7>`
- Content type: `application/json`

Example request:

```http
POST /registration/project
Authorization: Bearer <provider-token>
Idempotency-Key: 019b0000-0000-7000-8000-000000000001
Content-Type: application/json

{
  "workspace_name": "My workspace",
  "project_name": "My project",
  "project_description": "Optional description"
}
```

Allowed body fields are exactly `workspace_name`, `project_name`, and
`project_description`. If `workspace_name` is omitted, the Project name is
used. The Project name is required. The request cannot supply issuer, subject,
User ID, participant ID, or role.

A first successful registration returns HTTP 201. An idempotent replay returns
HTTP 200. Responses are `no-store`. Invalid requests return 400, invalid
credentials 401, missing registration scope 403, idempotency conflicts 409,
and unexpected failures a generic 500 response.

## SQLite adapter and tests

The implementation is `tools.mcp_server.project_registration`:

- `SQLiteSelfServiceProjectRegistration` performs the atomic bootstrap.
- `ProjectRegistrationASGI` is the dedicated HTTP boundary for unmapped
  verified identities.
- `self_service_project_registrations` stores a unique issuer/subject/key
  result and request fingerprint to make retries safe.
- The SQLite schema includes that idempotency table. No MySQL DDL, migration,
  or MySQL workflow is changed.

Run:

```bash
PYTHONPATH=. python -m unittest tests.mcp.test_project_self_service_registration -v
```

## Explicit deployment boundary

This is backend functionality, not a complete public signup launch. The
repository does not currently contain a public web registration UI. Before
real users can register, an operator must select and configure a provider-backed
verifier that validates signature/introspection, issuer, audience, expiry,
not-before, token type and the `clm:register` scope. The verifier must be
injected into the runtime; an unverified token or client-supplied identity is
never accepted.

The route is opt-in and is not mounted by the empty local MCP server. No
production endpoint is exposed, no real provider credentials are configured,
and no existing user/project database is modified by CI tests.
