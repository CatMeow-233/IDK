from __future__ import annotations

from collections.abc import Iterable

from leanc.backends.counterexample.properties import EXPRESSION_SEPARATOR, property_class
from leanc.foundation.models import CounterexampleInput, FailureReport
from leanc.rules.optional_checks import WAYS_TO_KEEP_AN_INTENDED_RESULT

MAX_EXPLAINED_INPUTS = 12

_DEREFERENCE_HINTS = (
    (
        "__ctype_b_loc",
        "A function of <ctype.h> takes EOF or the value of an unsigned char: write isdigit((unsigned char)c) where c is a char.",
    ),
    ("pointer null", "A NULL pointer is dereferenced."),
    ("outside object bounds", "Memory outside the bounds of an object is accessed (for example an off-by-one index)."),
    ("deallocated dynamic object", "Memory is accessed after it was freed (use after free)."),
    ("dead object", "An object is accessed after its lifetime ended (e.g. a pointer to a returned local variable)."),
    ("invalid integer address", "A pointer made from an arbitrary integer is dereferenced."),
    ("pointer invalid", "An invalid pointer is dereferenced."),
)
_GENERIC_DEREFERENCE_HINT = "An invalid pointer dereference can occur."

_CLASS_HINTS = {
    "array_bounds": "An array is indexed outside its declared bounds.",
    "division-by-zero": "A division or remainder by zero can occur.",
    "undefined-shift": "A shift is undefined in C (negative or too-large shift distance, or shifting a negative value).",
    "assertion": "An assertion of the approved harness (a functional postcondition or frame condition) does not hold.",
    "memory-leak": "Dynamically allocated memory is not freed.",
    "pointer_arithmetic": "Pointer arithmetic leaves the bounds of an object or overflows.",
    "pointer_primitives": "A pointer primitive is applied to an invalid pointer.",
    "precondition_instance": "A precondition of a C library function (as modelled by CBMC) is violated.",
    "NaN": "A floating-point operation produces NaN.",
    "enum-range-check": "An enum-typed expression holds a value outside the enumeration.",
    "truth-value": "The byte of a _Bool object was written through another type (a union, a pointer, memcpy) or never got a value, and is "
    "neither 0 nor 1; reading such an object as a _Bool is undefined. Write it as a _Bool; in a harness, give it a value with nondet_bool().",
    "variable-argument": "va_arg reads an argument behind the list of parameters with another type than the caller passed, or reads more arguments than "
    "there are, which is undefined in C (C17 7.16.1.1). char, short, _Bool and comparisons arrive as int, float as double: write (float)va_arg(ap, double).",
    "reported-failure": "The harness ends this run with abort(), exit() or a return from main() with a status other than 0, as a test driver "
    "does for a failed check. If the harness only leaves out an input there (a failed malloc(), for example), it must end with exit(0) or return 0.",
    "string-literal": "A string literal or an object that is defined const is written, which is undefined in C and stops the compiled program. "
    'Copy it into an array or a variable first (char text[] = "...";).',
}

_SIGNED_OVERFLOW_HINT = "A signed integer operation overflows, which is undefined behaviour in C."
_FLOAT_CONVERSION_HINT = (
    "A floating-point value is converted to an integer type that cannot represent it, which is undefined behaviour "
    "in C (C17 6.3.1.4)."
)
_OPTIONAL_CHECK_WAYS = (
    " It is reported because the spec enables the optional `{check}` check. If the result is intended, {way}. Only the "
    "spec owner can drop `{check}`, from verification.checks and from contract.safety (needs a new approval)."
)


def _optional_check_hint(meaning: str, check: str) -> str:
    return meaning + _OPTIONAL_CHECK_WAYS.format(check=check, way=WAYS_TO_KEEP_AN_INTENDED_RESULT[check])


_OPTIONAL_CONVERSION_HINT = _optional_check_hint(
    "An integer is converted, perhaps by an explicit cast, to a type that cannot represent it. This is not undefined "
    "behaviour: C17 6.3.1.3 defines the result (implementation-defined for a signed target type).",
    "conversion",
)
_OPTIONAL_WRAP_HINT = _optional_check_hint(
    "An unsigned integer operation wraps around. This is not undefined behaviour: C17 6.2.5p9 defines the result.",
    "unsigned-overflow",
)

