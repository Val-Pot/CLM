"""CI-only Contribution recognition and valuation command references.

These handlers exercise the shared Command Layer against the SQLite reference.
Optional initial valuation and configured Ledger posting execute in the same
UnitOfWork as Contribution recognition; they are not production adapters.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from typing import Callable

try:
    from .core import CommandError, LockPlan, _is_pipeline_authorized_context
except ImportError:
    from core import CommandError, LockPlan, _is_pipeline_authorized_context


def _id(value, label):
    if not isinstance(value, bytes) or len(value) != 16:
        raise CommandError("INVALID_REQUEST", f"{label} must be a 16-byte identifier")
    return value


def _decimal(value, label, *, positive=False):
    if not isinstance(value, str):
        raise CommandError("INVALID_REQUEST", f"{label} must be a decimal string")
    try:
        number = Decimal(value)
    except (InvalidOperation, ValueError) as exc:
        raise CommandError("INVALID_REQUEST", f"{label} must be a valid decimal string") from exc
    if not number.is_finite() or (number <= 0 if positive else number < 0):
        raise CommandError("DOMAIN_INVARIANT", f"{label} must be {'positive' if positive else 'non-negative'}")
    return number


def _required_text(value, label, maximum=64):
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise CommandError("INVALID_REQUEST", f"{label} is required and must be at most {maximum} characters")
    return value.strip()


def _ensure_context(context):
    if not _is_pipeline_authorized_context(context):
        raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
    if context.delegation_id is not None:
        raise CommandError("FORBIDDEN", "delegated recognition and valuation are not supported")


def _allowed_payload(payload, allowed):
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "payload must be an object")
    extra = set(payload) - set(allowed)
    if extra:
        raise CommandError("INVALID_REQUEST", f"unsupported payload field: {sorted(extra)[0]}")


def recognition_lock_plan(payload, actor, project_id):
    """Resolve the complete CI lock set from the immutable command request."""
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "payload must be an object")
    resources = {"ContributionInput": [], "ContributionInputValue": [], "Contribution": []}
    if payload.get("operation", "recognize") == "withdraw":
        resources["Contribution"].append(_id(payload.get("contribution_id"), "contribution_id"))
    else:
        sources = payload.get("sources")
        if not isinstance(sources, list) or not sources:
            raise CommandError("INVALID_REQUEST", "at least one source is required")
        for source in sources:
            if not isinstance(source, Mapping):
                raise CommandError("INVALID_REQUEST", "each source must be an object")
            resources["ContributionInput"].append(_id(source.get("contribution_input_id"), "contribution_input_id"))
            if source.get("contribution_input_value_id") is not None:
                resources["ContributionInputValue"].append(_id(source["contribution_input_value_id"], "contribution_input_value_id"))
        if payload.get("supersedes_contribution_id") is not None:
            resources["Contribution"].append(_id(payload["supersedes_contribution_id"], "supersedes_contribution_id"))
    return LockPlan.build([project_id], resources)


def valuation_lock_plan(payload, actor, project_id):
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "payload must be an object")
    resources = {"Contribution": [], "ContributionValuation": []}
    operation = payload.get("operation", "create")
    if operation == "withdraw":
        resources["ContributionValuation"].append(_id(payload.get("contribution_valuation_id"), "contribution_valuation_id"))
    else:
        resources["Contribution"].append(_id(payload.get("contribution_id"), "contribution_id"))
        if payload.get("supersedes_valuation_id") is not None:
            resources["ContributionValuation"].append(_id(payload["supersedes_valuation_id"], "supersedes_valuation_id"))
    return LockPlan.build([project_id], resources)


@dataclass(frozen=True)
class ContributionRecognized:
    contribution_id: bytes
    project_id: bytes
    project_participant_id: bytes
    contribution_type_id: bytes
    source_count: int
    superseded_contribution_id: bytes | None = None
    initial_valuation_id: bytes | None = None


@dataclass(frozen=True)
class ContributionWithdrawn:
    contribution_id: bytes
    project_id: bytes
    reason: str


@dataclass(frozen=True)
class ValuationCreated:
    contribution_valuation_id: bytes
    contribution_id: bytes
    amount: str
    currency_or_unit: str
    valuation_basis: str
    superseded_valuation_id: bytes | None = None


@dataclass(frozen=True)
class ValuationWithdrawn:
    contribution_valuation_id: bytes
    contribution_id: bytes
    reason: str


class RecognizeContribution:
    """Create a Contribution and immutable source set after checking every source."""

    def __init__(self, *, id_factory: Callable[[], bytes], clock: Callable[[], str], posting_service=None):
        if not callable(id_factory) or not callable(clock):
            raise ValueError("id_factory and clock are required")
        self._id_factory, self._clock = id_factory, clock
        self._posting_service = posting_service

    def __call__(self, context, payload):
        _ensure_context(context)
        operation = payload.get("operation", "recognize") if isinstance(payload, Mapping) else None
        if operation == "withdraw":
            return self._withdraw(context, payload)
        _allowed_payload(payload, {"sources", "supersedes_contribution_id", "initial_valuation"})
        raw_initial_valuation = payload.get("initial_valuation")
        if raw_initial_valuation is not None:
            _allowed_payload(raw_initial_valuation, {
                "amount", "currency_or_unit", "valuation_basis", "agreement_version_id",
            })
        raw_sources = payload.get("sources")
        if not isinstance(raw_sources, list) or not raw_sources or len(raw_sources) > 100:
            raise CommandError("INVALID_REQUEST", "sources must contain between 1 and 100 entries")

        sources = []
        seen = set()
        for raw in raw_sources:
            _allowed_payload(raw, {
                "contribution_input_id", "contribution_input_value_id",
                "allocated_value", "unit", "source_role",
                "shared_result_allocation_line_id",
            })
            input_id = _id(raw.get("contribution_input_id"), "contribution_input_id")
            value_id = raw.get("contribution_input_value_id")
            line_id = raw.get("shared_result_allocation_line_id")
            if value_id is not None:
                _id(value_id, "contribution_input_value_id")
            if line_id is not None:
                _id(line_id, "shared_result_allocation_line_id")
            source_role = _required_text(raw.get("source_role"), "source_role")
            source_identity = (input_id, value_id, line_id, source_role)
            if source_identity in seen:
                raise CommandError("INVALID_REQUEST", "duplicate ContributionSource")
            seen.add(source_identity)
            if value_id is None:
                if raw.get("allocated_value") is not None or raw.get("unit") is not None or line_id is not None:
                    raise CommandError("DOMAIN_INVARIANT", "qualitative source cannot carry allocation fields")
                allocation = None
                unit = None
            else:
                allocation = _decimal(raw.get("allocated_value"), "allocated_value", positive=True)
                unit = _required_text(raw.get("unit"), "unit")
            sources.append((input_id, value_id, allocation, unit, source_role, line_id))

        uow = context.unit_of_work
        rows = []
        dimensions = set()
        for input_id, value_id, allocation, unit, source_role, line_id in sources:
            row = uow.execute(
                """SELECT i.project_id,i.project_participant_id,i.contribution_type_id,
                          COALESCE(i.agreement_contribution_rule_id,(
                            SELECT ra.agreement_contribution_rule_id
                            FROM contribution_input_rule_assignments ra
                            WHERE ra.project_id=i.project_id
                              AND ra.contribution_input_id=i.contribution_input_id
                              AND NOT EXISTS (
                                SELECT 1 FROM contribution_input_rule_assignments nx
                                WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                              )
                            LIMIT 1
                          )),i.status,
                          r.measurement_required,r.acceptance_required,r.shared_result_allocation_required,
                          r.agreement_version_id,a.project_id,r.allocation_unit_or_currency,
                          r.allocation_value_role,r.contribution_type_id
                   FROM contribution_inputs i
                   LEFT JOIN agreement_contribution_rules r
                     ON r.agreement_contribution_rule_id=COALESCE(i.agreement_contribution_rule_id,(
                            SELECT ra.agreement_contribution_rule_id
                            FROM contribution_input_rule_assignments ra
                            WHERE ra.project_id=i.project_id
                              AND ra.contribution_input_id=i.contribution_input_id
                              AND NOT EXISTS (
                                SELECT 1 FROM contribution_input_rule_assignments nx
                                WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                              )
                            LIMIT 1
                          ))
                   LEFT JOIN agreement_versions av ON av.agreement_version_id=r.agreement_version_id
                   LEFT JOIN agreements a ON a.agreement_id=av.agreement_id
                   WHERE i.contribution_input_id=?""",
                (input_id,),
            ).fetchone()
            if row is None or row[0] != context.project_id:
                raise CommandError("NOT_FOUND", "source ContributionInput was not found in this Project")
            if row[3] is None or row[5] is None or row[8] is None or row[9] is None:
                raise CommandError("DOMAIN_INVARIANT", "each source requires a valid Project-scoped AgreementContributionRule")
            if row[4] not in ("SUBMITTED", "IN_REVIEW", "VERIFIED", "ACCEPTED"):
                raise CommandError("DOMAIN_INVARIANT", "source ContributionInput is not eligible for recognition")
            if row[9] != context.project_id or row[12] != row[2]:
                raise CommandError("DOMAIN_INVARIANT", "source Agreement must belong to this Project and ContributionType")
            if rows and (row[1] != rows[0][0] or row[2] != rows[0][1]):
                raise CommandError("DOMAIN_INVARIANT", "all sources must share ProjectParticipant and ContributionType")
            if bool(row[7]) != (line_id is not None):
                raise CommandError("DOMAIN_INVARIANT", "source allocation line must match the Agreement rule")
            if row[5]:
                measurement = uow.execute(
                    """SELECT 1 FROM measurement_records
                       WHERE contribution_input_id=? AND project_id=? AND status='CURRENT' LIMIT 1""",
                    (input_id, context.project_id),
                ).fetchone()
                if measurement is None:
                    raise CommandError("DOMAIN_INVARIANT", "required current MeasurementRecord is missing")
            if row[6]:
                acceptance = uow.execute(
                    """SELECT decision FROM acceptances
                       WHERE contribution_input_id=? AND record_status='CURRENT'""",
                    (input_id,),
                ).fetchone()
                if acceptance is None or acceptance[0] != "ACCEPTED":
                    raise CommandError("DOMAIN_INVARIANT", "required positive current Acceptance is missing")

            value = None
            if value_id is not None:
                value = uow.execute(
                    """SELECT value,unit,currency_code,value_role
                       FROM contribution_input_values
                       WHERE contribution_input_id=? AND contribution_input_value_id=?""",
                    (input_id, value_id),
                ).fetchone()
                if value is None:
                    raise CommandError("DOMAIN_INVARIANT", "ContributionInputValue does not belong to its source Input")
                expected_unit = value[1] if value[1] is not None else value[2]
                if unit != expected_unit:
                    raise CommandError("DOMAIN_INVARIANT", "allocation unit/currency differs from source value")
                if line_id is not None and (row[10] != expected_unit or row[11] != value[3]):
                    raise CommandError("DOMAIN_INVARIANT", "source value dimension differs from the Agreement allocation rule")
                if allocation > Decimal(value[0]):
                    raise CommandError("DOMAIN_INVARIANT", "allocation exceeds source value")
                dimensions.add((value[3], expected_unit))

            line = None
            if line_id is not None:
                line = uow.execute(
                    """SELECT l.project_id,l.project_participant_id,l.contribution_input_id,
                              l.contribution_input_value_id,l.allocated_value,l.unit_or_currency,
                              a.status,a.agreement_contribution_rule_id
                       FROM shared_result_allocation_lines l
                       JOIN shared_result_allocations a ON a.shared_result_allocation_id=l.shared_result_allocation_id
                       WHERE l.shared_result_allocation_line_id=?""",
                    (line_id,),
                ).fetchone()
                if (line is None or line[0] != context.project_id or line[1] != row[1]
                        or line[2] != input_id or line[3] != value_id or line[6] != "CONFIRMED"
                        or line[7] != row[3] or line[5] != unit or allocation > Decimal(line[4])):
                    raise CommandError("DOMAIN_INVARIANT", "source does not match a confirmed shared-result allocation line")
            rows.append((row[1], row[2], row[3], row[8], input_id, value_id,
                         allocation, unit, source_role, line_id))

        if len(dimensions) > 1:
            raise CommandError("DOMAIN_INVARIANT", "a Contribution cannot aggregate different value roles or units")

        participant_id, contribution_type_id = rows[0][0], rows[0][1]
        supersedes_id = payload.get("supersedes_contribution_id")
        if supersedes_id is not None:
            _id(supersedes_id, "supersedes_contribution_id")
            previous = uow.execute(
                """SELECT project_id,project_participant_id,contribution_type_id,status
                   FROM contributions WHERE contribution_id=?""", (supersedes_id,)
            ).fetchone()
            if previous is None or previous != (context.project_id, participant_id, contribution_type_id, "ACTIVE"):
                raise CommandError("STATE_CONFLICT", "only the matching active Contribution can be superseded")
            if self._posting_service is not None:
                self._posting_service.reverse_for_supersession(
                    context, supersedes_id, "Contribution superseded by a successor",
                )
            uow.execute(
                "UPDATE contributions SET status='SUPERSEDED' WHERE contribution_id=? AND status='ACTIVE'",
                (supersedes_id,),
            )
            if uow.execute("SELECT changes()").fetchone()[0] != 1:
                raise CommandError("STATE_CONFLICT", "Contribution changed before supersession")

        contribution_id = self._id_factory()
        source_ids = [self._id_factory() for _ in sources]
        if not isinstance(contribution_id, bytes) or len(contribution_id) != 16 or any(
            not isinstance(x, bytes) or len(x) != 16 for x in source_ids
        ):
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")

        # Both aggregate caps are evaluated after the old active version is superseded.
        pending_values = {}
        pending_lines = {}
        for input_id, value_id, allocation, unit, source_role, line_id in sources:
            if value_id is None:
                continue
            pending_values[value_id] = pending_values.get(value_id, Decimal(0)) + allocation
            if line_id is not None:
                pending_lines[line_id] = pending_lines.get(line_id, Decimal(0)) + allocation
        for value_id, pending_total in pending_values.items():
            existing_rows = uow.execute(
                """SELECT cs.allocated_value
                   FROM contribution_sources cs JOIN contributions c ON c.contribution_id=cs.contribution_id
                   WHERE cs.contribution_input_value_id=? AND c.status='ACTIVE'""",
                (value_id,),
            ).fetchall()
            existing_total = sum((Decimal(item[0]) for item in existing_rows), Decimal(0))
            source_row = uow.execute(
                "SELECT value FROM contribution_input_values WHERE contribution_input_value_id=?",
                (value_id,),
            ).fetchone()
            if existing_total + pending_total > Decimal(source_row[0]):
                raise CommandError("DOMAIN_INVARIANT", "active ContributionSource allocations exceed source value")
        for line_id, pending_total in pending_lines.items():
            line_rows = uow.execute(
                """SELECT cs.allocated_value
                   FROM contribution_sources cs JOIN contributions c ON c.contribution_id=cs.contribution_id
                   WHERE cs.shared_result_allocation_line_id=? AND c.status='ACTIVE'""",
                (line_id,),
            ).fetchall()
            existing_line_total = sum((Decimal(item[0]) for item in line_rows), Decimal(0))
            line_row = uow.execute(
                "SELECT allocated_value FROM shared_result_allocation_lines WHERE shared_result_allocation_line_id=?",
                (line_id,),
            ).fetchone()
            if existing_line_total + pending_total > Decimal(line_row[0]):
                raise CommandError("DOMAIN_INVARIANT", "active ContributionSource allocations exceed allocation line")

        now = self._clock()
        uow.execute(
            """INSERT INTO contributions
               (contribution_id,project_id,project_participant_id,contribution_type_id,
                recognized_at,status,created_at,supersedes_contribution_id)
               VALUES(?,?,?,?,?,'ACTIVE',?,?)""",
            (contribution_id, context.project_id, participant_id, contribution_type_id,
             now, now, supersedes_id),
        )
        for source_id, source in zip(source_ids, sources):
            input_id, value_id, allocation, unit, source_role, line_id = source
            uow.execute(
                """INSERT INTO contribution_sources
                   (contribution_source_id,contribution_id,contribution_input_id,
                    contribution_input_value_id,allocated_value,unit,source_role,
                    shared_result_allocation_line_id)
                   VALUES(?,?,?,?,?,?,?,?)""",
                (source_id, contribution_id, input_id, value_id,
                 None if allocation is None else str(allocation), unit, source_role, line_id),
            )
        initial_valuation_id = None
        if raw_initial_valuation is not None:
            initial_valuation_id = self._create_initial_valuation(
                context, contribution_id, rows, raw_initial_valuation,
            )
        elif self._posting_service is not None and self._posting_service.requires_valuation(
            {row[2] for row in rows}
        ):
            raise CommandError(
                "DOMAIN_INVARIANT",
                "the applicable Ledger Posting rule requires initial_valuation in contribution.recognize",
            )

        if self._posting_service is not None:
            self._posting_service.post_recognized(context, contribution_id)
        return ContributionRecognized(
            contribution_id, context.project_id, participant_id, contribution_type_id,
            len(sources), supersedes_id, initial_valuation_id,
        )

    def _create_initial_valuation(self, context, contribution_id, source_rows, raw):
        _allowed_payload(raw, {
            "amount", "currency_or_unit", "valuation_basis", "agreement_version_id",
        })
        amount = _decimal(raw.get("amount"), "initial_valuation.amount")
        currency_or_unit = _required_text(
            raw.get("currency_or_unit"), "initial_valuation.currency_or_unit"
        )
        valuation_basis = _required_text(
            raw.get("valuation_basis"), "initial_valuation.valuation_basis"
        )
        unit = context.unit_of_work.execute(
            "SELECT unit_code FROM unit_codes WHERE unit_code=?", (currency_or_unit,)
        ).fetchone()
        if unit is None:
            raise CommandError("DOMAIN_INVARIANT", "initial valuation currency/unit must exist in the unit catalog")

        rule_ids = {row[2] for row in source_rows}
        rule_rows = []
        for rule_id in rule_ids:
            rule = context.unit_of_work.execute(
                """SELECT valuation_required,agreement_version_id
                   FROM agreement_contribution_rules
                   WHERE agreement_contribution_rule_id=?""", (rule_id,)
            ).fetchone()
            if rule is None:
                raise CommandError("DOMAIN_INVARIANT", "initial valuation source rule was not found")
            rule_rows.append(rule)
        if any(not bool(rule[0]) for rule in rule_rows):
            raise CommandError("DOMAIN_INVARIANT", "initial valuation is not permitted unless every source rule requires valuation")
        if len({rule[1] for rule in rule_rows}) != 1:
            raise CommandError("DOMAIN_INVARIANT", "initial valuation requires one common AgreementVersion")

        for input_id, *_ in context.unit_of_work.execute(
            "SELECT contribution_input_id FROM contribution_sources WHERE contribution_id=?",
            (contribution_id,),
        ).fetchall():
            profile = context.unit_of_work.execute(
                """SELECT p.profile_code
                   FROM contribution_inputs i
                   JOIN contribution_input_profile_assignments pa
                     ON pa.contribution_input_id=i.contribution_input_id
                    AND pa.valid_from<=i.submitted_at
                    AND (pa.valid_to IS NULL OR pa.valid_to>i.submitted_at)
                   JOIN project_process_profile_versions p
                     ON p.project_process_profile_version_id=pa.project_process_profile_version_id
                   WHERE i.contribution_input_id=?""", (input_id,)
            ).fetchone()
            if profile is None or profile[0] != "FULL":
                raise CommandError("DOMAIN_INVARIANT", "initial valuation requires a historical FULL ProfileAssignment for every source Input")

        agreement_version_id = raw.get("agreement_version_id")
        expected_version = rule_rows[0][1]
        if agreement_version_id is not None:
            _id(agreement_version_id, "initial_valuation.agreement_version_id")
            if agreement_version_id != expected_version:
                raise CommandError("DOMAIN_INVARIANT", "initial valuation AgreementVersion must match its source Agreement rules")
        else:
            agreement_version_id = expected_version
        if agreement_version_id is None:
            raise CommandError("DOMAIN_INVARIANT", "initial valuation requires a source AgreementVersion")

        valuation_id = self._id_factory()
        if not isinstance(valuation_id, bytes) or len(valuation_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        context.unit_of_work.execute(
            """INSERT INTO contribution_valuations
               (contribution_valuation_id,contribution_id,amount,currency_or_unit,
                valuation_basis,valued_at,agreement_version_id,created_by_user_id,
                status,supersedes_valuation_id)
               VALUES(?,?,?,?,?,?,?,?,'ACTIVE',NULL)""",
            (valuation_id, contribution_id, str(amount), currency_or_unit,
             valuation_basis, self._clock(), agreement_version_id, context.actor.actor_user_id),
        )
        return valuation_id

    def _withdraw(self, context, payload):
        _allowed_payload(payload, {"operation", "contribution_id", "reason"})
        contribution_id = _id(payload.get("contribution_id"), "contribution_id")
        reason = _required_text(payload.get("reason"), "reason", 255)
        row = context.unit_of_work.execute(
            """SELECT project_id,status FROM contributions WHERE contribution_id=?""",
            (contribution_id,),
        ).fetchone()
        if row is None or row[0] != context.project_id:
            raise CommandError("NOT_FOUND", "Contribution was not found in this Project")
        if row[1] != "ACTIVE":
            raise CommandError("STATE_CONFLICT", "only an active Contribution can be withdrawn")
        context.unit_of_work.execute(
            "UPDATE contributions SET status='WITHDRAWN' WHERE contribution_id=? AND status='ACTIVE'",
            (contribution_id,),
        )
        if context.unit_of_work.execute("SELECT changes()").fetchone()[0] != 1:
            raise CommandError("STATE_CONFLICT", "Contribution changed before withdrawal")
        if self._posting_service is not None:
            self._posting_service.reverse_for_withdrawal(context, contribution_id, reason)
        return ContributionWithdrawn(contribution_id, context.project_id, reason)


class CreateContributionValuation:
    """Create an immutable valuation after checking every source's historical profile/rule."""

    def __init__(self, *, id_factory: Callable[[], bytes], clock: Callable[[], str]):
        if not callable(id_factory) or not callable(clock):
            raise ValueError("id_factory and clock are required")
        self._id_factory, self._clock = id_factory, clock

    def __call__(self, context, payload):
        _ensure_context(context)
        operation = payload.get("operation", "create") if isinstance(payload, Mapping) else None
        if operation == "withdraw":
            return self._withdraw(context, payload)
        _allowed_payload(payload, {
            "contribution_id", "amount", "currency_or_unit", "valuation_basis",
            "agreement_version_id", "supersedes_valuation_id",
        })
        contribution_id = _id(payload.get("contribution_id"), "contribution_id")
        amount = _decimal(payload.get("amount"), "amount")
        currency_or_unit = _required_text(payload.get("currency_or_unit"), "currency_or_unit")
        valuation_basis = _required_text(payload.get("valuation_basis"), "valuation_basis")
        unit_row = context.unit_of_work.execute(
            "SELECT unit_code FROM unit_codes WHERE unit_code=?", (currency_or_unit,)
        ).fetchone()
        if unit_row is None:
            raise CommandError("DOMAIN_INVARIANT", "valuation currency/unit must exist in the unit catalog")
        agreement_version_id = payload.get("agreement_version_id")
        if agreement_version_id is not None:
            _id(agreement_version_id, "agreement_version_id")
        uow = context.unit_of_work
        contribution = uow.execute(
            """SELECT project_id,project_participant_id,contribution_type_id,status,
                      supersedes_contribution_id
               FROM contributions WHERE contribution_id=?""", (contribution_id,)
        ).fetchone()
        if contribution is None or contribution[0] != context.project_id:
            raise CommandError("NOT_FOUND", "Contribution was not found in this Project")
        if contribution[3] != "ACTIVE":
            raise CommandError("STATE_CONFLICT", "only an active Contribution can be valued")
        sources = uow.execute(
            """SELECT i.contribution_input_id,i.submitted_at,COALESCE(i.agreement_contribution_rule_id,(
                            SELECT ra.agreement_contribution_rule_id
                            FROM contribution_input_rule_assignments ra
                            WHERE ra.project_id=i.project_id
                              AND ra.contribution_input_id=i.contribution_input_id
                              AND NOT EXISTS (
                                SELECT 1 FROM contribution_input_rule_assignments nx
                                WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                              )
                            LIMIT 1
                          )),
                      r.valuation_required,r.agreement_version_id,
                      p.profile_code,pa.valid_from,pa.valid_to
               FROM contribution_sources cs
               JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
               LEFT JOIN agreement_contribution_rules r
                 ON r.agreement_contribution_rule_id=i.agreement_contribution_rule_id
               LEFT JOIN contribution_input_profile_assignments pa
                 ON pa.contribution_input_id=i.contribution_input_id
                AND pa.valid_from<=i.submitted_at
                AND (pa.valid_to IS NULL OR pa.valid_to>i.submitted_at)
               LEFT JOIN project_process_profile_versions p
                 ON p.project_process_profile_version_id=pa.project_process_profile_version_id
               WHERE cs.contribution_id=?""", (contribution_id,)
        ).fetchall()
        if not sources:
            raise CommandError("DOMAIN_INVARIANT", "Contribution has no source Inputs")
        required_flags = set()
        rule_versions = set()
        for input_id, submitted_at, rule_id, required, rule_version, profile, valid_from, valid_to in sources:
            if rule_id is None or required is None:
                raise CommandError("DOMAIN_INVARIANT", "every source requires an AgreementContributionRule")
            required_flags.add(bool(required))
            rule_versions.add(rule_version)
            if not (profile == "FULL" and valid_from <= submitted_at and (valid_to is None or valid_to > submitted_at)):
                raise CommandError("DOMAIN_INVARIANT", "every source Input must have a historical FULL ProfileAssignment")
        if len(required_flags) != 1:
            raise CommandError("DOMAIN_INVARIANT", "source Agreement rules disagree on valuation_required")
        if required_flags != {True}:
            raise CommandError("DOMAIN_INVARIANT", "valuation is not required by the applicable Agreement rules")
        if agreement_version_id is not None:
            agreement = uow.execute(
                """SELECT a.project_id FROM agreement_versions av
                   JOIN agreements a ON a.agreement_id=av.agreement_id
                   WHERE av.agreement_version_id=?""", (agreement_version_id,)
            ).fetchone()
            if agreement is None or agreement[0] != context.project_id:
                raise CommandError("DOMAIN_INVARIANT", "valuation AgreementVersion must belong to this Project")
        elif len(rule_versions) == 1:
            agreement_version_id = next(iter(rule_versions))

        supersedes_id = payload.get("supersedes_valuation_id")
        if supersedes_id is not None:
            _id(supersedes_id, "supersedes_valuation_id")
            old = uow.execute(
                """SELECT v.contribution_id,v.amount,v.currency_or_unit,v.valuation_basis,v.status,
                          c.supersedes_contribution_id
                   FROM contribution_valuations v
                   JOIN contributions c ON c.contribution_id=v.contribution_id
                   WHERE v.contribution_valuation_id=?""", (supersedes_id,)
            ).fetchone()
            if old is None or old[4] != "ACTIVE" or old[0] not in (contribution_id, contribution[4]):
                raise CommandError("STATE_CONFLICT", "valuation successor must target the current valuation on this or the immediately previous Contribution")
            if old[2] != currency_or_unit or old[3] != valuation_basis:
                raise CommandError("DOMAIN_INVARIANT", "superseding valuation must preserve currency/unit and basis")
            uow.execute(
                "UPDATE contribution_valuations SET status='SUPERSEDED' WHERE contribution_valuation_id=? AND status='ACTIVE'",
                (supersedes_id,),
            )
            if uow.execute("SELECT changes()").fetchone()[0] != 1:
                raise CommandError("STATE_CONFLICT", "valuation changed before supersession")
        else:
            current = uow.execute(
                """SELECT 1 FROM contribution_valuations v
                   WHERE v.status='ACTIVE'
                     AND (v.contribution_id=? OR v.contribution_id=?)
                     AND v.currency_or_unit=? AND v.valuation_basis=? LIMIT 1""",
                (contribution_id, contribution[4], currency_or_unit, valuation_basis),
            ).fetchone()
            if current is not None:
                raise CommandError("STATE_CONFLICT", "a current valuation in this series requires explicit supersession")

        valuation_id = self._id_factory()
        if not isinstance(valuation_id, bytes) or len(valuation_id) != 16:
            raise CommandError("INTERNAL_ERROR", "ID factory returned an invalid identifier")
        now = self._clock()
        uow.execute(
            """INSERT INTO contribution_valuations
               (contribution_valuation_id,contribution_id,amount,currency_or_unit,
                valuation_basis,valued_at,agreement_version_id,created_by_user_id,
                status,supersedes_valuation_id)
               VALUES(?,?,?,?,?,?,?,?, 'ACTIVE',?)""",
            (valuation_id, contribution_id, str(amount), currency_or_unit,
             valuation_basis, now, agreement_version_id, context.actor.actor_user_id,
             supersedes_id),
        )
        return ValuationCreated(valuation_id, contribution_id, str(amount),
                                currency_or_unit, valuation_basis, supersedes_id)

    def _withdraw(self, context, payload):
        _allowed_payload(payload, {"operation", "contribution_valuation_id", "reason"})
        valuation_id = _id(payload.get("contribution_valuation_id"), "contribution_valuation_id")
        reason = _required_text(payload.get("reason"), "reason", 1000)
        row = context.unit_of_work.execute(
            """SELECT v.contribution_id,c.project_id,v.status
               FROM contribution_valuations v JOIN contributions c ON c.contribution_id=v.contribution_id
               WHERE v.contribution_valuation_id=?""", (valuation_id,)
        ).fetchone()
        if row is None or row[1] != context.project_id:
            raise CommandError("NOT_FOUND", "ContributionValuation was not found in this Project")
        if row[2] != "ACTIVE":
            raise CommandError("STATE_CONFLICT", "only an active valuation can be withdrawn")
        context.unit_of_work.execute(
            "UPDATE contribution_valuations SET status='WITHDRAWN' WHERE contribution_valuation_id=? AND status='ACTIVE'",
            (valuation_id,),
        )
        if context.unit_of_work.execute("SELECT changes()").fetchone()[0] != 1:
            raise CommandError("STATE_CONFLICT", "valuation changed before withdrawal")
        return ValuationWithdrawn(valuation_id, row[0], reason)


