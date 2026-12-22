"""Delegation list/detail queries with the approved D-01 visibility policy.

SQLite CI reference only. Delegators and delegates see their own records;
a user with an approved delegation.manage grant sees all records in that Project.
"""
from __future__ import annotations

from collections.abc import Mapping

from .core import CommandError, canonical_uuid_bytes
from .query import QueryAccessFacts, QueryDefinition, ReadModel

MANAGE = "delegation.manage"


def _denied(actor, project_id):
    return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)


def _validate_filters(filters, *, detail):
    expected = {"delegation_id"} if detail else set()
    if not isinstance(filters, Mapping) or set(filters) != expected:
        raise CommandError("INVALID_REQUEST", "invalid Delegation query filters")
    if detail:
        try:
            return canonical_uuid_bytes(filters["delegation_id"])
        except (TypeError, ValueError) as exc:
            raise CommandError("INVALID_REQUEST", "delegation_id must be UUIDv7") from exc
    return None


def _can_manage(repository_bundle, actor, project_id, clock):
    facts = repository_bundle.authorization.resolve_query_facts(
        actor.actor_user_id, project_id, MANAGE, now=clock(),
    )
    return facts is not None


def _access(read_only_session_factory, read_repository_bundle_factory, actor, project_id, filters, clock, *, detail):
    try:
        delegation_id = _validate_filters(filters, detail=detail)
    except CommandError:
        return _denied(actor, project_id)
    with read_only_session_factory.open() as session:
        repositories = read_repository_bundle_factory.for_read(session)
        user = repositories.delegations.get_delegation_query_access(
            project_id, actor.actor_user_id,
        )
        if user is None or user[0] != "ACTIVE":
            return _denied(actor, project_id)
        manage = _can_manage(repositories, actor, project_id, clock)
        own = repositories.delegations.has_visible_delegation(
            project_id, actor.actor_user_id, delegation_id,
        )
    allowed = manage or own
    return QueryAccessFacts(
        user_active=True,
        participant_active=allowed,
        participant_user_id=actor.actor_user_id,
        participant_project_id=project_id,
        query_allowed=allowed,
    )


def _serialize(row):
    if row[5] == "WORK_ITEM" and (row[14] is None or row[15] != row[6]):
        raise CommandError(
            "DOMAIN_INVARIANT",
            "object-scoped Delegation target must belong to the same Project",
        )
    return {
        "delegation_id": row[0].hex(),
        "delegator_participant_id": row[1].hex(),
        "delegator_user_id": row[2].hex(),
        "delegate_user_id": row[3].hex(),
        "permission_code": row[4],
        "object_type": row[5],
        "object_id": row[6].hex() if row[6] is not None else None,
        "valid_from": row[7],
        "valid_to": row[8],
        "status": row[9],
        "created_at": row[10],
        "revoked_at": row[11],
        "reason": row[12],
        "created_by_user_id": row[13].hex(),
    }


def _list_handler(clock):
    def handle(repo, actor, project_id, filters):
        _validate_filters(filters, detail=False)
        include_project = _can_manage(repo, actor, project_id, clock)
        rows = repo.delegations.list_visible_delegations(
            project_id, actor.actor_user_id, include_project=include_project,
        )
        return ReadModel({"items": tuple(_serialize(row) for row in rows)})
    return handle


def _get_handler(clock):
    def handle(repo, actor, project_id, filters):
        delegation_id = _validate_filters(filters, detail=True)
        include_project = _can_manage(repo, actor, project_id, clock)
        row = repo.delegations.get_visible_delegation(
            project_id, delegation_id, actor.actor_user_id,
            include_project=include_project,
        )
        if row is None:
            # Deliberately indistinguishable from a missing or cross-Project ID.
            raise CommandError("NOT_FOUND", "Delegation was not found")
        return ReadModel({"item": _serialize(row)})
    return handle


def build_delegation_query_definitions(*, read_only_session_factory, read_repository_bundle_factory, clock):
    if not callable(clock):
        raise ValueError("clock is required")
    if not callable(getattr(read_repository_bundle_factory, "for_read", None)):
        raise ValueError("read repository bundle factory is required")
    return (
        QueryDefinition(
            name="delegation.list",
            access_resolver=lambda actor, project_id, filters: _access(
                read_only_session_factory, read_repository_bundle_factory, actor, project_id, filters, clock, detail=False,
            ),
            handler=_list_handler(clock),
        ),
        QueryDefinition(
            name="delegation.get",
            access_resolver=lambda actor, project_id, filters: _access(
                read_only_session_factory, read_repository_bundle_factory, actor, project_id, filters, clock, detail=True,
            ),
            handler=_get_handler(clock),
        ),
    )
