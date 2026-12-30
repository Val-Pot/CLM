"""Protected pilot mode: a self-contained guard around the economic application.

Treat this module as a black box: use build_pilot_application() in place of
build_sqlite_economic_application(), and build_pilot_input_application() for
ContributionInput. It (1) publishes only pilot-path commands and queries,
(2) checks INVARIANTS inside the command transaction, before commit, and
(3) journals every command outcome to a separate SQLite file.

Money limits are enforced by Core and are not duplicated here.
A new pilot rule is one new invariant in the SQLite adapter plus a contract test.
Checks are Project-wide and fail closed: an existing violation blocks writes.
"""
from __future__ import annotations

from dataclasses import replace

from .core import CommandEndpoint, CommandError
from .domain_ports import CommandJournalRepository, PilotInvariantRepository

PILOT_COMMANDS = frozenset({
    "agreement.create", "agreement.party.add", "agreement.version.create_draft",
    "contract.repayment_policy.configure", "agreement.contribution_rule.add",
    "project.repayment_policy.configure",
    "agreement.version.confirm", "agreement.version.publish",
    "work_item.create", "work_log.record", "contract.work.verify",
    "shared_result_allocation.create", "shared_result_allocation.line.add",
    "shared_result_allocation.confirm", "shared_result_allocation.withdraw",
    "contract.work.accept", "contract.work.recognize", "work_item.complete",
    "compensation_obligation.create", "project_income.record",
    "repayment.allocate_and_settle", "settlement.confirm", "settlement.cancel",
    "agreement.close",
})

PILOT_QUERIES = frozenset({
    "contract.agreement.summary", "contract.work.list",
    "contract.compensation.summary", "contract.settlements.list",
})

def check_invariants(repository: PilotInvariantRepository, project_id: bytes) -> None:
    """Apply domain-facing pilot invariant contract through a persistence port."""
    repository.assert_project_clear(project_id)


def _default_invariant_repository(unit_of_work):
    from .sqlite_pilot_guard import SQLitePilotGuardRepository
    return SQLitePilotGuardRepository(unit_of_work)


from .sqlite_pilot_guard import CommandJournal  # compatibility re-export


class GuardedCommandEndpoint(CommandEndpoint):
    def __init__(self, endpoint, journal: CommandJournalRepository):
        self._endpoint = endpoint
        self._journal = journal

    def handle(self, request, actor):
        try:
            result = self._endpoint.handle(request, actor)
        except CommandError as error:
            self._journal.write(request, actor, error.code, error.message)
            raise
        except Exception as error:
            self._journal.write(request, actor, "INTERNAL_ERROR", type(error).__name__)
            raise
        self._journal.write(request, actor, "OK")
        return result


def install_precommit_checks(command_endpoint, invariant_repository_factory=_default_invariant_repository):
    """Run invariants after the audit writer, inside the same transaction."""
    # The only dependency on Core internals; covered by the install test.
    dispatcher = command_endpoint._CommandEndpoint__dispatcher
    write_audit = dispatcher.audit_writer

    def guarded_audit(context, result):
        write_audit(context, result)
        check_invariants(invariant_repository_factory(context.unit_of_work), context.project_id)

    dispatcher.audit_writer = guarded_audit


def build_pilot_application(*, journal_path, **economic_kwargs):
    """Same adapters as build_sqlite_economic_application, without the allow-lists."""
    from .economic_application import build_sqlite_economic_application

    application = build_sqlite_economic_application(
        command_allowlist=PILOT_COMMANDS, query_allowlist=PILOT_QUERIES, **economic_kwargs,
    )
    install_precommit_checks(application.core_application.command_endpoint)
    return replace(application, command_endpoint=GuardedCommandEndpoint(
        application.command_endpoint, CommandJournal(journal_path),
    ))


def build_pilot_input_application(*, journal_path, **input_kwargs):
    """Guarded ContributionInput creation, journaled like the economic commands.

    Takes the adapters of build_contribution_input_application except
    repository_bundle_factory. Only contribution_input.create_own is published.
    """
    from .contribution_input_application import CREATE_OWN, build_contribution_input_application
    from .economic_application import AllowlistedCommandEndpoint
    from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

    application = build_contribution_input_application(
        repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(), **input_kwargs,
    )
    install_precommit_checks(application.command_endpoint)
    return replace(application, command_endpoint=GuardedCommandEndpoint(
        AllowlistedCommandEndpoint(application.command_endpoint, frozenset({CREATE_OWN})),
        CommandJournal(journal_path),
    ))
