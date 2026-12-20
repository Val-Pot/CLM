"""Unified CI contract lifecycle commands over the shared CLM Command Layer.

This is a CI/reference composition. Trusted actor identity is resolved by the
Command Layer; party roles are derived from AgreementParty, never accepted
from transport. The SQLite extension remains non-canonical.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
import json

from .agreement_draft_application import (
    AgreementMutation, AGREEMENT_CREATE, AGREEMENT_EDIT_DRAFT,
    build_agreement_draft_ci_application, _write_audit,
)
from .application import build_ci_application
from .contract_economics import CompensationObligation, EconomicRuleError, money, require_agreement_closure
from .core import CommandDefinition, CommandError, LockPlan
from .query import QueryAccessFacts, QueryDefinition, ReadModel
from .sqlite_contract_economics import SQLiteContractEconomicsRepository
from .contribution_review import CreateVerificationRecord, DecideAcceptance, ReviewRecordCreated, write_review_record_audit
from .contribution_recognition import RecognizeContribution, ContributionRecognized, write_recognition_audit
from .sqlite_domain_repositories import SQLiteDomainRepositoryBundleFactory


class _ContractLifecycleReadRepositoryBundleFactory:
    """Legacy contract query adapter, scoped to one read-only session."""

    class Bundle:
        def __init__(self, session):
            self._session = session

        def fetch_one(self, sql, parameters=()):
            return self._session.fetch_one(sql, parameters)

        def fetch_all(self, sql, parameters=()):
            return self._session.fetch_all(sql, parameters)

    def for_write(self, unit_of_work):
        return SQLiteDomainRepositoryBundleFactory().for_write(unit_of_work)

    def for_read(self, session):
        return self.Bundle(session)


AGREEMENT_CONFIRM = "agreement.version.confirm"
AGREEMENT_PUBLISH = "agreement.version.publish"
REPAYMENT_POLICY_CONFIGURE = "contract.repayment_policy.configure"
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
AGREEMENT_CLOSE = "agreement.close"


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


def _actor_party(uow, actor, project_id, agreement_id):
    rows = uow.execute(
        """SELECT ap.agreement_party_id,ap.party_role,pp.project_participant_id
           FROM agreement_parties ap
           JOIN project_participants pp
             ON pp.project_id=ap.project_id
            AND pp.project_participant_id=ap.project_participant_id
           WHERE ap.project_id=? AND ap.agreement_id=? AND pp.user_id=?
             AND pp.status='ACTIVE' AND pp.left_at IS NULL
           ORDER BY ap.party_role""",
        (project_id, agreement_id, actor.actor_user_id),
    ).fetchall()
    if len(rows) != 1:
        raise CommandError("FORBIDDEN", "actor must resolve to exactly one active AgreementParty")
    if rows[0][1] not in ("FOUNDER", "EXECUTOR"):
        raise CommandError("FORBIDDEN", "AgreementParty role is not permitted for this contract operation")
    return rows[0]


def _agreement_version(uow, project_id, agreement_id, version_id):
    row = uow.execute(
        """SELECT a.status,v.status,v.raw_text_hash,v.parameterized_text_hash
           FROM agreements a JOIN agreement_versions v ON v.agreement_id=a.agreement_id
           WHERE a.project_id=? AND a.agreement_id=? AND v.agreement_version_id=?""",
        (project_id, agreement_id, version_id),
    ).fetchone()
    if row is None:
        raise CommandError("NOT_FOUND", "AgreementVersion was not found in this Project")
    return row


class ConfirmAgreementVersion:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "agreement_version_id"}:
            raise CommandError("INVALID_REQUEST", "invalid agreement confirmation payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        version = _agreement_version(context.unit_of_work, context.project_id, agreement_id, version_id)
        if version[0] != "DRAFT" or version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "only a draft AgreementVersion can be confirmed")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        existing = context.unit_of_work.execute(
            """SELECT raw_text_hash,parameterized_text_hash FROM ci_agreement_version_confirmations
               WHERE agreement_version_id=? AND agreement_party_id=?""",
            (version_id, party[0]),
        ).fetchone()
        if existing is not None:
            if existing != (version[2], version[3]):
                raise CommandError("DOMAIN_INVARIANT", "existing confirmation is for a different version hash")
            return ContractMutation(AGREEMENT_CONFIRM, "AGREEMENT_VERSION", version_id, agreement_id)
        context.unit_of_work.execute(
            """INSERT INTO ci_agreement_version_confirmations
               (agreement_version_id,agreement_party_id,party_role,raw_text_hash,
                parameterized_text_hash,confirmed_by_user_id,confirmed_at)
               VALUES(?,?,?,?,?,?,?)""",
            (version_id, party[0], party[1], version[2], version[3],
             context.actor.actor_user_id, self.clock()),
        )
        return ContractMutation(AGREEMENT_CONFIRM, "AGREEMENT_VERSION", version_id, agreement_id)


class PublishAgreementVersion:
    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "agreement_version_id"}:
            raise CommandError("INVALID_REQUEST", "invalid agreement publication payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        version = _agreement_version(context.unit_of_work, context.project_id, agreement_id, version_id)
        if version[0] != "DRAFT" or version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "only the current draft AgreementVersion can be published")
        publisher = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if publisher[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may publish an AgreementVersion")
        policy = context.unit_of_work.execute(
            "SELECT 1 FROM ci_repayment_policies WHERE agreement_version_id=?", (version_id,)
        ).fetchone()
        if policy is None:
            raise CommandError("DOMAIN_INVARIANT", "published contract requires an immutable repayment policy")
        parties = context.unit_of_work.execute(
            "SELECT agreement_party_id,party_role FROM agreement_parties WHERE project_id=? AND agreement_id=?",
            (context.project_id, agreement_id),
        ).fetchall()
        roles = {row[1] for row in parties}
        if not {"FOUNDER", "EXECUTOR"}.issubset(roles):
            raise CommandError("DOMAIN_INVARIANT", "publication requires Founder and Executor parties")
        confirmations = context.unit_of_work.execute(
            """SELECT agreement_party_id,party_role,raw_text_hash,parameterized_text_hash
               FROM ci_agreement_version_confirmations WHERE agreement_version_id=?""",
            (version_id,),
        ).fetchall()
        confirmed = {row[0]: row for row in confirmations}
        if len(confirmed) != len(parties):
            raise CommandError("DOMAIN_INVARIANT", "every AgreementParty must confirm the exact version")
        for party_id, role in parties:
            row = confirmed.get(party_id)
            if row is None or row[1] != role or row[2] != version[2] or row[3] != version[3]:
                raise CommandError("DOMAIN_INVARIANT", "AgreementVersion confirmations do not match the current version")
        context.unit_of_work.execute(
            "UPDATE agreement_versions SET status='PUBLISHED' WHERE agreement_version_id=? AND status='DRAFT'",
            (version_id,),
        )
        context.unit_of_work.execute(
            "UPDATE agreements SET status='ACTIVE' WHERE agreement_id=? AND project_id=? AND status='DRAFT'",
            (agreement_id, context.project_id),
        )
        return ContractMutation(AGREEMENT_PUBLISH, "AGREEMENT_VERSION", version_id, agreement_id)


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
        version = _agreement_version(context.unit_of_work, context.project_id, agreement_id, version_id)
        if version[0] != "DRAFT" or version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "contribution rules can only be added to a draft AgreementVersion")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may configure contribution rules")
        contribution_type = context.unit_of_work.execute(
            "SELECT 1 FROM contribution_types WHERE contribution_type_id=? AND status='ACTIVE'",
            (contribution_type_id,),
        ).fetchone()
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
        context.unit_of_work.execute(
            """INSERT INTO agreement_contribution_rules
               (agreement_contribution_rule_id,agreement_version_id,contribution_type_id,
                method_version_id,measurement_required,acceptance_required,valuation_required,
                shared_result_allocation_required,allocation_unit_or_currency,
                allocation_value_role,full_allocation_required,rule_parameters)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (rule_id, version_id, contribution_type_id, method_version_id,
             int(payload["measurement_required"]), int(payload["acceptance_required"]),
             int(payload["valuation_required"]), int(payload["shared_result_allocation_required"]),
             allocation_unit, allocation_role, int(payload["full_allocation_required"]), encoded),
        )
        return ContractMutation(AGREEMENT_RULE_CREATE, "AGREEMENT_CONTRIBUTION_RULE", rule_id, agreement_id)


