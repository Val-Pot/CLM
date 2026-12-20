"""Concrete CI application composition for the ContributionInput MVP slice.

This is an executable SQLite CI reference, not production runtime or transport
configuration. Security-sensitive resolvers and persistence providers are
injected explicitly; no permissions or role grants are inferred here.
"""
from __future__ import annotations

from .application import CIApplication, build_ci_application
from .core import CommandDefinition, LockPlan
from .contribution_input import (
    CreateContributionInputForSelf,
    write_contribution_input_audit,
)
from .contribution_input_query import (
    read_own_contribution_inputs,
    read_project_contribution_inputs,
)
from .query import QueryAccessFacts, QueryDefinition
from .persistence import UnitOfWorkFactory, ReadOnlySessionFactory
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory


OWN_QUERY = "contribution_input.list_own"
PROJECT_QUERY = "contribution_input.list_project"
CREATE_OWN = "contribution_input.create_own"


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
    """Compose create-own and read-own/read-project operations.

    authorization_resolver is the existing command-layer trusted resolver.
    query_access_resolver(actor, project_id, permission_code) must resolve
    current user/membership/grant facts from trusted server-side records and
    return QueryAccessFacts. It is called before any read-model SQL.
    """
    if not callable(query_access_resolver):
        raise ValueError("query_access_resolver is required")
    if not callable(audit_event_id_factory):
        raise ValueError("audit_event_id_factory is required")

    repository_bundle_factory = SQLiteDomainRepositoryBundleFactory()
    create_own_handler = CreateContributionInputForSelf(
        id_factory=id_factory,
        clock=clock,
        repository_bundle_factory=repository_bundle_factory,
    )

    def audit_writer(context, result):
        write_contribution_input_audit(
            context,
            result,
            repository_bundle_factory=repository_bundle_factory,
            audit_event_id_factory=audit_event_id_factory,
            clock=clock,
        )

    def own_access(actor, project_id, filters):
        return query_access_resolver(
            actor, project_id, "contribution_input.view_own"
        )

    def project_access(actor, project_id, filters):
        return query_access_resolver(
            actor, project_id, "contribution_input.view_project"
        )

    command = CommandDefinition(
        name=CREATE_OWN,
        permission_code=CREATE_OWN,
        lock_plan_resolver=lambda payload, actor, project_id: LockPlan.build([project_id]),
        handler=create_own_handler,
        own_subject_only=True,
        subject_participant_id_resolver=lambda uow, actor, project_id: (
            (row[0] if (row := uow.execute(
                "SELECT project_participant_id FROM project_participants "
                "WHERE project_id=? AND user_id=? AND status='ACTIVE' AND left_at IS NULL",
                (project_id, actor.actor_user_id),
            ).fetchone()) is not None else None)
        ),
    )
    queries = (
        QueryDefinition(
            name=OWN_QUERY,
            access_resolver=own_access,
            handler=read_own_contribution_inputs,
        ),
        QueryDefinition(
            name=PROJECT_QUERY,
            access_resolver=project_access,
            handler=read_project_contribution_inputs,
        ),
    )
    return build_ci_application(
        command_definitions=(command,),
        query_definitions=queries,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )
