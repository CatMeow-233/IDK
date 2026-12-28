from __future__ import annotations

import math
from collections.abc import Iterator
from ctypes import c_float
from dataclasses import replace
from fractions import Fraction
from itertools import chain
from typing import NamedTuple

from leanc.rules.clang_nodes import BINARY_OPERATOR, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED
from leanc.rules.clang_tree import (
    CASTS, COMPOUND_ASSIGNMENT, MEMBER, PARENTHESES, Wrap, children, end_offset, nodes, source_offset, spelled_type, wrapped,
)
from leanc.rules.constant_values import DOUBLE, FLOAT, EvaluatedCode
from leanc.rules.inserted_checks import INSERTED_PREFIX, copied, taken_out
from leanc.rules.library_models import EXACT_QUOTIENTS

__all__ = [
    "DIVIDED_IN_PLACE", "DIVIDED_VECTORS", "DIVIDEND", "DIVISOR", "UNSURE_QUOTIENT", "is_folded_wrongly", "may_be_read_again", "quotient_checks", "quotient_in_place",
    "read_again",
]


class Mantissa(NamedTuple):
    bits: int
    smallest_exponent: int


DIVIDEND, DIVISOR, QUOTIENT = f"{INSERTED_PREFIX}dividend", f"{INSERTED_PREFIX}divisor", f"{INSERTED_PREFIX}quotient"
SMALLEST_NORMAL = {FLOAT: "0x1p-126f", DOUBLE: "0x1p-1022"}
SUFFIX = {FLOAT: "f", DOUBLE: ""}
SMALLEST_NORMAL_VALUE = {FLOAT: 2.0**-126, DOUBLE: 2.0**-1022}
SURE_DIVISOR = 0.5
MANTISSA = {FLOAT: Mantissa(23, -126), DOUBLE: Mantissa(52, -1022)}
BEYOND_EVERY_DOUBLE = 2**1024
WIDER = {FLOAT: DOUBLE, DOUBLE: "__float128"}
EXACT_QUOTIENT = dict(zip((FLOAT, DOUBLE), EXACT_QUOTIENTS))
EXACT_MANTISSAS = (0.0, 0.5)
ANY_VALUE, ANY_BYTE = f"{INSERTED_PREFIX}any", f"{INSERTED_PREFIX}byte"
HIDDEN_FROM_SYMEX = f"); unsigned char {ANY_BYTE}; ({ANY_BYTE} & 1) == 2 ? {ANY_VALUE} : {DIVISOR}; }})"
INTEGER_TO_FLOAT, FLOAT_TO_FLOAT = "IntegralToFloating", "FloatingCast"
READ_AGAIN = CASTS | {
    REFERENCE, MEMBER, PARENTHESES, SUBSCRIPT, BINARY_OPERATOR, UNARY_OPERATOR, UNEVALUATED, "ConditionalOperator", "IntegerLiteral", "CharacterLiteral",
    "FloatingLiteral",
}
EFFECTS = STEPS | {"="}
VECTOR = "vector"
UNSURE_QUOTIENT = (
    "CBMC may round this quotient wrongly: the dividend can be a subnormal number (nearer to 0 than the smallest normal one) while the "
    "divisor lies between -0.5 and 0.5"
)
DIVIDED_IN_PLACE = (
    "CBMC may round the quotient of `{code}` wrongly (subnormal dividend, divisor between -0.5 and 0.5), and Lean C "
    "cannot check it in place; write `x = x / y` instead of `x /= y`"
)
DIVIDED_VECTORS = (
    "`{code}` divides vectors: CBMC may round an element wrongly (subnormal dividend, divisor between -0.5 and 0.5), and Lean C checks only the "
    "quotients of single numbers; divide the elements one by one"
)


def _is_whole(node: dict) -> bool:
    while node["kind"] == PARENTHESES or node.get("castKind") == FLOAT_TO_FLOAT:
        [node] = children(node)
    return node.get("castKind") == INTEGER_TO_FLOAT


def _comes_from_a_float(node: dict) -> bool:
    while node["kind"] == PARENTHESES:
        [node] = children(node)
    return node.get("castKind") == FLOAT_TO_FLOAT and spelled_type(children(node)[0].get("type")) == FLOAT


def _is_never_subnormal(code: EvaluatedCode, dividend: dict, kind: str) -> bool:
    if spelled_type(dividend.get("type")) != kind:
        return True
    value = code.value(dividend)
    if value is not None:
        return value == 0 or not abs(value) < SMALLEST_NORMAL_VALUE[kind]
    return _is_whole(dividend) or (kind == DOUBLE and _comes_from_a_float(dividend))


def _is_a_sure_divisor(code: EvaluatedCode, divisor: dict) -> bool:
    value = code.value(divisor)
    if value is not None:
        return not abs(value) < SURE_DIVISOR or abs(math.frexp(value)[0]) in EXACT_MANTISSAS
    return _is_whole(divisor)


def _divisions(code: EvaluatedCode) -> Iterator[tuple[dict, str, bool]]:
    for node, is_constant in code.evaluated:
        in_place = node["kind"] == COMPOUND_ASSIGNMENT and node["opcode"] == "/=" and spelled_type(node.get("type")) not in code.integers
        if in_place or (node["kind"] == BINARY_OPERATOR and node["opcode"] == "/"):
            kind = spelled_type(node.get("computeResultType") or node.get("type"))
            if VECTOR in kind and not is_constant and any(name in kind for name in SMALLEST_NORMAL):
                raise code.refusal(DIVIDED_VECTORS, node)
            if kind in SMALLEST_NORMAL:
                yield node, kind, is_constant


def is_folded_wrongly(dividend: float, divisor: float, kind: str) -> bool:
    if not divisor or not math.isfinite(dividend) or not math.isfinite(divisor):
        return False
    (numerator, unit), (denominator, other) = (_significand(abs(value), kind) for value in (dividend, divisor))
    scale, more_bits = Fraction(2) ** (unit - other), 2 * MANTISSA[kind].bits
    exact, folded = Fraction(numerator, denominator) * scale, Fraction((numerator << more_bits) // denominator, 1 << more_bits) * scale
    return exact < BEYOND_EVERY_DOUBLE and _rounded(exact, kind) != _rounded(folded, kind)


def _significand(value: float, kind: str) -> tuple[int, int]:
    bits, smallest_exponent = MANTISSA[kind]
    unit = max(math.frexp(value)[1] - 1, smallest_exponent) - bits
    return int(Fraction(value) / Fraction(2) ** unit), unit


def _rounded(value: Fraction, kind: str) -> float:
    return float(value) if kind == DOUBLE else c_float(float(value)).value


def _may_be_folded_wrongly(code: EvaluatedCode, dividend: dict, divisor: dict, kind: str) -> bool:
    values = code.value(dividend), code.value(divisor)
    if None not in values:
        return is_folded_wrongly(*map(float, values), kind)
    return values[0] != 0 and (values[1] is None or abs(math.frexp(values[1])[0]) not in EXACT_MANTISSAS)


def _assertion(kind: str) -> str:
    suffix = SUFFIX[kind]
    is_subnormal = f"{DIVIDEND} != 0 && __CPROVER_fabs{suffix}({DIVIDEND}) < {SMALLEST_NORMAL[kind]}"
    is_small = f"{DIVISOR} != 0 && __CPROVER_fabs{suffix}({DIVISOR}) < {SURE_DIVISOR}{suffix}"
    return f'__CPROVER_assert(!({is_subnormal} && {is_small}), "{UNSURE_QUOTIENT}"); '


def _exact(kind: str) -> str:
    function = EXACT_QUOTIENT[kind]
    return f"{kind} {function}({kind}, {kind}, {kind}); {function}({DIVIDEND}, {DIVISOR}, {QUOTIENT}); }})"


def may_be_read_again(place: dict) -> bool:
    return all(node["kind"] in READ_AGAIN and node.get("opcode") not in EFFECTS for node in nodes(place))


def read_again(text: str, place: dict, inserted: tuple[Wrap, ...]) -> str:
    begin, end = source_offset(place), end_offset(place)
    inside = [replace(wrap, begin=wrap.begin - begin, end=wrap.end - begin) for wrap in inserted if begin <= wrap.begin and wrap.end <= end]
    return copied(wrapped(text.encode("utf-8")[begin:end].decode("utf-8"), inside).replace("\n", " "))


def quotient_in_place(kind: str, dividend: str, assertion: str = "") -> tuple[str, str]:
    return f"({{ {kind} {DIVISOR} = (", f"), {DIVIDEND} = ({dividend}), {QUOTIENT} = {DIVIDEND} / {DIVISOR}; {assertion}{_exact(kind)}"


def _in_place(code: EvaluatedCode, node: dict, kind: str, assertion: str, inserted: tuple[Wrap, ...]) -> tuple[Wrap, ...]:
    target, divisor = children(node)
    slash = taken_out(code.text.encode("utf-8"), end_offset(target), source_offset(divisor), node["opcode"])
    if not assertion and not may_be_read_again(target):
        return (Wrap(source_offset(divisor), end_offset(divisor), f"({{ {kind} {ANY_VALUE}, {DIVISOR} = (", HIDDEN_FROM_SYMEX),)
    if slash is None or not may_be_read_again(target):
        raise code.refusal(DIVIDED_IN_PLACE, node)
    around = quotient_in_place(kind, read_again(code.text, target, inserted), assertion)
    return slash, Wrap(source_offset(divisor), end_offset(divisor), *around)


def _between(node: dict, kind: str, assertion: str) -> tuple[Wrap, Wrap]:
    dividend, divisor = children(node)
    return (
        Wrap(source_offset(dividend), end_offset(dividend), f"({{ {kind} {DIVIDEND} = (", f"), {DIVISOR}, {QUOTIENT} = {DIVIDEND}"),
        Wrap(source_offset(divisor), end_offset(divisor), f"({DIVISOR} = (", f")); {assertion}{_exact(kind)}"),
    )


def _constant_quotient(code: EvaluatedCode, node: dict, kind: str) -> tuple[Wrap, ...]:
    values = [code.value(operand) for operand in children(node)]
    begin, end = source_offset(node), end_offset(node)
    if None not in values:
        is_wrong = is_folded_wrongly(*map(float, values), kind)
        return (Wrap(begin, end, "(0 ? ", f" : {code.value(node).hex()}{SUFFIX[kind]})"),) if is_wrong else ()
    wider = f"({WIDER[kind]})("
    return (Wrap(begin, end, f"(({kind})(", "))"), *(Wrap(source_offset(part), end_offset(part), wider, ")") for part in children(node)))


def _assertion_of(code: EvaluatedCode, node: dict, kind: str) -> str | None:
    dividend, divisor = children(node)
    if not _may_be_folded_wrongly(code, dividend, divisor, kind):
        return None
    return "" if _is_never_subnormal(code, dividend, kind) or _is_a_sure_divisor(code, divisor) else _assertion(kind)


def quotient_checks(code: EvaluatedCode, inserted: tuple[Wrap, ...]) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    in_place: list[tuple[dict, str, str]] = []
    for node, kind, is_constant in _divisions(code):
        assertion = None if is_constant else _assertion_of(code, node, kind)
        if is_constant:
            checks += _constant_quotient(code, node, kind)
        elif assertion is not None and node["kind"] == COMPOUND_ASSIGNMENT:
            in_place.append((node, kind, assertion))
        elif assertion is not None:
            checks += _between(node, kind, assertion)
    beside = (*checks, *inserted)
    return *checks, *chain.from_iterable(_in_place(code, *division, beside) for division in in_place)
