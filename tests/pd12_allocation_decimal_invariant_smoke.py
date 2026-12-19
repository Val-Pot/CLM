"""Exact-decimal reference probes for PD-12 command predicates.

This is a deterministic test oracle, not production command implementation.
It intentionally accepts decimal strings and never uses float/SQLite REAL.
"""
from decimal import Decimal, InvalidOperation


def dec(value: str) -> Decimal:
    if not isinstance(value, str):
        raise TypeError("PD-12 decimal inputs must be strings")
    try:
        result = Decimal(value)
    except InvalidOperation as exc:
        raise ValueError(f"invalid decimal: {value!r}") from exc
    if not result.is_finite():
        raise ValueError("decimal must be finite")
    return result


def validate_allocation_pool(total: str, lines: list[str], full_required: bool) -> str:
    total_value = dec(total)
    line_values = [dec(value) for value in lines]
    if total_value <= 0:
        raise ValueError("Allocation total must be positive")
    if any(value <= 0 for value in line_values):
        raise ValueError("AllocationLine values must be positive")
    allocated = sum(line_values, Decimal("0"))
    if allocated > total_value:
        raise ValueError("P1 allocation pool cap exceeded")
    if full_required and allocated != total_value:
        raise ValueError("P1 full allocation equality required")
    return str(total_value - allocated)


def validate_recognition_caps(
    line_limit: str,
    active_line_recognition: list[str],
    input_value: str,
    active_input_recognition: list[str],
) -> None:
    line_cap = dec(line_limit)
    source_cap = dec(input_value)
    line_sum = sum((dec(v) for v in active_line_recognition), Decimal("0"))
    input_sum = sum((dec(v) for v in active_input_recognition), Decimal("0"))
    if line_cap <= 0 or source_cap <= 0:
        raise ValueError("recognition caps must be positive")
    if line_sum > line_cap:
        raise ValueError("P2 active recognition per AllocationLine exceeded")
    if input_sum > source_cap:
        raise ValueError("P3 active recognition per InputValue exceeded")


def must_fail(fn, message: str) -> None:
    try:
        fn()
    except ValueError as exc:
        if message not in str(exc):
            raise AssertionError(f"wrong failure: {exc}") from exc
    else:
        raise AssertionError(f"expected failure containing {message!r}")


# P1: exact addition; partial remainder is derived; full allocation requires equality.
assert validate_allocation_pool("0.3", ["0.1", "0.2"], False) == "0.0"
assert validate_allocation_pool("1.00", ["0.25", "0.25"], False) == "0.50"
assert validate_allocation_pool("1.00", ["0.25", "0.75"], True) == "0.00"
must_fail(lambda: validate_allocation_pool("1.00", ["0.40", "0.60"], True) if False else validate_allocation_pool("1.00", ["0.40"], True), "full allocation equality")
must_fail(lambda: validate_allocation_pool("1.00", ["0.70", "0.31"], False), "P1")
must_fail(lambda: validate_allocation_pool("1.00", ["0"], False), "positive")

# P2 and P3 are independent: one can pass while the other fails.
validate_recognition_caps("1.00", ["0.40", "0.60"], "2.00", ["0.40", "0.60"])
must_fail(
    lambda: validate_recognition_caps("1.00", ["0.70", "0.31"], "5.00", ["0.70", "0.31"]),
    "P2",
)
must_fail(
    lambda: validate_recognition_caps("5.00", ["0.70", "0.31"], "1.00", ["0.70", "0.31"]),
    "P3",
)

# Non-finite values and non-string inputs are never accepted.
must_fail(lambda: validate_allocation_pool("NaN", ["1"], False), "finite")
try:
    dec(0.1)  # type: ignore[arg-type]
except TypeError:
    pass
else:
    raise AssertionError("float input must be rejected")

print("PD12_EXACT_DECIMAL_INVARIANTS=PASS")
print("P1_ALLOCATION_POOL_CAP=PASS")
print("P2_ALLOCATION_LINE_RECOGNITION_CAP=PASS")
print("P3_INPUT_VALUE_RECOGNITION_CAP=PASS")
print("NO_FLOAT_ARITHMETIC=PASS")
