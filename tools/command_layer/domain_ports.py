"""Domain-facing repository ports and transaction-scoped repository bundles.

These protocols describe the target application boundary. Existing SQL-backed
handlers are not silently migrated by this module; adapter implementations and
handler-by-handler adoption are separate acceptance work.
"""
from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .persistence import ReadOnlySession, UnitOfWork


@runtime_checkable
class ProjectRepository(Protocol):
    def get_workspace_id(self, project_id: bytes) -> bytes: ...
    def get_project(self, project_id: bytes) -> Any: ...


@runtime_checkable
class MembershipRepository(Protocol):
    def get_active_participant(self, project_id: bytes, user_id: bytes) -> Any: ...
    def get_participant(self, project_id: bytes, participant_id: bytes) -> Any: ...
    def is_active_member(self, project_id: bytes, participant_id: bytes) -> bool: ...


@runtime_checkable
class ContributionInputReadRepository(Protocol):
    def get_input_in_project(self, project_id: bytes, input_id: bytes) -> Any: ...
    def list_own_inputs(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any, ...]: ...
    def list_project_inputs(self, project_id: bytes, filters: Any) -> tuple[Any, ...]: ...
    def list_input_values(self, input_ids: tuple[bytes, ...]) -> tuple[Any, ...]: ...


@runtime_checkable
class ContributionInputRepository(ContributionInputReadRepository, Protocol):
    def create_input(self, record: Any) -> None: ...
    def add_input_values(self, input_id: bytes, values: tuple[Any, ...]) -> None: ...
    def assign_process_profile(self, assignment: Any) -> None: ...


@runtime_checkable
class EvidenceReadRepository(Protocol):
    def get_evidence_in_project(self, project_id: bytes, evidence_id: bytes) -> Any: ...
    def list_evidence_for_input(self, project_id: bytes, input_ids: tuple[bytes, ...]) -> tuple[Any, ...]: ...


@runtime_checkable
class EvidenceRepository(EvidenceReadRepository, Protocol):
    def register_evidence(self, record: Any) -> None: ...
    def attach_to_contribution_input(self, link: Any) -> None: ...
    def attach_to_measurement(self, link: Any) -> None: ...


@runtime_checkable
class ReviewRepository(Protocol):
    def create_verification(self, record: Any) -> None: ...
    def create_acceptance(self, record: Any) -> None: ...
    def supersede_current_review(self, record_type: str, input_id: bytes, replacement_id: bytes) -> int: ...
    def list_project_reviews(self, project_id: bytes, filters: Any) -> tuple[Any, ...]: ...


@runtime_checkable
class AgreementRepository(Protocol):
    def get_agreement_in_project(self, project_id: bytes, agreement_id: bytes) -> Any: ...
    def create_agreement(self, record: Any) -> None: ...
    def add_party(self, record: Any) -> None: ...
    def remove_party(self, project_id: bytes, agreement_id: bytes, party_id: bytes) -> None: ...
    def get_contribution_rule(self, project_id: bytes, rule_id: bytes) -> Any: ...


@runtime_checkable
class ContributionRepository(Protocol):
    def recognize_contribution(self, record: Any) -> None: ...
    def add_contribution_source(self, record: Any) -> None: ...
    def get_contribution_in_project(self, project_id: bytes, contribution_id: bytes) -> Any: ...
    def supersede_contribution(self, contribution_id: bytes) -> int: ...
    def withdraw_contribution(self, contribution_id: bytes) -> int: ...
    def list_project_contributions(self, project_id: bytes, filters: Any) -> tuple[Any, ...]: ...


@runtime_checkable
class ValuationRepository(Protocol):
    def create_valuation(self, record: Any) -> None: ...
    def get_valuation_in_project(self, project_id: bytes, valuation_id: bytes) -> Any: ...
    def supersede_valuation(self, valuation_id: bytes) -> int: ...
    def withdraw_valuation(self, valuation_id: bytes) -> int: ...
    def list_contribution_valuations(self, project_id: bytes, contribution_ids: tuple[bytes, ...]) -> tuple[Any, ...]: ...


@runtime_checkable
class LedgerRepository(Protocol):
    def post_entry(self, record: Any) -> None: ...
    def get_entry_in_project(self, project_id: bytes, entry_id: bytes) -> Any: ...
    def create_correction(self, record: Any) -> None: ...
    def list_project_entries(self, project_id: bytes, filters: Any) -> tuple[Any, ...]: ...
    def list_own_entries(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any, ...]: ...
    def calculate_balances(self, project_id: bytes, participant_id: bytes | None, filters: Any) -> tuple[Any, ...]: ...


@runtime_checkable
class WorkReadRepository(Protocol):
    def get_work_item_in_project(self, project_id: bytes, work_item_id: bytes) -> Any: ...
    def list_work_items(self, project_id: bytes, filters: Any) -> tuple[Any, ...]: ...
    def list_work_logs(self, project_id: bytes, participant_id: bytes, filters: Any) -> tuple[Any, ...]: ...


class WorkRepository(WorkReadRepository, Protocol):
    def create_work_item(self, record: Any) -> None: ...
    def create_work_log(self, record: Any) -> None: ...


class ProjectIncomeReadRepository(Protocol):
    def get_income_event_in_project(self, project_id: bytes, event_id: bytes) -> Any: ...
    def list_income_events(self, project_id: bytes, filters: Any) -> tuple[Any, ...]: ...


