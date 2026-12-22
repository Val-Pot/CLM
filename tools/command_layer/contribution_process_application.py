"""Integrated SQLite-reference ContributionInput process: Measurement → Verification → Acceptance."""
from __future__ import annotations
from collections.abc import Mapping
from typing import Callable
from .application import build_application
from .core import CommandDefinition, CommandError, LockPlan
from .query import QueryDefinition, ReadModel
from .persistence import UnitOfWorkFactory, ReadOnlySessionFactory
from .domain_ports import RepositoryBundleFactory
from .measurement_lifecycle import RecordMeasurement, MeasurementRecordCreated, measurement_lock_plan, write_measurement_audit
from .contribution_review import CreateVerificationRecord, DecideAcceptance, ReviewRecordCreated, write_review_record_audit

RECORD_MEASUREMENT="measurement.record"
VERIFY_INPUT="contribution_input.verify"
DECIDE_ACCEPTANCE="acceptance.decide"
GET_REVIEW_PROCESS="contribution_input.review_process"

def _review_lock_plan(payload,actor,project_id):
    if not isinstance(payload,Mapping): raise CommandError("INVALID_REQUEST","review payload must be an object")
    input_id=payload.get("contribution_input_id")
    if not isinstance(input_id,bytes) or len(input_id)!=16: raise CommandError("INVALID_REQUEST","contribution_input_id must be a 16-byte identifier")
    return LockPlan.build([project_id],{"ContributionInput":[input_id]})

def _hex(value): return value.hex() if isinstance(value,bytes) else None


def build_contribution_process_query_definition(query_access_resolver, query_parent_visible=None):
    """Create the project-scoped process read model used by the MCP business surface."""
    def access(actor, project, filters):
        return query_access_resolver(actor, project, "contribution_input.view_project")
    def read_process(repositories, actor, project, filters):
        if not isinstance(filters, Mapping) or set(filters) != {"contribution_input_id"}:
            raise CommandError("INVALID_REQUEST", "contribution_input_id is required")
        input_id = filters["contribution_input_id"]
        if not isinstance(input_id, bytes) or len(input_id) != 16:
            raise CommandError("INVALID_REQUEST", "ContributionInput ID is invalid")
        facts = repositories.reviews.get_review_process_facts(project, input_id)
        if facts is None:
            raise CommandError("NOT_FOUND", "ContributionInput was not found in this Project")
        if query_parent_visible is not None and not query_parent_visible(actor, project, input_id):
            raise CommandError("FORBIDDEN", "ContributionInput is not visible")
        measurement_required, acceptance_required = bool(facts[4]), bool(facts[5])
        measurement_id, verification_result, acceptance_decision = facts[7], facts[9], facts[11]
        measurement_ready = (not measurement_required) or measurement_id is not None
        verification_ready = verification_result == "VERIFIED"
        acceptance_ready = (not acceptance_required) or acceptance_decision == "ACCEPTED"
        recognition_ready = measurement_ready and acceptance_ready
        if not measurement_ready:
            state, next_action = "MEASUREMENT_REQUIRED", RECORD_MEASUREMENT
        elif acceptance_required and not verification_ready:
            state, next_action = "VERIFICATION_REQUIRED", VERIFY_INPUT
        elif acceptance_required and not acceptance_ready:
            state, next_action = "ACCEPTANCE_REQUIRED", DECIDE_ACCEPTANCE
        else:
            state, next_action = "READY_FOR_RECOGNITION", None
        measurement_history = repositories.measurements.list_measurement_chain(project, input_id)
        review_history = tuple(row for row in repositories.reviews.list_project_reviews(project, {}) if row[2] == input_id)
        return ReadModel({
            "contribution_input_id": input_id.hex(), "input_status": facts[0],
            "agreement_contribution_rule_id": _hex(facts[3]),
            "measurement_required": measurement_required, "acceptance_required": acceptance_required,
            "required_method_version_id": _hex(facts[6]),
            "current_measurement_record_id": _hex(measurement_id),
            "current_verification_record_id": _hex(facts[8]),
            "current_verification_result": verification_result,
            "current_acceptance_id": _hex(facts[10]),
            "current_acceptance_decision": acceptance_decision,
            "measurement_ready": measurement_ready, "verification_ready": verification_ready,
            "acceptance_ready": acceptance_ready, "recognition_ready": recognition_ready,
            "process_state": state, "next_action": next_action,
            "measurement_history": tuple({
                "measurement_record_id": row[0].hex(), "method_version_id": row[1].hex(),
                "measured_value": row[2], "unit": row[3], "measured_at": row[4],
                "recorded_at": row[5], "status": row[6],
                "supersedes_measurement_record_id": _hex(row[8]),
            } for row in measurement_history),
            "review_history": tuple({
                "record_kind": row[0], "record_id": row[1].hex(), "result": row[3],
                "status": row[4], "recorded_at": row[7],
                "supersedes_record_id": _hex(row[9]),
            } for row in review_history),
        })
    return QueryDefinition(name=GET_REVIEW_PROCESS, access_resolver=access, handler=read_process)


