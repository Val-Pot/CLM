"""Unified CI contract lifecycle commands over the shared CLM Command Layer.

This is a CI/reference composition. Trusted actor identity is resolved by the
Command Layer; party roles are derived from AgreementParty, never accepted
from transport. Contract economics persist in the canonical SQLite schema.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from decimal import Decimal
import json

from .agreement_draft_application import (
    AgreementMutation, AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT,
    build_agreement_draft_application, _write_audit,
)
from .application import build_application
from .contract_economics import CompensationObligation, EconomicRuleError, money, require_agreement_closure
from .core import CommandDefinition, CommandError, LockPlan
from .query import QueryAccessFacts, QueryDefinition, ReadModel
from .contribution_review import CreateVerificationRecord, DecideAcceptance, ReviewRecordCreated, write_review_record_audit
from .contribution_recognition import RecognizeContribution, ContributionRecognized, write_recognition_audit
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory


class _ContractLifecycleReadRepositoryBundleFactory:
    """Use the canonical SQLite domain repository bundle for both scopes."""

    def for_write(self, unit_of_work):
        return SQLiteDomainRepositoryBundleFactory().for_write(unit_of_work)

    def for_read(self, session):
        return SQLiteDomainRepositoryBundleFactory().for_read(session)


AGREEMENT_CONFIRM = "agreement.version.confirm"
AGREEMENT_PROPOSE = "agreement.version.propose"
AGREEMENT_PUBLISH = "agreement.version.publish"
REPAYMENT_POLICY_CONFIGURE = "contract.repayment_policy.configure"
PROJECT_REPAYMENT_POLICY_CONFIGURE = "project.repayment_policy.configure"
AGREEMENT_RULE_CREATE = "agreement.contribution_rule.add"
WORK_ITEM_CREATE = "work_item.create"
WORK_ITEM_COMPLETE = "work_item.complete"
WORK_LOG_RECORD = "work_log.record"
WORK_VERIFY = "contract.work.verify"
WORK_ACCEPT = "contract.work.accept"
WORK_RECOGNIZE = "contract.work.recognize"
OBLIGATION_CREATE = "compensation_obligation.create"
INCOME_RECORD = "project_income.record"
REPAYMENT_ALLOCATE = "repayment.allocate_and_settle"
SETTLEMENT_CONFIRM = "settlement.confirm"
SETTLEMENT_CANCEL = "settlement.cancel"
AGREEMENT_CLOSE = "agreement.close"
REVIEWER_ASSIGN = "contract.work.reviewer.assign"
REVIEWER_REVOKE = "contract.work.reviewer.revoke"
CONSULTANT_ASSIGN = "contract.work.consultant.assign"
CONSULTANT_REVOKE = "contract.work.consultant.revoke"
ALLOCATION_CREATE = "shared_result_allocation.create"
ALLOCATION_LINE_ADD = "shared_result_allocation.line.add"
ALLOCATION_CONFIRM = "shared_result_allocation.confirm"
ALLOCATION_WITHDRAW = "shared_result_allocation.withdraw"
ALLOCATION_MANAGE = "shared_result_allocation.manage"


@dataclass(frozen=True)
class ContractMutation:
    action_code: str
    object_type: str
    object_id: bytes
    agreement_id: bytes


def _id(payload, field):
    value = payload.get(field) if isinstance(payload, Mapping) else None
    if not isinstance(value, bytes) or len(value) != 16:
        raise CommandError("INVALID_REQUEST", f"{field} must be a 16-byte identifier")
    return value


def _text(value, field, maximum=200):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise CommandError("INVALID_REQUEST", f"{field} must be non-empty text within {maximum} characters")
    return value


def _amount(value, field):
    try:
        return money(value)
    except Exception as exc:
        raise CommandError("INVALID_REQUEST", f"{field} must be an exact decimal amount") from exc


def _actor_party(repositories, actor, project_id, agreement_id):
    row = repositories.agreements.get_actor_party(project_id, agreement_id, actor.actor_user_id)
    if row is None:
        raise CommandError("FORBIDDEN", "actor must resolve to exactly one active AgreementParty")
    if row[1] not in ("FOUNDER", "EXECUTOR"):
        raise CommandError("FORBIDDEN", "AgreementParty role is not permitted for this contract operation")
    return row



def _has_active_project_role(repositories, actor, project_id, role_code, now):
    participant = repositories.memberships.get_query_membership_facts(
        project_id, actor.actor_user_id,
    )
    if participant is None or participant[0] != "ACTIVE" or participant[1] != "ACTIVE":
        return False
    return any(
        row[0] == role_code
        for row in repositories.memberships.list_active_project_roles(participant[4], now)
    )


def _is_active_project_manager(repositories, actor, project_id, now):
    return _has_active_project_role(repositories, actor, project_id, "PROJECT_MANAGER", now)


def _is_active_project_founder(repositories, actor, project_id, now):
    return _has_active_project_role(repositories, actor, project_id, "FOUNDER", now)


def _agreement_version(repositories, project_id, agreement_id, version_id):
    row = repositories.agreements.get_version_for_lifecycle(project_id, agreement_id, version_id)
    if row is None:
        raise CommandError("NOT_FOUND", "AgreementVersion was not found in this Project")
    return row

def _confirmation_parameterized_hash(repositories, version_id, raw_text_hash, parameterized_text_hash):
    policy = repositories.agreements.get_repayment_policy(version_id)
    if policy is None:
        raise CommandError("DOMAIN_INVARIANT", "repayment currency and principal must be fixed before confirmation")
    rules = repositories.agreements.list_contribution_rules(version_id)
    snapshot = {
        "raw_text_hash": raw_text_hash.hex(),
        "parameterized_text_hash": parameterized_text_hash.hex(),
        "repayment_policy": {"currency": policy[0], "principal": str(money(policy[1]))},
        "contribution_rules": [
            {
                "rule_id": row[0].hex(), "contribution_type_id": row[1].hex(),
                "method_version_id": row[2].hex() if row[2] else None,
                "measurement_required": bool(row[3]), "acceptance_required": bool(row[4]),
                "valuation_required": bool(row[5]), "shared_result_allocation_required": bool(row[6]),
                "allocation_unit_or_currency": row[7], "allocation_value_role": row[8],
                "full_allocation_required": bool(row[9]),
                "rule_parameters": json.loads(row[10]) if row[10] else {},
            }
            for row in rules
        ],
    }
    encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(encoded.encode("utf-8")).digest()



def _assert_shared_result_rule_compatibility(repositories, version_id):
    repayment_policy = repositories.agreements.get_repayment_policy(version_id)
    if repayment_policy is None:
        raise CommandError(
            "DOMAIN_INVARIANT",
            "AgreementVersion cannot be validated before its repayment policy is configured",
        )
    for contribution_rule in repositories.agreements.list_contribution_rules(version_id):
        if contribution_rule[6] == 1 and (
            contribution_rule[7] != repayment_policy[0]
            or contribution_rule[8] != "CONTRACTUAL_VALUE"
        ):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "shared-result allocation rules must use the AgreementVersion repayment currency and CONTRACTUAL_VALUE role; conversion is unsupported",
            )


class ConfirmAgreementVersion:
    def __init__(self, clock, id_factory=None):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "agreement_version_id", "snapshot_hash"}:
            raise CommandError("INVALID_REQUEST", "invalid agreement confirmation payload")
        expected_snapshot_hash = payload["snapshot_hash"]
        if not isinstance(expected_snapshot_hash, str) or len(expected_snapshot_hash) != 64:
            raise CommandError("INVALID_REQUEST", "snapshot_hash must be a SHA-256 hex digest")
        try:
            bytes.fromhex(expected_snapshot_hash)
        except ValueError:
            raise CommandError("INVALID_REQUEST", "snapshot_hash must be a SHA-256 hex digest") from None
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        repositories = context.repositories
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[0] not in {"DRAFT", "ACTIVE"} or version[1] not in {"DRAFT", "PROPOSED"}:
            raise CommandError("DOMAIN_INVARIANT", "only a current draft or proposed AgreementVersion can be confirmed")
        if version[0] == "ACTIVE" and version[1] != "PROPOSED":
            raise CommandError("DOMAIN_INVARIANT", "an active Agreement amendment must be proposed and frozen before party acceptance")
        pending_case = repositories.onboarding.get_case_for_version(
            context.project_id, agreement_id, version_id, "AWAITING_ACCEPTANCE",
        )
        if pending_case is not None and version[1] != "PROPOSED":
            raise CommandError("DOMAIN_INVARIANT", "an onboarding AgreementVersion must be formally proposed before party acceptance")
        if repositories.agreements.get_repayment_policy(version_id) is None:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion cannot be confirmed before its repayment policy is configured")
        if not repositories.agreements.list_contribution_rules(version_id):
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion cannot be confirmed before at least one ContributionType accounting rule is configured")
        _assert_shared_result_rule_compatibility(repositories, version_id)
        confirmation_hash = _confirmation_parameterized_hash(repositories, version_id, version[2], version[3])
        if confirmation_hash.hex() != expected_snapshot_hash.lower():
            raise CommandError("STATE_CONFLICT", "AgreementVersion conditions changed after they were read; reload the summary and obtain fresh consent")
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        existing = repositories.agreements.get_version_confirmation(version_id, party[0])
        confirmation_record = {
            "version_id": version_id, "party_id": party[0], "party_role": party[1],
            "raw_text_hash": version[2], "parameterized_text_hash": confirmation_hash,
            "confirmed_by_user_id": context.actor.actor_user_id, "confirmed_at": self.clock(),
        }
        if existing is not None:
            if existing == (version[2], confirmation_hash):
                return ContractMutation(AGREEMENT_CONFIRM, "AGREEMENT_VERSION", version_id, agreement_id)
            if existing[0] != version[2]:
                raise CommandError("DOMAIN_INVARIANT", "legacy confirmation text does not match this immutable AgreementVersion")
            # Never rewrite or reinterpret the old consent row. Require a new,
            # explicit acceptance of the full structured snapshot in its own
            # append-only record.
            repositories.agreements.create_version_reconfirmation(confirmation_record)
        else:
            repositories.agreements.create_version_confirmation(confirmation_record)
        # When every AgreementParty has accepted this exact immutable version,
        # move its linked onboarding case to the explicit activation-ready state.
        case = repositories.onboarding.get_case_for_version(
            context.project_id, agreement_id, version_id, "AWAITING_ACCEPTANCE",
        )
        if case is not None:
            case_status = case[1]
            party_count = repositories.onboarding.count_agreement_parties(
                context.project_id, agreement_id,
            )
            current_confirmations = repositories.agreements.list_version_confirmations(version_id)
            confirmation_count = sum(1 for row in current_confirmations if row[3] == confirmation_hash)
            next_status = "ACTIVATION_READY" if party_count > 0 and confirmation_count == party_count else case_status
            if next_status != case_status:
                repositories.onboarding.set_case_status(
                    context.project_id, case[0], "AWAITING_ACCEPTANCE",
                    "ACTIVATION_READY", self.clock(),
                )
            if self.id_factory is not None:
                _case_event(
                    context, case_id=case[0], from_status=case_status, to_status=next_status,
                    event_type="PARTY_ACCEPTED_VERSION", event_id_factory=self.id_factory,
                    clock=self.clock, payload_json={"agreement_version_id": version_id.hex(),
                    "agreement_party_id": party[0].hex(), "party_role": party[1]},
                )
        return ContractMutation(AGREEMENT_CONFIRM, "AGREEMENT_VERSION", version_id, agreement_id)




class ProposeAgreementAmendmentVersion:
    """Freeze a complete successor version before either party can accept it."""

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "agreement_version_id"}:
            raise CommandError("INVALID_REQUEST", "invalid AgreementVersion proposal payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        repositories = context.repositories
        # Resolve party authority before inspecting amendment state. Non-Founder
        # callers must receive FORBIDDEN even when the referenced version is not
        # currently eligible for proposal; domain state must not become an ACL oracle.
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder AgreementParty may propose an Agreement amendment")
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[0] != "ACTIVE" or version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "only a current draft amendment on an active Agreement can be proposed")
        latest = repositories.agreements.get_latest_version_summary(context.project_id, agreement_id)
        if latest is None or latest[3] != version_id:
            raise CommandError("DOMAIN_INVARIANT", "only the latest AgreementVersion draft can be proposed")
        if repositories.agreements.get_repayment_policy(version_id) is None:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion cannot be proposed before its repayment policy is configured")
        if not repositories.agreements.list_contribution_rules(version_id):
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion cannot be proposed before its contribution rules are configured")
        _assert_shared_result_rule_compatibility(repositories, version_id)
        if repositories.agreements.propose_version(
            context.project_id, agreement_id, version_id,
        ) != 1:
            raise CommandError("STATE_CONFLICT", "AgreementVersion changed before formal proposal")
        return ContractMutation(AGREEMENT_PROPOSE, "AGREEMENT_VERSION", version_id, agreement_id)


class PublishAgreementVersion:
    def __init__(self, *, id_factory=None, clock=None, onboarding_activation=False):
        self.id_factory, self.clock = id_factory, clock
        self.onboarding_activation = onboarding_activation

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "agreement_version_id"}:
            raise CommandError("INVALID_REQUEST", "invalid agreement publication payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        repositories = context.repositories
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[0] not in {"DRAFT", "ACTIVE"} or version[1] not in {"DRAFT", "PROPOSED"}:
            raise CommandError("DOMAIN_INVARIANT", "only the current draft or proposed AgreementVersion can be published")
        if self.onboarding_activation and version[1] != "PROPOSED":
            raise CommandError("DOMAIN_INVARIANT", "OnboardingCase activation requires an immutable proposed AgreementVersion")
        if version[0] == "ACTIVE" and version[1] != "PROPOSED":
            raise CommandError("DOMAIN_INVARIANT", "an active Agreement amendment must be proposed before publication")
        terminal_case = repositories.onboarding.get_case_for_version_in_statuses(
            context.project_id, agreement_id, version_id,
            ("WITHDRAWN", "REJECTED", "CANCELLED", "EXPIRED"),
        )
        if terminal_case is not None:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "a terminal onboarding case cannot authorize publication; a new onboarding agreement and fresh party consent are required",
            )
        if not self.onboarding_activation:
            onboarding_case = (
                repositories.onboarding.get_case_for_version(
                    context.project_id, agreement_id, version_id, "AWAITING_ACCEPTANCE",
                )
                or repositories.onboarding.get_case_for_version(
                    context.project_id, agreement_id, version_id, "ACTIVATION_READY",
                )
            )
            if onboarding_case is not None:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "initial onboarding AgreementVersion must be published through OnboardingCase activation",
                )
        publisher = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if publisher[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may publish an AgreementVersion")
        if not repositories.agreements.has_repayment_policy(version_id):
            raise CommandError("DOMAIN_INVARIANT", "published contract requires an immutable repayment policy")
        _assert_shared_result_rule_compatibility(repositories, version_id)
        if not repositories.agreements.list_contribution_rules(version_id):
            raise CommandError("DOMAIN_INVARIANT", "published contract requires at least one ContributionType accounting rule")
        if version[0] == "ACTIVE":
            prior_version_id = repositories.agreements.get_latest_published_version_id(agreement_id)
            prior_policy = (
                repositories.agreements.get_repayment_policy(prior_version_id)
                if prior_version_id is not None else None
            )
            next_policy = repositories.agreements.get_repayment_policy(version_id)
            if prior_policy is not None and next_policy is not None and prior_policy[0] != next_policy[0]:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "repayment currency changes are unsupported while prior-version work and obligations may remain outstanding",
                )
        latest = repositories.agreements.get_latest_version_summary(context.project_id, agreement_id)
        if latest is None or latest[3] != version_id:
            raise CommandError("DOMAIN_INVARIANT", "an older AgreementVersion draft cannot be published after a newer version exists")
        parties = repositories.agreements.list_agreement_parties(context.project_id, agreement_id)
        roles = {row[1] for row in parties}
        if not {"FOUNDER", "EXECUTOR"}.issubset(roles):
            raise CommandError("DOMAIN_INVARIANT", "publication requires Founder and Executor parties")
        confirmations = repositories.agreements.list_version_confirmations(version_id)
        confirmed = {row[0]: row for row in confirmations}
        if len(confirmed) != len(parties):
            raise CommandError("DOMAIN_INVARIANT", "every AgreementParty must confirm the exact version")
        expected_confirmation_hash = _confirmation_parameterized_hash(
            repositories, version_id, version[2], version[3],
        )
        for party_id, role in parties:
            row = confirmed.get(party_id)
            if row is None or row[1] != role or row[2] != version[2] or row[3] != expected_confirmation_hash:
                raise CommandError("DOMAIN_INVARIANT", "AgreementVersion confirmations do not match the current structured economic and accounting snapshot")
        repositories.agreements.publish_version(context.project_id, agreement_id, version_id)
        if version[0] == "ACTIVE" and self.id_factory is not None and self.clock is not None:
            case = context.repositories.onboarding.get_active_case_for_agreement(
                context.project_id, agreement_id,
            )
            if case is not None:
                handoff_id = self.id_factory()
                now = self.clock()
                context.repositories.onboarding.set_case_current_version(
                    context.project_id, case[0], version_id, now,
                )
                context.repositories.onboarding.create_execution_handoff({
                    "id": handoff_id, "project_id": context.project_id,
                    "case_id": case[0], "agreement_id": agreement_id,
                    "version_id": version_id, "created_at": now,
                    "created_by_user_id": context.actor.actor_user_id,
                })
                _case_event(
                    context, case_id=case[0], from_status="ACTIVATED", to_status="ACTIVATED",
                    event_type="AMENDMENT_PUBLISHED", event_id_factory=self.id_factory,
                    clock=self.clock, payload_json={"agreement_version_id": version_id.hex(),
                    "execution_handoff_id": handoff_id.hex()},
                )
        return ContractMutation(AGREEMENT_PUBLISH, "AGREEMENT_VERSION", version_id, agreement_id)




class WithdrawAgreementDraftVersion:
    """Explicitly withdraw an unpublished version without deleting its history."""

    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {
            "agreement_id", "agreement_version_id", "reason",
        }:
            raise CommandError("INVALID_REQUEST", "invalid AgreementVersion withdrawal payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        reason = _text(payload["reason"], "reason", 2000)
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may withdraw an AgreementVersion draft")
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[1] not in {"DRAFT", "PROPOSED"}:
            raise CommandError("STATE_CONFLICT", "only an unpublished draft or proposed AgreementVersion can be withdrawn")
        latest = repositories.agreements.get_latest_version_summary(context.project_id, agreement_id)
        if latest is None or latest[3] != version_id:
            raise CommandError("STATE_CONFLICT", "only the current latest draft can be withdrawn")
        if any(
            repositories.onboarding.get_case_for_version(
                context.project_id, agreement_id, version_id, case_status,
            ) is not None
            for case_status in ("AWAITING_ACCEPTANCE", "ACTIVATION_READY")
        ):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "withdraw or reject the pending onboarding submission before withdrawing its AgreementVersion",
            )
        if repositories.agreements.withdraw_draft_version(
            context.project_id, agreement_id, version_id,
        ) != 1:
            raise CommandError("STATE_CONFLICT", "AgreementVersion changed before withdrawal")
        return ContractMutation(
            "agreement.version.withdraw_draft", "AGREEMENT_VERSION", version_id, agreement_id,
        )




class CreateAgreementContributionRule:
    def __call__(self, context, payload):
        required = {
            "agreement_id", "agreement_version_id", "agreement_contribution_rule_id",
            "contribution_type_id", "method_version_id", "measurement_required",
            "acceptance_required", "valuation_required", "shared_result_allocation_required",
            "allocation_unit_or_currency", "allocation_value_role", "full_allocation_required",
            "rule_parameters",
        }
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid AgreementContributionRule payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        rule_id = _id(payload, "agreement_contribution_rule_id")
        contribution_type_id = _id(payload, "contribution_type_id")
        method_version_id = payload["method_version_id"]
        if method_version_id is not None:
            method_version_id = _id(payload, "method_version_id")
        flags = ("measurement_required", "acceptance_required", "valuation_required",
                 "shared_result_allocation_required", "full_allocation_required")
        if any(type(payload[field]) is not bool for field in flags):
            raise CommandError("INVALID_REQUEST", "AgreementContributionRule flags must be booleans")
        repositories = context.repositories
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[0] not in {"DRAFT", "ACTIVE"} or version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "contribution rules can only be added to a current draft AgreementVersion")
        if repositories.onboarding.get_case_for_version(
            context.project_id, agreement_id, version_id, "AWAITING_ACCEPTANCE",
        ) is not None:
            raise CommandError("DOMAIN_INVARIANT", "contribution rules are frozen after the AgreementVersion is submitted for acceptance")
        if repositories.agreements.list_version_confirmations(version_id):
            raise CommandError("DOMAIN_INVARIANT", "contribution rules are immutable after the first party confirms the AgreementVersion")
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may configure contribution rules")
        contribution_type = repositories.contribution_inputs.get_active_contribution_type(contribution_type_id)
        if contribution_type is None:
            raise CommandError("DOMAIN_INVARIANT", "ContributionType must be active")
        parameters = payload["rule_parameters"]
        if not isinstance(parameters, Mapping):
            raise CommandError("INVALID_REQUEST", "rule_parameters must be a JSON object")
        try:
            encoded = json.dumps(dict(parameters), ensure_ascii=False, sort_keys=True,
                                 separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError):
            raise CommandError("INVALID_REQUEST", "rule_parameters must contain JSON values") from None
        if len(encoded.encode("utf-8")) > 4096:
            raise CommandError("INVALID_REQUEST", "rule_parameters exceeds the size limit")
        allocation_unit = payload["allocation_unit_or_currency"]
        allocation_role = payload["allocation_value_role"]
        for field, value in (("allocation_unit_or_currency", allocation_unit),
                             ("allocation_value_role", allocation_role)):
            if value is not None and (not isinstance(value, str) or not value or len(value) > 64):
                raise CommandError("INVALID_REQUEST", f"{field} must be bounded text or null")
        if payload["shared_result_allocation_required"] and (
            allocation_unit is None or allocation_role is None
        ):
            raise CommandError("DOMAIN_INVARIANT", "shared allocation requires unit and value role")
        if payload["shared_result_allocation_required"]:
            dimension = repositories.agreements.get_allocation_dimension(allocation_unit, allocation_role)
            if dimension is None or dimension[0] != dimension[1]:
                raise CommandError("DOMAIN_INVARIANT", "shared allocation unit and value role must use the same registered dimension")
        repositories.agreements.create_contribution_rule({
            "id": rule_id, "version_id": version_id,
            "contribution_type_id": contribution_type_id, "method_version_id": method_version_id,
            "measurement_required": payload["measurement_required"],
            "acceptance_required": payload["acceptance_required"],
            "valuation_required": payload["valuation_required"],
            "shared_result_allocation_required": payload["shared_result_allocation_required"],
            "allocation_unit_or_currency": allocation_unit, "allocation_value_role": allocation_role,
            "full_allocation_required": payload["full_allocation_required"],
            "rule_parameters": encoded,
        })
        return ContractMutation(AGREEMENT_RULE_CREATE, "AGREEMENT_CONTRIBUTION_RULE", rule_id, agreement_id)




class ConfigureRepaymentPolicy:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "agreement_version_id", "currency", "principal"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid AgreementVersion compensation principal payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        repositories = context.repositories
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[0] not in {"DRAFT", "ACTIVE"} or version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "repayment policy can only be configured on a current draft AgreementVersion")
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may configure repayment economics")
        currency = _text(payload["currency"], "currency", 3)
        if len(currency) != 3 or not currency.isascii() or not currency.isupper():
            raise CommandError("INVALID_REQUEST", "currency must be a three-letter uppercase code")
        principal = _amount(payload["principal"], "principal")
        if principal <= 0:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion principal must be positive")
        # Reject unsupported currency changes before either party confirms the
        # amendment. A late publication-time rejection would strand a consented
        # draft that cannot be corrected without invalidating that consent.
        if version[0] == "ACTIVE":
            prior_version_id = repositories.agreements.get_latest_published_version_id(agreement_id)
            prior_policy = (
                repositories.agreements.get_repayment_policy(prior_version_id)
                if prior_version_id is not None else None
            )
            if prior_policy is not None and prior_policy[0] != currency:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "repayment currency cannot change while prior-version work or obligations may remain outstanding",
                )
        if repositories.onboarding.get_case_for_version(
            context.project_id, agreement_id, version_id, "AWAITING_ACCEPTANCE",
        ) is not None:
            raise CommandError("DOMAIN_INVARIANT", "repayment economics are frozen after the AgreementVersion is submitted for acceptance")
        if repositories.agreements.list_version_confirmations(version_id):
            raise CommandError("DOMAIN_INVARIANT", "repayment currency and principal are immutable after the first party confirms the AgreementVersion")
        repositories.agreements.create_repayment_policy({
            "version_id": version_id, "currency": currency, "principal": str(principal),
            "configured_by_user_id": context.actor.actor_user_id,
            "configured_at": self.clock(),
        })
        return ContractMutation(REPAYMENT_POLICY_CONFIGURE, "REPAYMENT_POLICY", version_id, agreement_id)




class ConfigureProjectRepaymentPolicy:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"currency", "allocation_rate"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid project repayment policy payload")
        now = self.clock()
        if not _is_active_project_founder(
            context.repositories, context.actor, context.project_id, now,
        ):
            raise CommandError("FORBIDDEN", "only an active Project Founder may configure the project repayment policy")
        currency = _text(payload["currency"], "currency", 3)
        if len(currency) != 3 or not currency.isascii() or not currency.isupper():
            raise CommandError("INVALID_REQUEST", "currency must be a three-letter uppercase code")
        rate = _amount(payload["allocation_rate"], "allocation_rate")
        if rate < 0 or rate > 1:
            raise CommandError("DOMAIN_INVARIANT", "project allocation rate must be between zero and one")
        context.repositories.agreements.create_project_repayment_policy({
            "project_id": context.project_id, "currency": currency,
            "allocation_rate": str(rate),
            "configured_by_user_id": context.actor.actor_user_id,
            "configured_at": now,
        })
        return ContractMutation(
            PROJECT_REPAYMENT_POLICY_CONFIGURE, "PROJECT_REPAYMENT_POLICY",
            context.project_id, b"\0" * 16,
        )


class CreateContractWorkItem:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "agreement_version_id", "work_item_id", "title", "description"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid WorkItem payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        work_id = _id(payload, "work_item_id")
        repositories = context.repositories
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[0] != "ACTIVE" or version[1] != "PUBLISHED":
            raise CommandError("DOMAIN_INVARIANT", "WorkItem requires a published AgreementVersion")
        rules = repositories.agreements.list_contribution_rules(version_id)
        if not rules:
            raise CommandError("DOMAIN_INVARIANT", "WorkItem cannot be created until the published AgreementVersion contains at least one ContributionType accounting rule")
        is_project_manager = _is_active_project_manager(
            repositories, context.actor, context.project_id, self.clock(),
        )
        if not is_project_manager:
            party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
            if party[1] != "FOUNDER":
                raise CommandError("FORBIDDEN", "only the Founder party or active Project Manager may create contract WorkItems")
        title = _text(payload["title"], "title")
        description = payload["description"]
        if description is not None and not isinstance(description, str):
            raise CommandError("INVALID_REQUEST", "description must be text or null")
        repositories.work.create_work_item({
            "id": work_id, "project_id": context.project_id, "title": title,
            "description": description, "created_at": self.clock(),
            "created_by_user_id": context.actor.actor_user_id,
            "agreement_version_id": version_id,
        })
        return ContractMutation(WORK_ITEM_CREATE, "WORK_ITEM", work_id, agreement_id)




class CompleteContractWorkItem:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "work_item_id"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid WorkItem completion payload")
        agreement_id = _id(payload, "agreement_id")
        work_item_id = _id(payload, "work_item_id")
        repositories = context.repositories
        is_project_manager = _is_active_project_manager(
            repositories, context.actor, context.project_id, self.clock(),
        )
        if not is_project_manager:
            party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
            if party[1] != "FOUNDER":
                raise CommandError("FORBIDDEN", "only the Founder party or active Project Manager may complete a contract WorkItem")
        row = repositories.work.get_work_item_for_completion(context.project_id, work_item_id, agreement_id)
        if row is None or row[0] not in ("OPEN", "IN_PROGRESS"):
            raise CommandError("DOMAIN_INVARIANT", "WorkItem is not open under this active Agreement")
        rules = repositories.agreements.list_contribution_rules(row[1])
        shared_rules = [rule for rule in rules if bool(rule[6])]
        used_rule_ids = set()
        for work_log in repositories.work.list_work_logs_for_work_item(
            context.project_id, work_item_id,
        ):
            source = repositories.work.get_input_for_work_log(
                context.project_id, work_log[2],
            )
            if source is not None and source[3] is not None:
                used_rule_ids.add(source[3])
        for rule in shared_rules:
            if rule[0] not in used_rule_ids:
                continue
            allocation = repositories.work.get_current_confirmed_shared_result_allocation_for_rule(
                context.project_id, work_item_id, rule[0],
            )
            if allocation is None or allocation[2] != "CONFIRMED":
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "WorkItem cannot complete until every used shared-result rule has a confirmed allocation",
                )
        counts = repositories.work.get_work_item_completion_counts(context.project_id, work_item_id)
        if counts[0] == 0 or counts[1] != 0:
            raise CommandError("DOMAIN_INVARIANT", "WorkItem requires at least one WorkLog and all logged work accepted")
        repositories.work.complete_work_item(context.project_id, work_item_id)
        return ContractMutation(WORK_ITEM_COMPLETE, "WORK_ITEM", work_item_id, agreement_id)




class RecordContractWorkLog:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "work_item_id", "work_log_id", "contribution_input_id",
                    "started_at", "ended_at", "quantity", "unit", "description"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid WorkLog payload")
        agreement_id = _id(payload, "agreement_id")
        work_id = _id(payload, "work_item_id")
        log_id = _id(payload, "work_log_id")
        input_id = _id(payload, "contribution_input_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "EXECUTOR":
            raise CommandError("FORBIDDEN", "only the Executor party may record contract work")
        mapping = repositories.work.get_work_item_for_agreement(context.project_id, work_id, agreement_id)
        if mapping is None or mapping[0] not in ("OPEN", "IN_PROGRESS"):
            raise CommandError("DOMAIN_INVARIANT", "WorkItem is not active under the published Agreement")
        contribution = repositories.work.get_input_for_work_log(context.project_id, input_id)
        if contribution is None or contribution[0] != party[2]:
            raise CommandError("FORBIDDEN", "WorkLog contribution input must belong to the Executor")
        if contribution[1] not in ("SUBMITTED", "IN_REVIEW", "ACCEPTED"):
            raise CommandError("DOMAIN_INVARIANT", "ContributionInput is not in a loggable state")
        # A distributed source becomes economically immutable as soon as an
        # obligation is created. Reject reuse before binding the input to this
        # WorkItem or writing either the WorkLog or WorkItem status.
        if repositories.compensation.get_obligation_for_source(input_id) is not None:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "a ContributionInput already funds a CompensationObligation and cannot be logged for another WorkItem",
            )
        rule = repositories.work.get_rule_for_work_item(mapping[1], contribution[2])
        if rule is None:
            raise CommandError("DOMAIN_INVARIANT", "published AgreementVersion has no matching ContributionType rule")
        if contribution[3] is not None and contribution[3] != rule[0]:
            raise CommandError("DOMAIN_INVARIANT", "ContributionInput is already governed by a different Agreement rule")
        if contribution[3] is None:
            repositories.contribution_inputs.set_contract_input_rule(context.project_id, input_id, rule[0])
        started, ended = payload["started_at"], payload["ended_at"]
        if not isinstance(started, str) or (ended is not None and not isinstance(ended, str)):
            raise CommandError("INVALID_REQUEST", "WorkLog timestamps must be text")
        if ended is not None and ended < started:
            raise CommandError("INVALID_REQUEST", "ended_at cannot precede started_at")
        quantity = payload["quantity"]
        if quantity is not None:
            quantity = _amount(quantity, "quantity")
            if quantity < 0:
                raise CommandError("INVALID_REQUEST", "quantity cannot be negative")
        unit = payload["unit"]
        if quantity is not None and (not isinstance(unit, str) or not unit.strip()):
            raise CommandError("INVALID_REQUEST", "quantity requires a unit")
        if unit is not None and not isinstance(unit, str):
            raise CommandError("INVALID_REQUEST", "unit must be text or null")
        desc = payload["description"]
        if desc is not None and not isinstance(desc, str):
            raise CommandError("INVALID_REQUEST", "description must be text or null")
        repositories.work.create_work_log({
            "id": log_id, "project_id": context.project_id, "work_item_id": work_id,
            "participant_id": party[2], "input_id": input_id,
            "created_by_user_id": context.actor.actor_user_id,
            "started_at": started, "ended_at": ended,
            "quantity": str(quantity) if quantity is not None else None,
            "unit": unit, "description": desc, "created_at": self.clock(),
        })
        repositories.work.set_work_item_in_progress(context.project_id, work_id)
        return ContractMutation(WORK_LOG_RECORD, "WORK_LOG", log_id, agreement_id)




class VerifyContractWork:
    def __init__(self, review_handler, clock):
        self.review_handler = review_handler
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "contribution_input_id", "comment"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid contract work verification payload")
        agreement_id = _id(payload, "agreement_id")
        input_id = _id(payload, "contribution_input_id")
        repositories = context.repositories
        party = repositories.agreements.get_actor_party(context.project_id, agreement_id, context.actor.actor_user_id)
        if party is not None and party[1] == "FOUNDER":
            pass
        else:
            reviewer = repositories.reviews.get_active_reviewer_participant(context.project_id, context.actor.actor_user_id)
            roles = set(row[0] for row in repositories.memberships.list_active_project_roles(
                reviewer[0], self.clock(),
            )) if reviewer is not None else set()
            if reviewer is None or "REVIEWER" not in roles:
                raise CommandError("FORBIDDEN", "only the Founder or an assigned active Reviewer may verify contract work")
            assignment = repositories.reviews.get_active_contract_work_reviewer_assignment(
                context.project_id, agreement_id, input_id, reviewer[0],
            )
            if assignment is None:
                raise CommandError("FORBIDDEN", "Reviewer is not assigned to this exact ContributionInput")
        if not repositories.work.has_work_log_under_agreement(context.project_id, input_id, agreement_id):
            raise CommandError("DOMAIN_INVARIANT", "work must be logged under this Agreement before verification")
        return self.review_handler(context, {
            "contribution_input_id": input_id, "result": "VERIFIED",
            "comment": payload["comment"], "supersedes_record_id": None,
        })




class AssignContractWorkReviewer:
    def __init__(self, id_factory, clock):
        self.id_factory, self.clock = id_factory, clock

    def __call__(self, context, payload):
        required = {"agreement_id","contribution_input_id","reviewer_project_participant_id","reason"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST","invalid Reviewer assignment payload")
        agreement_id = _id(payload,"agreement_id")
        input_id = _id(payload,"contribution_input_id")
        reviewer_id = _id(payload,"reviewer_project_participant_id")
        reason = _text(payload["reason"],"reason",1000)
        repos = context.repositories
        founder = _actor_party(repos,context.actor,context.project_id,agreement_id)
        if founder[1] != "FOUNDER":
            raise CommandError("FORBIDDEN","only the Agreement Founder may assign a Reviewer")
        subject = repos.reviews.get_contract_work_review_subject(context.project_id,agreement_id,input_id)
        if subject is None:
            raise CommandError("DOMAIN_INVARIANT","Reviewer assignment requires logged work under this published Agreement")
        reviewer = repos.memberships.get_participant(context.project_id,reviewer_id)
        if reviewer is None or reviewer[3] != "ACTIVE" or reviewer[5] is not None:
            raise CommandError("FORBIDDEN","Reviewer must be an active Project participant")
        roles = {row[0] for row in repos.memberships.list_active_project_roles(reviewer_id,self.clock())}
        if "REVIEWER" not in roles:
            raise CommandError("FORBIDDEN","target participant does not hold the active Reviewer role")
        if repos.reviews.get_active_contract_work_reviewer_assignment(
            context.project_id,agreement_id,input_id,None,
        ) is not None:
            raise CommandError("STATE_CONFLICT","ContributionInput already has an active Reviewer assignment")
        assignment_id = self.id_factory()
        repos.reviews.create_contract_work_reviewer_assignment({
            "id":assignment_id,"project_id":context.project_id,"agreement_id":agreement_id,
            "input_id":input_id,"reviewer_participant_id":reviewer_id,
            "assigned_by_participant_id":founder[2],"assigned_at":self.clock(),"reason":reason,
        })
        return ContractMutation(REVIEWER_ASSIGN,"CONTRACT_WORK_REVIEWER_ASSIGNMENT",assignment_id,agreement_id)


class RevokeContractWorkReviewer:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id","assignment_id","reason"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST","invalid Reviewer assignment revocation payload")
        agreement_id = _id(payload,"agreement_id")
        assignment_id = _id(payload,"assignment_id")
        reason = _text(payload["reason"],"reason",1000)
        repos = context.repositories
        founder = _actor_party(repos,context.actor,context.project_id,agreement_id)
        if founder[1] != "FOUNDER":
            raise CommandError("FORBIDDEN","only the Agreement Founder may revoke a Reviewer assignment")
        assignment = repos.reviews.get_contract_work_reviewer_assignment(
            context.project_id,agreement_id,assignment_id,
        )
        if assignment is None or assignment[2] is not None:
            raise CommandError("NOT_FOUND","active Reviewer assignment was not found")
        changed = repos.reviews.revoke_contract_work_reviewer_assignment(
            context.project_id,assignment_id,founder[2],self.clock(),reason,
        )
        if changed != 1:
            raise CommandError("STATE_CONFLICT","Reviewer assignment changed before revocation")
        return ContractMutation(REVIEWER_REVOKE,"CONTRACT_WORK_REVIEWER_ASSIGNMENT",assignment_id,agreement_id)


class AssignContractWorkConsultant:
    def __init__(self, id_factory, clock):
        self.id_factory, self.clock = id_factory, clock

    def __call__(self, context, payload):
        required={"agreement_id","work_item_id","consultant_project_participant_id","valid_until","reason"}
        if not isinstance(payload,Mapping) or set(payload)!=required:
            raise CommandError("INVALID_REQUEST","invalid Consultant assignment payload")
        agreement_id=_id(payload,"agreement_id")
        work_item_id=_id(payload,"work_item_id")
        consultant_id=_id(payload,"consultant_project_participant_id")
        valid_until=_text(payload["valid_until"],"valid_until",27)
        reason=_text(payload["reason"],"reason",1000)
        now=self.clock()
        if valid_until<=now:
            raise CommandError("INVALID_REQUEST","Consultant assignment expiry must be in the future")
        repos=context.repositories
        founder=_actor_party(repos,context.actor,context.project_id,agreement_id)
        if founder[1]!="FOUNDER":
            raise CommandError("FORBIDDEN","only Agreement Founder may delegate Consultant review access")
        if repos.work.get_work_item_for_agreement(context.project_id,work_item_id,agreement_id) is None:
            raise CommandError("NOT_FOUND","WorkItem not found under this Agreement")
        consultant=repos.memberships.get_participant(context.project_id,consultant_id)
        if consultant is None or consultant[3]!="ACTIVE" or consultant[5] is not None:
            raise CommandError("FORBIDDEN","Consultant must be an active Project participant")
        roles={row[0] for row in repos.memberships.list_active_project_roles(consultant_id,now)}
        if "CONSULTANT" not in roles:
            raise CommandError("FORBIDDEN","target participant does not hold active Consultant role")
        existing = repos.reviews.get_active_contract_work_consultant_assignment(
            context.project_id,agreement_id,work_item_id,consultant_id,now,
        )
        if existing is not None:
            raise CommandError("STATE_CONFLICT","Consultant already has an active assignment for this WorkItem")
        assignment_id=self.id_factory()
        repos.reviews.create_contract_work_consultant_assignment({
            "id":assignment_id,"project_id":context.project_id,"agreement_id":agreement_id,
            "work_item_id":work_item_id,"consultant_id":consultant_id,
            "assigned_by_id":founder[2],"assigned_at":now,"valid_until":valid_until,"reason":reason,
        })
        return ContractMutation(CONSULTANT_ASSIGN,"CONTRACT_WORK_CONSULTANT_ASSIGNMENT",assignment_id,agreement_id)


class RevokeContractWorkConsultant:
    def __init__(self,clock): self.clock=clock

    def __call__(self,context,payload):
        required={"agreement_id","assignment_id","reason"}
        if not isinstance(payload,Mapping) or set(payload)!=required:
            raise CommandError("INVALID_REQUEST","invalid Consultant revocation payload")
        agreement_id=_id(payload,"agreement_id")
        assignment_id=_id(payload,"assignment_id")
        reason=_text(payload["reason"],"reason",1000)
        repos=context.repositories
        founder=_actor_party(repos,context.actor,context.project_id,agreement_id)
        if founder[1]!="FOUNDER":
            raise CommandError("FORBIDDEN","only Agreement Founder may revoke Consultant access")
        assignment=repos.reviews.get_contract_work_consultant_assignment(context.project_id,agreement_id,assignment_id)
        if assignment is None or assignment[2] is not None:
            raise CommandError("NOT_FOUND","active Consultant assignment not found")
        changed=repos.reviews.revoke_contract_work_consultant_assignment(
            context.project_id,assignment_id,founder[2],self.clock(),reason,
        )
        if changed!=1: raise CommandError("STATE_CONFLICT","Consultant assignment changed before revocation")
        return ContractMutation(CONSULTANT_REVOKE,"CONTRACT_WORK_CONSULTANT_ASSIGNMENT",assignment_id,agreement_id)


class AcceptContractWork:
    def __init__(self, review_handler):
        self.review_handler = review_handler

    def __call__(self, context, payload):
        required = {"agreement_id", "contribution_input_id", "comment"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid contract work acceptance payload")
        agreement_id = _id(payload, "agreement_id")
        input_id = _id(payload, "contribution_input_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may accept contract work")
        verified = repositories.reviews.get_current_verification_result(input_id)
        if verified is None or verified[0] != "VERIFIED":
            raise CommandError("DOMAIN_INVARIANT", "positive current Verification is required before Acceptance")
        if (verified[3] != context.project_id or verified[4] != context.project_id
                or verified[5] != verified[1] or verified[6] != verified[2]):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "current Verification actor must belong to the source Input Project and match its recorded user",
            )
        result = self.review_handler(context, {
            "contribution_input_id": input_id, "decision": "ACCEPTED",
            "comment": payload["comment"], "supersedes_record_id": None, "parameters": {},
        })
        repositories.contribution_inputs.set_contract_input_status(context.project_id, input_id, "ACCEPTED")
        return result




class RecognizeContractWork:
    def __init__(self, recognition_handler):
        self.recognition_handler = recognition_handler

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "sources"}:
            raise CommandError("INVALID_REQUEST", "invalid contract work recognition payload")
        agreement_id = _id(payload, "agreement_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may recognize contract work")
        sources = payload["sources"]
        if not isinstance(sources, list) or not sources:
            raise CommandError("INVALID_REQUEST", "sources must be a non-empty list")
        for source in sources:
            if not isinstance(source, Mapping) or not isinstance(source.get("contribution_input_id"), bytes):
                raise CommandError("INVALID_REQUEST", "each recognition source needs a ContributionInput ID")
            row = repositories.agreements.get_recognition_source_context(
                context.project_id, source["contribution_input_id"],
            )
            if row is None or row[1] != agreement_id or (
                row[2] != "PUBLISHED" and not (
                    row[2] == "SUPERSEDED" and repositories.work.has_work_log_under_agreement(
                        context.project_id, source["contribution_input_id"], agreement_id,
                    )
                )
            ):
                raise CommandError("DOMAIN_INVARIANT", "recognition source must be governed by the published AgreementVersion or by a superseded version with work already logged before amendment")
            if not repositories.agreements.is_executor_party(context.project_id, agreement_id, row[0]):
                raise CommandError("DOMAIN_INVARIANT", "recognition source must belong to the Agreement Executor")
        return self.recognition_handler(context, {"sources": sources})




class CreateSharedResultAllocation:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "work_item_id", "allocation_id", "agreement_contribution_rule_id",
                    "total_value", "unit_or_currency", "reason", "supersedes_allocation_id"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid shared-result allocation payload")
        agreement_id = _id(payload, "agreement_id")
        work_item_id = _id(payload, "work_item_id")
        allocation_id = _id(payload, "allocation_id")
        rule_id = _id(payload, "agreement_contribution_rule_id")
        supersedes_id = payload["supersedes_allocation_id"]
        if supersedes_id is not None and (not isinstance(supersedes_id, bytes) or len(supersedes_id) != 16):
            raise CommandError("INVALID_REQUEST", "supersedes_allocation_id must be a 16-byte ID or null")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may create shared-result allocations")
        work = repositories.work.get_work_item_for_agreement(context.project_id, work_item_id, agreement_id)
        if work is None or work[0] not in {"OPEN", "IN_PROGRESS"}:
            raise CommandError("DOMAIN_INVARIANT", "allocation requires an open WorkItem under this Agreement")
        version_id = work[1]
        rules = repositories.agreements.list_contribution_rules(version_id)
        rule = next((item for item in rules if item[0] == rule_id), None)
        if rule is None or rule[6] != 1:
            raise CommandError("DOMAIN_INVARIANT", "allocation rule must be enabled in the WorkItem's pinned AgreementVersion")
        unit = _text(payload["unit_or_currency"], "unit_or_currency", 64)
        if unit != rule[7]:
            raise CommandError("DOMAIN_INVARIANT", "allocation dimension must match the pinned contribution rule")
        total = _amount(payload["total_value"], "total_value")
        if total <= 0:
            raise CommandError("DOMAIN_INVARIANT", "allocation total must be positive")
        reason = _text(payload["reason"], "reason", 2000)
        latest = repositories.work.get_latest_shared_result_allocation(
            context.project_id, work_item_id, rule_id,
        )
        current = repositories.work.get_current_confirmed_shared_result_allocation_for_rule(
            context.project_id, work_item_id, rule_id,
        )
        if latest is None:
            if supersedes_id is not None:
                raise CommandError("DOMAIN_INVARIANT", "first allocation cannot supersede another allocation")
            version_no = 1
        else:
            if latest[2] == "DRAFT":
                raise CommandError("STATE_CONFLICT", "a draft allocation already exists for this WorkItem")
            expected_supersedes = current[0] if current is not None else None
            if supersedes_id != expected_supersedes:
                raise CommandError("STATE_CONFLICT", "replacement must identify the current confirmed allocation, or null when none exists")
            version_no = latest[1] + 1
        repositories.work.create_shared_result_allocation({
            "id": allocation_id, "project_id": context.project_id, "work_item_id": work_item_id,
            "agreement_version_id": version_id, "agreement_contribution_rule_id": rule_id,
            "allocation_version_no": version_no, "total_value": money(total), "unit_or_currency": unit,
            "created_by_user_id": context.actor.actor_user_id, "created_at": self.clock(),
            "reason": reason, "supersedes_allocation_id": supersedes_id,
        })
        return ContractMutation(ALLOCATION_CREATE, "SHARED_RESULT_ALLOCATION", allocation_id, agreement_id)


class AddSharedResultAllocationLine:
    def __call__(self, context, payload):
        required = {"agreement_id", "allocation_id", "allocation_line_id", "project_participant_id",
                    "contribution_input_id", "contribution_input_value_id", "allocated_value",
                    "unit_or_currency", "rationale"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid shared-result allocation line payload")
        agreement_id = _id(payload, "agreement_id")
        allocation_id = _id(payload, "allocation_id")
        line_id = _id(payload, "allocation_line_id")
        participant_id = _id(payload, "project_participant_id")
        input_id = _id(payload, "contribution_input_id")
        value_id = _id(payload, "contribution_input_value_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may add allocation lines")
        allocation = repositories.work.get_shared_result_allocation(context.project_id, allocation_id)
        if allocation is None:
            raise CommandError("NOT_FOUND", "shared-result allocation was not found")
        if allocation[7] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "allocation lines can only be added to a draft")
        work = repositories.work.get_work_item_for_agreement(context.project_id, allocation[1], agreement_id)
        if work is None or work[1] != allocation[2]:
            raise CommandError("DOMAIN_INVARIANT", "allocation WorkItem and AgreementVersion provenance mismatch")
        if not repositories.work.has_work_log_for_allocation_source(
            context.project_id, allocation[1], input_id, participant_id,
        ):
            raise CommandError("DOMAIN_INVARIANT", "allocation source must be logged against this WorkItem by the same participant")
        # The source must remain available for a single obligation. Checking
        # here prevents a stale draft allocation from being extended after
        # another command has already consumed its ContributionInput.
        if repositories.compensation.get_obligation_for_source(input_id) is not None:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "a ContributionInput already funds a CompensationObligation and cannot enter another allocation",
            )
        source = repositories.work.get_input_for_work_log(context.project_id, input_id)
        if source is None or source[0] != participant_id:
            raise CommandError("DOMAIN_INVARIANT", "allocation source participant mismatch")
        if source[1] not in {"SUBMITTED", "IN_REVIEW", "VERIFIED", "ACCEPTED"}:
            raise CommandError("DOMAIN_INVARIANT", "allocation source ContributionInput is not eligible")
        if source[3] is not None:
            source_rule_matches = source[3] == allocation[3]
        else:
            source_rule = repositories.work.get_rule_for_work_item(allocation[2], source[2])
            source_rule_matches = source_rule is not None and source_rule[0] == allocation[3]
        if not source_rule_matches:
            raise CommandError("DOMAIN_INVARIANT", "allocation source must use the pinned ContributionRule")
        value = repositories.contributions.get_input_value(input_id, value_id)
        if value is None or value[3] is None:
            raise CommandError("DOMAIN_INVARIANT", "allocation source value is missing or has no value role")
        rule = next((item for item in repositories.agreements.list_contribution_rules(allocation[2])
                     if item[0] == allocation[3]), None)
        if rule is None or value[3] != rule[8]:
            raise CommandError("DOMAIN_INVARIANT", "source value role does not match the allocation rule")
        unit = _text(payload["unit_or_currency"], "unit_or_currency", 64)
        if unit != allocation[6] or (value[1] or value[2]) != unit:
            raise CommandError("DOMAIN_INVARIANT", "allocation line dimension mismatch")
        amount = _amount(payload["allocated_value"], "allocated_value")
        source_amount = _amount(value[0], "source value")
        if amount <= 0 or amount > source_amount:
            raise CommandError("DOMAIN_INVARIANT", "allocated value must be positive and cannot exceed its source value")
        repositories.work.add_shared_result_allocation_line({
            "id": line_id, "project_id": context.project_id, "allocation_id": allocation_id,
            "project_participant_id": participant_id, "contribution_input_id": input_id,
            "contribution_input_value_id": value_id, "allocated_value": money(amount),
            "unit_or_currency": unit, "rationale": _text(payload["rationale"], "rationale", 2000),
        })
        return ContractMutation(ALLOCATION_LINE_ADD, "SHARED_RESULT_ALLOCATION_LINE", line_id, agreement_id)


class WithdrawSharedResultAllocation:
    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "allocation_id"}:
            raise CommandError("INVALID_REQUEST", "invalid allocation withdrawal payload")
        agreement_id = _id(payload, "agreement_id")
        allocation_id = _id(payload, "allocation_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may withdraw shared-result allocations")
        allocation = repositories.work.get_shared_result_allocation(context.project_id, allocation_id)
        if allocation is None:
            raise CommandError("NOT_FOUND", "shared-result allocation was not found")
        if allocation[7] not in {"DRAFT", "CONFIRMED"}:
            raise CommandError("STATE_CONFLICT", "only draft or current confirmed allocations can be withdrawn")
        if allocation[7] == "CONFIRMED":
            work = repositories.work.get_work_item_for_agreement(
                context.project_id, allocation[1], agreement_id,
            )
            if work is None or work[1] != allocation[2]:
                raise CommandError("DOMAIN_INVARIANT", "allocation WorkItem and AgreementVersion provenance mismatch")
            if work[0] == "COMPLETED":
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "a confirmed allocation cannot be withdrawn after its WorkItem is completed",
                )
            lines = repositories.work.list_shared_result_allocation_lines(context.project_id, allocation_id)
            if any(repositories.contributions.active_allocation_line_rows(line[0]) for line in lines):
                raise CommandError("DOMAIN_INVARIANT", "an allocation consumed by recognized work cannot be withdrawn")
        if repositories.work.withdraw_shared_result_allocation(context.project_id, allocation_id) != 1:
            raise CommandError("STATE_CONFLICT", "allocation changed before withdrawal")
        return ContractMutation(ALLOCATION_WITHDRAW, "SHARED_RESULT_ALLOCATION", allocation_id, agreement_id)


class ConfirmSharedResultAllocation:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "allocation_id"}:
            raise CommandError("INVALID_REQUEST", "invalid allocation confirmation payload")
        agreement_id = _id(payload, "agreement_id")
        allocation_id = _id(payload, "allocation_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may confirm shared-result allocations")
        allocation = repositories.work.get_shared_result_allocation(context.project_id, allocation_id)
        if allocation is None:
            raise CommandError("NOT_FOUND", "shared-result allocation was not found")
        if allocation[7] != "DRAFT":
            raise CommandError("STATE_CONFLICT", "only a draft allocation can be confirmed")
        work = repositories.work.get_work_item_for_agreement(context.project_id, allocation[1], agreement_id)
        if work is None or work[1] != allocation[2]:
            raise CommandError("DOMAIN_INVARIANT", "allocation WorkItem and AgreementVersion provenance mismatch")
        rule = next((item for item in repositories.agreements.list_contribution_rules(allocation[2])
                     if item[0] == allocation[3]), None)
        if rule is None or rule[6] != 1:
            raise CommandError("DOMAIN_INVARIANT", "allocation rule is no longer valid in its pinned AgreementVersion")
        lines = repositories.work.list_shared_result_allocation_lines(context.project_id, allocation_id)
        if not lines:
            raise CommandError("DOMAIN_INVARIANT", "allocation requires at least one line")
        total = Decimal("0.00")
        proposed_by_value = {}
        source_values = {}
        for line in lines:
            amount = _amount(line[4], "allocated_value")
            if amount <= 0 or line[5] != allocation[6]:
                raise CommandError("DOMAIN_INVARIANT", "allocation line has an invalid amount or dimension")
            total += amount
            source_value = repositories.contributions.get_input_value(line[2], line[3])
            if source_value is None:
                raise CommandError("DOMAIN_INVARIANT", "allocation source value is missing")
            proposed_by_value[line[3]] = proposed_by_value.get(line[3], Decimal("0.00")) + amount
            source_values[line[3]] = _amount(source_value[0], "source value")
        # A ContributionInputValue may be split across WorkItems and rules.
        # Recheck the aggregate at confirmation, inside the command UoW, so
        # independently-created drafts cannot over-allocate the same result.
        for value_id, proposed in proposed_by_value.items():
            committed = repositories.contributions.sum_confirmed_allocation_value(
                context.project_id, value_id,
                excluding_allocation_id=allocation[12],
            )
            if committed + proposed > source_values[value_id]:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "confirmed shared-result allocations across WorkItems cannot exceed the source value",
                )
        header_total = _amount(allocation[5], "total_value")
        policy = repositories.agreements.get_repayment_policy(allocation[2])
        if policy is None:
            raise CommandError("DOMAIN_INVARIANT", "allocation requires the pinned AgreementVersion repayment policy")
        if allocation[6] != policy[0]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "shared-result allocation dimension must match the AgreementVersion repayment currency; unit conversion is unsupported",
            )
        if header_total > _amount(policy[1], "repayment principal"):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "shared-result allocation cannot exceed the AgreementVersion repayment principal",
            )
        agreement_reserved = repositories.compensation.sum_agreement_reserved_principal(
            context.project_id, agreement_id, policy[0],
            excluding_allocation_id=allocation[12],
        )
        if agreement_reserved + header_total > _amount(policy[1], "repayment principal"):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "confirmed allocations and existing obligations would exceed the Agreement principal limit",
            )
        if total > header_total or (rule[9] == 1 and total != header_total):
            raise CommandError("DOMAIN_INVARIANT", "allocation lines must not exceed the total and must equal it when full allocation is required")
        previous_id = allocation[12]
        if previous_id is not None:
            previous = repositories.work.get_shared_result_allocation(context.project_id, previous_id)
            if (previous is None or previous[7] != "CONFIRMED" or previous[1] != allocation[1]
                    or previous[2] != allocation[2] or previous[3] != allocation[3]):
                raise CommandError("DOMAIN_INVARIANT", "replacement must reference the current confirmed allocation for the same WorkItem and rule")
            previous_lines = repositories.work.list_shared_result_allocation_lines(context.project_id, previous_id)
            if any(repositories.contributions.active_allocation_line_rows(line[0]) for line in previous_lines):
                raise CommandError("DOMAIN_INVARIANT", "a confirmed allocation already used by recognized work cannot be superseded")
            if repositories.work.supersede_shared_result_allocation(context.project_id, previous_id) != 1:
                raise CommandError("STATE_CONFLICT", "previous allocation changed before replacement")
        if repositories.work.confirm_shared_result_allocation(
            context.project_id, allocation_id, self.clock(),
        ) != 1:
            raise CommandError("STATE_CONFLICT", "allocation changed before confirmation")
        return ContractMutation(ALLOCATION_CONFIRM, "SHARED_RESULT_ALLOCATION", allocation_id, agreement_id)


class CreateCompensationObligation:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "agreement_version_id", "obligation_id",
                    "executor_participant_id", "principal", "source_contribution_input_ids"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid CompensationObligation payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        obligation_id = _id(payload, "obligation_id")
        executor_id = _id(payload, "executor_participant_id")
        if not isinstance(payload["source_contribution_input_ids"], (tuple, list)):
            raise CommandError("INVALID_REQUEST", "source_contribution_input_ids must be a list")
        source_ids = tuple(payload["source_contribution_input_ids"])
        if not source_ids or len(source_ids) != len(set(source_ids)) or any(
            not isinstance(v, bytes) or len(v) != 16 for v in source_ids
        ):
            raise CommandError("INVALID_REQUEST", "one or more distinct source ContributionInputs are required")
        repositories = context.repositories
        version = _agreement_version(repositories, context.project_id, agreement_id, version_id)
        if version[0] != "ACTIVE" or version[1] not in {"PUBLISHED", "SUPERSEDED"}:
            raise CommandError("DOMAIN_INVARIANT", "obligation requires a published or superseded AgreementVersion")
        policy = repositories.agreements.get_repayment_policy(version_id)
        if policy is None:
            raise CommandError("DOMAIN_INVARIANT", "published AgreementVersion has no repayment policy")
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may create the obligation")
        if not repositories.agreements.is_executor_party(context.project_id, agreement_id, executor_id):
            raise CommandError("DOMAIN_INVARIANT", "obligation executor must be an Agreement Executor")
        source_facts = []
        for input_id in source_ids:
            prior_obligation = repositories.compensation.get_obligation_for_source(input_id)
            if prior_obligation is not None:
                raise CommandError(
                    "DOMAIN_INVARIANT",
                    "a ContributionInput can fund only one CompensationObligation; source coverage cannot be reused",
                )
            row = repositories.work.get_obligation_source_facts(context.project_id, version_id, input_id)
            recognized = repositories.contributions.has_active_contribution_for_input(context.project_id, input_id)
            if row is None:
                raise CommandError("DOMAIN_INVARIANT", "every obligation source must be verified, recognized Executor work logged under this AgreementVersion")
            acceptance_status_ok = (
                row[1] == "ACCEPTED" if row[6] == 1
                else row[1] in {"SUBMITTED", "VERIFIED", "ACCEPTED"}
            )
            if (row[0] != executor_id or not acceptance_status_ok
                    or row[3] < 1 or row[4] != 1 or row[5] != 1
                    or row[6] not in (0, 1)
                    or row[2] != (1 if row[6] == 1 else 0)
                    or row[7] != 0 or not recognized):
                raise CommandError("DOMAIN_INVARIANT", "every obligation source must satisfy its pinned acceptance policy and be verified, recognized Executor work logged under this AgreementVersion")
            source_facts.append(row)
        shared_flags = [row[8] for row in source_facts]
        if any(flag not in (0, 1, None) for flag in shared_flags):
            raise CommandError("DOMAIN_INVARIANT", "obligation source has an invalid allocation policy")
        if any(flag == 1 for flag in shared_flags):
            if not all(flag == 1 for flag in shared_flags):
                raise CommandError("DOMAIN_INVARIANT", "allocated and non-allocated inputs cannot be mixed in one obligation")
            derived_principal = Decimal("0.00")
            for input_id in source_ids:
                facts = repositories.contributions.list_confirmed_allocation_facts_for_input(
                    context.project_id, version_id, input_id,
                )
                if not facts:
                    raise CommandError("DOMAIN_INVARIANT", "shared-result obligation source requires a confirmed allocation")
                for fact in facts:
                    if fact[0] != executor_id or fact[2] != policy[0]:
                        raise CommandError("DOMAIN_INVARIANT", "allocation must belong to the obligation Executor and use the repayment currency")
                    recognized_amount = _amount(fact[1], "recognized allocation value")
                    line_amount = _amount(fact[5], "confirmed allocation line")
                    if recognized_amount != line_amount:
                        raise CommandError("DOMAIN_INVARIANT", "the full confirmed allocation line must be recognized before it can become an obligation")
                    derived_principal += recognized_amount
            principal = derived_principal
            supplied_principal = _amount(payload["principal"], "principal")
            if supplied_principal != principal:
                raise CommandError("DOMAIN_INVARIANT", "shared-result obligation principal must equal the confirmed allocation total for this Executor")
        else:
            principal = _amount(payload["principal"], "principal")
        if principal <= 0:
            raise CommandError("DOMAIN_INVARIANT", "obligation principal allocation must be positive")
        # For ordinary (non-allocated) inputs, the new obligation adds fresh
        # principal. Shared-result lines are already reserved while confirmed
        # and are converted to this obligation without being counted twice.
        reserved = repositories.compensation.sum_agreement_reserved_principal(
            context.project_id, agreement_id, policy[0],
        )
        if not any(flag == 1 for flag in shared_flags) and reserved + principal > _amount(
            policy[1], "repayment principal",
        ):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "new CompensationObligation would exceed the Agreement principal limit",
            )
        if reserved > _amount(policy[1], "repayment principal"):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "existing obligations and confirmed allocations already exceed the Agreement principal limit",
            )
        repositories.compensation.create_obligation({
            "id": obligation_id, "project_id": context.project_id,
            "agreement_version_id": version_id, "executor_participant_id": executor_id,
            "currency": policy[0], "principal": money(principal),
            "created_at": self.clock(),
        })
        for input_id in source_ids:
            repositories.compensation.add_obligation_source({
                "obligation_id": obligation_id, "input_id": input_id,
            })
        return ContractMutation(OBLIGATION_CREATE, "COMPENSATION_OBLIGATION", obligation_id, agreement_id)




class RecordProjectIncome:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"income_event_id", "currency", "income_amount", "eligible_expenses", "occurred_at", "source_reference"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid ProjectIncomeEvent payload")
        now = self.clock()
        if not _is_active_project_founder(
            context.repositories, context.actor, context.project_id, now,
        ):
            raise CommandError("FORBIDDEN", "only an active Project Founder may register ProjectIncomeEvent")
        event_id = _id(payload, "income_event_id")
        context.repositories.project_income.record_income_event({
            "id": event_id, "project_id": context.project_id,
            "currency": _text(payload["currency"], "currency", 3),
            "income_amount": _amount(payload["income_amount"], "income_amount"),
            "eligible_expenses": _amount(payload["eligible_expenses"], "eligible_expenses"),
            "occurred_at": _text(payload["occurred_at"], "occurred_at", 27),
            "source_reference": _text(payload["source_reference"], "source_reference"),
            "actor_user_id": context.actor.actor_user_id,
        })
        return ContractMutation(INCOME_RECORD, "PROJECT_INCOME_EVENT", event_id, b"\0"*16)




class AllocateRepaymentAndCreateSettlement:
    def __call__(self, context, payload):
        required = {"agreement_id", "obligation_id", "income_event_id", "allocation_id", "settlement_id"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid repayment allocation payload")
        agreement_id = _id(payload, "agreement_id")
        obligation_id = _id(payload, "obligation_id")
        event_id = _id(payload, "income_event_id")
        allocation_id = _id(payload, "allocation_id")
        settlement_id = _id(payload, "settlement_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may allocate project income")
        obligation = repositories.compensation.get_obligation_in_project(context.project_id, obligation_id)
        if obligation is None:
            raise CommandError("NOT_FOUND", "CompensationObligation was not found")
        version = repositories.agreements.get_agreement_version_parent(context.project_id, obligation[0])
        if version is None or version[0] != agreement_id or version[1] not in {"PUBLISHED", "SUPERSEDED"}:
            raise CommandError("DOMAIN_INVARIANT", "obligation is not attached to a published AgreementVersion")
        policy = repositories.agreements.get_repayment_policy(obligation[0])
        if policy is None or policy[0] != obligation[1]:
            raise CommandError("DOMAIN_INVARIANT", "repayment policy is missing or inconsistent")
        event = repositories.project_income.get_income_event_in_project(context.project_id, event_id)
        if event is None or event[2] != policy[0]:
            raise CommandError("DOMAIN_INVARIANT", "income and obligation currencies must match")
        repositories.settlements.create_allocation({
            "id": allocation_id, "event_id": event_id,
            "obligation_id": obligation_id,
        })
        repositories.settlements.create_settlement({
            "id": settlement_id, "allocation_id": allocation_id,
        })
        return ContractMutation(REPAYMENT_ALLOCATE, "SETTLEMENT", settlement_id, agreement_id)




class ConfirmContractSettlement:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "settlement_id"}:
            raise CommandError("INVALID_REQUEST", "invalid Settlement confirmation payload")
        agreement_id = _id(payload, "agreement_id")
        settlement_id = _id(payload, "settlement_id")
        repositories = context.repositories
        row = repositories.settlements.get_settlement_in_project(context.project_id, settlement_id)
        if row is None:
            raise CommandError("NOT_FOUND", "Settlement was not found in this Project")
        version = repositories.agreements.get_agreement_version_parent(context.project_id, row[5])
        if version is None or version[0] != agreement_id:
            raise CommandError("DOMAIN_INVARIANT", "Settlement does not belong to this Agreement")
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        repositories.settlements.confirm_settlement(
            settlement_id, party[2], context.actor.actor_user_id, self.clock(),
        )
        return ContractMutation(SETTLEMENT_CONFIRM, "SETTLEMENT", settlement_id, agreement_id)




class CancelContractSettlement:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "settlement_id", "reason"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid Settlement cancellation payload")
        agreement_id = _id(payload, "agreement_id")
        settlement_id = _id(payload, "settlement_id")
        reason = _text(payload["reason"], "reason", 2000)
        repositories = context.repositories
        row = repositories.settlements.get_settlement_in_project(context.project_id, settlement_id)
        if row is None:
            raise CommandError("NOT_FOUND", "Settlement was not found in this Project")
        version = repositories.agreements.get_agreement_version_parent(context.project_id, row[5])
        if version is None or version[0] != agreement_id:
            raise CommandError("DOMAIN_INVARIANT", "Settlement does not belong to this Agreement")
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may cancel a pending Settlement")
        repositories.settlements.cancel_settlement(
            settlement_id, context.actor.actor_user_id, self.clock(), reason,
        )
        return ContractMutation(SETTLEMENT_CANCEL, "SETTLEMENT", settlement_id, agreement_id)


class CloseContractAgreement:
    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id"}:
            raise CommandError("INVALID_REQUEST", "invalid Agreement closure payload")
        agreement_id = _id(payload, "agreement_id")
        repositories = context.repositories
        party = _actor_party(repositories, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may close the Agreement")
        agreement = repositories.agreements.get_agreement_status(context.project_id, agreement_id)
        if agreement is None:
            raise CommandError("NOT_FOUND", "Agreement was not found")
        if agreement[0] != "ACTIVE":
            raise CommandError("DOMAIN_INVARIANT", "only an active Agreement can be closed")
        obligations = repositories.compensation.list_obligation_closure_facts(
            context.project_id, agreement_id,
        )
        unresolved_work = repositories.work.count_open_work_items(context.project_id, agreement_id)
        draft_shared_allocations = repositories.work.count_draft_shared_result_allocations(
            context.project_id, agreement_id,
        )
        unresolved_shared_allocations = repositories.work.count_unresolved_shared_result_allocations(
            context.project_id, agreement_id,
        )
        pending_settlements = repositories.settlements.count_unpaid_agreement_settlements(
            context.project_id, agreement_id,
        )
        unresolved_allocations = repositories.settlements.count_unresolved_agreement_allocations(
            context.project_id, agreement_id,
        )
        if (unresolved_work or draft_shared_allocations or unresolved_shared_allocations
                or pending_settlements or unresolved_allocations):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Agreement cannot close while WorkItems, draft or undisposed shared-result allocations, pending settlements, or unresolved allocations remain",
            )
        try:
            for row in obligations:
                if row[7] != context.project_id or row[8] != row[3]:
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "CompensationObligation executor participant must belong to the same Project",
                    )
                obligation = CompensationObligation(
                    row[0].hex(), row[1].hex(), row[2].hex(), row[3].hex(),
                    row[4], money(row[5]), money(row[6]),
                )
                require_agreement_closure(
                    obligation, unresolved_work_items=unresolved_work,
                    pending_settlements=pending_settlements,
                    unresolved_allocations=unresolved_allocations,
                )
        except EconomicRuleError as exc:
            raise CommandError("DOMAIN_INVARIANT", str(exc)) from exc
        repositories.agreements.close_agreement(context.project_id, agreement_id)
        return ContractMutation(AGREEMENT_CLOSE, "AGREEMENT", agreement_id, agreement_id)





# Project onboarding lifecycle commands. All writes run in the same Command Layer
# Unit of Work as their audit event and therefore commit or roll back together.
ONBOARDING_CASE_CREATE = "onboarding.case.create"
ONBOARDING_CANDIDATE_LINK = "onboarding.candidate.link_user"
ONBOARDING_AGREEMENT_LINK = "onboarding.case.link_agreement"
ONBOARDING_VERSION_SUBMIT = "onboarding.case.submit_version"
ONBOARDING_ACTIVATE = "onboarding.case.activate"
ONBOARDING_WITHDRAW = "onboarding.case.withdraw"
ONBOARDING_REJECT = "onboarding.case.reject"
ONBOARDING_CANCEL = "onboarding.case.cancel"
ONBOARDING_TERMINATION_REQUEST = "onboarding.case.request_termination"
ONBOARDING_TERMINATION_CONFIRM = "onboarding.case.confirm_termination"
ONBOARDING_CLOSEOUT = "onboarding.case.closeout"


def _case_row(context, case_id):
    row = context.repositories.onboarding.get_case(context.project_id, case_id)
    if row is None:
        raise CommandError("NOT_FOUND", "OnboardingCase was not found in this Project")
    return row


def _case_event(context, *, case_id, from_status, to_status, event_type,
                event_id_factory, clock, reason=None, payload_json=None):
    import json
    context.repositories.onboarding.append_case_event({
        "id": event_id_factory(), "project_id": context.project_id,
        "case_id": case_id, "from_status": from_status, "to_status": to_status,
        "event_type": event_type, "actor_user_id": context.actor.actor_user_id,
        "occurred_at": clock(), "reason": reason,
        "payload_json": None if payload_json is None else json.dumps(
            payload_json, sort_keys=True, separators=(",", ":"),
        ),
    })


def _case_manager_required(context, now):
    if not (_is_active_project_founder(context.repositories, context.actor, context.project_id, now)
            or _is_active_project_manager(context.repositories, context.actor, context.project_id, now)):
        raise CommandError("FORBIDDEN", "active Project Founder or Project Manager role is required")


def _withdraw_case_proposal(context, case):
    if case[2] is not None and case[3] is not None:
        context.repositories.agreements.withdraw_proposed_version(
            context.project_id, case[2], case[3],
        )


class CreateOnboardingCase:
    def __init__(self, *, id_factory, clock):
        self.id_factory, self.clock = id_factory, clock

    def __call__(self, context, payload):
        required = {"onboarding_case_id", "candidate_id", "display_label", "contact_reference", "expires_at"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid onboarding case creation payload")
        case_id = _id(payload, "onboarding_case_id")
        candidate_id = _id(payload, "candidate_id")
        display_label = _text(payload["display_label"], "display_label", 200)
        contact_reference = payload["contact_reference"]
        if contact_reference is not None and (not isinstance(contact_reference, str) or len(contact_reference) > 500):
            raise CommandError("INVALID_REQUEST", "contact_reference must be text up to 500 characters or null")
        expires_at = payload["expires_at"]
        if expires_at is not None and (
            not isinstance(expires_at, str) or len(expires_at) != 27
            or expires_at[10:11] != "T" or expires_at[-1:] != "Z"
        ):
            raise CommandError("INVALID_REQUEST", "expires_at must be a canonical UTC timestamp or null")
        _case_manager_required(context, self.clock())
        now = self.clock()
        context.repositories.onboarding.create_candidate({
            "candidate_id": candidate_id, "project_id": context.project_id,
            "display_label": display_label, "contact_reference": contact_reference,
            "created_by_user_id": context.actor.actor_user_id, "created_at": now,
        })
        context.repositories.onboarding.create_case({
            "case_id": case_id, "project_id": context.project_id,
            "candidate_id": candidate_id, "expires_at": expires_at,
            "initiated_by_user_id": context.actor.actor_user_id,
            "created_at": now, "updated_at": now,
        })
        _case_event(context, case_id=case_id, from_status=None, to_status="OPEN",
                    event_type="CASE_CREATED", event_id_factory=self.id_factory, clock=self.clock)
        return ContractMutation(ONBOARDING_CASE_CREATE, "ONBOARDING_CASE", case_id, case_id)


class LinkCandidateUser:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"candidate_id", "user_id"}:
            raise CommandError("INVALID_REQUEST", "invalid Candidate identity-link payload")
        candidate_id, user_id = _id(payload, "candidate_id"), _id(payload, "user_id")
        _case_manager_required(context, self.clock())
        active = context.repositories.memberships.get_active_participant(
            context.project_id, user_id,
        )
        if active is None:
            raise CommandError("DOMAIN_INVARIANT", "linked User must already be an active participant in this Project")
        row = context.repositories.onboarding.get_candidate(context.project_id, candidate_id)
        if row is None:
            raise CommandError("NOT_FOUND", "Candidate was not found in this Project")
        if row[1] == "LINKED":
            if row[0] == user_id:
                return ContractMutation(ONBOARDING_CANDIDATE_LINK, "CANDIDATE", candidate_id, candidate_id)
            raise CommandError("STATE_CONFLICT", "Candidate is already linked to another User")
        if row[1] != "OPEN":
            raise CommandError("DOMAIN_INVARIANT", "only an open Candidate can be linked")
        context.repositories.onboarding.link_candidate_user(
            context.project_id, candidate_id, user_id, self.clock(),
        )
        cases = context.repositories.onboarding.list_candidate_cases(
            context.project_id, candidate_id, ("OPEN", "NEGOTIATING"),
        )
        for case_id, case_status in cases:
            _case_event(
                context, case_id=case_id, from_status=case_status, to_status=case_status,
                event_type="CANDIDATE_LINKED_TO_USER", event_id_factory=self.id_factory,
                clock=self.clock, payload_json={"user_id": user_id.hex()},
            )
        return ContractMutation(ONBOARDING_CANDIDATE_LINK, "CANDIDATE", candidate_id, candidate_id)


class LinkOnboardingAgreement:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id", "agreement_id"}:
            raise CommandError("INVALID_REQUEST", "invalid OnboardingCase Agreement link payload")
        case_id, agreement_id = _id(payload, "onboarding_case_id"), _id(payload, "agreement_id")
        _case_manager_required(context, self.clock())
        case = _case_row(context, case_id)
        agreement = context.repositories.agreements.get_agreement_in_project(context.project_id, agreement_id)
        if agreement is None or agreement[2] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "OnboardingCase can link only to a draft Agreement")
        if case[4] not in {"OPEN", "NEGOTIATING", "TERMS_READY"}:
            raise CommandError("DOMAIN_INVARIANT", "Agreement can only be linked before acceptance")
        if case[2] is not None and case[2] != agreement_id:
            raise CommandError("STATE_CONFLICT", "OnboardingCase is already linked to another Agreement")
        context.repositories.onboarding.link_case_agreement(
            context.project_id, case_id, agreement_id, self.clock(),
        )
        _case_event(context, case_id=case_id, from_status=case[4], to_status="NEGOTIATING",
                    event_type="AGREEMENT_LINKED", event_id_factory=self.id_factory, clock=self.clock)
        return ContractMutation(ONBOARDING_AGREEMENT_LINK, "ONBOARDING_CASE", case_id, agreement_id)


class SubmitOnboardingVersion:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id", "agreement_version_id"}:
            raise CommandError("INVALID_REQUEST", "invalid OnboardingCase version submission payload")
        case_id, version_id = _id(payload, "onboarding_case_id"), _id(payload, "agreement_version_id")
        case = _case_row(context, case_id)
        if case[2] is None or case[4] not in {"NEGOTIATING", "TERMS_READY"}:
            raise CommandError("DOMAIN_INVARIANT", "OnboardingCase is not ready to submit Agreement terms")
        version = _agreement_version(context.repositories, context.project_id, case[2], version_id)
        if version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "only a draft AgreementVersion can be submitted")
        proposer = _actor_party(
            context.repositories, context.actor, context.project_id, case[2],
        )
        if proposer[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder AgreementParty may formally propose an AgreementVersion")
        # Validate the immutable economic snapshot before changing the case state.
        # Submission must not create an AWAITING_ACCEPTANCE case that cannot be
        # confirmed or activated because required economics are still absent.
        policy = context.repositories.agreements.get_repayment_policy(version_id)
        rules = context.repositories.agreements.list_contribution_rules(version_id)
        if policy is None or not rules:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "AgreementVersion is not ready for submission: repayment policy and at least one contribution rule are required",
            )
        if money(policy[1]) <= 0:
            raise CommandError("DOMAIN_INVARIANT", "AgreementVersion repayment principal must be positive")
        _confirmation_parameterized_hash(
            context.repositories, version_id, version[2], version[3],
        )
        if context.repositories.agreements.propose_version(
            context.project_id, case[2], version_id,
        ) != 1:
            raise CommandError("STATE_CONFLICT", "AgreementVersion changed before formal proposal")
        if context.repositories.onboarding.submit_case_version(
            context.project_id, case_id, version_id, self.clock(),
        ) != 1:
            raise CommandError("STATE_CONFLICT", "OnboardingCase changed before proposal submission")
        _case_event(context, case_id=case_id, from_status=case[4], to_status="AWAITING_ACCEPTANCE",
                    event_type="VERSION_SUBMITTED", event_id_factory=self.id_factory, clock=self.clock,
                    payload_json={"agreement_version_id": version_id.hex()})
        return ContractMutation(ONBOARDING_VERSION_SUBMIT, "AGREEMENT_VERSION", version_id, case[2])


class ActivateOnboardingCase:
    def __init__(self, *, id_factory, clock):
        self.id_factory, self.clock = id_factory, clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id"}:
            raise CommandError("INVALID_REQUEST", "invalid OnboardingCase activation payload")
        case_id = _id(payload, "onboarding_case_id")
        case = _case_row(context, case_id)
        if case[2] is None or case[3] is None:
            raise CommandError("DOMAIN_INVARIANT", "OnboardingCase has no AgreementVersion")
        if case[4] == "ACTIVATED":
            existing = context.repositories.onboarding.get_execution_handoff(context.project_id, case_id, case[2], case[3])
            if existing is not None:
                return ContractMutation(ONBOARDING_ACTIVATE, "EXECUTION_HANDOFF", existing[0], case[2])
        if case[4] not in {"AWAITING_ACCEPTANCE", "ACTIVATION_READY"}:
            raise CommandError("DOMAIN_INVARIANT", "OnboardingCase is not awaiting activation")
        candidate = context.repositories.onboarding.get_candidate(context.project_id, case[1])
        if candidate is None or candidate[0] is None or candidate[1] != "LINKED":
            raise CommandError("DOMAIN_INVARIANT", "Candidate must be explicitly linked to an internal User")
        executor = context.repositories.onboarding.list_executor_user_ids(
            context.project_id, case[2],
        )
        total_parties = context.repositories.onboarding.count_agreement_parties(
            context.project_id, case[2],
        )
        founders = context.repositories.onboarding.count_agreement_parties_by_role(
            context.project_id, case[2], "FOUNDER",
        )
        if total_parties != 2 or founders != 1 or len(executor) != 1 or executor[0] != candidate[0]:
            raise CommandError("DOMAIN_INVARIANT", "activation requires exactly one Founder and one Executor matching the linked Candidate User")
        version = _agreement_version(context.repositories, context.project_id, case[2], case[3])
        if version[1] != "PROPOSED":
            raise CommandError("DOMAIN_INVARIANT", "only the immutable proposed version can activate")
        # Reuses the existing bilateral hash verification and immutable repayment-policy gate.
        PublishAgreementVersion(
            id_factory=self.id_factory, clock=self.clock, onboarding_activation=True,
        )(context, {"agreement_id": case[2], "agreement_version_id": case[3]})
        handoff_id = self.id_factory()
        now = self.clock()
        context.repositories.onboarding.create_execution_handoff({
            "id": handoff_id, "project_id": context.project_id,
            "case_id": case_id, "agreement_id": case[2],
            "version_id": case[3], "created_at": now,
            "created_by_user_id": context.actor.actor_user_id,
        })
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, case[4], "ACTIVATED", now,
        )
        _case_event(context, case_id=case_id, from_status=case[4], to_status="ACTIVATED",
                    event_type="ACTIVATED_AND_HANDED_OFF", event_id_factory=self.id_factory,
                    clock=self.clock, payload_json={"agreement_id": case[2].hex(),
                    "agreement_version_id": case[3].hex(), "execution_handoff_id": handoff_id.hex()})
        return ContractMutation(ONBOARDING_ACTIVATE, "EXECUTION_HANDOFF", handoff_id, case[2])


class ExpireOnboardingCase:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id"}:
            raise CommandError("INVALID_REQUEST", "invalid expiry payload")
        case_id = _id(payload, "onboarding_case_id")
        _case_manager_required(context, self.clock())
        case = context.repositories.onboarding.get_case(context.project_id, case_id)
        if case is None:
            raise CommandError("NOT_FOUND", "OnboardingCase was not found in this Project")
        if case[4] == "EXPIRED":
            return ContractMutation("onboarding.case.expire", "ONBOARDING_CASE", case_id, case_id)
        if case[4] not in {"OPEN", "NEGOTIATING", "TERMS_READY", "AWAITING_ACCEPTANCE"}:
            raise CommandError("DOMAIN_INVARIANT", "only a pre-activation case can expire")
        if case[5] is None or case[5] > self.clock():
            raise CommandError("DOMAIN_INVARIANT", "OnboardingCase has no elapsed explicit expiry deadline")
        _withdraw_case_proposal(context, case)
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, case[4], "EXPIRED",
            self.clock(), "Explicit deadline elapsed",
        )
        _case_event(context, case_id=case_id, from_status=case[4], to_status="EXPIRED",
                    event_type="CASE_EXPIRED", event_id_factory=self.id_factory, clock=self.clock,
                    reason="Explicit deadline elapsed")
        return ContractMutation("onboarding.case.expire", "ONBOARDING_CASE", case_id, case_id)


class WithdrawOnboardingCase:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id", "reason"}:
            raise CommandError("INVALID_REQUEST", "invalid withdrawal payload")
        case_id, reason = _id(payload, "onboarding_case_id"), _text(payload["reason"], "reason", 2000)
        case = _case_row(context, case_id)
        candidate = context.repositories.onboarding.get_candidate(context.project_id, case[1])
        if candidate is None or candidate[0] != context.actor.actor_user_id:
            raise CommandError("FORBIDDEN", "only the linked Candidate User can withdraw this case")
        if case[4] not in {"OPEN", "NEGOTIATING", "TERMS_READY", "AWAITING_ACCEPTANCE"}:
            raise CommandError("DOMAIN_INVARIANT", "withdrawal is allowed only before activation")
        _withdraw_case_proposal(context, case)
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, case[4], "WITHDRAWN", self.clock(), reason,
        )
        context.repositories.onboarding.set_candidate_status(
            context.project_id, case[1], "WITHDRAWN",
        )
        _case_event(context, case_id=case_id, from_status=case[4], to_status="WITHDRAWN",
                    event_type="CANDIDATE_WITHDREW", event_id_factory=self.id_factory,
                    clock=self.clock, reason=reason)
        return ContractMutation(ONBOARDING_WITHDRAW, "ONBOARDING_CASE", case_id, case[2] or case_id)


class RejectOnboardingCase:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id", "reason"}:
            raise CommandError("INVALID_REQUEST", "invalid rejection payload")
        case_id, reason = _id(payload, "onboarding_case_id"), _text(payload["reason"], "reason", 2000)
        _case_manager_required(context, self.clock())
        case = _case_row(context, case_id)
        if case[4] not in {"OPEN", "NEGOTIATING", "TERMS_READY", "AWAITING_ACCEPTANCE"}:
            raise CommandError("DOMAIN_INVARIANT", "only a pre-activation case can be rejected")
        _withdraw_case_proposal(context, case)
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, case[4], "REJECTED", self.clock(), reason,
        )
        _case_event(context, case_id=case_id, from_status=case[4], to_status="REJECTED",
                    event_type="CASE_REJECTED", event_id_factory=self.id_factory, clock=self.clock, reason=reason)
        return ContractMutation(ONBOARDING_REJECT, "ONBOARDING_CASE", case_id, case[2] or case_id)


class CancelOnboardingCase:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id", "reason"}:
            raise CommandError("INVALID_REQUEST", "invalid cancellation payload")
        case_id, reason = _id(payload, "onboarding_case_id"), _text(payload["reason"], "reason", 2000)
        _case_manager_required(context, self.clock())
        case = _case_row(context, case_id)
        if case[4] not in {"OPEN", "NEGOTIATING", "TERMS_READY", "AWAITING_ACCEPTANCE"}:
            raise CommandError("DOMAIN_INVARIANT", "only a pre-activation case can be cancelled")
        _withdraw_case_proposal(context, case)
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, case[4], "CANCELLED", self.clock(), reason,
        )
        _case_event(context, case_id=case_id, from_status=case[4], to_status="CANCELLED",
                    event_type="CASE_CANCELLED", event_id_factory=self.id_factory, clock=self.clock, reason=reason)
        return ContractMutation(ONBOARDING_CANCEL, "ONBOARDING_CASE", case_id, case[2] or case_id)


class RequestAgreementTermination:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id", "reason"}:
            raise CommandError("INVALID_REQUEST", "invalid termination request payload")
        case_id, reason = _id(payload, "onboarding_case_id"), _text(payload["reason"], "reason", 2000)
        case = _case_row(context, case_id)
        if case[2] is None or case[4] != "ACTIVATED":
            raise CommandError("DOMAIN_INVARIANT", "only an activated Agreement can enter termination")
        _actor_party(context.repositories, context.actor, context.project_id, case[2])
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, "ACTIVATED", "TERMINATION_PENDING", self.clock(), reason,
        )
        _case_event(context, case_id=case_id, from_status="ACTIVATED", to_status="TERMINATION_PENDING",
                    event_type="TERMINATION_REQUESTED", event_id_factory=self.id_factory,
                    clock=self.clock, reason=reason)
        return ContractMutation(ONBOARDING_TERMINATION_REQUEST, "ONBOARDING_CASE", case_id, case[2])


class ConfirmAgreementTermination:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id", "reason"}:
            raise CommandError("INVALID_REQUEST", "invalid termination confirmation payload")
        case_id, reason = _id(payload, "onboarding_case_id"), _text(payload["reason"], "reason", 2000)
        case = _case_row(context, case_id)
        if case[2] is None or case[4] != "TERMINATION_PENDING":
            raise CommandError("DOMAIN_INVARIANT", "there is no pending termination request")
        party = _actor_party(context.repositories, context.actor, context.project_id, case[2])
        request = context.repositories.onboarding.get_latest_termination_request_actor(context.project_id, case_id)
        if request is None or request[0] == context.actor.actor_user_id:
            raise CommandError("FORBIDDEN", "termination must be confirmed by the other Agreement party")
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, "TERMINATION_PENDING", "TERMINATED",
            self.clock(), reason,
        )
        _case_event(context, case_id=case_id, from_status="TERMINATION_PENDING", to_status="TERMINATED",
                    event_type="TERMINATION_CONFIRMED", event_id_factory=self.id_factory,
                    clock=self.clock, reason=reason,
                    payload_json={"confirming_party_role": party[1]})
        return ContractMutation(ONBOARDING_TERMINATION_CONFIRM, "ONBOARDING_CASE", case_id, case[2])


class CloseoutOnboardingCase:
    def __init__(self, *, clock, id_factory):
        self.clock, self.id_factory = clock, id_factory

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"onboarding_case_id"}:
            raise CommandError("INVALID_REQUEST", "invalid closeout payload")
        case_id = _id(payload, "onboarding_case_id")
        case = _case_row(context, case_id)
        if case[4] != "TERMINATED" or case[2] is None:
            raise CommandError("DOMAIN_INVARIANT", "closeout requires a terminated Agreement relationship")
        # Existing economic closeout guard remains authoritative: no unresolved work,
        # unpaid settlements or unresolved allocations may be bypassed here.
        CloseContractAgreement()(context, {"agreement_id": case[2]})
        context.repositories.onboarding.set_case_status(
            context.project_id, case_id, "TERMINATED", "CLOSED", self.clock(),
        )
        _case_event(context, case_id=case_id, from_status="TERMINATED", to_status="CLOSED",
                    event_type="CLOSEOUT_COMPLETED", event_id_factory=self.id_factory, clock=self.clock)
        return ContractMutation(ONBOARDING_CLOSEOUT, "ONBOARDING_CASE", case_id, case[2])



def _project_lock(payload, actor, project_id):
    return LockPlan.build([project_id])


def _agreement_lock(payload, actor, project_id):
    # The current global LockPlan catalogue supports these established resource
    # types. Agreement-level transitions are serialized by the Project anchor.
    resources = {}
    if isinstance(payload, Mapping) and isinstance(payload.get("work_log_id"), bytes):
        resources["WorkLog"] = [payload["work_log_id"]]
    if isinstance(payload, Mapping) and isinstance(payload.get("contribution_input_id"), bytes):
        resources["ContributionInput"] = [payload["contribution_input_id"]]
    if isinstance(payload, Mapping) and isinstance(payload.get("contribution_input_value_id"), bytes):
        resources["ContributionInputValue"] = [payload["contribution_input_value_id"]]
    if isinstance(payload, Mapping) and isinstance(payload.get("acceptance_id"), bytes):
        resources["Acceptance"] = [payload["acceptance_id"]]
    source_ids = payload.get("sources") if isinstance(payload, Mapping) else None
    if isinstance(source_ids, list):
        resources["ContributionInput"] = [
            source["contribution_input_id"] for source in source_ids
            if isinstance(source, Mapping) and isinstance(source.get("contribution_input_id"), bytes)
        ]
    return LockPlan.build([project_id], resources)


def _version_lock(payload, actor, project_id):
    resources = {}
    source_ids = payload.get("source_contribution_input_ids") if isinstance(payload, Mapping) else None
    if isinstance(source_ids, (list, tuple)):
        resources["ContributionInput"] = source_ids
    return LockPlan.build([project_id], resources)


def _contract_query_access(read_only_session_factory, actor, project_id, filters, query_name, now):
    agreement_id = filters.get("agreement_id") if isinstance(filters, Mapping) else None
    if not isinstance(agreement_id, bytes) or len(agreement_id) != 16:
        return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
    with read_only_session_factory.open() as session:
        repositories = SQLiteDomainRepositoryBundleFactory().for_read(session)
        participant = repositories.memberships.get_query_membership_facts(
            project_id, actor.actor_user_id,
        )
        if participant is None:
            return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
        party = repositories.agreements.get_actor_party_query_access(
            project_id, agreement_id, actor.actor_user_id,
        )
        roles = {
            row[0] for row in repositories.memberships.list_active_project_roles(
                participant[4], now,
            )
        }
        reviewer = repositories.reviews.get_active_reviewer_participant(
            project_id, actor.actor_user_id,
        ) if "REVIEWER" in roles and query_name == "contract.work.list" else None
        reviewer_assignments = repositories.reviews.list_active_contract_work_reviewer_assignments(
            project_id, agreement_id, reviewer[0], now,
        ) if reviewer is not None else ()
    party_role = party[4] if party is not None else None
    if party_role in ("FOUNDER", "EXECUTOR"):
        allowed = True
    elif "PROJECT_MANAGER" in roles and query_name in {
        "contract.agreement.summary", "contract.work.list",
    }:
        allowed = True
    elif "OBSERVER" in roles and query_name == "contract.agreement.summary":
        allowed = True
    elif "REVIEWER" in roles and query_name == "contract.work.list":
        allowed = bool(reviewer_assignments)
    else:
        # Consultant access remains fail-closed until object-scoped delegation exists.
        allowed = False
    return QueryAccessFacts(
        participant[0] == "ACTIVE", participant[1] == "ACTIVE",
        participant[2], participant[3], allowed,
    )


def _consultant_query_access(read_only_session_factory, actor, project_id, filters, now):
    if not isinstance(filters, Mapping) or set(filters) != {"agreement_id","work_item_id","assignment_id"}:
        return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
    agreement_id, work_item_id, assignment_id = (
        filters.get("agreement_id"), filters.get("work_item_id"), filters.get("assignment_id"),
    )
    if any(not isinstance(value, bytes) or len(value) != 16
           for value in (agreement_id, work_item_id, assignment_id)):
        return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
    with read_only_session_factory.open() as session:
        repositories = SQLiteDomainRepositoryBundleFactory().for_read(session)
        participant = repositories.memberships.get_query_membership_facts(project_id, actor.actor_user_id)
        if participant is None:
            return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
        roles = {row[0] for row in repositories.memberships.list_active_project_roles(participant[4], now)}
        allowed = False
        if "CONSULTANT" in roles:
            assignment = repositories.reviews.get_active_contract_work_consultant_assignment(
                project_id,agreement_id,work_item_id,participant[4],now,
            )
            if assignment is not None and assignment[0] != assignment_id:
                assignment = None
            work_item = repositories.work.get_work_item_for_agreement(
                project_id,work_item_id,agreement_id,
            ) if assignment is not None else None
            allowed = assignment is not None and work_item is not None
    return QueryAccessFacts(
        participant[0] == "ACTIVE", participant[1] == "ACTIVE",
        participant[2], participant[3], allowed,
    )


def _contract_work_consult(repo, actor, project_id, filters):
    work_item_id = filters["work_item_id"]
    if repo.work.get_work_item_for_agreement(project_id, work_item_id, filters["agreement_id"]) is None:
        raise CommandError("NOT_FOUND", "delegated WorkItem was not found under this Agreement")
    item = repo.work.get_work_item_in_project(project_id, work_item_id)
    if item is None:
        raise CommandError("NOT_FOUND", "WorkItem was not found")
    logs = repo.work.list_work_logs_for_work_item(project_id, work_item_id)
    if any(row[11] != project_id or row[12] != row[1] or row[13] != row[1] for row in logs):
        raise CommandError(
            "DOMAIN_INVARIANT",
            "WorkLog participant must belong to the WorkItem Project",
        )
    return ReadModel({
        "agreement_id": filters["agreement_id"].hex(),
        "work_item": {"work_item_id": item[0].hex(), "title": item[2],
                      "description": item[3], "status": item[4]},
        "work_logs": [{"work_log_id": row[0].hex(),
                       "contribution_input_id": row[2].hex() if row[2] else None,
                       "started_at": row[3], "ended_at": row[4],
                       "quantity": row[5], "unit": row[6],
                       "description": row[7], "status": row[8],
                       "contribution_description": row[9],
                       "contribution_status": row[10]} for row in logs],
    })


def _contract_agreement_summary(repo, actor, project_id, filters):
    agreement_id = filters["agreement_id"]
    row = repo.agreements.get_latest_version_summary(project_id, agreement_id)
    if row is None:
        raise CommandError("NOT_FOUND", "Agreement was not found")
    policy = repo.agreements.get_repayment_policy(row[3]) if row[3] else None
    rules = repo.agreements.list_contribution_rules(row[3]) if row[3] else ()
    version_snapshot = (
        _agreement_version(repo, project_id, agreement_id, row[3])
        if row[3] is not None and policy is not None else None
    )
    snapshot_hash = (
        _confirmation_parameterized_hash(repo, row[3], version_snapshot[2], version_snapshot[3]).hex()
        if version_snapshot is not None else None
    )
    return ReadModel({"agreement_id": row[0].hex(), "agreement_type": row[1],
                      "status": row[2], "current_version_id": row[3].hex() if row[3] else None,
                      "snapshot_hash": snapshot_hash,
                      "version_no": row[4], "version_status": row[5],
                      "valid_from": row[6], "valid_to": row[7],
                      "repayment_policy": ({"currency": policy[0], "principal": str(money(policy[1]))} if policy else None),
                      "contribution_rules": [{"rule_id": rule[0].hex(), "contribution_type_id": rule[1].hex(),
                          "method_version_id": rule[2].hex() if rule[2] else None,
                          "measurement_required": bool(rule[3]), "acceptance_required": bool(rule[4]),
                          "valuation_required": bool(rule[5]), "shared_result_allocation_required": bool(rule[6]),
                          "allocation_unit_or_currency": rule[7], "allocation_value_role": rule[8],
                          "full_allocation_required": bool(rule[9]), "rule_parameters": json.loads(rule[10]) if rule[10] else {}}
                          for rule in rules]})


def _contract_work_list(repo, actor, project_id, filters):
    party = repo.agreements.get_actor_party_query_access(
        project_id, filters["agreement_id"], actor.actor_user_id,
    )
    participant = repo.memberships.get_query_membership_facts(project_id, actor.actor_user_id)
    roles = {row[0] for row in repo.memberships.list_active_project_roles(
        participant[4], filters.get("_now", "9999-12-31T23:59:59.999999Z"),
    )} if participant is not None else set()
    if party is None and "REVIEWER" in roles:
        reviewer = repo.reviews.get_active_reviewer_participant(project_id, actor.actor_user_id)
        assignments = repo.reviews.list_active_contract_work_reviewer_assignments(
            project_id, filters["agreement_id"], reviewer[0], filters.get("_now", "9999-12-31T23:59:59.999999Z"),
        ) if reviewer is not None else ()
        return ReadModel({"agreement_id": filters["agreement_id"].hex(),
                          "review_materials": [{"contribution_input_id": row[0].hex(),
                                                "work_item_id": row[1].hex(),
                                                "description": row[2],
                                                "assignment_id": row[3].hex(),
                                                "work_log": {"started_at": row[4], "ended_at": row[5],
                                                             "quantity": row[6], "unit": row[7],
                                                             "description": row[8]}}
                                               for row in assignments]})
    participant_id = party[5] if party is not None and party[4] == "EXECUTOR" else None
    rows = repo.work.list_work_items(project_id, filters, participant_id=participant_id)
    if any(row[6] for row in rows):
        raise CommandError(
            "DOMAIN_INVARIANT",
            "WorkLog participant must belong to the WorkItem Project",
        )
    return ReadModel({"agreement_id": filters["agreement_id"].hex(),
                      "work_items": [{"work_item_id": row[0].hex(), "title": row[1],
                                      "description": row[2], "status": row[3],
                                      "work_log_count": row[4], "accepted_work_count": row[5]}
                                     for row in rows]})


def _contract_compensation_summary(repo, actor, project_id, filters):
    party = repo.agreements.get_actor_party_query_access(
        project_id, filters["agreement_id"], actor.actor_user_id,
    )
    participant_id = party[5] if party is not None and party[4] == "EXECUTOR" else None
    rows = repo.compensation.list_agreement_obligations(
        project_id, filters["agreement_id"], executor_participant_id=participant_id,
    )
    obligations = []
    totals = {}
    for row in rows:
        if row[5] != project_id or row[6] != row[4]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "CompensationObligation executor participant must belong to the same Project",
            )
        principal, paid = money(row[2]), money(row[3])
        obligations.append({"obligation_id": row[0].hex(), "currency": row[1],
                            "principal": str(principal), "paid": str(paid),
                            "outstanding": str(principal - paid)})
        current = totals.setdefault(row[1], [Decimal("0.00"), Decimal("0.00")])
        current[0] += principal
        current[1] += paid
    return ReadModel({
        "agreement_id": filters["agreement_id"].hex(),
        "obligations": obligations,
        "totals": [{"currency": currency, "principal": str(values[0]),
                    "paid": str(values[1]), "outstanding": str(values[0] - values[1])}
                   for currency, values in sorted(totals.items())],
    })


def _contract_settlement_list(repo, actor, project_id, filters):
    party = repo.agreements.get_actor_party_query_access(
        project_id, filters["agreement_id"], actor.actor_user_id,
    )
    participant_id = party[5] if party is not None and party[4] == "EXECUTOR" else None
    rows = repo.settlements.list_agreement_settlements(
        project_id, filters["agreement_id"], executor_participant_id=participant_id,
    )
    for row in rows:
        if row[7] != project_id or row[8] != row[6]:
            raise CommandError(
                "DOMAIN_INVARIANT",
                "Settlement obligation executor participant must belong to the same Project",
            )
    return ReadModel({
        "agreement_id": filters["agreement_id"].hex(),
        "settlements": [{"settlement_id": row[0].hex(), "currency": row[1],
                         "amount": str(money(row[2])), "status": row[3],
                         "founder_confirmed": bool(row[4]),
                         "executor_confirmed": bool(row[5])} for row in rows],
    })


def build_contract_lifecycle_application(
    *, unit_of_work_factory, read_only_session_factory, authorization_resolver,
    lock_backend_factory, audit_event_id_factory, id_factory, clock,
):
    """Compose the complete Agreement, Compensation and Settlement application."""
    def parent_visible(context, input_id):
        return context.repositories.contribution_inputs.get_input_in_project(
            context.project_id, input_id,
        ) is not None

    verify = VerifyContractWork(CreateVerificationRecord(
        id_factory=id_factory, clock=clock, parent_visible=parent_visible,
    ), clock=clock)
    accept = AcceptContractWork(DecideAcceptance(
        id_factory=id_factory, clock=clock, parent_visible=parent_visible,
    ))
    recognize = RecognizeContractWork(RecognizeContribution(
        id_factory=id_factory, clock=clock,
    ))
    repository_bundle_factory = SQLiteDomainRepositoryBundleFactory()
    base = build_agreement_draft_application(
        repository_bundle_factory=repository_bundle_factory,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_event_id_factory=audit_event_id_factory,
        id_factory=id_factory, clock=clock,
    )
    commands = (
        CommandDefinition(AGREEMENT_CONFIRM, AGREEMENT_CONFIRM, _version_lock, ConfirmAgreementVersion(clock, id_factory=id_factory)),
        CommandDefinition(AGREEMENT_PROPOSE, AGREEMENT_EDIT_DRAFT, _version_lock, ProposeAgreementAmendmentVersion()),
        CommandDefinition(AGREEMENT_PUBLISH, AGREEMENT_PUBLISH, _version_lock, PublishAgreementVersion(id_factory=id_factory, clock=clock)),
        CommandDefinition("agreement.version.withdraw_draft", AGREEMENT_EDIT_DRAFT, _version_lock, WithdrawAgreementDraftVersion(clock)),
        CommandDefinition(REPAYMENT_POLICY_CONFIGURE, REPAYMENT_POLICY_CONFIGURE, _version_lock, ConfigureRepaymentPolicy(clock)),
        CommandDefinition(PROJECT_REPAYMENT_POLICY_CONFIGURE, REPAYMENT_POLICY_CONFIGURE, _project_lock, ConfigureProjectRepaymentPolicy(clock)),
        CommandDefinition(AGREEMENT_RULE_CREATE, AGREEMENT_RULE_CREATE, _version_lock, CreateAgreementContributionRule()),
        CommandDefinition(ALLOCATION_CREATE, ALLOCATION_MANAGE, _agreement_lock, CreateSharedResultAllocation(clock)),
        CommandDefinition(ALLOCATION_LINE_ADD, ALLOCATION_MANAGE, _agreement_lock, AddSharedResultAllocationLine()),
        CommandDefinition(ALLOCATION_CONFIRM, ALLOCATION_MANAGE, _agreement_lock, ConfirmSharedResultAllocation(clock)),
        CommandDefinition(ALLOCATION_WITHDRAW, ALLOCATION_MANAGE, _agreement_lock, WithdrawSharedResultAllocation()),
        CommandDefinition(WORK_ITEM_CREATE, WORK_ITEM_CREATE, _version_lock, CreateContractWorkItem(clock)),
        CommandDefinition(WORK_ITEM_COMPLETE, WORK_ITEM_COMPLETE, _agreement_lock, CompleteContractWorkItem(clock)),
        CommandDefinition(WORK_LOG_RECORD, WORK_LOG_RECORD, _agreement_lock, RecordContractWorkLog(clock)),
        CommandDefinition(WORK_VERIFY, WORK_VERIFY, _agreement_lock, verify),
        CommandDefinition(REVIEWER_ASSIGN, REVIEWER_ASSIGN, _agreement_lock, AssignContractWorkReviewer(id_factory,clock)),
        CommandDefinition(REVIEWER_REVOKE, REVIEWER_REVOKE, _agreement_lock, RevokeContractWorkReviewer(clock)),
        CommandDefinition(CONSULTANT_ASSIGN, CONSULTANT_ASSIGN, _agreement_lock, AssignContractWorkConsultant(id_factory,clock)),
        CommandDefinition(CONSULTANT_REVOKE, CONSULTANT_REVOKE, _agreement_lock, RevokeContractWorkConsultant(clock)),
        CommandDefinition(WORK_ACCEPT, WORK_ACCEPT, _agreement_lock, accept),
        CommandDefinition(WORK_RECOGNIZE, WORK_RECOGNIZE, _agreement_lock, recognize),
        CommandDefinition(OBLIGATION_CREATE, OBLIGATION_CREATE, _version_lock, CreateCompensationObligation(clock)),
        CommandDefinition(INCOME_RECORD, INCOME_RECORD, _project_lock, RecordProjectIncome(clock)),
        CommandDefinition(REPAYMENT_ALLOCATE, REPAYMENT_ALLOCATE, _agreement_lock, AllocateRepaymentAndCreateSettlement()),
        CommandDefinition(SETTLEMENT_CONFIRM, SETTLEMENT_CONFIRM, _agreement_lock, ConfirmContractSettlement(clock)),
        CommandDefinition(SETTLEMENT_CANCEL, SETTLEMENT_CONFIRM, _agreement_lock, CancelContractSettlement(clock)),
        CommandDefinition(AGREEMENT_CLOSE, AGREEMENT_CLOSE, _agreement_lock, CloseContractAgreement()),
        CommandDefinition(ONBOARDING_CASE_CREATE, AGREEMENT_CREATE, _project_lock, CreateOnboardingCase(id_factory=id_factory, clock=clock)),
        CommandDefinition(ONBOARDING_CANDIDATE_LINK, AGREEMENT_EDIT_DRAFT, _project_lock, LinkCandidateUser(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_AGREEMENT_LINK, AGREEMENT_EDIT_DRAFT, _agreement_lock, LinkOnboardingAgreement(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_VERSION_SUBMIT, AGREEMENT_EDIT_DRAFT, _agreement_lock, SubmitOnboardingVersion(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_ACTIVATE, AGREEMENT_PUBLISH, _agreement_lock, ActivateOnboardingCase(id_factory=id_factory, clock=clock)),
        CommandDefinition(ONBOARDING_WITHDRAW, AGREEMENT_EDIT_DRAFT, _agreement_lock, WithdrawOnboardingCase(clock=clock, id_factory=id_factory)),
        CommandDefinition("onboarding.case.expire", AGREEMENT_EDIT_DRAFT, _agreement_lock, ExpireOnboardingCase(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_REJECT, AGREEMENT_EDIT_DRAFT, _agreement_lock, RejectOnboardingCase(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_CANCEL, AGREEMENT_EDIT_DRAFT, _agreement_lock, CancelOnboardingCase(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_TERMINATION_REQUEST, AGREEMENT_CONFIRM, _agreement_lock, RequestAgreementTermination(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_TERMINATION_CONFIRM, AGREEMENT_CONFIRM, _agreement_lock, ConfirmAgreementTermination(clock=clock, id_factory=id_factory)),
        CommandDefinition(ONBOARDING_CLOSEOUT, AGREEMENT_CLOSE, _agreement_lock, CloseoutOnboardingCase(clock=clock, id_factory=id_factory)),
    )

    def audit_writer(context, result):
        if isinstance(result, AgreementMutation):
            from .agreement_draft_application import _write_audit as write_agreement_audit
            return write_agreement_audit(
                context, result, repository_bundle_factory=repository_bundle_factory,
                audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, ReviewRecordCreated):
            return write_review_record_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, ContributionRecognized):
            return write_recognition_audit(
                context, result, audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        if isinstance(result, ContractMutation):
            mutation = AgreementMutation(
                result.action_code, result.object_type, result.object_id, result.agreement_id,
            )
            return _write_audit(
                context, mutation, repository_bundle_factory=repository_bundle_factory,
                audit_event_id_factory=audit_event_id_factory, clock=clock,
            )
        raise CommandError("INTERNAL_ERROR", "no audit writer for contract command result")

    query_definitions = (
        QueryDefinition(
            "contract.agreement.summary",
            lambda actor, project_id, filters: _contract_query_access(
                read_only_session_factory, actor, project_id, filters, "contract.agreement.summary", clock()
            ),
            _contract_agreement_summary,
        ),
        QueryDefinition(
            "contract.work.list",
            lambda actor, project_id, filters: _contract_query_access(
                read_only_session_factory, actor, project_id, filters, "contract.work.list", clock()
            ),
            lambda repo, actor, project_id, filters: _contract_work_list(
                repo, actor, project_id, {**filters, "_now": clock()},
            ),
        ),
        QueryDefinition(
            "contract.work.consult",
            lambda actor, project_id, filters: _consultant_query_access(
                read_only_session_factory, actor, project_id, filters, clock(),
            ),
            _contract_work_consult,
        ),
        QueryDefinition(
            "contract.compensation.summary",
            lambda actor, project_id, filters: _contract_query_access(
                read_only_session_factory, actor, project_id, filters, "contract.compensation.summary", clock()
            ),
            _contract_compensation_summary,
        ),
        QueryDefinition(
            "contract.settlements.list",
            lambda actor, project_id, filters: _contract_query_access(
                read_only_session_factory, actor, project_id, filters, "contract.settlements.list", clock()
            ),
            _contract_settlement_list,
        ),
    )
    return build_application(
        command_definitions=tuple(base.command_registry.definitions.values()) + commands,
        query_definitions=query_definitions,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=_ContractLifecycleReadRepositoryBundleFactory(),
    )


# Backward-compatible name retained for existing CI/reference fixtures.
build_contract_lifecycle_ci_application = build_contract_lifecycle_application
