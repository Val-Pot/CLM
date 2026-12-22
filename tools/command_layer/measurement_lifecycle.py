"""SQLite-reference MeasurementRecord lifecycle over domain repository ports."""
from __future__ import annotations
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Callable
from .core import CommandError, LockPlan, _is_pipeline_authorized_context

def _id(value,label):
    if not isinstance(value,bytes) or len(value)!=16:
        raise CommandError("INVALID_REQUEST",f"{label} must be a 16-byte identifier")
    return value

def _timestamp(value,label):
    if not isinstance(value,str) or len(value)!=27 or not value.endswith("Z"):
        raise CommandError("INVALID_REQUEST",f"{label} must be canonical UTC with microseconds")
    try: return datetime.strptime(value,"%Y-%m-%dT%H:%M:%S.%fZ")
    except ValueError as exc: raise CommandError("INVALID_REQUEST",f"{label} must be a valid UTC timestamp") from exc

def measurement_lock_plan(payload,actor,project_id):
    if not isinstance(payload,Mapping): raise CommandError("INVALID_REQUEST","measurement payload must be an object")
    input_id=_id(payload.get("contribution_input_id"),"contribution_input_id")
    resources={"ContributionInput":[input_id],"MeasurementRecord":[]}
    if payload.get("supersedes_measurement_record_id") is not None:
        resources["MeasurementRecord"].append(_id(payload["supersedes_measurement_record_id"],"supersedes_measurement_record_id"))
    return LockPlan.build([project_id],resources)

@dataclass(frozen=True)
class MeasurementRecordCreated:
    measurement_record_id:bytes
    project_id:bytes
    contribution_input_id:bytes
    method_version_id:bytes
    superseded_measurement_record_id:bytes|None
    actor_user_id:bytes

class RecordMeasurement:
    def __init__(self,*,id_factory:Callable[[],bytes],clock:Callable[[],str]):
        if not callable(id_factory) or not callable(clock): raise ValueError("id_factory and clock are required")
        self._id_factory,self._clock=id_factory,clock
    def __call__(self,context,payload):
        if not _is_pipeline_authorized_context(context): raise CommandError("FORBIDDEN","pipeline-authorized context is required")
        if context.delegation_id is not None: raise CommandError("FORBIDDEN","delegated measurement recording is not permitted")
        allowed={"contribution_input_id","method_version_id","measured_value","unit","measured_at","supersedes_measurement_record_id"}
        if not isinstance(payload,Mapping) or set(payload)-allowed: raise CommandError("INVALID_REQUEST","measurement payload contains unsupported fields")
        input_id=_id(payload.get("contribution_input_id"),"contribution_input_id")
        method_id=_id(payload.get("method_version_id"),"method_version_id")
        measured_value=payload.get("measured_value")
        if not isinstance(measured_value,str) or not measured_value or len(measured_value)>64: raise CommandError("INVALID_REQUEST","measured_value must be a decimal string")
        try: number=Decimal(measured_value)
        except (InvalidOperation,ValueError) as exc: raise CommandError("INVALID_REQUEST","measured_value must be a valid decimal string") from exc
        if not number.is_finite(): raise CommandError("DOMAIN_INVARIANT","measured_value must be finite")
        unit=payload.get("unit")
        if not isinstance(unit,str) or not unit.strip() or len(unit)>64 or any(ord(ch)<32 or ord(ch)>126 for ch in unit): raise CommandError("INVALID_REQUEST","unit must be non-empty ASCII text of at most 64 characters")
        unit=unit.strip()
        measured_at_text=payload.get("measured_at")
        measured_at=_timestamp(measured_at_text,"measured_at")
        recorded_at=self._clock()
        _timestamp(recorded_at,"recorded_at")
        if context.repositories is None: raise CommandError("INTERNAL_ERROR","Measurement repository bundle is required")
        repo=context.repositories.measurements
        subject=repo.get_measurement_context(context.project_id,input_id)
        if subject is None: raise CommandError("NOT_FOUND","ContributionInput was not found in this Project")
        if subject[5] != subject[4] or subject[6] != context.project_id:
            raise CommandError("DOMAIN_INVARIANT","Measurement Agreement rule must match the Input type and Project")
        if subject[1] not in {"SUBMITTED","IN_REVIEW","VERIFIED"}: raise CommandError("STATE_CONFLICT","ContributionInput is not in a measurable state")
        if subject[3]!=1 or subject[2] is None: raise CommandError("DOMAIN_INVARIANT","Agreement rule does not require a configured measurement")
        if subject[2]!=method_id: raise CommandError("DOMAIN_INVARIANT","method version differs from the version fixed by the Agreement rule")
        method=repo.get_method_version(method_id)
        if method is None: raise CommandError("NOT_FOUND","Measurement method version was not found")
        if method[2]!="ACTIVE" or method[6]!="ACTIVE": raise CommandError("STATE_CONFLICT","Measurement method version is not active")
        date=measured_at.date().isoformat()
        if date<method[3] or (method[4] is not None and date>=method[4]): raise CommandError("DOMAIN_INVARIANT","measured_at is outside the method version validity interval")
        supersedes=payload.get("supersedes_measurement_record_id")
        if supersedes is not None: _id(supersedes,"supersedes_measurement_record_id")
        current=repo.get_current_measurement(context.project_id,input_id)
        if current is None and supersedes is not None: raise CommandError("STATE_CONFLICT","there is no current MeasurementRecord to supersede")
        if current is not None and supersedes!=current[0]: raise CommandError("STATE_CONFLICT","a current MeasurementRecord exists; explicit supersession is required")
        if supersedes is not None and repo.has_measurement_downstream(context.project_id,input_id):
            raise CommandError("STATE_CONFLICT","measurement has downstream review or recognition records; use the correction lifecycle")
        measurement_id=_id(self._id_factory(),"generated measurement_record_id")
        if supersedes is not None and repo.supersede_measurement(context.project_id,input_id,supersedes)!=1:
            raise CommandError("STATE_CONFLICT","current MeasurementRecord changed before supersession")
        repo.create_measurement({"id":measurement_id,"project_id":context.project_id,"contribution_input_id":input_id,
            "method_version_id":method_id,"measured_value":measured_value,"unit":unit,"measured_at":measured_at_text,
            "recorded_at":recorded_at,"created_by_user_id":context.actor.actor_user_id,
            "supersedes_measurement_record_id":supersedes})
        return MeasurementRecordCreated(measurement_id,context.project_id,input_id,method_id,supersedes,context.actor.actor_user_id)

def write_measurement_audit(context,result,*,audit_event_id_factory,clock):
    if not isinstance(result,MeasurementRecordCreated): raise CommandError("INTERNAL_ERROR","measurement result is invalid")
    if context.repositories is None: raise CommandError("INTERNAL_ERROR","Audit repository bundle is required")
    workspace_id=context.repositories.projects.get_workspace_id(result.project_id)
    context.repositories.audit.append_event({"id":audit_event_id_factory(),"workspace_id":workspace_id,
        "project_id":result.project_id,"actor_user_id":context.actor.actor_user_id,
        "action_code":"MEASUREMENT_RECORDED","object_type":"MeasurementRecord","object_id":result.measurement_record_id,
        "occurred_at":clock(),"result":"SUCCESS","delegation_id":None,
        "context_reference":f"supersedes:{result.superseded_measurement_record_id.hex()}" if result.superseded_measurement_record_id else None})
