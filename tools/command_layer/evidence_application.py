"""Composed Evidence and Measurement application over domain repository ports.

This is a SQLite-verifiable reference composition. It does not publish production
MCP tools or select a production database/storage provider.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Callable

from .application import build_application
from .core import CommandDefinition, CommandError, LockPlan
from .query import QueryAccessFacts, QueryDefinition, ReadModel
from .persistence import UnitOfWorkFactory, ReadOnlySessionFactory
from .domain_ports import RepositoryBundleFactory
from .evidence import AttachEvidenceToOwnInput, EvidenceAttached, write_evidence_attach_audit
from .evidence_registration import (
    EvidenceRegistered, RegisterEvidenceUpload, write_evidence_upload_audit,
)
from .measurement_evidence import (
    AttachEvidenceToMeasurement, MeasurementEvidenceAttached,
    write_measurement_evidence_attach_audit,
)

REGISTER_UPLOAD = "evidence.register_upload"
ATTACH_OWN_INPUT = "evidence.attach_own"
ATTACH_MEASUREMENT = "measurement.evidence.attach"
LIST_FOR_INPUT = "evidence.list_for_input"
LIST_FOR_MEASUREMENT = "evidence.list_for_measurement"


def _parent_lock(payload, actor, project_id, field, resource_type):
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "Evidence command payload must be an object")
    parent_id = payload.get(field)
    if not isinstance(parent_id, bytes) or len(parent_id) != 16:
        raise CommandError("INVALID_REQUEST", "Evidence parent identifier is required")
    return LockPlan.build([project_id], {resource_type: [parent_id]})


def _read_evidence_item(row):
    return {
        "evidence_id": row[1].hex(),
        "evidence_type": row[2],
        "filename": row[3],
        "mime_type": row[4],
        "size_bytes": row[5],
        "description": row[6],
        "created_at": row[7],
    }


def build_evidence_measurement_application(
    *,
    unit_of_work_factory: UnitOfWorkFactory,
    read_only_session_factory: ReadOnlySessionFactory,
    repository_bundle_factory: RepositoryBundleFactory,
    authorization_resolver,
    query_access_resolver: Callable,
    lock_backend_factory,
    receipt_validator: Callable,
    id_factory: Callable[[], bytes],
    audit_event_id_factory: Callable[[], bytes],
    clock: Callable[[], str],
    measurement_parent_visible: Callable,
    measurement_attachable: Callable,
    query_parent_visible: Callable,
):
    """Build upload registration, input/measurement attachment and read projections.

    query_access_resolver(actor, project_id, permission_code) returns QueryAccessFacts.
    query_parent_visible(actor, project_id, parent_kind, parent_id) applies parent-level
    visibility independently from the Project-level evidence.view permission.
    """
    if not isinstance(repository_bundle_factory, RepositoryBundleFactory):
        raise ValueError("RepositoryBundleFactory implementation is required")
    callbacks = (
        authorization_resolver, query_access_resolver, lock_backend_factory,
        receipt_validator, id_factory, audit_event_id_factory, clock,
        measurement_parent_visible, measurement_attachable, query_parent_visible,
    )
    if not all(callable(callback) for callback in callbacks):
        raise ValueError("all Evidence and Measurement composition callbacks are required")

    register = RegisterEvidenceUpload(
        receipt_validator=receipt_validator, id_factory=id_factory, clock=clock,
    )
    attach_own = AttachEvidenceToOwnInput(id_factory=id_factory)
    attach_measurement = AttachEvidenceToMeasurement(
        id_factory=id_factory,
        parent_visible=measurement_parent_visible,
        measurement_attachable=measurement_attachable,
    )

    commands = (
        CommandDefinition(
            name=REGISTER_UPLOAD, permission_code=REGISTER_UPLOAD,
            lock_plan_resolver=lambda payload, actor, project: LockPlan.build([project]),
            handler=register,
        ),
        CommandDefinition(
            name=ATTACH_OWN_INPUT, permission_code=ATTACH_OWN_INPUT,
            lock_plan_resolver=lambda payload, actor, project: _parent_lock(
                payload, actor, project, "contribution_input_id", "ContributionInput"
            ),
            handler=attach_own,
        ),
        CommandDefinition(
            name=ATTACH_MEASUREMENT, permission_code=ATTACH_MEASUREMENT,
            lock_plan_resolver=lambda payload, actor, project: _parent_lock(
                payload, actor, project, "measurement_record_id", "MeasurementRecord"
            ),
            handler=attach_measurement,
        ),
    )

    def input_access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, "evidence.view")

    def measurement_access(actor, project_id, filters):
        return query_access_resolver(actor, project_id, "evidence.view")

    def read_input(repositories, actor, project_id, filters):
        if set(filters) != {"contribution_input_id"}:
            raise CommandError("INVALID_REQUEST", "contribution_input_id is required")
        parent_id = filters["contribution_input_id"]
        if not isinstance(parent_id, bytes) or len(parent_id) != 16:
            raise CommandError("INVALID_REQUEST", "ContributionInput ID is invalid")
        if repositories.contribution_inputs.get_input_in_project(project_id, parent_id) is None:
            raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
        if not query_parent_visible(actor, project_id, "CONTRIBUTION_INPUT", parent_id):
            raise CommandError("FORBIDDEN", "ContributionInput is not visible")
        rows = repositories.evidence.list_evidence_for_input(project_id, (parent_id,))
        return ReadModel({"items": tuple(_read_evidence_item(row) for row in rows)})

    def read_measurement(repositories, actor, project_id, filters):
        if set(filters) != {"measurement_record_id"}:
            raise CommandError("INVALID_REQUEST", "measurement_record_id is required")
        parent_id = filters["measurement_record_id"]
        if not isinstance(parent_id, bytes) or len(parent_id) != 16:
            raise CommandError("INVALID_REQUEST", "MeasurementRecord ID is invalid")
        if repositories.measurements.get_measurement_in_project(project_id, parent_id) is None:
            raise CommandError("NOT_FOUND", "MeasurementRecord was not found in this Project")
        if not query_parent_visible(actor, project_id, "MEASUREMENT_RECORD", parent_id):
            raise CommandError("FORBIDDEN", "MeasurementRecord is not visible")
        rows = repositories.evidence.list_evidence_for_measurement(project_id, parent_id)
        return ReadModel({"items": tuple(_read_evidence_item(row) for row in rows)})

    queries = (
        QueryDefinition(name=LIST_FOR_INPUT, access_resolver=input_access, handler=read_input),
        QueryDefinition(name=LIST_FOR_MEASUREMENT, access_resolver=measurement_access, handler=read_measurement),
    )

    def audit_writer(context, result):
        if isinstance(result, EvidenceRegistered):
            write_evidence_upload_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        elif isinstance(result, EvidenceAttached):
            write_evidence_attach_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        elif isinstance(result, MeasurementEvidenceAttached):
            write_measurement_evidence_attach_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        else:
            raise CommandError("INTERNAL_ERROR", "unsupported Evidence application result")

    return build_application(
        command_definitions=commands,
        query_definitions=queries,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=repository_bundle_factory,
    )