class ProjectIncomeRepository(ProjectIncomeReadRepository, Protocol):
    def record_income_event(self, record: Any) -> None: ...


class CompensationReadRepository(Protocol):
    def get_obligation_in_project(self, project_id: bytes, obligation_id: bytes) -> Any: ...
    def calculate_outstanding(self, project_id: bytes, obligation_id: bytes) -> Any: ...


class CompensationRepository(CompensationReadRepository, Protocol):
    def create_obligation(self, record: Any) -> None: ...


class SettlementReadRepository(Protocol):
    def get_allocation_in_project(self, project_id: bytes, allocation_id: bytes) -> Any: ...
    def get_settlement_in_project(self, project_id: bytes, settlement_id: bytes) -> Any: ...
    def list_agreement_settlements(self, project_id: bytes, agreement_id: bytes) -> tuple[Any, ...]: ...


class SettlementRepository(SettlementReadRepository, Protocol):
    def create_allocation(self, record: Any) -> None: ...
    def create_settlement(self, record: Any) -> None: ...
    def confirm_settlement(self, settlement_id: bytes, party_participant_id: bytes, confirmed_at: str) -> Any: ...


class AuditRepository(Protocol):
    def append_event(self, event: Any) -> None: ...


@runtime_checkable
class AuthorizationRepository(Protocol):
    def resolve_command_facts(self, actor_user_id: bytes, project_id: bytes, permission_code: str) -> Any: ...
    def resolve_query_facts(self, actor_user_id: bytes, project_id: bytes, permission_code: str) -> Any: ...
    def resolve_delegation(self, actor_user_id: bytes, project_id: bytes, permission_code: str, object_id: bytes | None) -> Any: ...


@runtime_checkable
class LockRepository(Protocol):
    def lock_project_anchor(self, project_id: bytes) -> None: ...
    def lock_resource(self, resource_type: str, resource_id: bytes) -> None: ...


@runtime_checkable
class WriteRepositoryBundle(Protocol):
    """All write repositories in one command share the supplied transaction."""

    unit_of_work: UnitOfWork
    projects: ProjectRepository
    memberships: MembershipRepository
    contribution_inputs: ContributionInputRepository
    evidence: EvidenceRepository
    reviews: ReviewRepository
    agreements: AgreementRepository
    work: WorkRepository
    project_income: ProjectIncomeRepository
    compensation: CompensationRepository
    settlements: SettlementRepository
    contributions: ContributionRepository
    valuations: ValuationRepository
    ledger: LedgerRepository
    audit: AuditRepository
    authorization: AuthorizationRepository
    locks: LockRepository


@runtime_checkable
class ReadRepositoryBundle(Protocol):
    """Read-only repositories share one read-only session and expose no writes."""

    session: ReadOnlySession
    projects: ProjectRepository
    memberships: MembershipRepository
    contribution_inputs: ContributionInputReadRepository
    evidence: EvidenceReadRepository
    reviews: ReviewRepository
    agreements: AgreementRepository
    work: WorkReadRepository
    project_income: ProjectIncomeReadRepository
    compensation: CompensationReadRepository
    settlements: SettlementReadRepository
    contributions: ContributionRepository
    valuations: ValuationRepository
    ledger: LedgerRepository
    authorization: AuthorizationRepository


@runtime_checkable
class RepositoryBundleFactory(Protocol):
    def for_write(self, unit_of_work: UnitOfWork) -> WriteRepositoryBundle: ...
    def for_read(self, session: ReadOnlySession) -> ReadRepositoryBundle: ...


PORT_CATALOGUE = {
    "project": ("get_workspace_id", "get_project"),
    "membership": ("get_active_participant", "get_participant", "is_active_member"),
    "contribution_input": ("create_input", "add_input_values", "assign_process_profile", "get_input_in_project", "list_own_inputs", "list_project_inputs"),
    "evidence": ("register_evidence", "get_evidence_in_project", "attach_to_contribution_input", "attach_to_measurement", "list_evidence_for_input"),
    "review": ("create_verification", "create_acceptance", "supersede_current_review", "list_project_reviews"),
    "agreement": ("get_agreement_in_project", "create_agreement", "add_party", "remove_party", "get_contribution_rule"),
    "work": ("create_work_item", "get_work_item_in_project", "list_work_items", "create_work_log", "list_work_logs"),
    "project_income": ("record_income_event", "get_income_event_in_project", "list_income_events"),
    "compensation": ("create_obligation", "get_obligation_in_project", "calculate_outstanding"),
    "settlements": ("create_allocation", "get_allocation_in_project", "create_settlement", "confirm_settlement", "get_settlement_in_project", "list_agreement_settlements"),
    "contribution": ("recognize_contribution", "add_contribution_source", "get_contribution_in_project", "supersede_contribution", "withdraw_contribution", "list_project_contributions"),
    "valuation": ("create_valuation", "get_valuation_in_project", "supersede_valuation", "withdraw_valuation", "list_contribution_valuations"),
    "ledger": ("post_entry", "get_entry_in_project", "create_correction", "list_project_entries", "list_own_entries", "calculate_balances"),
    "audit": ("append_event",),
    "authorization": ("resolve_command_facts", "resolve_query_facts", "resolve_delegation"),
    "locks": ("lock_project_anchor", "lock_resource"),
}
