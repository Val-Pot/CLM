"""Adapter-neutral MeasurementRecord application composition."""
from __future__ import annotations
from collections.abc import Mapping
from typing import Callable
from .application import build_application
from .core import CommandDefinition,CommandError
from .query import QueryAccessFacts,QueryDefinition,ReadModel
from .persistence import UnitOfWorkFactory,ReadOnlySessionFactory
from .domain_ports import RepositoryBundleFactory
from .measurement_lifecycle import RecordMeasurement,MeasurementRecordCreated,measurement_lock_plan,write_measurement_audit
RECORD_MEASUREMENT="measurement.record"
LIST_MEASUREMENTS_FOR_INPUT="measurement.list_for_input"

def build_measurement_application(*,unit_of_work_factory:UnitOfWorkFactory,read_only_session_factory:ReadOnlySessionFactory,
    repository_bundle_factory:RepositoryBundleFactory,authorization_resolver,query_access_resolver:Callable,lock_backend_factory,
    id_factory:Callable[[],bytes],audit_event_id_factory:Callable[[],bytes],clock:Callable[[],str],query_parent_visible:Callable):
    if not isinstance(repository_bundle_factory,RepositoryBundleFactory): raise ValueError("RepositoryBundleFactory implementation is required")
    if not all(callable(x) for x in (authorization_resolver,query_access_resolver,lock_backend_factory,id_factory,audit_event_id_factory,clock,query_parent_visible)):
        raise ValueError("all Measurement application callbacks are required")
    command=CommandDefinition(name=RECORD_MEASUREMENT,permission_code="measurement.create",
        lock_plan_resolver=measurement_lock_plan,handler=RecordMeasurement(id_factory=id_factory,clock=clock))
    def access(actor,project_id,filters): return query_access_resolver(actor,project_id,"measurement.view")
    def list_for_input(repositories,actor,project_id,filters):
        if not isinstance(filters,Mapping) or set(filters)!={"contribution_input_id"}: raise CommandError("INVALID_REQUEST","contribution_input_id is required")
        input_id=filters["contribution_input_id"]
        if not isinstance(input_id,bytes) or len(input_id)!=16: raise CommandError("INVALID_REQUEST","ContributionInput ID is invalid")
        if repositories.measurements.get_measurement_context(project_id,input_id) is None: raise CommandError("NOT_FOUND","ContributionInput was not found in this Project")
        if not query_parent_visible(actor,project_id,input_id): raise CommandError("FORBIDDEN","ContributionInput is not visible")
        rows=repositories.measurements.list_measurement_chain(project_id,input_id)
        return ReadModel({"items":tuple({"measurement_record_id":r[0].hex(),"method_version_id":r[1].hex(),
            "measured_value":r[2],"unit":r[3],"measured_at":r[4],"recorded_at":r[5],"status":r[6],
            "created_by_user_id":r[7].hex(),"supersedes_measurement_record_id":r[8].hex() if r[8] else None,
            "measurement_method_id":r[9].hex(),"method_version_no":r[10],"method_code":r[11],"method_name":r[12]} for r in rows)})
    def audit_writer(context,result):
        if not isinstance(result,MeasurementRecordCreated): raise CommandError("INTERNAL_ERROR","unsupported Measurement application result")
        write_measurement_audit(context,result,audit_event_id_factory=audit_event_id_factory,clock=clock)
    return build_application(command_definitions=(command,),
        query_definitions=(QueryDefinition(name=LIST_MEASUREMENTS_FOR_INPUT,access_resolver=access,handler=list_for_input),),
        unit_of_work_factory=unit_of_work_factory,read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,repository_bundle_factory=repository_bundle_factory)
