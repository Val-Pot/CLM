"""CI-only Ledger Posting and Correction command contracts.

The module deliberately requires server-owned, versioned configuration. It does not
invent production EntryType semantics or expose a generic LedgerEntry CRUD command.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from types import MappingProxyType
from typing import Callable

try:
    from .core import CommandError, LockPlan, _is_pipeline_authorized_context
except ImportError:
    from core import CommandError, LockPlan, _is_pipeline_authorized_context


def _id(value, label):
    if not isinstance(value, bytes) or len(value) != 16:
        raise CommandError("INVALID_REQUEST", f"{label} must be a 16-byte identifier")
    return value


def _decimal(value, label, *, positive=False, scale=None):
    if isinstance(value, bool):
        raise CommandError("INVALID_REQUEST", f"{label} must be a decimal")
    try:
        raw = str(value)
        if len(raw) > 128:
            raise InvalidOperation
        result = Decimal(raw)
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise CommandError("INVALID_REQUEST", f"{label} must be a decimal") from exc
    if not result.is_finite() or (result <= 0 if positive else result < 0):
        raise CommandError("DOMAIN_INVARIANT", f"{label} must be {'positive' if positive else 'non-negative'}")
    if scale is not None:
        if not isinstance(scale, int) or isinstance(scale, bool) or not 0 <= scale <= 18:
            raise CommandError("DOMAIN_INVARIANT", "configured decimal scale must be between 0 and 18")
        parts = result.as_tuple()
        trailing_zeros = 0
        if result:
            for digit in reversed(parts.digits):
                if digit != 0:
                    break
                trailing_zeros += 1
            actual_scale = max(0, -parts.exponent - trailing_zeros)
        else:
            actual_scale = 0
        if actual_scale > scale:
            raise CommandError("DOMAIN_INVARIANT", f"{label} exceeds configured scale {scale}")
        return Decimal(format(result, f".{scale}f"))
    return result


def _text(value, label, limit=255):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit:
        raise CommandError("INVALID_REQUEST", f"{label} is required")
    return value.strip()


def _context(context):
    if not _is_pipeline_authorized_context(context):
        raise CommandError("FORBIDDEN", "pipeline-authorized context is required")
    if context.delegation_id is not None:
        raise CommandError("FORBIDDEN", "delegated ledger operations are not supported")


@dataclass(frozen=True)
class EntryTypeDefinition:
    code: str
    direction: int
    reversal_code: str
    allowed_balance_type_codes: frozenset[str]
    allowed_value_kinds: frozenset[str]

    def __post_init__(self):
        _text(self.code, "EntryType code", 32)
        _text(self.reversal_code, "reversal EntryType code", 32)
        if isinstance(self.direction, bool) or self.direction not in (-1, 1):
            raise ValueError("EntryType direction must be -1 or +1")
        balances = frozenset(self.allowed_balance_type_codes)
        kinds = frozenset(self.allowed_value_kinds)
        if not balances or any(not isinstance(code, str) or not code.strip() for code in balances):
            raise ValueError("EntryType must declare supported BalanceType codes")
        if not kinds or not kinds <= {"QUANTITY", "AMOUNT"}:
            raise ValueError("EntryType must declare supported value kinds")
        object.__setattr__(self, "allowed_balance_type_codes", balances)
        object.__setattr__(self, "allowed_value_kinds", kinds)


@dataclass(frozen=True)
class LedgerPostingRule:
    agreement_contribution_rule_id: bytes
    mode: str
    balance_type_code: str | None = None
    entry_type_code: str | None = None
    value_kind: str | None = None
    value_role: str | None = None
    unit_or_currency: str | None = None
    supersession_mode: str = "REVERSE_AND_REPOST"
    value_scale: int | None = None

    def __post_init__(self):
        _id(self.agreement_contribution_rule_id, "agreement_contribution_rule_id")
        if self.mode not in ("NONE", "SOURCE", "VALUATION"):
            raise ValueError("posting mode must be NONE, SOURCE, or VALUATION")
        if self.supersession_mode not in ("REVERSE_AND_REPOST", "CARRY_FORWARD"):
            raise ValueError("supersession_mode must be REVERSE_AND_REPOST or CARRY_FORWARD")
        if self.mode != "NONE":
            for field in ("balance_type_code", "entry_type_code", "value_kind", "unit_or_currency"):
                _text(getattr(self, field), field)
            if self.value_kind not in ("QUANTITY", "AMOUNT"):
                raise ValueError("value_kind must be QUANTITY or AMOUNT")
            if not isinstance(self.value_scale, int) or isinstance(self.value_scale, bool) or not 0 <= self.value_scale <= 18:
                raise ValueError("posting rule must declare value_scale between 0 and 18")
            if self.value_kind == "AMOUNT" and (len(self.unit_or_currency) != 3 or not self.unit_or_currency.isalpha() or not self.unit_or_currency.isupper()):
                raise ValueError("amount posting requires an ISO-like uppercase currency code")


class LedgerPostingConfig:
    """Immutable server-owned catalog/rules snapshot, versioned by its caller."""

    def __init__(self, *, version: str, rules, entry_types):
        self.version = _text(version, "config version", 64)
        rules = tuple(rules)
        entry_types = tuple(entry_types)
        rules_by_id = {rule.agreement_contribution_rule_id: rule for rule in rules}
        if len(rules_by_id) != len(rules):
            raise ValueError("duplicate posting rule")
        entry_types_by_code = {entry.code: entry for entry in entry_types}
        if len(entry_types_by_code) != len(entry_types):
            raise ValueError("duplicate EntryType")
        self.rules = MappingProxyType(rules_by_id)
        self.entry_types = MappingProxyType(entry_types_by_code)
        for entry in self.entry_types.values():
            if entry.reversal_code not in self.entry_types:
                raise ValueError("every EntryType requires a configured reversal EntryType")
            reverse = self.entry_types[entry.reversal_code]
            if reverse.reversal_code != entry.code or reverse.direction != -entry.direction:
                raise ValueError("EntryType reversal mapping must be reciprocal and opposite")
            if (reverse.allowed_balance_type_codes != entry.allowed_balance_type_codes
                    or reverse.allowed_value_kinds != entry.allowed_value_kinds):
                raise ValueError("reversal EntryTypes must support identical BalanceType/value dimensions")
        for rule in self.rules.values():
            if rule.mode == "NONE":
                continue
            entry = self.entry_types.get(rule.entry_type_code)
            if entry is None:
                raise ValueError("posting rule references an unknown EntryType")
            if rule.balance_type_code not in entry.allowed_balance_type_codes:
                raise ValueError("posting rule EntryType is incompatible with BalanceType")
            if rule.value_kind not in entry.allowed_value_kinds:
                raise ValueError("posting rule EntryType is incompatible with value kind")


@dataclass(frozen=True)
class LedgerPostingResult:
    contribution_id: bytes
    entry_ids: tuple[bytes, ...]
    posting_batch_id: bytes


@dataclass(frozen=True)
class LedgerCorrectionResult:
    correction_id: bytes
    source_entry_id: bytes
    reversal_entry_id: bytes
    replacement_entry_id: bytes | None


def ledger_posting_lock_plan(payload, actor, project_id):
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "payload must be an object")
    contribution_id = _id(payload.get("contribution_id"), "contribution_id")
    return LockPlan.build([project_id], {"Contribution": [contribution_id]})


def ledger_correction_lock_plan(payload, actor, project_id):
    if not isinstance(payload, Mapping):
        raise CommandError("INVALID_REQUEST", "payload must be an object")
    source_id = _id(payload.get("source_entry_id"), "source_entry_id")
    return LockPlan.build([project_id], {"LedgerEntry": [source_id]})


class LedgerPostingService:
    def __init__(self, *, config: LedgerPostingConfig, id_factory: Callable[[], bytes], clock: Callable[[], str]):
        if not isinstance(config, LedgerPostingConfig) or not callable(id_factory) or not callable(clock):
            raise ValueError("config, id_factory and clock are required")
        self.config, self._id, self._clock = config, id_factory, clock

    def _new_id(self):
        value = self._id()
        return _id(value, "generated identifier")

    def requires_valuation(self, rule_ids):
        return any(
            self.config.rules.get(rule_id) is not None
            and self.config.rules[rule_id].mode == "VALUATION"
            for rule_id in rule_ids
        )

    def _balance_id(self, uow, code):
        row = uow.execute("SELECT balance_type_id,status FROM balance_types WHERE code=?", (code,)).fetchone()
        if row is None or row[1] != "ACTIVE":
            raise CommandError("DOMAIN_INVARIANT", "configured BalanceType is missing or inactive")
        return row[0]

    def _entry_type(self, code):
        try:
            return self.config.entry_types[code]
        except KeyError as exc:
            raise CommandError("DOMAIN_INVARIANT", "configured EntryType is missing") from exc

    def _insert_entry(self, context, *, participant_id, contribution_id, entry_type_code,
                      balance_type_id, value_kind, value, unit_or_currency, source_reference,
                      value_scale, reason=None, occurred_at=None):
        entry_type = self._entry_type(entry_type_code)
        balance = context.unit_of_work.execute(
            "SELECT code FROM balance_types WHERE balance_type_id=?", (balance_type_id,)
        ).fetchone()
        if (balance is None or balance[0] not in entry_type.allowed_balance_type_codes
                or value_kind not in entry_type.allowed_value_kinds):
            raise CommandError("DOMAIN_INVARIANT", "EntryType is incompatible with BalanceType/value kind")
        signed = _decimal(value, "ledger magnitude", scale=value_scale) * entry_type.direction
        entry_id = self._new_id()
        now = self._clock()
        if value_kind == "QUANTITY":
            context.unit_of_work.execute(
                """INSERT INTO contribution_ledger_entries
                   (ledger_entry_id,project_id,project_participant_id,contribution_id,entry_type,
                    balance_type_id,quantity,unit,amount,currency,occurred_at,recorded_at,
                    source_reference,reason,created_by_user_id)
                   VALUES(?,?,?,?,?,?,?, ?,NULL,NULL,?,?,?, ?,?)""",
                (entry_id, context.project_id, participant_id, contribution_id, entry_type_code,
                 balance_type_id, str(signed), unit_or_currency, occurred_at or now, now,
                 source_reference, reason, context.actor.actor_user_id),
            )
        elif value_kind == "AMOUNT":
            context.unit_of_work.execute(
                """INSERT INTO contribution_ledger_entries
                   (ledger_entry_id,project_id,project_participant_id,contribution_id,entry_type,
                    balance_type_id,quantity,unit,amount,currency,occurred_at,recorded_at,
                    source_reference,reason,created_by_user_id)
                   VALUES(?,?,?,?,?,?,NULL,NULL,?,?, ?,?,?,?,?)""",
                (entry_id, context.project_id, participant_id, contribution_id, entry_type_code,
                 balance_type_id, str(signed), unit_or_currency, occurred_at or now, now,
                 source_reference, reason, context.actor.actor_user_id),
            )
        else:
            raise CommandError("DOMAIN_INVARIANT", "unsupported ledger value kind")
        return entry_id

    def reverse_for_supersession(self, context, contribution_id, reason):
        """Reverse current postings only where the old source rule says REVERSE."""
        _context(context)
        uow = context.unit_of_work
        source_rows = uow.execute(
            """SELECT DISTINCT COALESCE((
                          SELECT ra.agreement_contribution_rule_id
                          FROM contribution_input_rule_assignments ra
                          WHERE ra.project_id=i.project_id
                            AND ra.contribution_input_id=i.contribution_input_id
                            AND NOT EXISTS (
                              SELECT 1 FROM contribution_input_rule_assignments nx
                              WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                            )
                          LIMIT 1
                        ),i.agreement_contribution_rule_id)
               FROM contribution_sources cs
               JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
               WHERE cs.contribution_id=?""", (contribution_id,)
        ).fetchall()
        reverse_rule_ids = set()
        for (rule_id,) in source_rows:
            rule = self.config.rules.get(rule_id)
            if rule is None:
                prefix_check = f"CLMPOST:{contribution_id.hex()}:"
                posted = uow.execute(
                    """SELECT source_reference FROM contribution_ledger_entries
                       WHERE contribution_id=? AND source_reference LIKE ?""",
                    (contribution_id, prefix_check + "%"),
                ).fetchall()
                if any(
                    len(parts := row[0].split(":")) >= 6
                    and parts[0] == "CLMPOST"
                    and parts[-2] == rule_id.hex()
                    for row in posted
                ):
                    raise CommandError(
                        "DOMAIN_INVARIANT",
                        "server posting configuration is missing for a superseded Contribution rule",
                    )
            elif rule.supersession_mode == "REVERSE_AND_REPOST":
                reverse_rule_ids.add(rule_id)
        if not reverse_rule_ids:
            return ()
        prefix = f"CLMPOST:{contribution_id.hex()}:"
        base_rows = uow.execute(
            """SELECT ledger_entry_id,source_reference
               FROM contribution_ledger_entries
               WHERE contribution_id=? AND source_reference LIKE ?
               ORDER BY ledger_entry_id""", (contribution_id, prefix + "%")
        ).fetchall()
        effective_ids = []
        for base_id, source_reference in base_rows:
            parts = source_reference.split(":")
            if len(parts) < 6 or parts[0] != "CLMPOST":
                continue
            try:
                rule_id = bytes.fromhex(parts[-2])
            except ValueError:
                continue
            if rule_id not in reverse_rule_ids:
                continue
            current_id = base_id
            while True:
                correction = uow.execute(
                    "SELECT replacement_entry_id FROM contribution_ledger_corrections WHERE source_entry_id=?",
                    (current_id,),
                ).fetchone()
                if correction is None or correction[0] is None:
                    break
                current_id = correction[0]
            if current_id != base_id:
                effective_ids.append(current_id)
            else:
                effective_ids.append(base_id)
        results = []
        for entry_id in effective_ids:
            results.append(self._reverse(
                context, entry_id, reason=reason or "Contribution superseded",
            ))
        return tuple(results)

    def post_recognized(self, context, contribution_id):
        _context(context)
        contribution_id = _id(contribution_id, "contribution_id")
        uow = context.unit_of_work
        contribution = uow.execute(
            """SELECT project_id,project_participant_id,status,supersedes_contribution_id
               FROM contributions WHERE contribution_id=?""", (contribution_id,)
        ).fetchone()
        if contribution is None or contribution[0] != context.project_id or contribution[2] != "ACTIVE":
            raise CommandError("DOMAIN_INVARIANT", "posting requires an active Contribution in this Project")
        sources = uow.execute(
            """SELECT cs.contribution_source_id,cs.allocated_value,cs.unit,
                      COALESCE((
                          SELECT ra.agreement_contribution_rule_id
                          FROM contribution_input_rule_assignments ra
                          WHERE ra.project_id=i.project_id
                            AND ra.contribution_input_id=i.contribution_input_id
                            AND NOT EXISTS (
                              SELECT 1 FROM contribution_input_rule_assignments nx
                              WHERE nx.supersedes_assignment_id=ra.contribution_input_rule_assignment_id
                            )
                          LIMIT 1
                        ),i.agreement_contribution_rule_id),i.occurred_at,v.value_role
               FROM contribution_sources cs
               JOIN contribution_inputs i ON i.contribution_input_id=cs.contribution_input_id
               LEFT JOIN contribution_input_values v
                 ON v.contribution_input_value_id=cs.contribution_input_value_id
               WHERE cs.contribution_id=? ORDER BY cs.contribution_source_id""", (contribution_id,)
        ).fetchall()
        if not sources:
            raise CommandError("DOMAIN_INVARIANT", "posting requires ContributionSources")
        rule_ids = {row[3] for row in sources}
        if None in rule_ids:
            raise CommandError("DOMAIN_INVARIANT", "every source requires an AgreementContributionRule")
        batch_id = self._new_id()
        groups = {}
        valuation_cache = None
        for source_id, allocation, source_unit, rule_id, occurred_at, source_value_role in sources:
            rule = self.config.rules.get(rule_id)
            if rule is None:
                raise CommandError("DOMAIN_INVARIANT", "server posting configuration is missing for an AgreementContributionRule")
            if rule.mode == "NONE":
                continue
            if contribution[3] is not None and rule.supersession_mode == "CARRY_FORWARD":
                continue
            balance_id = self._balance_id(uow, rule.balance_type_code)
            entry_type = self._entry_type(rule.entry_type_code)
            if rule.mode == "SOURCE":
                if allocation is None or source_unit is None:
                    raise CommandError("DOMAIN_INVARIANT", "SOURCE posting requires a quantitative ContributionSource")
                if source_unit != rule.unit_or_currency or (rule.value_role is not None and source_value_role != rule.value_role):
                    raise CommandError("DOMAIN_INVARIANT", "ContributionSource value role/unit is incompatible with posting rule")
                amount = _decimal(allocation, "allocated_value", positive=True, scale=rule.value_scale)
                key = (rule_id, balance_id, entry_type.code, rule.value_kind, rule.unit_or_currency)
                current = groups.setdefault(key, [Decimal("0"), occurred_at])
                current[0] += amount
                if occurred_at and (current[1] is None or occurred_at < current[1]):
                    current[1] = occurred_at
            elif rule.mode == "VALUATION":
                if len(rule_ids) != 1:
                    raise CommandError("DOMAIN_INVARIANT", "VALUATION posting requires a single applicable AgreementContributionRule")
                if valuation_cache is None:
                    valuation_cache = uow.execute(
                        """SELECT amount,currency_or_unit,status FROM contribution_valuations
                           WHERE contribution_id=? AND status='ACTIVE' AND currency_or_unit=?
                           ORDER BY valued_at DESC""",
                        (contribution_id, rule.unit_or_currency),
                    ).fetchall()
                if len(valuation_cache) != 1:
                    raise CommandError("DOMAIN_INVARIANT", "VALUATION posting requires exactly one active ContributionValuation")
                amount, currency, status = valuation_cache[0]
                if currency != rule.unit_or_currency or rule.value_kind != "AMOUNT":
                    raise CommandError("DOMAIN_INVARIANT", "ContributionValuation is incompatible with posting rule")
                key = (rule_id, balance_id, entry_type.code, rule.value_kind, rule.unit_or_currency)
                groups[key] = [_decimal(amount, "valuation amount", positive=True, scale=rule.value_scale), occurred_at]
        # Replay protection is independent of config version: a rule may produce
        # only one effective posting identity for a Contribution. Historical
        # corrections use CLMREV/CLMREPL references and do not satisfy this check.
        existing_refs = uow.execute(
            "SELECT source_reference FROM contribution_ledger_entries WHERE contribution_id=? AND source_reference LIKE ?",
            (contribution_id, f"CLMPOST:{contribution_id.hex()}:%"),
        ).fetchall()
        existing_rule_ids = set()
        for (reference,) in existing_refs:
            parts = reference.split(":")
            if len(parts) >= 6 and parts[0] == "CLMPOST":
                try:
                    existing_rule_ids.add(bytes.fromhex(parts[-2]))
                except ValueError:
                    continue
        duplicate_rules = rule_ids.intersection(existing_rule_ids)
        if duplicate_rules:
            raise CommandError(
                "STATE_CONFLICT",
                "Contribution already has a Ledger posting for one or more AgreementContributionRules",
            )
        prefix = f"CLMPOST:{contribution_id.hex()}:{self.config.version}:"
        entry_ids = []
        for index, ((rule_id, balance_id, entry_type_code, value_kind, unit), (value, occurred_at)) in enumerate(sorted(groups.items(), key=lambda item: item[0][0])):
            reference = f"{prefix}{batch_id.hex()}:{rule_id.hex()}:{index}"
            entry_ids.append(self._insert_entry(
                context, participant_id=contribution[1], contribution_id=contribution_id,
                entry_type_code=entry_type_code, balance_type_id=balance_id,
                value_kind=value_kind, value=value, unit_or_currency=unit,
                source_reference=reference, value_scale=self.config.rules[rule_id].value_scale,
                occurred_at=occurred_at,
            ))
        return LedgerPostingResult(contribution_id, tuple(entry_ids), batch_id)

    def _reverse(self, context, source_entry_id, *, reason, replacement_value=None):
        uow = context.unit_of_work
        source = uow.execute(
            """SELECT project_id,project_participant_id,contribution_id,entry_type,balance_type_id,
                      quantity,unit,amount,currency,occurred_at
               FROM contribution_ledger_entries WHERE ledger_entry_id=?""", (source_entry_id,)
        ).fetchone()
        if source is None or source[0] != context.project_id:
            raise CommandError("NOT_FOUND", "LedgerEntry was not found in this Project")
        prior = uow.execute(
            "SELECT source_entry_id,replacement_entry_id FROM contribution_ledger_corrections WHERE source_entry_id=?",
            (source_entry_id,),
        ).fetchone()
        if prior is not None:
            raise CommandError("STATE_CONFLICT", "LedgerEntry has already been corrected")
        # A reversal leg is never an effective source. An original or current replacement is.
        is_reversal = uow.execute(
            "SELECT 1 FROM contribution_ledger_corrections WHERE reversal_entry_id=?",
            (source_entry_id,),
        ).fetchone()
        if is_reversal is not None:
            raise CommandError("STATE_CONFLICT", "a reversal leg cannot be corrected")
        entry_type = self._entry_type(source[3])
        reverse_code = entry_type.reversal_code
        is_quantity = source[5] is not None
        value_kind = "QUANTITY" if is_quantity else "AMOUNT"
        original_value = source[5] if is_quantity else source[7]
        unit = source[6] if is_quantity else source[8]
        original_decimal = abs(_decimal(original_value, "source ledger value"))
        value_scale = max(0, -original_decimal.as_tuple().exponent)
        magnitude = original_decimal
        if replacement_value is not None:
            replacement_value = _decimal(replacement_value, "replacement_value", positive=True, scale=value_scale)
        balance_id = source[4]
        reversal_id = self._insert_entry(
            context, participant_id=source[1], contribution_id=source[2],
            entry_type_code=reverse_code, balance_type_id=balance_id,
            value_kind=value_kind, value=magnitude, unit_or_currency=unit,
            source_reference=f"CLMREV:{source_entry_id.hex()}", value_scale=value_scale,
            reason=reason, occurred_at=source[9],
        )
        replacement_id = None
        if replacement_value is not None:
            replacement_id = self._insert_entry(
                context, participant_id=source[1], contribution_id=source[2],
                entry_type_code=source[3], balance_type_id=balance_id,
                value_kind=value_kind, value=replacement_value, unit_or_currency=unit,
                source_reference=f"CLMREPL:{source_entry_id.hex()}", value_scale=value_scale,
                reason=reason, occurred_at=source[9],
            )
        correction_id = self._new_id()
        uow.execute(
            """INSERT INTO contribution_ledger_corrections
               (ledger_correction_id,project_id,source_entry_id,reversal_entry_id,
                replacement_entry_id,reason,created_by_user_id,created_at)
               VALUES(?,?,?,?,?,?,?,?)""",
            (correction_id, context.project_id, source_entry_id, reversal_id,
             replacement_id, reason, context.actor.actor_user_id, self._clock()),
        )
        return LedgerCorrectionResult(correction_id, source_entry_id, reversal_id, replacement_id)

    def correct(self, context, payload):
        _context(context)
        if not isinstance(payload, Mapping) or set(payload) - {"source_entry_id", "reason", "replacement_value"}:
            raise CommandError("INVALID_REQUEST", "unsupported LedgerCorrection payload")
        source_id = _id(payload.get("source_entry_id"), "source_entry_id")
        reason = _text(payload.get("reason"), "reason", 1000)
        return self._reverse(context, source_id, reason=reason, replacement_value=payload.get("replacement_value"))

    def reverse_for_withdrawal(self, context, contribution_id, reason):
        _context(context)
        rows = context.unit_of_work.execute(
            """SELECT e.ledger_entry_id
               FROM contribution_ledger_entries e
               WHERE e.contribution_id=? AND NOT EXISTS (
                 SELECT 1 FROM contribution_ledger_corrections c
                 WHERE c.source_entry_id=e.ledger_entry_id OR c.reversal_entry_id=e.ledger_entry_id
               )
               ORDER BY e.ledger_entry_id""", (contribution_id,)
        ).fetchall()
        results = []
        for (entry_id,) in rows:
            results.append(self._reverse(context, entry_id, reason=reason))
        return tuple(results)


def write_ledger_correction_audit(context, result, *, audit_event_id_factory, clock):
    _context(context)
    if not isinstance(result, LedgerCorrectionResult):
        raise CommandError("INTERNAL_ERROR", "LedgerCorrection result is invalid")
    workspace = context.unit_of_work.execute(
        "SELECT workspace_id FROM projects WHERE project_id=?", (context.project_id,)
    ).fetchone()
    if workspace is None:
        raise CommandError("NOT_FOUND", "Project was not found")
    context.unit_of_work.execute(
        """INSERT INTO audit_events
           (audit_event_id,workspace_id,project_id,actor_user_id,action_code,
            object_type,object_id,occurred_at,result,delegation_id,context_reference)
           VALUES(?,?,?,?,?,'LedgerCorrection',?,?,'SUCCESS',NULL,?)""",
        (audit_event_id_factory(), workspace[0], context.project_id,
         context.actor.actor_user_id, "LEDGER_CORRECTION_CREATED",
         result.correction_id, clock(), result.source_entry_id.hex()),
    )