def write_recognition_audit(context, result, *, audit_event_id_factory, clock):
    _ensure_context(context)
    if not isinstance(result, (ContributionRecognized, ContributionWithdrawn)):
        raise CommandError("INTERNAL_ERROR", "recognition result is invalid")
    workspace = context.unit_of_work.execute(
        "SELECT workspace_id FROM projects WHERE project_id=?", (context.project_id,)
    ).fetchone()
    if workspace is None:
        raise CommandError("NOT_FOUND", "Project was not found")
    action = "CONTRIBUTION_RECOGNIZED" if isinstance(result, ContributionRecognized) else "CONTRIBUTION_WITHDRAWN"
    object_id = result.contribution_id
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,delegation_id,context_reference)
           VALUES(?,?,?,?,?,?,?,?,'SUCCESS',NULL,?)""",
        (audit_event_id_factory(), workspace[0], context.project_id,
         context.actor.actor_user_id, action, "Contribution", object_id, clock(),
         result.reason if isinstance(result, ContributionWithdrawn) else None),
    )
    if isinstance(result, ContributionRecognized) and result.initial_valuation_id is not None:
        context.unit_of_work.execute(
            """INSERT INTO audit_events
               (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
                object_type,object_id,occurred_at,result,delegation_id,context_reference)
               VALUES(?,?,?,?,?,'ContributionValuation',?,?,'SUCCESS',NULL,?)""",
            (audit_event_id_factory(), workspace[0], context.project_id,
             context.actor.actor_user_id, "CONTRIBUTION_VALUATION_CREATED",
             result.initial_valuation_id, clock(), "created atomically by contribution.recognize"),
        )


def write_valuation_audit(context, result, *, audit_event_id_factory, clock):
    _ensure_context(context)
    if not isinstance(result, (ValuationCreated, ValuationWithdrawn)):
        raise CommandError("INTERNAL_ERROR", "valuation result is invalid")
    workspace = context.unit_of_work.execute(
        "SELECT workspace_id FROM projects WHERE project_id=?", (context.project_id,)
    ).fetchone()
    if workspace is None:
        raise CommandError("NOT_FOUND", "Project was not found")
    action = "CONTRIBUTION_VALUATION_CREATED" if isinstance(result, ValuationCreated) else "CONTRIBUTION_VALUATION_WITHDRAWN"
    object_id = result.contribution_valuation_id
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,delegation_id,context_reference)
           VALUES(?,?,?,?,?,?,?,?,'SUCCESS',NULL,?)""",
        (audit_event_id_factory(), workspace[0], context.project_id,
         context.actor.actor_user_id, action, "ContributionValuation", object_id, clock(),
         result.reason if isinstance(result, ValuationWithdrawn) else None),
    )
