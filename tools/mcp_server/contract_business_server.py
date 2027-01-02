"""CI-only operation-specific MCP tools for the contract lifecycle.

Every tool has a fixed Core command mapping and a strict Pydantic input DTO.
No client-selected command name, actor, role, grant or permission is accepted.
This module is not part of the production MCP registry.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal
from datetime import datetime
import logging
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError

from tools.command_layer.core import ActorContext, CommandEndpoint, CommandError, CommandRequest, canonical_uuid_bytes
from tools.command_layer.query import QueryEndpoint, QueryRequest, ReadModel
from tools.command_layer.contribution_review import ReviewRecordCreated
from tools.command_layer.contribution_recognition import ContributionRecognized
from tools.command_layer.agreement_draft_application import AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT, AgreementMutation
from tools.command_layer.contract_lifecycle_application import (
    ContractMutation, ReviewRecordCreated, ContributionRecognized,
    AGREEMENT_CONFIRM, AGREEMENT_PROPOSE, AGREEMENT_PUBLISH, REPAYMENT_POLICY_CONFIGURE, PROJECT_REPAYMENT_POLICY_CONFIGURE, AGREEMENT_RULE_CREATE, AGREEMENT_CLOSE,
    WORK_ITEM_CREATE, WORK_ITEM_COMPLETE, WORK_LOG_RECORD, WORK_VERIFY, WORK_ACCEPT, WORK_RECOGNIZE,
    ALLOCATION_CREATE, ALLOCATION_LINE_ADD, ALLOCATION_CONFIRM, ALLOCATION_WITHDRAW,
    CONSULTANT_ASSIGN, CONSULTANT_REVOKE, REVIEWER_ASSIGN, REVIEWER_REVOKE,
    OBLIGATION_CREATE, INCOME_RECORD, REPAYMENT_ALLOCATE, SETTLEMENT_CONFIRM, SETTLEMENT_CANCEL,
    ONBOARDING_CASE_CREATE, ONBOARDING_CANDIDATE_LINK, ONBOARDING_AGREEMENT_LINK,
    ONBOARDING_VERSION_SUBMIT, ONBOARDING_ACTIVATE, ONBOARDING_WITHDRAW,
    ONBOARDING_REJECT, ONBOARDING_CANCEL, ONBOARDING_TERMINATION_REQUEST,
    ONBOARDING_TERMINATION_CONFIRM, ONBOARDING_CLOSEOUT,
)




def _validate_utc_timestamp(value: str | None) -> str | None:
    if value is None:
        return value
    try:
        parsed = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S.%fZ")
    except (TypeError, ValueError) as exc:
        raise ValueError("timestamp must be a real UTC timestamp with six fractional digits") from exc
    if parsed.strftime("%Y-%m-%dT%H:%M:%S.%fZ") != value:
        raise ValueError("timestamp must use canonical UTC form")
    return value


CONTRACT_TOOL_OPERATIONS = {
    "clm.agreement.get_summary": "contract.agreement.summary",
    "clm.work.list": "contract.work.list",
    "clm.work.reviewer.assign": "contract.work.reviewer.assign",
    "clm.work.reviewer.revoke": "contract.work.reviewer.revoke",
    "clm.work.consult": "contract.work.consult",
    "clm.work.consultant.assign": "contract.work.consultant.assign",
    "clm.work.consultant.revoke": "contract.work.consultant.revoke",
    "clm.compensation.get_summary": "contract.compensation.summary",
    "clm.settlement.list": "contract.settlements.list",
    "clm.agreement.create": "agreement.create",
    "clm.agreement.add_party": "agreement.party.add",
    "clm.agreement.remove_party": "agreement.party.remove",
    "clm.agreement.create_draft_version": "agreement.version.create_draft",
    "clm.agreement.withdraw_draft_version": "agreement.version.withdraw_draft",
    "clm.agreement.close": "agreement.close",
    "clm.agreement.confirm_version": "agreement.version.confirm",
    "clm.agreement.propose_version": "agreement.version.propose",
    "clm.agreement.publish_version": "agreement.version.publish",
    "clm.contract.configure_repayment_policy": "contract.repayment_policy.configure",
    "clm.project.configure_repayment_policy": "project.repayment_policy.configure",
    "clm.agreement.add_contribution_rule": "agreement.contribution_rule.add",
    "clm.work_item.create": "work_item.create",
    "clm.work_item.complete": "work_item.complete",
    "clm.shared_result_allocation.create": "shared_result_allocation.create",
    "clm.shared_result_allocation.line.add": "shared_result_allocation.line.add",
    "clm.shared_result_allocation.confirm": "shared_result_allocation.confirm",
    "clm.shared_result_allocation.withdraw": "shared_result_allocation.withdraw",
    "clm.work_log.record": "work_log.record",
    "clm.work.verify": "contract.work.verify",
    "clm.work.accept": "contract.work.accept",
    "clm.work.recognize": "contract.work.recognize",
    "clm.compensation.create_obligation": "compensation_obligation.create",
    "clm.project_income.record": "project_income.record",
    "clm.repayment.allocate_and_settle": "repayment.allocate_and_settle",
    "clm.settlement.confirm": "settlement.confirm",
    "clm.settlement.cancel": "settlement.cancel",
    "clm.onboarding.case.create": "onboarding.case.create",
    "clm.onboarding.candidate.link_user": "onboarding.candidate.link_user",
    "clm.onboarding.case.link_agreement": "onboarding.case.link_agreement",
    "clm.onboarding.case.submit_version": "onboarding.case.submit_version",
    "clm.onboarding.case.activate": "onboarding.case.activate",
    "clm.onboarding.case.withdraw": "onboarding.case.withdraw",
    "clm.onboarding.case.reject": "onboarding.case.reject",
    "clm.onboarding.case.cancel": "onboarding.case.cancel",
    "clm.onboarding.case.request_termination": "onboarding.case.request_termination",
    "clm.onboarding.case.confirm_termination": "onboarding.case.confirm_termination",
    "clm.onboarding.case.closeout": "onboarding.case.closeout",
    "clm.onboarding.case.expire": "onboarding.case.expire"
}
CONTRACT_TOOL_NAMES = frozenset(CONTRACT_TOOL_OPERATIONS)
CONTRACT_QUERY_OPERATIONS = frozenset({
    "contract.agreement.summary", "contract.work.list", "contract.work.consult",
    "contract.compensation.summary", "contract.settlements.list",
})

logger = logging.getLogger(__name__)

UUID7 = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-7[0-9a-fA-F]{3}-[89aAbB][0-9a-fA-F]{3}-[0-9a-fA-F]{12}$"
Uuid7 = Annotated[str, Field(pattern=UUID7)]
Money = Annotated[str, Field(pattern=r"^(0|[1-9][0-9]{0,11})(\.[0-9]{1,2})?$", max_length=16)]


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class AgreementCreateInput(StrictInput):
    agreement_id: Uuid7
    agreement_type: Annotated[str, Field(min_length=1, max_length=64)]


class AgreementPartyAddInput(StrictInput):
    agreement_id: Uuid7
    agreement_party_id: Uuid7
    project_participant_id: Uuid7
    party_role: Literal["FOUNDER", "EXECUTOR"]


class AgreementPartyRemoveInput(StrictInput):
    agreement_id: Uuid7
    agreement_party_id: Uuid7


class AgreementVersionDraftInput(StrictInput):
    agreement_id: Uuid7
    agreement_version_id: Uuid7
    valid_from: Annotated[str, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    valid_to: Annotated[str | None, Field(pattern=r"^\d{4}-\d{2}-\d{2}$")] = None
    raw_agreed_text: Annotated[str, Field(min_length=1, max_length=20000)]
    parameterized_agreed_text: Annotated[str, Field(min_length=1, max_length=20000)]
    change_reason: Annotated[str | None, Field(max_length=2000)] = None


class AgreementCloseInput(StrictInput):
    agreement_id: Uuid7


class OnboardingCaseCreateInput(StrictInput):
    onboarding_case_id: Uuid7
    candidate_id: Uuid7
    display_label: Annotated[str, Field(min_length=1, max_length=200)]
    contact_reference: Annotated[str | None, Field(max_length=500)]
    expires_at: Annotated[str | None, Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$", max_length=27)]

    @field_validator("expires_at")
    @classmethod
    def validate_expires_at(cls, value: str | None) -> str | None:
        return _validate_utc_timestamp(value)


class CandidateLinkInput(StrictInput):
    candidate_id: Uuid7
    user_id: Uuid7


class OnboardingAgreementLinkInput(StrictInput):
    onboarding_case_id: Uuid7
    agreement_id: Uuid7


class OnboardingVersionSubmitInput(StrictInput):
    onboarding_case_id: Uuid7
    agreement_version_id: Uuid7


class OnboardingCaseInput(StrictInput):
    onboarding_case_id: Uuid7


class OnboardingCaseReasonInput(StrictInput):
    onboarding_case_id: Uuid7
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class AgreementVersionInput(StrictInput):
    agreement_id: Uuid7
    agreement_version_id: Uuid7


class AgreementVersionWithdrawInput(AgreementVersionInput):
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class AgreementConfirmInput(AgreementVersionInput):
    snapshot_hash: Annotated[str, Field(pattern=r"^[a-fA-F0-9]{64}$")]


class RepaymentPolicyInput(AgreementVersionInput):
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    principal: Money


class ProjectRepaymentPolicyInput(StrictInput):
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    allocation_rate: Annotated[str, Field(pattern=r"^(0(\.[0-9]{1,2})?|1(\.0{1,2})?)$")]

class ContributionRuleInput(StrictInput):
    agreement_id: Uuid7
    agreement_version_id: Uuid7
    agreement_contribution_rule_id: Uuid7
    contribution_type_id: Uuid7
    method_version_id: Uuid7 | None = None
    measurement_required: bool
    acceptance_required: bool
    valuation_required: bool
    shared_result_allocation_required: bool
    allocation_unit_or_currency: Annotated[str | None, Field(max_length=64)] = None
    allocation_value_role: Annotated[str | None, Field(max_length=64)] = None
    full_allocation_required: bool = False
    rule_parameters: dict[str, str | int | bool | None] = Field(max_length=64)


class WorkItemInput(AgreementVersionInput):
    work_item_id: Uuid7
    title: Annotated[str, Field(min_length=1, max_length=200)]
    description: str | None = Field(default=None, max_length=4000)


class WorkItemCompleteInput(StrictInput):
    agreement_id: Uuid7
    work_item_id: Uuid7


class SharedResultAllocationCreateInput(StrictInput):
    agreement_id: Uuid7
    work_item_id: Uuid7
    allocation_id: Uuid7
    agreement_contribution_rule_id: Uuid7
    total_value: Money
    unit_or_currency: Annotated[str, Field(min_length=1, max_length=64)]
    reason: Annotated[str, Field(min_length=1, max_length=2000)]
    supersedes_allocation_id: Uuid7 | None = None


class SharedResultAllocationLineAddInput(StrictInput):
    agreement_id: Uuid7
    allocation_id: Uuid7
    allocation_line_id: Uuid7
    project_participant_id: Uuid7
    contribution_input_id: Uuid7
    contribution_input_value_id: Uuid7
    allocated_value: Money
    unit_or_currency: Annotated[str, Field(min_length=1, max_length=64)]
    rationale: Annotated[str, Field(min_length=1, max_length=2000)]


class SharedResultAllocationConfirmInput(StrictInput):
    agreement_id: Uuid7
    allocation_id: Uuid7


class SharedResultAllocationWithdrawInput(StrictInput):
    agreement_id: Uuid7
    allocation_id: Uuid7


class WorkLogInput(StrictInput):
    agreement_id: Uuid7
    work_item_id: Uuid7
    work_log_id: Uuid7
    contribution_input_id: Uuid7
    started_at: Annotated[str, Field(min_length=20, max_length=27)]
    ended_at: Annotated[str | None, Field(max_length=27)] = None
    quantity: Money | None = None
    unit: Annotated[str | None, Field(max_length=40)] = None
    description: Annotated[str | None, Field(max_length=4000)] = None

    @field_validator("started_at", "ended_at")
    @classmethod
    def validate_timestamps(cls, value: str | None) -> str | None:
        return _validate_utc_timestamp(value)


class WorkReviewInput(StrictInput):
    agreement_id: Uuid7
    contribution_input_id: Uuid7
    comment: Annotated[str, Field(min_length=1, max_length=2000)]


class RecognitionSource(StrictInput):
    contribution_input_id: Uuid7
    source_role: Annotated[str, Field(min_length=1, max_length=64)]
    contribution_input_value_id: Uuid7 | None = None
    allocated_value: Money | None = None
    unit: Annotated[str, Field(min_length=1, max_length=64)] | None = None
    shared_result_allocation_line_id: Uuid7 | None = None


class RecognitionInput(StrictInput):
    agreement_id: Uuid7
    sources: Annotated[list[RecognitionSource], Field(min_length=1, max_length=50)]


class ObligationInput(StrictInput):
    agreement_id: Uuid7
    agreement_version_id: Uuid7
    obligation_id: Uuid7
    executor_participant_id: Uuid7
    principal: Money
    source_contribution_input_ids: Annotated[list[Uuid7], Field(min_length=1, max_length=100)]


class IncomeInput(StrictInput):
    income_event_id: Uuid7
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    income_amount: Money
    eligible_expenses: Money
    occurred_at: Annotated[str, Field(min_length=20, max_length=27)]
    source_reference: Annotated[str, Field(min_length=1, max_length=200)]

    @field_validator("occurred_at")
    @classmethod
    def validate_timestamp(cls, value: str) -> str:
        return _validate_utc_timestamp(value)


class RepaymentInput(StrictInput):
    agreement_id: Uuid7
    obligation_id: Uuid7
    income_event_id: Uuid7
    allocation_id: Uuid7
    settlement_id: Uuid7


class SettlementConfirmInput(StrictInput):
    agreement_id: Uuid7
    settlement_id: Uuid7


class SettlementCancelInput(StrictInput):
    agreement_id: Uuid7
    settlement_id: Uuid7
    reason: Annotated[str, Field(min_length=1, max_length=2000)]


class AgreementQueryInput(StrictInput):
    agreement_id: Uuid7


class ReviewerAssignmentInput(StrictInput):
    agreement_id: Uuid7
    contribution_input_id: Uuid7
    reviewer_project_participant_id: Uuid7
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class ReviewerAssignmentRevokeInput(StrictInput):
    agreement_id: Uuid7
    assignment_id: Uuid7
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class ConsultantAssignmentInput(StrictInput):
    agreement_id: Uuid7
    work_item_id: Uuid7
    consultant_project_participant_id: Uuid7
    valid_until: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$")
    reason: str = Field(min_length=1, max_length=1000)

    @field_validator("valid_until")
    @classmethod
    def validate_valid_until(cls, value: str) -> str:
        return _validate_utc_timestamp(value)


class ConsultantAssignmentRevokeInput(StrictInput):
    agreement_id: Uuid7
    assignment_id: Uuid7
    reason: str = Field(min_length=1, max_length=1000)


class ConsultantWorkQueryInput(StrictInput):
    agreement_id: Uuid7
    work_item_id: Uuid7
    assignment_id: Uuid7


class ConsultantWorkItemDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_item_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(max_length=4000)
    status: str = Field(min_length=1, max_length=32)


class ConsultantWorkLogDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_log_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    contribution_input_id: str | None = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    started_at: str
    ended_at: str | None
    quantity: str | None
    unit: str | None
    description: str | None
    status: str
    contribution_description: str | None
    contribution_status: str | None


class ConsultantWorkResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    agreement_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    work_item: ConsultantWorkItemDTO
    work_logs: list[ConsultantWorkLogDTO] = Field(max_length=200)


class WorkItemReadDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    work_item_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(max_length=4000)
    status: str = Field(min_length=1, max_length=32)
    work_log_count: int = Field(ge=0, le=10000)
    accepted_work_count: int = Field(ge=0, le=10000)


class AgreementRepaymentPolicyDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    principal: Money


class AgreementContributionRuleDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rule_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    contribution_type_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    method_version_id: str | None = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    measurement_required: bool
    acceptance_required: bool
    valuation_required: bool
    shared_result_allocation_required: bool
    allocation_unit_or_currency: str | None = Field(max_length=64)
    allocation_value_role: str | None = Field(max_length=64)
    full_allocation_required: bool
    rule_parameters: dict[str, Any]


class AgreementSummaryDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agreement_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    agreement_type: str = Field(min_length=1, max_length=64)
    status: str = Field(min_length=1, max_length=32)
    current_version_id: str | None = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    snapshot_hash: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    version_no: int | None = Field(ge=1)
    version_status: str | None = Field(max_length=32)
    valid_from: str | None = Field(max_length=10)
    valid_to: str | None = Field(max_length=10)
    repayment_policy: AgreementRepaymentPolicyDTO | None
    contribution_rules: list[AgreementContributionRuleDTO] = Field(max_length=100)


class AgreementSummaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    data: AgreementSummaryDTO


class WorkListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    agreement_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    work_items: list[WorkItemReadDTO] | None = Field(default=None, max_length=100)
    review_materials: list[dict[str, Any]] | None = Field(default=None, max_length=100)


class ObligationReadDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    obligation_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    principal: Money
    paid: Money
    outstanding: Money


class CompensationTotalDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    principal: Money
    paid: Money
    outstanding: Money


class CompensationSummaryResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    agreement_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    obligations: list[ObligationReadDTO] = Field(max_length=100)
    totals: list[CompensationTotalDTO] = Field(max_length=10)


class SettlementReadDTO(BaseModel):
    model_config = ConfigDict(extra="forbid")
    settlement_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    amount: Money
    status: str = Field(min_length=1, max_length=32)
    founder_confirmed: bool
    executor_confirmed: bool


class SettlementListResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    agreement_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    settlements: list[SettlementReadDTO] = Field(max_length=200)


def _canonical_uuid_text(value: Any) -> Any:
    """Serialize UUID identifiers in the public MCP contract as canonical UUIDv7."""
    if isinstance(value, bytes):
        if len(value) != 16:
            return value
        return str(UUID(bytes=value))
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, str) and len(value) == 32:
        try:
            parsed = UUID(hex=value)
        except ValueError:
            return value
        if parsed.version == 7:
            return str(parsed)
    return value


def _canonicalize_read_ids(value: Any) -> Any:
    """Normalize identifier values recursively at the MCP read-model boundary."""
    if isinstance(value, dict):
        return {
            key: (
                _canonical_uuid_text(item)
                if key.endswith("_id")
                else _canonicalize_read_ids(item)
            )
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_canonicalize_read_ids(item) for item in value]
    if isinstance(value, tuple):
        return [_canonicalize_read_ids(item) for item in value]
    return value


class MutationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ok: bool
    action_code: str = Field(min_length=1, max_length=100)
    object_type: str = Field(min_length=1, max_length=100)
    object_id: str = Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
    agreement_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")


def _actor(ctx: Context) -> ActorContext:
    request_context = getattr(ctx, "request_context", None)
    request = getattr(request_context, "request", None)
    scope = getattr(request, "scope", None)
    state = scope.get("state") if isinstance(scope, dict) else None
    actor = state.get("clm_actor") if isinstance(state, dict) else None
    if not isinstance(actor, ActorContext):
        raise CommandError("FORBIDDEN", "authenticated request actor is unavailable")
    return actor


def _bytes(value: str) -> bytes:
    try:
        return canonical_uuid_bytes(UUID(value).bytes)
    except (ValueError, TypeError, AttributeError):
        raise CommandError("INVALID_REQUEST", "identifier is invalid") from None


def _payload(dto: StrictInput) -> dict:
    data = dto.model_dump(mode="python")
    for key, value in tuple(data.items()):
        if key.endswith("_id") and isinstance(value, str):
            data[key] = _bytes(value)
    if "source_contribution_input_ids" in data:
        data["source_contribution_input_ids"] = [
            _bytes(value) for value in data["source_contribution_input_ids"]
        ]
    if "sources" in data:
        converted_sources = []
        for source in data["sources"]:
            converted = dict(source)
            for key in (
                "contribution_input_id",
                "contribution_input_value_id",
                "shared_result_allocation_line_id",
            ):
                if converted.get(key) is not None:
                    converted[key] = _bytes(converted[key])
            converted_sources.append(converted)
        data["sources"] = converted_sources
    return data


def _public_error(error: Exception) -> ToolError:
    if isinstance(error, CommandError):
        descriptions = {
            "FORBIDDEN": "Request is not authorized",
            "INVALID_REQUEST": "Request is invalid",
            "STATE_CONFLICT": "Request conflicts with the current state",
            "DOMAIN_INVARIANT": "Request violates a business rule",
            "NOT_FOUND": "Requested object was not found",
            "INTERNAL_ERROR": "Application operation failed",
        }
        description = descriptions.get(error.code, "Application operation failed")
        if error.code == "INTERNAL_ERROR":
            # This module is CI-only; surface the stable Core diagnostic message
            # so integration failures can be fixed without exposing DB internals.
            description = error.message
        return ToolError(f"{error.code}: {description}")
    import logging
    logging.getLogger(__name__).exception("Unexpected contract MCP application failure", exc_info=error)
    return ToolError("INTERNAL_ERROR: Application operation failed")


def create_ci_contract_business_server(*, command_endpoint: CommandEndpoint, query_endpoint: QueryEndpoint, tool_allowlist: frozenset[str] | None = None, server_name: str = "CLM CI Contract Business Tools") -> MCPServer:
    """Register fixed strict tools; an explicit allow-list narrows publication."""

    if not isinstance(command_endpoint, CommandEndpoint):
        raise CommandError("INVALID_REQUEST", "Core CommandEndpoint is required")
    if not isinstance(query_endpoint, QueryEndpoint):
        raise CommandError("INVALID_REQUEST", "Core QueryEndpoint is required")
    if tool_allowlist is None:
        enabled_tools = CONTRACT_TOOL_NAMES
    elif not isinstance(tool_allowlist, frozenset) or not tool_allowlist.issubset(CONTRACT_TOOL_NAMES):
        raise CommandError("INVALID_REQUEST", "MCP tool allow-list must be an immutable subset of the fixed catalogue")
    else:
        enabled_tools = tool_allowlist
    server = MCPServer(server_name)

    def register_tool(*, name: str, description: str):
        def register(handler):
            if name in enabled_tools:
                server.tool(name=name, description=description)(handler)
            return handler
        return register


    def invoke(command_name: str, project_id: str, dto: StrictInput, ctx: Context) -> MutationResult:
        try:
            actor = _actor(ctx)
            request = CommandRequest(
                command_name=command_name,
                project_id=_bytes(project_id),
                payload=_payload(dto),
            )
            result = command_endpoint.handle(request, actor)
            if isinstance(result, (AgreementMutation, ContractMutation)):
                action_code = result.action_code
                object_type = result.object_type
                object_id = result.object_id
                agreement_id = result.agreement_id
            elif isinstance(result, ReviewRecordCreated):
                action_code = request.command_name
                object_type = result.record_kind
                object_id = result.record_id
                agreement_id = _bytes(dto.agreement_id)
            elif isinstance(result, ContributionRecognized):
                action_code = request.command_name
                object_type = "CONTRIBUTION"
                object_id = result.contribution_id
                agreement_id = _bytes(dto.agreement_id)
            else:
                raise CommandError("INTERNAL_ERROR", "Core returned an unapproved mutation result type")
            project_scoped_commands = {
                PROJECT_REPAYMENT_POLICY_CONFIGURE,
                INCOME_RECORD,
            }
            fields = {
                "ok": True,
                "action_code": action_code,
                "object_type": object_type,
                "object_id": _canonical_uuid_text(object_id),
                "agreement_id": (
                    None
                    if request.command_name in project_scoped_commands
                    else _canonical_uuid_text(agreement_id)
                ),
            }
            return MutationResult.model_validate(fields)
        except Exception as error:
            logger.exception("contract MCP command failed")
            raise _public_error(error) from error

    def invoke_query(query_name: str, project_id: str, dto: AgreementQueryInput, ctx: Context):
        try:
            actor = _actor(ctx)
            filters = {"agreement_id": _bytes(dto.agreement_id)}
            if isinstance(dto, ConsultantWorkQueryInput):
                filters.update({
                    "work_item_id": _bytes(dto.work_item_id),
                    "assignment_id": _bytes(dto.assignment_id),
                })
            request = QueryRequest(
                query_name=query_name,
                project_id=_bytes(project_id),
                filters=filters,
            )
            result = query_endpoint.handle(request, actor)
            if not isinstance(result, ReadModel):
                raise CommandError("INTERNAL_ERROR", "Core returned an unapproved query result type")
            data = _canonicalize_read_ids(dict(result.data))
            if query_name == "contract.agreement.summary":
                return AgreementSummaryResult(ok=True, data=AgreementSummaryDTO.model_validate(data))
            if query_name == "contract.work.list":
                return WorkListResult(ok=True, **data)
            if query_name == "contract.work.consult":
                return ConsultantWorkResult(ok=True, **data)
            if query_name == "contract.compensation.summary":
                return CompensationSummaryResult(ok=True, **data)
            if query_name == "contract.settlements.list":
                return SettlementListResult(ok=True, **data)
            raise CommandError("INTERNAL_ERROR", "query mapping is not registered")
        except Exception as error:
            logger.exception("contract MCP query failed")
            raise _public_error(error) from error

    @register_tool(name="clm.agreement.get_summary", description="Read the current Agreement and AgreementVersion state as an authorized party.")
    def agreement_summary(project_id: Uuid7, filters: AgreementQueryInput, ctx: Context) -> AgreementSummaryResult:
        return invoke_query("contract.agreement.summary", project_id, filters, ctx)

    @register_tool(name="clm.work.list", description="List bounded WorkItem progress and work-log counts for an Agreement.")
    def work_list(project_id: Uuid7, filters: AgreementQueryInput, ctx: Context) -> WorkListResult:
        return invoke_query("contract.work.list", project_id, filters, ctx)

    @register_tool(name="clm.work.reviewer.assign", description="Assign an active Reviewer to one exact contract ContributionInput for verification only.")
    def reviewer_assign(project_id: Uuid7, payload: ReviewerAssignmentInput, ctx: Context) -> MutationResult:
        return invoke(REVIEWER_ASSIGN, project_id, payload, ctx)

    @register_tool(name="clm.work.reviewer.revoke", description="Revoke an active Reviewer assignment to one contract ContributionInput.")
    def reviewer_revoke(project_id: Uuid7, payload: ReviewerAssignmentRevokeInput, ctx: Context) -> MutationResult:
        return invoke(REVIEWER_REVOKE, project_id, payload, ctx)

    @register_tool(name="clm.work.consultant.assign", description="Grant an active Consultant time-limited read access to one exact WorkItem.")
    def consultant_assign(project_id: Uuid7, payload: ConsultantAssignmentInput, ctx: Context) -> MutationResult:
        return invoke(CONSULTANT_ASSIGN, project_id, payload, ctx)

    @register_tool(name="clm.work.consultant.revoke", description="Revoke an active Consultant assignment to one WorkItem.")
    def consultant_revoke(project_id: Uuid7, payload: ConsultantAssignmentRevokeInput, ctx: Context) -> MutationResult:
        return invoke(CONSULTANT_REVOKE, project_id, payload, ctx)

    @register_tool(name="clm.work.consult", description="Read one WorkItem and its work logs only when an active Consultant delegation names that exact WorkItem.")
    def work_consult(project_id: Uuid7, filters: ConsultantWorkQueryInput, ctx: Context) -> ConsultantWorkResult:
        return invoke_query("contract.work.consult", project_id, filters, ctx)

    @register_tool(name="clm.compensation.get_summary", description="Read obligation principal, paid amount and outstanding balance for an Agreement.")
    def compensation_summary(project_id: Uuid7, filters: AgreementQueryInput, ctx: Context) -> CompensationSummaryResult:
        return invoke_query("contract.compensation.summary", project_id, filters, ctx)

    @register_tool(name="clm.settlement.list", description="List bounded Settlement status and bilateral confirmation state for an Agreement.")
    def settlement_list(project_id: Uuid7, filters: AgreementQueryInput, ctx: Context) -> SettlementListResult:
        return invoke_query("contract.settlements.list", project_id, filters, ctx)


    @register_tool(name="clm.onboarding.case.create", description="Create a Project-scoped Candidate and OnboardingCase for a prospective Executor.")
    def onboarding_case_create(project_id: Uuid7, payload: OnboardingCaseCreateInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_CASE_CREATE, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.candidate.link_user", description="Link an open Candidate to an existing active Project participant User.")
    def onboarding_candidate_link(project_id: Uuid7, payload: CandidateLinkInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_CANDIDATE_LINK, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.link_agreement", description="Link an OnboardingCase to its draft Agreement.")
    def onboarding_agreement_link(project_id: Uuid7, payload: OnboardingAgreementLinkInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_AGREEMENT_LINK, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.submit_version", description="Submit one exact draft AgreementVersion for bilateral acceptance.")
    def onboarding_version_submit(project_id: Uuid7, payload: OnboardingVersionSubmitInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_VERSION_SUBMIT, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.activate", description="Activate an accepted onboarding case and create its immutable execution handoff.")
    def onboarding_activate(project_id: Uuid7, payload: OnboardingCaseInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_ACTIVATE, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.withdraw", description="Withdraw a pre-activation onboarding case as its linked Candidate User.")
    def onboarding_withdraw(project_id: Uuid7, payload: OnboardingCaseReasonInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_WITHDRAW, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.reject", description="Reject a pre-activation onboarding case as an authorized Project manager.")
    def onboarding_reject(project_id: Uuid7, payload: OnboardingCaseReasonInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_REJECT, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.cancel", description="Cancel a pre-activation onboarding case as an authorized Project manager.")
    def onboarding_cancel(project_id: Uuid7, payload: OnboardingCaseReasonInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_CANCEL, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.request_termination", description="Request bilateral termination of an activated Agreement relationship.")
    def onboarding_termination_request(project_id: Uuid7, payload: OnboardingCaseReasonInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_TERMINATION_REQUEST, project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.confirm_termination", description="Confirm a pending termination request as the other Agreement party.")
    def onboarding_termination_confirm(project_id: Uuid7, payload: OnboardingCaseReasonInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_TERMINATION_CONFIRM, project_id, payload, ctx)


    @register_tool(name="clm.onboarding.case.expire", description="Expire a pre-activation onboarding case after its explicit deadline has elapsed.")
    def onboarding_expire(project_id: Uuid7, payload: OnboardingCaseInput, ctx: Context) -> MutationResult:
        return invoke("onboarding.case.expire", project_id, payload, ctx)

    @register_tool(name="clm.onboarding.case.closeout", description="Close a terminated onboarding case only after the Agreement economic closeout guard succeeds.")
    def onboarding_closeout(project_id: Uuid7, payload: OnboardingCaseInput, ctx: Context) -> MutationResult:
        return invoke(ONBOARDING_CLOSEOUT, project_id, payload, ctx)

    @register_tool(name="clm.agreement.create", description="Create a draft Agreement in the authenticated Project.")
    def agreement_create(project_id: Uuid7, payload: AgreementCreateInput, ctx: Context) -> MutationResult:
        return invoke(AGREEMENT_CREATE, project_id, payload, ctx)

    @register_tool(name="clm.agreement.add_party", description="Add an active Project participant as a Founder or Executor party to a draft Agreement.")
    def agreement_add_party(project_id: Uuid7, payload: AgreementPartyAddInput, ctx: Context) -> MutationResult:
        return invoke("agreement.party.add", project_id, payload, ctx)

    @register_tool(name="clm.agreement.remove_party", description="Remove a party from a draft Agreement; Project Managers cannot remove the Founder party.")
    def agreement_remove_party(project_id: Uuid7, payload: AgreementPartyRemoveInput, ctx: Context) -> MutationResult:
        return invoke("agreement.party.remove", project_id, payload, ctx)

    @register_tool(name="clm.agreement.create_draft_version", description="Create a draft AgreementVersion with the agreed texts and validity period.")
    def agreement_create_version(project_id: Uuid7, payload: AgreementVersionDraftInput, ctx: Context) -> MutationResult:
        return invoke("agreement.version.create_draft", project_id, payload, ctx)

    @register_tool(name="clm.agreement.withdraw_draft_version", description="Withdraw the current unpublished AgreementVersion draft while preserving its history, so a corrected successor can be created.")
    def agreement_withdraw_version(project_id: Uuid7, payload: AgreementVersionWithdrawInput, ctx: Context) -> MutationResult:
        return invoke("agreement.version.withdraw_draft", project_id, payload, ctx)

    @register_tool(name="clm.agreement.close", description="Close an Agreement only when all work is completed and every compensation obligation is fully settled.")
    def agreement_close(project_id: Uuid7, payload: AgreementCloseInput, ctx: Context) -> MutationResult:
        return invoke(AGREEMENT_CLOSE, project_id, payload, ctx)

    @register_tool(name="clm.agreement.confirm_version", description="Confirm the exact current draft AgreementVersion as the authenticated AgreementParty.")
    def agreement_confirm(project_id: Uuid7, payload: AgreementConfirmInput, ctx: Context) -> MutationResult:
        return invoke(AGREEMENT_CONFIRM, project_id, payload, ctx)

    @register_tool(name="clm.agreement.propose_version", description="Freeze a complete successor version of an active Agreement before bilateral acceptance; Founder party only.")
    def agreement_propose(project_id: Uuid7, payload: AgreementVersionInput, ctx: Context) -> MutationResult:
        return invoke(AGREEMENT_PROPOSE, project_id, payload, ctx)

    @register_tool(name="clm.agreement.publish_version", description="Publish a fully confirmed AgreementVersion; Founder party only.")
    def agreement_publish(project_id: Uuid7, payload: AgreementVersionInput, ctx: Context) -> MutationResult:
        return invoke(AGREEMENT_PUBLISH, project_id, payload, ctx)

    @register_tool(name="clm.contract.configure_repayment_policy", description="Set the immutable compensation principal and currency for a draft AgreementVersion; Agreement Founder party only.")
    def repayment_policy(project_id: Uuid7, payload: RepaymentPolicyInput, ctx: Context) -> MutationResult:
        return invoke(REPAYMENT_POLICY_CONFIGURE, project_id, payload, ctx)

    @register_tool(name="clm.project.configure_repayment_policy", description="Set a new immutable project-wide repayment allocation rate for future income events; active Project Founder only.")
    def project_repayment_policy(project_id: Uuid7, payload: ProjectRepaymentPolicyInput, ctx: Context) -> MutationResult:
        return invoke(PROJECT_REPAYMENT_POLICY_CONFIGURE, project_id, payload, ctx)

    @register_tool(name="clm.agreement.add_contribution_rule", description="Add a typed ContributionType rule to a draft AgreementVersion; Founder only.")
    def agreement_rule_create(project_id: Uuid7, payload: ContributionRuleInput, ctx: Context) -> MutationResult:
        return invoke(AGREEMENT_RULE_CREATE, project_id, payload, ctx)

    @register_tool(name="clm.work_item.create", description="Create a WorkItem under a published AgreementVersion; Founder or Project Manager.")
    def work_item_create(project_id: Uuid7, payload: WorkItemInput, ctx: Context) -> MutationResult:
        return invoke(WORK_ITEM_CREATE, project_id, payload, ctx)

    @register_tool(name="clm.work_item.complete", description="Complete a WorkItem after all its logged work has been accepted; Founder or Project Manager.")
    def work_item_complete(project_id: Uuid7, payload: WorkItemCompleteInput, ctx: Context) -> MutationResult:
        return invoke(WORK_ITEM_COMPLETE, project_id, payload, ctx)

    @register_tool(name="clm.shared_result_allocation.create", description="Create a draft shared-result allocation pinned to one WorkItem and its AgreementVersion; Founder only.")
    def shared_result_allocation_create(project_id: Uuid7, payload: SharedResultAllocationCreateInput, ctx: Context) -> MutationResult:
        return invoke(ALLOCATION_CREATE, project_id, payload, ctx)

    @register_tool(name="clm.shared_result_allocation.line.add", description="Add a participant-bound source value and exact amount to a draft shared-result allocation; Founder only.")
    def shared_result_allocation_line_add(project_id: Uuid7, payload: SharedResultAllocationLineAddInput, ctx: Context) -> MutationResult:
        return invoke(ALLOCATION_LINE_ADD, project_id, payload, ctx)

    @register_tool(name="clm.shared_result_allocation.confirm", description="Validate and confirm a shared-result allocation, superseding its prior confirmed version when applicable; Founder only.")
    def shared_result_allocation_confirm(project_id: Uuid7, payload: SharedResultAllocationConfirmInput, ctx: Context) -> MutationResult:
        return invoke(ALLOCATION_CONFIRM, project_id, payload, ctx)

    @register_tool(name="clm.shared_result_allocation.withdraw", description="Withdraw a draft or unused confirmed shared-result allocation; recognized allocations cannot be withdrawn; Founder only.")
    def shared_result_allocation_withdraw(project_id: Uuid7, payload: SharedResultAllocationWithdrawInput, ctx: Context) -> MutationResult:
        return invoke(ALLOCATION_WITHDRAW, project_id, payload, ctx)

    @register_tool(name="clm.work_log.record", description="Record Executor work against a WorkItem and the Executor's ContributionInput.")
    def work_log_record(project_id: Uuid7, payload: WorkLogInput, ctx: Context) -> MutationResult:
        return invoke(WORK_LOG_RECORD, project_id, payload, ctx)

    @register_tool(name="clm.work.verify", description="Verify logged contract work; Founder only.")
    def work_verify(project_id: Uuid7, payload: WorkReviewInput, ctx: Context) -> MutationResult:
        return invoke(WORK_VERIFY, project_id, payload, ctx)

    @register_tool(name="clm.work.accept", description="Accept verified contract work; Founder only.")
    def work_accept(project_id: Uuid7, payload: WorkReviewInput, ctx: Context) -> MutationResult:
        return invoke(WORK_ACCEPT, project_id, payload, ctx)

    @register_tool(name="clm.work.recognize", description="Recognize accepted contract contributions; Founder only.")
    def work_recognize(project_id: Uuid7, payload: RecognitionInput, ctx: Context) -> MutationResult:
        return invoke(WORK_RECOGNIZE, project_id, payload, ctx)

    @register_tool(name="clm.compensation.create_obligation", description="Create the Agreement-bound compensation obligation from accepted and recognized Executor work.")
    def obligation_create(project_id: Uuid7, payload: ObligationInput, ctx: Context) -> MutationResult:
        return invoke(OBLIGATION_CREATE, project_id, payload, ctx)

    @register_tool(name="clm.project_income.record", description="Record an immutable project income and eligible expense event.")
    def income_record(project_id: Uuid7, payload: IncomeInput, ctx: Context) -> MutationResult:
        return invoke(INCOME_RECORD, project_id, payload, ctx)

    @register_tool(name="clm.repayment.allocate_and_settle", description="Allocate the version-bound share of positive net project income and create a pending Settlement.")
    def repayment_allocate(project_id: Uuid7, payload: RepaymentInput, ctx: Context) -> MutationResult:
        return invoke(REPAYMENT_ALLOCATE, project_id, payload, ctx)

    @register_tool(name="clm.settlement.confirm", description="Confirm a pending Settlement as the authenticated Founder or Executor party.")
    def settlement_confirm(project_id: Uuid7, payload: SettlementConfirmInput, ctx: Context) -> MutationResult:
        return invoke(SETTLEMENT_CONFIRM, project_id, payload, ctx)

    @register_tool(name="clm.settlement.cancel", description="Cancel a pending Settlement; Founder party only.")
    def settlement_cancel(project_id: Uuid7, payload: SettlementCancelInput, ctx: Context) -> MutationResult:
        return invoke(SETTLEMENT_CANCEL, project_id, payload, ctx)

    return server



def create_production_contract_business_server(*, command_endpoint: CommandEndpoint, query_endpoint: QueryEndpoint, tool_allowlist: frozenset[str] = frozenset()) -> MCPServer:
    """Create a closed production-facing catalogue; no tools are published by default."""
    return create_ci_contract_business_server(
        command_endpoint=command_endpoint,
        query_endpoint=query_endpoint,
        tool_allowlist=tool_allowlist,
        server_name="CLM Contract Business Tools",
    )