_COUNTEREXAMPLE_SCOPE = (
    "The counterexample is a concrete execution under CBMC's C semantics within the approved "
    "harness constraints and bounds; see the raw trace for every step."
)
_UNWIND_CONSEQUENCE = (
    "Executions beyond the bound were not explored, so the result is not sound for the whole input "
    "space. Raising the bound (verification.unwind / unwindset) changes the specification and "
    "requires a re-approved spec; it is not a defect of the code under test unless the loop "
    "should terminate sooner."
)
_REPEATED_ITERATIONS_NOTE = (
    "In the trace, the last {count} iteration(s) of this loop wrote the same values as the iteration before them, so "
    "they changed nothing for these inputs: check whether the loop makes progress before raising the bound."
)
_VACUITY_CONSEQUENCE = (
    "The harness assumptions (LEANC_ASSUME) or the code make this point "
    "unreachable, so every check after it holds vacuously and proves nothing. The harness or its "
    "assumptions must be reviewed (a change requires re-approval)."
)


def _dereference_hint(description: str) -> str:
    for marker, hint in _DEREFERENCE_HINTS:
        if marker in description:
            return hint
    return _GENERIC_DEREFERENCE_HINT


def _overflow_hint(description: str) -> str:
    operation = description.split(EXPRESSION_SEPARATOR, 1)[0]
    if "type conversion" in operation:
        return _FLOAT_CONVERSION_HINT if "float to" in operation else _OPTIONAL_CONVERSION_HINT
    if "unsigned" in operation:
        return _OPTIONAL_WRAP_HINT
    if "signed" in operation:
        return _SIGNED_OVERFLOW_HINT
    if "float" in operation:
        return "A floating-point operation overflows to infinity."
    return "An arithmetic overflow can occur."


def _hint(property_cls: str, description: str) -> str:
    lowered = description.lower()
    if property_cls == "pointer_dereference":
        return _dereference_hint(lowered)
    if property_cls == "overflow":
        return _overflow_hint(lowered)
    return _CLASS_HINTS.get(property_cls, "")


def _format_inputs(inputs: Iterable[CounterexampleInput], limit: int = MAX_EXPLAINED_INPUTS) -> str:
    items = list(inputs)
    parts = [f"{item.name} = {item.value}" for item in items[:limit]]
    if len(items) > limit:
        parts.append(f"... (+{len(items) - limit} more)")
    return ", ".join(parts)


def _explain_violation(failure: FailureReport, where: str) -> str:
    parts = [
        (
            f"CBMC found an execution of the approved harness that violates property "
            f"{failure.property_id or '?'} ({failure.description}){where}."
        )
    ]
    hint = _hint(property_class(failure.property_id, failure.description), failure.description)
    if hint:
        parts.append(hint)
    if failure.call_stack:
        parts.append(f"Call stack at the failure: {' -> '.join(failure.call_stack)}.")
    if failure.inputs:
        parts.append(f"Inputs leading to the failure: {_format_inputs(failure.inputs)}.")
    else:
        parts.append("No harness inputs could be extracted from the trace.")
    parts.append(_COUNTEREXAMPLE_SCOPE)
    return " ".join(parts)


def _explain_insufficient_unwind(failure: FailureReport, where: str, unwind: int | None, repeated: int) -> str:
    unwound = "recursion" if property_class(failure.property_id, failure.description) == "recursion" else "loop"
    bound = f"the unwind bound {unwind}" if unwind is not None else "the unwind bound"
    parts = [
        (
            f"CBMC's unwinding assertion {failure.property_id or '?'} for the {unwound}{where} failed: some execution "
            f"allowed by the harness needs more iterations than {bound} permits."
        )
    ]
    if failure.inputs:
        parts.append(f"For example: {_format_inputs(failure.inputs)}.")
    if repeated:
        parts.append(_REPEATED_ITERATIONS_NOTE.format(count=repeated))
    parts.append(_UNWIND_CONSEQUENCE)
    return " ".join(parts)


def explain_counterexample(
    failure: FailureReport, *, unwind: int | None = None, repeated_iterations: int = 0
) -> str:
    where = f" at {failure.location.short()}" if failure.location else ""
    if failure.kind == "counterexample":
        return _explain_violation(failure, where)
    if failure.kind == "unwind":
        return _explain_insufficient_unwind(failure, where, unwind, repeated_iterations)
    if failure.kind == "vacuity":
        return f"{failure.description}{where}. {_VACUITY_CONSEQUENCE}"
    rule = f" ({failure.property_id})" if failure.property_id else ""
    return f"{failure.tool} reported a {failure.kind} failure{rule}{where}: {failure.description}"
