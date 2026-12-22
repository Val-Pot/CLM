# ContributionInput — Domain Repository Port Contract

**Status:** SQLite reference implementation and contract tests.  
**Scope:** ContributionInput creation, rule assignment, read projections and ProjectProcessProfile assignment history.  
**Boundary:** No MySQL DDL, adapter, migration or production operation publication is authorized by this document.

## 1. Composition boundary

`build_contribution_input_application` composes the ContributionInput use cases against an injected `RepositoryBundleFactory`. It does not select a database adapter. The existing `build_contribution_input_ci_application` remains a SQLite convenience wrapper and supplies `SQLiteDomainRepositoryBundleFactory`.

The write bundle is created from the active command UnitOfWork. All ContributionInput, InputValue, ProcessProfileAssignment and AuditEvent writes therefore share one command transaction. The read bundle is created from the independent read-only session and exposes only read capabilities.

## 2. Port surface

### Read capabilities

- Load a ContributionInput within a Project.
- List own inputs or project inputs using explicit filters.
- Load InputValue rows for a bounded set of input identifiers.
- List ProjectProcessProfile versions and assignment history.

### Write capabilities

- Validate active ContributionType and value-role/unit compatibility.
- Resolve the effective ProjectProcessProfile version at submission time.
- Create a ContributionInput, its InputValues and its initial profile assignment.
- Read and mutate Agreement rule assignment state, including explicit supersession.
- Read and mutate profile version/assignment lifecycle state.

The canonical method inventory is `PORT_CATALOGUE["contribution_input"]`. The runtime-checkable protocols in `domain_ports.py` are the contract; SQL statements and SQLite row mapping remain inside `sqlite_domain_repositories.py`.

## 3. Invariants

1. A write repository is bound to the active UnitOfWork supplied by the command pipeline.
2. All writes for one command, including audit, are atomic.
3. A read repository is bound to a read-only session; no write method is exposed by the read port.
4. ContributionInput handlers and queries do not issue SQL directly; they use named domain repository methods. The transaction-scoped UnitOfWork is used by composition to bind the write bundle and is not part of the repository port surface.
5. Project scope is included in reads and conditional updates where applicable.
6. Profile assignment history is queried through the read port, not through a generic SQL session or write repository.
7. Rule reassignment is explicit and rejected once downstream measurement, verification, acceptance or contribution-source records exist.
8. SQLite adapter tests establish reference behavior only; they do not establish MySQL concurrency or production persistence readiness.

## 4. Verification

The acceptance suite checks:
- exact ContributionInput port method inventory;
- read/write protocol separation for profile history;
- adapter-free generic composition;
- create, audit and read projections through the composed SQLite application;
- negative authorization, project isolation and audit rollback;
- explicit rule assignment and downstream rejection.

Production allow-lists, external MCP tools and MySQL artifacts remain unchanged.
