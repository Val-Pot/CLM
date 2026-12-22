"""Strict, CI-only transport DTO contracts for the 28 catalogued CLM operations.

These schemas are design/validation contracts only. They do not register tools,
approve production exposure, or replace Core authorization and visibility.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal
import json
import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


UUID7_PATTERN = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-7[0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
DECIMAL_PATTERN = r"^-?(0|[1-9][0-9]{0,37})(\.[0-9]{1,18})?$"
UTC_PATTERN = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$"

UUID7 = Annotated[str, Field(pattern=UUID7_PATTERN)]
DecimalText = Annotated[str, Field(pattern=DECIMAL_PATTERN, max_length=60)]
PositiveDecimalText = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,37})(\.[0-9]{1,18})?$", max_length=60)]
UTCInstant = Annotated[str, Field(pattern=UTC_PATTERN, max_length=27)]
ShortText = Annotated[str, Field(min_length=1, max_length=64)]
LongText = Annotated[str, Field(min_length=1, max_length=4000)]


class StrictDTO(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class EmptyFilters(StrictDTO):
    """Current CI query handlers accept no client-supplied filters."""


def _validate_bounded_json_object(value):
    if not isinstance(value, dict) or len(value) > 100:
        raise ValueError("parameters must be an object with at most 100 properties")
    budget = [0]

    def visit(node, depth):
        budget[0] += 1
        if budget[0] > 500 or depth > 6:
            raise ValueError("parameters exceed the JSON depth or node limit")
        if node is None or isinstance(node, (bool, int)):
            return
        if isinstance(node, float):
            if not math.isfinite(node):
                raise ValueError("parameters cannot contain non-finite numbers")
            return
        if isinstance(node, str):
            if len(node) > 4000:
                raise ValueError("parameter strings are limited to 4000 characters")
            return
        if isinstance(node, list):
            if len(node) > 100:
                raise ValueError("parameter arrays are limited to 100 items")
            for item in node:
                visit(item, depth + 1)
            return
        if isinstance(node, dict):
            if len(node) > 100:
                raise ValueError("nested parameter objects are limited to 100 properties")
            for key, item in node.items():
                if not isinstance(key, str) or len(key) > 128:
                    raise ValueError("parameter keys must be strings of at most 128 characters")
                visit(item, depth + 1)
            return
        raise ValueError("parameters must contain JSON values only")

    visit(value, 0)
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode("utf-8")) > 32768:
        raise ValueError("parameters exceed the 32 KiB serialized limit")


class InputValueDTO(StrictDTO):
    value: DecimalText
    value_role: ShortText
    unit: Annotated[str | None, Field(max_length=64)] = None
    currency_code: Annotated[str | None, Field(pattern=r"^[A-Z]{3}$")] = None

    @model_validator(mode="after")
    def exactly_one_dimension(self):
        if (self.unit is None) == (self.currency_code is None):
            raise ValueError("exactly one of unit and currency_code is required")
        return self


class ContributionInputCreateOwnInput(StrictDTO):
    contribution_type_id: UUID7
    input_kind: ShortText
    description: Annotated[str | None, Field(max_length=4000)] = None
    occurred_at: UTCInstant | None = None
    parameters: dict[str, object] = Field(default_factory=dict, max_length=100)
    values: list[InputValueDTO] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def bounded_parameters(self):
        _validate_bounded_json_object(self.parameters)
        return self


class VerificationInput(StrictDTO):
    contribution_input_id: UUID7
    result: Literal["VERIFIED", "NOT_VERIFIED", "NEEDS_CLARIFICATION"]
    comment: Annotated[str | None, Field(max_length=2000)] = None
    supersedes_record_id: UUID7 | None = None


class AcceptanceInput(StrictDTO):
    contribution_input_id: UUID7
    decision: Literal["ACCEPTED", "REJECTED"]
    comment: Annotated[str | None, Field(max_length=2000)] = None
    supersedes_record_id: UUID7 | None = None
    parameters: dict[str, object] = Field(default_factory=dict, max_length=100)

    @model_validator(mode="after")
    def bounded_parameters(self):
        _validate_bounded_json_object(self.parameters)
        return self


class RecognitionSourceInput(StrictDTO):
    contribution_input_id: UUID7
    contribution_input_value_id: UUID7 | None = None
    allocated_value: PositiveDecimalText | None = None
    unit: Annotated[str | None, Field(max_length=64)] = None
    source_role: ShortText
    shared_result_allocation_line_id: UUID7 | None = None

    @model_validator(mode="after")
    def allocation_fields_match_value(self):
        if self.contribution_input_value_id is None:
            if any(x is not None for x in (self.allocated_value, self.unit, self.shared_result_allocation_line_id)):
                raise ValueError("qualitative source cannot contain allocation fields")
        elif self.allocated_value is None or self.unit is None:
            raise ValueError("quantitative source requires allocated_value and unit")
        if self.allocated_value is not None and Decimal(self.allocated_value) <= Decimal(0):
            raise ValueError("allocated_value must be greater than zero")
        return self


class InitialValuationInput(StrictDTO):
    amount: DecimalText
    currency_or_unit: ShortText
    valuation_basis: ShortText
    agreement_version_id: UUID7 | None = None


class ContributionRecognizeInput(StrictDTO):
    sources: list[RecognitionSourceInput] = Field(min_length=1, max_length=100)
    supersedes_contribution_id: UUID7 | None = None
    initial_valuation: InitialValuationInput | None = None


class ValuationCreateInput(StrictDTO):
    contribution_id: UUID7
    amount: DecimalText
    currency_or_unit: ShortText
    valuation_basis: ShortText
    agreement_version_id: UUID7 | None = None
    supersedes_valuation_id: UUID7 | None = None


class EvidenceAttachOwnInput(StrictDTO):
    contribution_input_id: UUID7
    evidence_id: UUID7
    relation_description: Annotated[str | None, Field(max_length=2000)] = None


class MeasurementEvidenceAttachInput(StrictDTO):
    measurement_record_id: UUID7
    evidence_id: UUID7
    relation_description: Annotated[str | None, Field(max_length=2000)] = None


class LedgerAdjustInput(StrictDTO):
    source_entry_id: UUID7
    reason: Annotated[str, Field(min_length=1, max_length=1000)]
    replacement_value: PositiveDecimalText | None = None

    @model_validator(mode="after")
    def positive_replacement(self):
        if self.replacement_value is not None and Decimal(self.replacement_value) <= Decimal(0):
            raise ValueError("replacement_value must be greater than zero")
        return self


class AgreementCreateInput(StrictDTO):
    agreement_id: UUID7
    agreement_type: ShortText


class AgreementPartyAddInput(StrictDTO):
    agreement_id: UUID7
    agreement_party_id: UUID7
    project_participant_id: UUID7
    party_role: ShortText


class AgreementPartyRemoveInput(StrictDTO):
    agreement_id: UUID7
    agreement_party_id: UUID7


class AgreementDraftVersionInput(StrictDTO):
    agreement_id: UUID7
    agreement_version_id: UUID7
    valid_from: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    valid_to: Annotated[str | None, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    raw_agreed_text: Annotated[str, Field(min_length=1, max_length=20000)]
    parameterized_agreed_text: Annotated[str, Field(min_length=1, max_length=20000)]
    change_reason: Annotated[str | None, Field(max_length=2000)]


class ProjectDecisionCreateInput(StrictDTO):
    decision_id: UUID7
    title: Annotated[str, Field(min_length=1, max_length=200)]
    decision_text: Annotated[str, Field(min_length=1, max_length=20000)]
    rationale: Annotated[str | None, Field(max_length=4000)]
    participants: list[UUID7] = Field(min_length=1, max_length=200)


# Public DTO candidates intentionally omit trusted actor IDs, ACL facts, raw
# repository values, storage keys, comments without an approved field policy,
# and private audit metadata. All remain CI-only until reviewed and approved.

class ContributionInputCreatedResult(StrictDTO):
    ok: Literal[True] = True
    contribution_input_id: UUID7
    project_participant_id: UUID7


class VerificationResult(StrictDTO):
    ok: Literal[True] = True
    verification_record_id: UUID7
    contribution_input_id: UUID7
    result: Literal["VERIFIED", "NOT_VERIFIED", "NEEDS_CLARIFICATION"]
    supersedes_record_id: UUID7 | None = None


class AcceptanceResult(StrictDTO):
    ok: Literal[True] = True
    acceptance_id: UUID7
    contribution_input_id: UUID7
    decision: Literal["ACCEPTED", "REJECTED"]
    supersedes_record_id: UUID7 | None = None


class ContributionRecognizedResult(StrictDTO):
    ok: Literal[True] = True
    contribution_id: UUID7
    source_count: int = Field(ge=1, le=100)
    superseded_contribution_id: UUID7 | None = None
    initial_valuation_id: UUID7 | None = None


class ValuationCreatedResult(StrictDTO):
    ok: Literal[True] = True
    contribution_valuation_id: UUID7
    contribution_id: UUID7
    amount: DecimalText
    currency_or_unit: ShortText
    valuation_basis: ShortText
    superseded_valuation_id: UUID7 | None = None


class EvidenceAttachedResult(StrictDTO):
    ok: Literal[True] = True
    contribution_input_evidence_id: UUID7
    contribution_input_id: UUID7
    evidence_id: UUID7


class EvidenceRegisteredResult(StrictDTO):
    ok: Literal[True] = True
    evidence_id: UUID7
    evidence_type: Literal["DOCUMENT", "IMAGE"]
    mime_type: Literal["application/pdf", "image/jpeg", "image/png", "image/webp"]
    size_bytes: int = Field(ge=1, le=26214400)


class MeasurementEvidenceAttachedResult(StrictDTO):
    ok: Literal[True] = True
    measurement_evidence_id: UUID7
    measurement_record_id: UUID7
    evidence_id: UUID7


class LedgerCorrectionResultDTO(StrictDTO):
    ok: Literal[True] = True
    correction_id: UUID7
    source_entry_id: UUID7
    reversal_entry_id: UUID7
    replacement_entry_id: UUID7 | None = None


class InputValueReadDTO(StrictDTO):
    id: UUID7
    value: DecimalText
    unit: Annotated[str | None, Field(max_length=64)] = None
    value_role: ShortText
    currency_code: Annotated[str | None, Field(pattern=r"^[A-Z]{3}$")] = None


class EvidenceReadDTO(StrictDTO):
    id: UUID7
    evidence_type: ShortText
    filename: Annotated[str, Field(min_length=1, max_length=255)]
    mime_type: Annotated[str, Field(min_length=1, max_length=100)]
    size_bytes: int = Field(ge=1, le=26214400)
    description: Annotated[str | None, Field(max_length=2000)] = None
    created_at: UTCInstant


class ContributionInputReadDTO(StrictDTO):
    id: UUID7
    project_participant_id: UUID7
    contribution_type_id: UUID7
    input_kind: ShortText
    description: Annotated[str | None, Field(max_length=4000)] = None
    occurred_at: UTCInstant | None = None
    submitted_at: UTCInstant
    status: ShortText
    values: list[InputValueReadDTO] = Field(max_length=100)
    evidence: list[EvidenceReadDTO] = Field(max_length=100)


class ItemListResult(StrictDTO):
    ok: Literal[True] = True
    items: list[dict[str, object]] = Field(max_length=500)


class ContributionInputListResult(StrictDTO):
    ok: Literal[True] = True
    items: list[ContributionInputReadDTO] = Field(max_length=500)


class ReviewRecordReadDTO(StrictDTO):
    id: UUID7
    contribution_input_id: UUID7
    status: ShortText
    reviewer_participant_id: UUID7 | None = None
    occurred_at: UTCInstant
    supersedes_id: UUID7 | None = None
    result: ShortText | None = None
    decision: ShortText | None = None


class ReviewListResult(StrictDTO):
    ok: Literal[True] = True
    verification_records: list[ReviewRecordReadDTO] = Field(max_length=500)
    acceptances: list[ReviewRecordReadDTO] = Field(max_length=500)


class MeasurementReadDTO(StrictDTO):
    id: UUID7
    contribution_input_id: UUID7
    method_version_id: UUID7
    measured_value: DecimalText
    unit: ShortText
    measured_at: UTCInstant
    recorded_at: UTCInstant
    status: ShortText
    supersedes_id: UUID7 | None = None


class MeasurementListResult(StrictDTO):
    ok: Literal[True] = True
    items: list[MeasurementReadDTO] = Field(max_length=500)



class MeasurementRecordInput(StrictDTO):
    contribution_input_id: UUID7
    method_version_id: UUID7
    measured_value: DecimalText
    unit: ShortText
    measured_at: UTCInstant
    supersedes_measurement_record_id: UUID7 | None = None

class MeasurementRecordResult(StrictDTO):
    ok: Literal[True] = True
    measurement_record_id: UUID7
    contribution_input_id: UUID7
    method_version_id: UUID7
    superseded_measurement_record_id: UUID7 | None = None

class ContributionProcessQueryInput(StrictDTO):
    contribution_input_id: UUID7

class MeasurementHistoryReadDTO(StrictDTO):
    measurement_record_id: UUID7
    method_version_id: UUID7
    measured_value: DecimalText
    unit: ShortText
    measured_at: UTCInstant
    recorded_at: UTCInstant
    status: ShortText
    supersedes_measurement_record_id: UUID7 | None = None

class ReviewHistoryReadDTO(StrictDTO):
    record_kind: Literal["VERIFICATION", "ACCEPTANCE"]
    record_id: UUID7
    result: ShortText
    status: ShortText
    recorded_at: UTCInstant
    supersedes_record_id: UUID7 | None = None

class ContributionProcessResult(StrictDTO):
    ok: Literal[True] = True
    contribution_input_id: UUID7
    input_status: ShortText
    agreement_contribution_rule_id: UUID7 | None = None
    measurement_required: bool
    acceptance_required: bool
    required_method_version_id: UUID7 | None = None
    current_measurement_record_id: UUID7 | None = None
    current_verification_record_id: UUID7 | None = None
    current_verification_result: ShortText | None = None
    current_acceptance_id: UUID7 | None = None
    current_acceptance_decision: ShortText | None = None
    measurement_ready: bool
    verification_ready: bool
    acceptance_ready: bool
    recognition_ready: bool
    process_state: Literal["MEASUREMENT_REQUIRED", "VERIFICATION_REQUIRED", "ACCEPTANCE_REQUIRED", "READY_FOR_RECOGNITION"]
    next_action: Literal["measurement.record", "contribution_input.verify", "acceptance.decide"] | None = None
    measurement_history: list[MeasurementHistoryReadDTO] = Field(max_length=500)
    review_history: list[ReviewHistoryReadDTO] = Field(max_length=500)

class EvidenceForInputQuery(StrictDTO):
    contribution_input_id: UUID7

class EvidenceForMeasurementQuery(StrictDTO):
    measurement_record_id: UUID7

class EvidenceItemsResult(StrictDTO):
    ok: Literal[True] = True
    items: list[EvidenceReadDTO] = Field(max_length=500)


class ContributionSourceReadDTO(StrictDTO):
    contribution_input_id: UUID7
    contribution_input_value_id: UUID7 | None = None
    allocated_value: DecimalText | None = None
    unit: Annotated[str | None, Field(max_length=64)] = None
    source_role: ShortText
    shared_result_allocation_line_id: UUID7 | None = None


class ValuationReadDTO(StrictDTO):
    id: UUID7
    amount: DecimalText
    currency_or_unit: ShortText
    valuation_basis: ShortText
    valued_at: UTCInstant
    agreement_version_id: UUID7 | None = None
    status: ShortText
    supersedes_id: UUID7 | None = None


class ContributionReadDTO(StrictDTO):
    id: UUID7
    project_participant_id: UUID7
    contribution_type_id: UUID7
    recognized_at: UTCInstant
    status: ShortText
    created_at: UTCInstant
    supersedes_id: UUID7 | None = None
    sources: list[ContributionSourceReadDTO] = Field(max_length=100)
    valuations: list[ValuationReadDTO] = Field(max_length=100)


class ContributionListResult(StrictDTO):
    ok: Literal[True] = True
    items: list[ContributionReadDTO] = Field(max_length=500)


class LedgerEntryReadDTO(StrictDTO):
    id: UUID7
    project_participant_id: UUID7
    contribution_id: UUID7 | None = None
    entry_type: ShortText
    balance_type_code: ShortText
    balance_type_name: Annotated[str, Field(min_length=1, max_length=100)]
    quantity: DecimalText | None = None
    unit: Annotated[str | None, Field(max_length=64)] = None
    amount: DecimalText | None = None
    currency: Annotated[str | None, Field(pattern=r"^[A-Z]{3}$")] = None
    occurred_at: UTCInstant
    recorded_at: UTCInstant
    source_reference: Annotated[str | None, Field(max_length=255)] = None
    reason: Annotated[str | None, Field(max_length=1000)] = None


class LedgerListResult(StrictDTO):
    ok: Literal[True] = True
    entries: list[LedgerEntryReadDTO] = Field(max_length=1000)


class BalanceReadDTO(StrictDTO):
    project_participant_id: UUID7
    balance_type_code: ShortText
    balance_type_name: Annotated[str, Field(min_length=1, max_length=100)]
    value_kind: Literal["QUANTITY", "AMOUNT"]
    unit_or_currency: ShortText
    total: DecimalText


class BalanceListResult(StrictDTO):
    ok: Literal[True] = True
    balances: list[BalanceReadDTO] = Field(max_length=500)


class AgreementMutationResult(StrictDTO):
    ok: Literal[True] = True
    action_code: Annotated[str, Field(min_length=1, max_length=100)]
    object_type: Annotated[str, Field(min_length=1, max_length=100)]
    object_id: UUID7
    agreement_id: UUID7


class ProjectDecisionCreatedResult(StrictDTO):
    ok: Literal[True] = True
    decision_id: UUID7


class DecisionParticipantReadDTO(StrictDTO):
    participant_row_id: UUID7
    project_participant_id: UUID7
    participation_role: ShortText
    acknowledgement_status: ShortText
    acknowledged_at: UTCInstant | None = None


class ProjectDecisionReadDTO(StrictDTO):
    id: UUID7
    title: Annotated[str, Field(min_length=1, max_length=200)]
    decision_text: Annotated[str, Field(min_length=1, max_length=20000)]
    rationale: Annotated[str | None, Field(max_length=4000)] = None
    recorded_at: UTCInstant
    status: ShortText
    supersedes_decision_id: UUID7 | None = None
    participants: list[DecisionParticipantReadDTO] = Field(max_length=200)


class ProjectDecisionListResult(StrictDTO):
    ok: Literal[True] = True
    items: list[ProjectDecisionReadDTO] = Field(max_length=500)


# Each catalogued operation has a fixed pair of DTO contracts. None is used
# only where the current handler accepts a server-created capability object
# (UploadReceipt) that must never be fabricated by an MCP client.
OPERATION_DTO_CONTRACTS = {
    "contribution_input.create_own": (ContributionInputCreateOwnInput, ContributionInputCreatedResult),
    "measurement.record": (MeasurementRecordInput, MeasurementRecordResult),
    "contribution_input.verify": (VerificationInput, VerificationResult),
    "acceptance.decide": (AcceptanceInput, AcceptanceResult),
    "contribution.recognize": (ContributionRecognizeInput, ContributionRecognizedResult),
    "valuation.create": (ValuationCreateInput, ValuationCreatedResult),
    "evidence.attach_own": (EvidenceAttachOwnInput, EvidenceAttachedResult),
    "evidence.upload.register": (None, EvidenceRegisteredResult),
    "measurement.evidence.attach": (MeasurementEvidenceAttachInput, MeasurementEvidenceAttachedResult),
    "ledger.adjust": (LedgerAdjustInput, LedgerCorrectionResultDTO),
    "contribution_input.list_own": (EmptyFilters, ContributionInputListResult),
    "contribution_input.list_project": (EmptyFilters, ContributionInputListResult),
    "review.list_project": (EmptyFilters, ReviewListResult),
    "measurement.list_project": (EmptyFilters, MeasurementListResult),
    "contribution_input.review_process": (ContributionProcessQueryInput, ContributionProcessResult),
    "evidence.list_for_input": (EvidenceForInputQuery, EvidenceItemsResult),
    "evidence.list_for_measurement": (EvidenceForMeasurementQuery, EvidenceItemsResult),
    "contribution.list_project": (EmptyFilters, ContributionListResult),
    "ledger.list_own": (EmptyFilters, LedgerListResult),
    "ledger.list_project": (EmptyFilters, LedgerListResult),
    "ledger.balance_own": (EmptyFilters, BalanceListResult),
    "ledger.balance_project": (EmptyFilters, BalanceListResult),
    "agreement.create": (AgreementCreateInput, AgreementMutationResult),
    "agreement.party.add": (AgreementPartyAddInput, AgreementMutationResult),
    "agreement.party.remove": (AgreementPartyRemoveInput, AgreementMutationResult),
    "agreement.version.create_draft": (AgreementDraftVersionInput, AgreementMutationResult),
    "project.decision.create": (ProjectDecisionCreateInput, ProjectDecisionCreatedResult),
    "project.decision.list": (EmptyFilters, ProjectDecisionListResult),
}

OPERATION_ENDPOINTS = {
    **{name: "CommandEndpoint" for name, (input_model, _) in OPERATION_DTO_CONTRACTS.items()
       if name not in {
           "contribution_input.list_own", "contribution_input.list_project",
           "review.list_project", "measurement.list_project", "contribution_input.review_process",
           "evidence.list_for_input", "evidence.list_for_measurement", "contribution.list_project",
           "ledger.list_own", "ledger.list_project", "ledger.balance_own",
           "ledger.balance_project", "project.decision.list",
       }},
    **{name: "QueryEndpoint" for name in {
        "contribution_input.list_own", "contribution_input.list_project",
        "review.list_project", "measurement.list_project", "contribution_input.review_process",
        "evidence.list_for_input", "evidence.list_for_measurement", "contribution.list_project",
        "ledger.list_own", "ledger.list_project", "ledger.balance_own",
        "ledger.balance_project", "project.decision.list",
    }},
}

def operation_input_schema(operation: str) -> dict | None:
    """Return a fixed project-scoped input JSON Schema, or None for internal-only input."""
    input_model = OPERATION_DTO_CONTRACTS[operation][0]
    if input_model is None:
        return None
    property_name = "filters" if OPERATION_ENDPOINTS[operation] == "QueryEndpoint" else "payload"
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["project_id", property_name],
        "properties": {
            "project_id": {"type": "string", "pattern": UUID7_PATTERN},
            property_name: input_model.model_json_schema(),
        },
    }

def operation_output_schema(operation: str) -> dict:
    return OPERATION_DTO_CONTRACTS[operation][1].model_json_schema()


OPERATION_SURFACES = {
    **{name: "clm_contribution_lifecycle_ci" for name in {
        "contribution_input.create_own", "measurement.record", "contribution_input.verify",
        "acceptance.decide", "contribution.recognize", "valuation.create",
        "evidence.attach_own", "evidence.upload.register",
        "measurement.evidence.attach", "ledger.adjust",
        "contribution_input.list_own", "contribution_input.list_project",
        "review.list_project", "measurement.list_project", "contribution_input.review_process",
        "evidence.list_for_input", "evidence.list_for_measurement",
        "contribution.list_project", "ledger.list_own", "ledger.list_project",
        "ledger.balance_own", "ledger.balance_project",
    }},
    **{name: "agreement_draft_ci" for name in {
        "agreement.create", "agreement.party.add", "agreement.party.remove",
        "agreement.version.create_draft",
    }},
    **{name: "project_decision_ci" for name in {
        "project.decision.create", "project.decision.list",
    }},
}