class ConfigureRepaymentPolicy:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        required = {"agreement_id", "agreement_version_id", "currency", "principal", "allocation_rate"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid repayment policy payload")
        agreement_id = _id(payload, "agreement_id")
        version_id = _id(payload, "agreement_version_id")
        version = _agreement_version(context.unit_of_work, context.project_id, agreement_id, version_id)
        if version[0] != "DRAFT" or version[1] != "DRAFT":
            raise CommandError("DOMAIN_INVARIANT", "repayment policy can only be configured on a draft AgreementVersion")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may configure repayment economics")
        currency = _text(payload["currency"], "currency", 3)
        if len(currency) != 3 or not currency.isascii() or not currency.isupper():
            raise CommandError("INVALID_REQUEST", "currency must be a three-letter uppercase code")
        principal = _amount(payload["principal"], "principal")
        rate = _amount(payload["allocation_rate"], "allocation_rate")
        if principal <= 0 or rate < 0 or rate > 1:
            raise CommandError("DOMAIN_INVARIANT", "principal must be positive and allocation rate between zero and one")
        context.unit_of_work.execute(
            """INSERT INTO ci_repayment_policies
               (agreement_version_id,currency,principal,allocation_rate,configured_by_user_id,configured_at)
               VALUES(?,?,?,?,?,?)""",
            (version_id, currency, str(principal), str(rate), context.actor.actor_user_id, self.clock()),
        )
        return ContractMutation(REPAYMENT_POLICY_CONFIGURE, "REPAYMENT_POLICY", version_id, agreement_id)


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
        version = _agreement_version(context.unit_of_work, context.project_id, agreement_id, version_id)
        if version[0] != "ACTIVE" or version[1] != "PUBLISHED":
            raise CommandError("DOMAIN_INVARIANT", "WorkItem requires a published AgreementVersion")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may create contract WorkItems")
        title = _text(payload["title"], "title")
        description = payload["description"]
        if description is not None and not isinstance(description, str):
            raise CommandError("INVALID_REQUEST", "description must be text or null")
        context.unit_of_work.execute(
            """INSERT INTO work_items
               (work_item_id,project_id,title,description,status,created_at,created_by_user_id)
               VALUES(?,?,?,?,'OPEN',?,?)""",
            (work_id, context.project_id, title, description, self.clock(), context.actor.actor_user_id),
        )
        context.unit_of_work.execute(
            "INSERT INTO ci_work_item_agreements(work_item_id,agreement_version_id) VALUES(?,?)",
            (work_id, version_id),
        )
        return ContractMutation(WORK_ITEM_CREATE, "WORK_ITEM", work_id, agreement_id)


class CompleteContractWorkItem:
    def __call__(self, context, payload):
        required = {"agreement_id", "work_item_id"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid WorkItem completion payload")
        agreement_id = _id(payload, "agreement_id")
        work_item_id = _id(payload, "work_item_id")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may complete a contract WorkItem")
        row = context.unit_of_work.execute(
            """SELECT wi.status FROM work_items wi
               JOIN ci_work_item_agreements cia ON cia.work_item_id=wi.work_item_id
               JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
               WHERE wi.project_id=? AND wi.work_item_id=? AND av.agreement_id=?
                 AND av.status='PUBLISHED'""",
            (context.project_id, work_item_id, agreement_id),
        ).fetchone()
        if row is None or row[0] not in ("OPEN", "IN_PROGRESS"):
            raise CommandError("DOMAIN_INVARIANT", "WorkItem is not open under this published Agreement")
        counts = context.unit_of_work.execute(
            """SELECT COUNT(*),
                      SUM(CASE WHEN ci.status<>'ACCEPTED' THEN 1 ELSE 0 END)
               FROM work_logs wl
               JOIN contribution_inputs ci ON ci.contribution_input_id=wl.contribution_input_id
               WHERE wl.project_id=? AND wl.work_item_id=?""",
            (context.project_id, work_item_id),
        ).fetchone()
        if counts[0] == 0 or counts[1] != 0:
            raise CommandError("DOMAIN_INVARIANT", "WorkItem requires at least one WorkLog and all logged work accepted")
        context.unit_of_work.execute(
            "UPDATE work_items SET status='COMPLETED' WHERE work_item_id=? AND project_id=?",
            (work_item_id, context.project_id),
        )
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
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "EXECUTOR":
            raise CommandError("FORBIDDEN", "only the Executor party may record contract work")
        mapping = context.unit_of_work.execute(
            """SELECT wi.status,cia.agreement_version_id
               FROM work_items wi JOIN ci_work_item_agreements cia ON cia.work_item_id=wi.work_item_id
               JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
               WHERE wi.project_id=? AND wi.work_item_id=? AND av.agreement_id=? AND av.status='PUBLISHED'""",
            (context.project_id, work_id, agreement_id),
        ).fetchone()
        if mapping is None or mapping[0] not in ("OPEN", "IN_PROGRESS"):
            raise CommandError("DOMAIN_INVARIANT", "WorkItem is not active under the published Agreement")
        contribution = context.unit_of_work.execute(
            """SELECT project_participant_id,status,contribution_type_id,agreement_contribution_rule_id
               FROM contribution_inputs WHERE project_id=? AND contribution_input_id=?""",
            (context.project_id, input_id),
        ).fetchone()
        if contribution is None or contribution[0] != party[2]:
            raise CommandError("FORBIDDEN", "WorkLog contribution input must belong to the Executor")
        if contribution[1] not in ("SUBMITTED", "IN_REVIEW", "ACCEPTED"):
            raise CommandError("DOMAIN_INVARIANT", "ContributionInput is not in a loggable state")
        rule = context.unit_of_work.execute(
            """SELECT agreement_contribution_rule_id FROM agreement_contribution_rules
               WHERE agreement_version_id=? AND contribution_type_id=?""",
            (mapping[1], contribution[2]),
        ).fetchone()
        if rule is None:
            raise CommandError("DOMAIN_INVARIANT", "published AgreementVersion has no matching ContributionType rule")
        if contribution[3] is not None and contribution[3] != rule[0]:
            raise CommandError("DOMAIN_INVARIANT", "ContributionInput is already governed by a different Agreement rule")
        if contribution[3] is None:
            context.unit_of_work.execute(
                "UPDATE contribution_inputs SET agreement_contribution_rule_id=? WHERE contribution_input_id=?",
                (rule[0], input_id),
            )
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
        context.unit_of_work.execute(
            """INSERT INTO work_logs
               (work_log_id,project_id,work_item_id,project_participant_id,contribution_input_id,
                created_by_user_id,started_at,ended_at,quantity,unit,description,created_at,status)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?, 'ACTIVE')""",
            (log_id, context.project_id, work_id, party[2], input_id, context.actor.actor_user_id,
             started, ended, str(quantity) if quantity is not None else None, unit, desc, self.clock()),
        )
        context.unit_of_work.execute(
            "UPDATE work_items SET status='IN_PROGRESS' WHERE work_item_id=? AND project_id=? AND status='OPEN'",
            (work_id, context.project_id),
        )
        return ContractMutation(WORK_LOG_RECORD, "WORK_LOG", log_id, agreement_id)


class VerifyContractWork:
    def __init__(self, review_handler):
        self.review_handler = review_handler

    def __call__(self, context, payload):
        required = {"agreement_id", "contribution_input_id", "comment"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid contract work verification payload")
        agreement_id = _id(payload, "agreement_id")
        input_id = _id(payload, "contribution_input_id")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may verify contract work")
        logged = context.unit_of_work.execute(
            """SELECT 1 FROM work_logs wl JOIN ci_work_item_agreements cia
                 ON cia.work_item_id=wl.work_item_id
               JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
               WHERE wl.project_id=? AND wl.contribution_input_id=?
                 AND av.agreement_id=? AND av.status='PUBLISHED' LIMIT 1""",
            (context.project_id, input_id, agreement_id),
        ).fetchone()
        if logged is None:
            raise CommandError("DOMAIN_INVARIANT", "work must be logged under this Agreement before verification")
        return self.review_handler(context, {
            "contribution_input_id": input_id, "result": "VERIFIED",
            "comment": payload["comment"], "supersedes_record_id": None,
        })


class AcceptContractWork:
    def __init__(self, review_handler):
        self.review_handler = review_handler

    def __call__(self, context, payload):
        required = {"agreement_id", "contribution_input_id", "comment"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid contract work acceptance payload")
        agreement_id = _id(payload, "agreement_id")
        input_id = _id(payload, "contribution_input_id")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may accept contract work")
        verified = context.unit_of_work.execute(
            """SELECT result FROM verification_records
               WHERE contribution_input_id=? AND record_status='CURRENT'""", (input_id,)
        ).fetchone()
        if verified is None or verified[0] != "VERIFIED":
            raise CommandError("DOMAIN_INVARIANT", "positive current Verification is required before Acceptance")
        result = self.review_handler(context, {
            "contribution_input_id": input_id, "decision": "ACCEPTED",
            "comment": payload["comment"], "supersedes_record_id": None, "parameters": {},
        })
        context.unit_of_work.execute(
            "UPDATE contribution_inputs SET status='ACCEPTED' WHERE contribution_input_id=?",
            (input_id,),
        )
        return result


class RecognizeContractWork:
    def __init__(self, recognition_handler):
        self.recognition_handler = recognition_handler

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "sources"}:
            raise CommandError("INVALID_REQUEST", "invalid contract work recognition payload")
        agreement_id = _id(payload, "agreement_id")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may recognize contract work")
        sources = payload["sources"]
        if not isinstance(sources, list) or not sources:
            raise CommandError("INVALID_REQUEST", "sources must be a non-empty list")
        for source in sources:
            if not isinstance(source, Mapping) or not isinstance(source.get("contribution_input_id"), bytes):
                raise CommandError("INVALID_REQUEST", "each recognition source needs a ContributionInput ID")
            row = context.unit_of_work.execute(
                """SELECT ci.project_participant_id,av.agreement_id,av.status
                   FROM contribution_inputs ci
                   JOIN agreement_contribution_rules r
                     ON r.agreement_contribution_rule_id=ci.agreement_contribution_rule_id
                   JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
                   WHERE ci.project_id=? AND ci.contribution_input_id=?""",
                (context.project_id, source["contribution_input_id"]),
            ).fetchone()
            if row is None or row[1] != agreement_id or row[2] != "PUBLISHED":
                raise CommandError("DOMAIN_INVARIANT", "recognition source must be governed by this published Agreement")
            executor = context.unit_of_work.execute(
                """SELECT 1 FROM agreement_parties
                   WHERE project_id=? AND agreement_id=? AND project_participant_id=? AND party_role='EXECUTOR'""",
                (context.project_id, agreement_id, row[0]),
            ).fetchone()
            if executor is None:
                raise CommandError("DOMAIN_INVARIANT", "recognition source must belong to the Agreement Executor")
        return self.recognition_handler(context, {"sources": sources})




class CreateCompensationObligation:
    def __init__(self):
        pass

    def __call__(self, context, payload):
        required = {"agreement_id", "agreement_version_id", "obligation_id",
                    "executor_participant_id", "source_contribution_input_ids"}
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
        version = _agreement_version(context.unit_of_work, context.project_id, agreement_id, version_id)
        if version[0] != "ACTIVE" or version[1] != "PUBLISHED":
            raise CommandError("DOMAIN_INVARIANT", "obligation requires a published AgreementVersion")
        policy = context.unit_of_work.execute(
            "SELECT currency,principal FROM ci_repayment_policies WHERE agreement_version_id=?",
            (version_id,),
        ).fetchone()
        if policy is None:
            raise CommandError("DOMAIN_INVARIANT", "published AgreementVersion has no repayment policy")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may create the obligation")
        executor_party = context.unit_of_work.execute(
            """SELECT 1 FROM agreement_parties
               WHERE project_id=? AND agreement_id=? AND project_participant_id=? AND party_role='EXECUTOR'""",
            (context.project_id, agreement_id, executor_id),
        ).fetchone()
        if executor_party is None:
            raise CommandError("DOMAIN_INVARIANT", "obligation executor must be an Agreement Executor")
        for input_id in source_ids:
            row = context.unit_of_work.execute(
                """SELECT ci.project_participant_id,ci.status,
                          (SELECT COUNT(*) FROM acceptances a
                           WHERE a.contribution_input_id=ci.contribution_input_id
                             AND a.record_status='CURRENT' AND a.decision='ACCEPTED'),
                          (SELECT COUNT(*) FROM work_logs wl JOIN ci_work_item_agreements cia
                             ON cia.work_item_id=wl.work_item_id
                           WHERE wl.project_id=ci.project_id
                             AND wl.contribution_input_id=ci.contribution_input_id
                             AND cia.agreement_version_id=?)
                   FROM contribution_inputs ci
                   WHERE ci.project_id=? AND ci.contribution_input_id=?""",
                (version_id, context.project_id, input_id),
            ).fetchone()
            recognized = context.unit_of_work.execute(
                """SELECT 1 FROM contribution_sources cs
                   JOIN contributions c ON c.contribution_id=cs.contribution_id
                   WHERE cs.contribution_input_id=? AND c.project_id=? AND c.status='ACTIVE'
                   LIMIT 1""", (input_id, context.project_id),
            ).fetchone()
            if (row is None or row[0] != executor_id or row[1] != "ACCEPTED"
                    or row[2] != 1 or row[3] < 1 or recognized is None):
                raise CommandError("DOMAIN_INVARIANT", "every obligation source must be verified, accepted, recognized Executor work logged under this AgreementVersion")
        adapter = SQLiteContractEconomicsRepository(context.unit_of_work)
        adapter.create_obligation(
            obligation_id=obligation_id, project_id=context.project_id,
            agreement_version_id=version_id, executor_participant_id=executor_id,
            currency=policy[0], principal=money(policy[1]),
        )
        for input_id in source_ids:
            context.unit_of_work.execute(
                "INSERT INTO ci_obligation_sources(obligation_id,contribution_input_id) VALUES(?,?)",
                (obligation_id, input_id),
            )
        return ContractMutation(OBLIGATION_CREATE, "COMPENSATION_OBLIGATION", obligation_id, agreement_id)


class RecordProjectIncome:
    def __init__(self):
        pass

    def __call__(self, context, payload):
        required = {"income_event_id", "currency", "income_amount", "eligible_expenses", "occurred_at", "source_reference"}
        if not isinstance(payload, Mapping) or set(payload) != required:
            raise CommandError("INVALID_REQUEST", "invalid ProjectIncomeEvent payload")
        event_id = _id(payload, "income_event_id")
        adapter = SQLiteContractEconomicsRepository(context.unit_of_work)
        adapter.record_income_event(
            event_id=event_id, project_id=context.project_id,
            currency=_text(payload["currency"], "currency", 3),
            income_amount=_amount(payload["income_amount"], "income_amount"),
            eligible_expenses=_amount(payload["eligible_expenses"], "eligible_expenses"),
            occurred_at=_text(payload["occurred_at"], "occurred_at", 27),
            source_reference=_text(payload["source_reference"], "source_reference"),
            actor_user_id=context.actor.actor_user_id,
        )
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
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may allocate project income")
        obligation = context.unit_of_work.execute(
            """SELECT agreement_version_id,currency FROM ci_compensation_obligations
               WHERE obligation_id=? AND project_id=?""",
            (obligation_id, context.project_id),
        ).fetchone()
        if obligation is None:
            raise CommandError("NOT_FOUND", "CompensationObligation was not found")
        version = context.unit_of_work.execute(
            "SELECT agreement_id,status FROM agreement_versions WHERE agreement_version_id=?",
            (obligation[0],),
        ).fetchone()
        if version is None or version[0] != agreement_id or version[1] != "PUBLISHED":
            raise CommandError("DOMAIN_INVARIANT", "obligation is not attached to this published Agreement")
        policy = context.unit_of_work.execute(
            "SELECT currency,allocation_rate FROM ci_repayment_policies WHERE agreement_version_id=?",
            (obligation[0],),
        ).fetchone()
        if policy is None or policy[0] != obligation[1]:
            raise CommandError("DOMAIN_INVARIANT", "repayment policy is missing or inconsistent")
        event = context.unit_of_work.execute(
            "SELECT currency FROM ci_project_income_events WHERE income_event_id=? AND project_id=?",
            (event_id, context.project_id),
        ).fetchone()
        if event is None or event[0] != policy[0]:
            raise CommandError("DOMAIN_INVARIANT", "income and obligation currencies must match")
        adapter = SQLiteContractEconomicsRepository(context.unit_of_work)
        allocation = adapter.allocate_income_event(
            allocation_id=allocation_id, event_id=event_id,
            obligation_id=obligation_id, rate=money(policy[1]),
        )
        adapter.create_settlement(settlement_id=settlement_id, allocation_id=allocation_id)
        return ContractMutation(REPAYMENT_ALLOCATE, "SETTLEMENT", settlement_id, agreement_id)


class ConfirmContractSettlement:
    def __init__(self, clock):
        self.clock = clock

    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id", "settlement_id"}:
            raise CommandError("INVALID_REQUEST", "invalid Settlement confirmation payload")
        agreement_id = _id(payload, "agreement_id")
        settlement_id = _id(payload, "settlement_id")
        row = context.unit_of_work.execute(
            """SELECT o.agreement_version_id
               FROM ci_settlements s JOIN ci_compensation_obligations o ON o.obligation_id=s.obligation_id
               WHERE s.settlement_id=? AND o.project_id=?""",
            (settlement_id, context.project_id),
        ).fetchone()
        if row is None:
            raise CommandError("NOT_FOUND", "Settlement was not found in this Project")
        version = context.unit_of_work.execute(
            "SELECT agreement_id FROM agreement_versions WHERE agreement_version_id=?",
            (row[0],),
        ).fetchone()
        if version is None or version[0] != agreement_id:
            raise CommandError("DOMAIN_INVARIANT", "Settlement does not belong to this Agreement")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        adapter = SQLiteContractEconomicsRepository(context.unit_of_work)
        adapter.confirm_settlement(
            settlement_id=settlement_id, party_role=party[1],
            actor_user_id=context.actor.actor_user_id,
            confirmed_at=self.clock(),
        )
        return ContractMutation(SETTLEMENT_CONFIRM, "SETTLEMENT", settlement_id, agreement_id)


class CloseContractAgreement:
    def __call__(self, context, payload):
        if not isinstance(payload, Mapping) or set(payload) != {"agreement_id"}:
            raise CommandError("INVALID_REQUEST", "invalid Agreement closure payload")
        agreement_id = _id(payload, "agreement_id")
        party = _actor_party(context.unit_of_work, context.actor, context.project_id, agreement_id)
        if party[1] != "FOUNDER":
            raise CommandError("FORBIDDEN", "only the Founder party may close the Agreement")
        agreement = context.unit_of_work.execute(
            "SELECT status FROM agreements WHERE agreement_id=? AND project_id=?",
            (agreement_id, context.project_id),
        ).fetchone()
        if agreement is None:
            raise CommandError("NOT_FOUND", "Agreement was not found")
        if agreement[0] != "ACTIVE":
            raise CommandError("DOMAIN_INVARIANT", "only an active Agreement can be closed")
        obligations = context.unit_of_work.execute(
            """SELECT o.obligation_id,o.agreement_version_id,o.project_id,
                      o.executor_participant_id,o.currency,o.principal,o.paid
               FROM ci_compensation_obligations o
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               WHERE o.project_id=? AND v.agreement_id=?""",
            (context.project_id, agreement_id),
        ).fetchall()
        if not obligations:
            raise CommandError("DOMAIN_INVARIANT", "Agreement has no recognized compensation obligation")
        unresolved_work = context.unit_of_work.execute(
            """SELECT COUNT(*) FROM work_items wi
               JOIN ci_work_item_agreements cia ON cia.work_item_id=wi.work_item_id
               JOIN agreement_versions v ON v.agreement_version_id=cia.agreement_version_id
               WHERE wi.project_id=? AND v.agreement_id=?
                 AND wi.status NOT IN ('COMPLETED','CANCELLED')""",
            (context.project_id, agreement_id),
        ).fetchone()[0]
        pending_settlements = context.unit_of_work.execute(
            """SELECT COUNT(*) FROM ci_settlements s
               JOIN ci_compensation_obligations o ON o.obligation_id=s.obligation_id
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               WHERE o.project_id=? AND v.agreement_id=? AND s.status<>'PAID'""",
            (context.project_id, agreement_id),
        ).fetchone()[0]
        unresolved_allocations = context.unit_of_work.execute(
            """SELECT COUNT(*) FROM ci_repayment_allocations a
               JOIN ci_compensation_obligations o ON o.obligation_id=a.obligation_id
               JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
               LEFT JOIN ci_settlements s ON s.allocation_id=a.allocation_id
               WHERE o.project_id=? AND v.agreement_id=?
                 AND (s.settlement_id IS NULL OR s.status<>'PAID')""",
            (context.project_id, agreement_id),
        ).fetchone()[0]
        try:
            for row in obligations:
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
        context.unit_of_work.execute(
            "UPDATE agreements SET status='CLOSED' WHERE agreement_id=? AND project_id=? AND status='ACTIVE'",
            (agreement_id, context.project_id),
        )
        return ContractMutation(AGREEMENT_CLOSE, "AGREEMENT", agreement_id, agreement_id)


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


def _contract_query_access(read_only_session_factory, actor, project_id, filters):
    agreement_id = filters.get("agreement_id") if isinstance(filters, Mapping) else None
    if not isinstance(agreement_id, bytes) or len(agreement_id) != 16:
        return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
    with read_only_session_factory.open() as session:
        row = session.fetch_one(
            """SELECT u.status,pp.status,pp.user_id,pp.project_id,ap.party_role
               FROM agreement_parties ap
               JOIN project_participants pp ON pp.project_participant_id=ap.project_participant_id
               JOIN users u ON u.user_id=pp.user_id
               WHERE ap.project_id=? AND ap.agreement_id=? AND pp.user_id=?
                 AND pp.status='ACTIVE' AND pp.left_at IS NULL""",
            (project_id, agreement_id, actor.actor_user_id),
        )
    if row is None:
        return QueryAccessFacts(False, False, actor.actor_user_id, project_id, False)
    return QueryAccessFacts(
        row[0] == "ACTIVE", row[1] == "ACTIVE", row[2], row[3],
        row[4] in ("FOUNDER", "EXECUTOR"),
    )


def _contract_agreement_summary(repo, actor, project_id, filters):
    agreement_id = filters["agreement_id"]
    row = repo.fetch_one(
        """SELECT a.agreement_id,a.agreement_type,a.status,v.agreement_version_id,
                  v.version_no,v.status,v.valid_from,v.valid_to
           FROM agreements a LEFT JOIN agreement_versions v
             ON v.agreement_id=a.agreement_id
           WHERE a.project_id=? AND a.agreement_id=?
           ORDER BY v.version_no DESC LIMIT 1""",
        (project_id, agreement_id),
    )
    if row is None:
        raise CommandError("NOT_FOUND", "Agreement was not found")
    return ReadModel({"agreement_id": row[0].hex(), "agreement_type": row[1],
                      "status": row[2], "current_version_id": row[3].hex() if row[3] else None,
                      "version_no": row[4], "version_status": row[5],
                      "valid_from": row[6], "valid_to": row[7]})


def _contract_work_list(repo, actor, project_id, filters):
    rows = repo.fetch_all(
        """SELECT wi.work_item_id,wi.title,wi.description,wi.status,
                  COUNT(DISTINCT wl.work_log_id),
                  COUNT(DISTINCT CASE WHEN ci.status='ACCEPTED' THEN wl.contribution_input_id END)
           FROM work_items wi
           JOIN ci_work_item_agreements cia ON cia.work_item_id=wi.work_item_id
           JOIN agreement_versions av ON av.agreement_version_id=cia.agreement_version_id
           LEFT JOIN work_logs wl ON wl.work_item_id=wi.work_item_id
           LEFT JOIN contribution_inputs ci ON ci.contribution_input_id=wl.contribution_input_id
           WHERE wi.project_id=? AND av.agreement_id=?
           GROUP BY wi.work_item_id,wi.title,wi.description,wi.status
           ORDER BY wi.created_at,wi.work_item_id LIMIT 100""",
        (project_id, filters["agreement_id"]),
    )
    return ReadModel({"agreement_id": filters["agreement_id"].hex(),
                      "work_items": [{"work_item_id": row[0].hex(), "title": row[1],
                                      "description": row[2], "status": row[3],
                                      "work_log_count": row[4], "accepted_work_count": row[5]}
                                     for row in rows]})


def _contract_compensation_summary(repo, actor, project_id, filters):
    rows = repo.fetch_all(
        """SELECT o.obligation_id,o.currency,o.principal,o.paid
           FROM ci_compensation_obligations o
           JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
           WHERE o.project_id=? AND v.agreement_id=? ORDER BY o.obligation_id""",
        (project_id, filters["agreement_id"]),
    )
    obligations = []
    totals = {}
    for row in rows:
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
    rows = repo.fetch_all(
        """SELECT s.settlement_id,s.currency,s.amount,s.status,
                  EXISTS(SELECT 1 FROM ci_settlement_confirmations c
                         WHERE c.settlement_id=s.settlement_id AND c.party_role='FOUNDER'),
                  EXISTS(SELECT 1 FROM ci_settlement_confirmations c
                         WHERE c.settlement_id=s.settlement_id AND c.party_role='EXECUTOR')
           FROM ci_settlements s
           JOIN ci_compensation_obligations o ON o.obligation_id=s.obligation_id
           JOIN agreement_versions v ON v.agreement_version_id=o.agreement_version_id
           WHERE o.project_id=? AND v.agreement_id=?
           ORDER BY s.settlement_id LIMIT 200""",
        (project_id, filters["agreement_id"]),
    )
    return ReadModel({
        "agreement_id": filters["agreement_id"].hex(),
        "settlements": [{"settlement_id": row[0].hex(), "currency": row[1],
                         "amount": str(money(row[2])), "status": row[3],
                         "founder_confirmed": bool(row[4]),
                         "executor_confirmed": bool(row[5])} for row in rows],
    })


def build_contract_lifecycle_ci_application(
    *, unit_of_work_factory, read_only_session_factory, authorization_resolver,
    lock_backend_factory, audit_event_id_factory, id_factory, clock,
):
    """Compose draft, consent, publication, work acceptance and repayment commands."""
    def parent_visible(context, input_id):
        return context.unit_of_work.execute(
            "SELECT 1 FROM contribution_inputs WHERE project_id=? AND contribution_input_id=?",
            (context.project_id, input_id),
        ).fetchone() is not None

    verify = VerifyContractWork(CreateVerificationRecord(
        id_factory=id_factory, clock=clock, parent_visible=parent_visible,
    ))
    accept = AcceptContractWork(DecideAcceptance(
        id_factory=id_factory, clock=clock, parent_visible=parent_visible,
    ))
    recognize = RecognizeContractWork(RecognizeContribution(
        id_factory=id_factory, clock=clock,
    ))
    repository_bundle_factory = SQLiteDomainRepositoryBundleFactory()
    base = build_agreement_draft_ci_application(
        repository_bundle_factory=repository_bundle_factory,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_event_id_factory=audit_event_id_factory,
        id_factory=id_factory, clock=clock,
    )
    commands = (
        CommandDefinition(AGREEMENT_CONFIRM, AGREEMENT_CONFIRM, _version_lock, ConfirmAgreementVersion(clock)),
        CommandDefinition(AGREEMENT_PUBLISH, AGREEMENT_PUBLISH, _version_lock, PublishAgreementVersion()),
        CommandDefinition(REPAYMENT_POLICY_CONFIGURE, REPAYMENT_POLICY_CONFIGURE, _version_lock, ConfigureRepaymentPolicy(clock)),
        CommandDefinition(AGREEMENT_RULE_CREATE, AGREEMENT_RULE_CREATE, _version_lock, CreateAgreementContributionRule()),
        CommandDefinition(WORK_ITEM_CREATE, WORK_ITEM_CREATE, _version_lock, CreateContractWorkItem(clock)),
        CommandDefinition(WORK_ITEM_COMPLETE, WORK_ITEM_COMPLETE, _agreement_lock, CompleteContractWorkItem()),
        CommandDefinition(WORK_LOG_RECORD, WORK_LOG_RECORD, _agreement_lock, RecordContractWorkLog(clock)),
        CommandDefinition(WORK_VERIFY, WORK_VERIFY, _agreement_lock, verify),
        CommandDefinition(WORK_ACCEPT, WORK_ACCEPT, _agreement_lock, accept),
        CommandDefinition(WORK_RECOGNIZE, WORK_RECOGNIZE, _agreement_lock, recognize),
        CommandDefinition(OBLIGATION_CREATE, OBLIGATION_CREATE, _version_lock, CreateCompensationObligation()),
        CommandDefinition(INCOME_RECORD, INCOME_RECORD, _project_lock, RecordProjectIncome()),
        CommandDefinition(REPAYMENT_ALLOCATE, REPAYMENT_ALLOCATE, _agreement_lock, AllocateRepaymentAndCreateSettlement()),
        CommandDefinition(SETTLEMENT_CONFIRM, SETTLEMENT_CONFIRM, _agreement_lock, ConfirmContractSettlement(clock)),
        CommandDefinition(AGREEMENT_CLOSE, AGREEMENT_CLOSE, _agreement_lock, CloseContractAgreement()),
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
                read_only_session_factory, actor, project_id, filters
            ),
            _contract_agreement_summary,
        ),
        QueryDefinition(
            "contract.work.list",
            lambda actor, project_id, filters: _contract_query_access(
                read_only_session_factory, actor, project_id, filters
            ),
            _contract_work_list,
        ),
        QueryDefinition(
            "contract.compensation.summary",
            lambda actor, project_id, filters: _contract_query_access(
                read_only_session_factory, actor, project_id, filters
            ),
            _contract_compensation_summary,
        ),
        QueryDefinition(
            "contract.settlements.list",
            lambda actor, project_id, filters: _contract_query_access(
                read_only_session_factory, actor, project_id, filters
            ),
            _contract_settlement_list,
        ),
    )
    return build_ci_application(
        command_definitions=tuple(base.command_registry.definitions.values()) + commands,
        query_definitions=query_definitions,
        unit_of_work_factory=unit_of_work_factory,
        read_only_session_factory=read_only_session_factory,
        authorization_resolver=authorization_resolver,
        lock_backend_factory=lock_backend_factory,
        audit_writer=audit_writer,
        repository_bundle_factory=_ContractLifecycleReadRepositoryBundleFactory(),
    )