def build_contribution_process_application(*,unit_of_work_factory:UnitOfWorkFactory,
    read_only_session_factory:ReadOnlySessionFactory,repository_bundle_factory:RepositoryBundleFactory,
    authorization_resolver,query_access_resolver:Callable,lock_backend_factory,
    id_factory:Callable[[],bytes],audit_event_id_factory:Callable[[],bytes],clock:Callable[[],str],
    review_parent_visible:Callable,query_parent_visible:Callable):
    """Compose Measurement, Verification and Acceptance through one dispatcher and audit boundary."""
    callbacks=(authorization_resolver,query_access_resolver,lock_backend_factory,id_factory,audit_event_id_factory,
               clock,review_parent_visible,query_parent_visible)
    if not isinstance(repository_bundle_factory,RepositoryBundleFactory): raise ValueError("RepositoryBundleFactory implementation is required")
    if not all(callable(x) for x in callbacks): raise ValueError("all Contribution process callbacks are required")
    measurement=RecordMeasurement(id_factory=id_factory,clock=clock)
    verification=CreateVerificationRecord(id_factory=id_factory,clock=clock,parent_visible=review_parent_visible)
    acceptance=DecideAcceptance(id_factory=id_factory,clock=clock,parent_visible=review_parent_visible)
    commands=(
      CommandDefinition(name=RECORD_MEASUREMENT,permission_code="measurement.create",lock_plan_resolver=measurement_lock_plan,handler=measurement),
      CommandDefinition(name=VERIFY_INPUT,permission_code=VERIFY_INPUT,lock_plan_resolver=_review_lock_plan,handler=verification),
      CommandDefinition(name=DECIDE_ACCEPTANCE,permission_code=DECIDE_ACCEPTANCE,lock_plan_resolver=_review_lock_plan,handler=acceptance),
    )
    def access(actor,project,filters): return query_access_resolver(actor,project,"contribution_input.view_project")
    def read_process(repositories,actor,project,filters):
        if not isinstance(filters,Mapping) or set(filters)!={"contribution_input_id"}: raise CommandError("INVALID_REQUEST","contribution_input_id is required")
        input_id=filters["contribution_input_id"]
        if not isinstance(input_id,bytes) or len(input_id)!=16: raise CommandError("INVALID_REQUEST","ContributionInput ID is invalid")
        facts=repositories.reviews.get_review_process_facts(project,input_id)
        if facts is None: raise CommandError("NOT_FOUND","ContributionInput was not found in this Project")
        if not query_parent_visible(actor,project,input_id): raise CommandError("FORBIDDEN","ContributionInput is not visible")
        measurement_required,acceptance_required=bool(facts[4]),bool(facts[5])
        measurement_id,verification_result,acceptance_decision=facts[7],facts[9],facts[11]
        measurement_ready=(not measurement_required) or measurement_id is not None
        verification_ready=verification_result=="VERIFIED"
        acceptance_ready=(not acceptance_required) or acceptance_decision=="ACCEPTED"
        recognition_ready=measurement_ready and acceptance_ready
        if not measurement_ready: state,next_action="MEASUREMENT_REQUIRED",RECORD_MEASUREMENT
        elif acceptance_required and not verification_ready: state,next_action="VERIFICATION_REQUIRED",VERIFY_INPUT
        elif acceptance_required and not acceptance_ready: state,next_action="ACCEPTANCE_REQUIRED",DECIDE_ACCEPTANCE
        else: state,next_action="READY_FOR_RECOGNITION",None
        measurement_history=repositories.measurements.list_measurement_chain(project,input_id)
        review_history=tuple(row for row in repositories.reviews.list_project_reviews(project,{}) if row[2]==input_id)
        return ReadModel({
          "contribution_input_id":input_id.hex(),"input_status":facts[0],
          "agreement_contribution_rule_id":_hex(facts[3]),"measurement_required":measurement_required,
          "acceptance_required":acceptance_required,"required_method_version_id":_hex(facts[6]),
          "current_measurement_record_id":_hex(measurement_id),"current_verification_record_id":_hex(facts[8]),
          "current_verification_result":verification_result,"current_acceptance_id":_hex(facts[10]),
          "current_acceptance_decision":acceptance_decision,"measurement_ready":measurement_ready,
          "verification_ready":verification_ready,"acceptance_ready":acceptance_ready,
          "recognition_ready":recognition_ready,"process_state":state,"next_action":next_action,
          "measurement_history":tuple({"measurement_record_id":r[0].hex(),"method_version_id":r[1].hex(),
             "measured_value":r[2],"unit":r[3],"measured_at":r[4],"recorded_at":r[5],"status":r[6],
             "supersedes_measurement_record_id":_hex(r[8])} for r in measurement_history),
          "review_history":tuple({"record_kind":r[0],"record_id":r[1].hex(),"result":r[3],
             "status":r[4],"recorded_at":r[7],"supersedes_record_id":_hex(r[9])} for r in review_history),
        })
    query=QueryDefinition(name=GET_REVIEW_PROCESS,access_resolver=access,handler=read_process)
    def audit_writer(context,result):
        if isinstance(result,MeasurementRecordCreated):
            write_measurement_audit(context,result,audit_event_id_factory=audit_event_id_factory,clock=clock)
        elif isinstance(result,ReviewRecordCreated):
            write_review_record_audit(context,result,audit_event_id_factory=audit_event_id_factory,clock=clock)
        else: raise CommandError("INTERNAL_ERROR","unsupported Contribution process result")
    return build_application(command_definitions=commands,query_definitions=(query,),
      unit_of_work_factory=unit_of_work_factory,read_only_session_factory=read_only_session_factory,
      authorization_resolver=authorization_resolver,lock_backend_factory=lock_backend_factory,
      audit_writer=audit_writer,repository_bundle_factory=repository_bundle_factory)
