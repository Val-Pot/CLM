"""Concrete CI application composition for the ContributionInput MVP slice.

This is an executable SQLite CI reference, not production runtime or transport
configuration. Security-sensitive resolvers and persistence providers are
injected explicitly; no permissions or role grants are inferred here.
"""
from __future__ import annotations

from collections.abc import Mapping

from .application import CIApplication, build_ci_application
from .core import CommandDefinition, CommandError, LockPlan
from .contribution_input import (
    CreateContributionInputForSelf,
    write_contribution_input_audit,
)
from .contribution_input_rule_assignment import (
    AssignContributionInputRule,
    ContributionInputRuleAssigned,
    write_contribution_input_rule_assignment_audit,
)
from .contribution_input_query import (
    read_own_contribution_inputs,
    read_project_contribution_inputs,
)
from .query import QueryAccessFacts, QueryDefinition
from .persistence import UnitOfWorkFactory, ReadOnlySessionFactory


OWN_QUERY = "contribution_input.list_own"
PROJECT_QUERY = "contribution_input.list_project"
CREATE_OWN = "contribution_input.create_own"
ASSIGN_RULE = "contribution_input.assign_rule"


def _assignment_lock_plan(payload, actor, project_id):
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "rule assignment payload must be an object")
    input_id = payload.get("contribution_input_id")
    if not isinstance(input_id, bytes) or len(input_id) != 16:
        raise CommandError("INVALID_REQUEST", "contribution_input_id must be a 16-byte identifier")
    return LockPlan.build([project_id], {"ContributionInput": [input_id]})


def build_contribution_input_application(
    *,
    unit_of_work_factory: UnitOfWorkFactory,
    read_only_session_factory: ReadOnlySessionFactory,
    repository_bundle_factory,
    authorization_resolver,
    query_access_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
) -> CIApplication:
    """Compose ContributionInput use cases against domain repository ports.

    This composition owns no database adapter. The supplied bundle factory
    creates transaction-scoped write repositories and session-scoped read
    repositories. It is therefore suitable for adapter contract tests and for
    future runtime composition, but does not itself authorize production use.
    """
    from .domain_ports import RepositoryBundleFactory

    if not isinstance(repository_bundle_factory, RepositoryBundleFactory):
        raise ValueError("a RepositoryBundleFactory implementation is required")
    if not callable(query_access_resolver):
        raise ValueError("query_access_resolver is required")
    if not callable(audit_event_id_factory):
        raise ValueError("audit_event_id_factory is required")

    create_own_handler = CreateContributionInputForSelf(
        id_factory=id_factory,
        clock=clock,
        repository_bundle_factory=repository_bundle_factory,
    )
    assign_rule_handler = AssignContributionInputRule(
        id_factory=id_factory,
        clock=clock,
    )

    def audit_writer(context, result):
        if isinstance(result, ContributionInputRuleAssigned):
            write_contribution_input_rule_assignment_audit(
                context,
                result,
                audit_event_id_factory=audit_event_id_factory,
                clock=clock,
            )
            return
        write_contribution_input_audit(
            context,
            result,
            repository_bundle_factory=repository_bundle_factory,
            audit_event_id_factory=audit_event_id_factory,
            clock=clock,
        )

    def own_access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, "contribution_input.view_own")

    def project_access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, "contribution_input.view_project")

    command = CommandDefinition(
        name=CREATE_OWN,
        permission_code=CREATE_OWN,
        lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
        handler=create_own_handler,
        own_subject_only=True,
        subject_participant_id_resolver=lambda uow, payload, actor, project_id: (
            (row[0] if (row := repository_bundle_factory.for_write(uow).memberships.get_active_participant(
                project_id, actor.actor_user_id
            )) is not None else None)
        ),
    )
    assign_rule = CommandDefinition(
        name=ASSIGN_RULE,
        permission_code=ASSIGN_RULE,
        lock_plan_resolver=_assignment_lock_plan,
        handler=assign_rule_handler,
    )
    queries = (
        QueryDefinition(name=OWN_QUERY, access_resolver=own_access, handler=read_own_contribution_inputs),
        QueryDefinition(name=PROJECT_QUERY, access_resolver=project_access, handler=read_project_contribution_inputs),
    )
    return build_ci_application(
        command_definitions=(command, assign_rule),
        query_definitions=queries,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )


def build_contribution_input_ci_application(
    *,
    unit_of_work_factory: UnitOfWorkFactory,
    read_only_session_factory: ReadOnlySessionFactory,
    authorization_resolver,
    query_access_resolver,
    lock_backend_factory,
    audit_event_id_factory,
    id_factory,
    clock,
) -> CIApplication:
    """SQLite CI convenience composition; never a production runtime root."""
    from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory

    return build_contribution_input_application(
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        repository_bundle_factory=SQLiteDomainRepositoryBundleFactory(),
        authorization_resolver=authorization_resolver,
        query_access_resolver=query_access_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_event_id_factory=audit_event_id_factory,
        id_factory=id_factory,
        clock=clock,
    )
