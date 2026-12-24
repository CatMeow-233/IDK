from __future__ import annotations

import math
from collections.abc import Iterator
from dataclasses import replace

from leanc.rules.clang_nodes import BINARY_OPERATOR, REFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, UNEVALUATED
from leanc.rules.clang_tree import (
    CASTS, COMPOUND_ASSIGNMENT, MEMBER, PARENTHESES, RefusedCode, Wrap, children, end_offset, nodes, source_offset, spelled_type, wrapped,
)
from leanc.rules.constant_values import DOUBLE, FLOAT, EvaluatedCode

__all__ = ["DIVIDED_IN_PLACE", "DIVIDED_VECTORS", "DIVIDEND", "RESERVED_NAME", "UNSURE_QUOTIENT", "quotient_checks"]

DIVIDEND, DIVISOR, QUOTIENT = "lean_c_dividend", "lean_c_divisor", "lean_c_quotient"
SMALLEST_NORMAL = {FLOAT: "0x1p-126f", DOUBLE: "0x1p-1022"}
SUFFIX = {FLOAT: "f", DOUBLE: ""}
SMALLEST_NORMAL_VALUE = {FLOAT: 2.0**-126, DOUBLE: 2.0**-1022}
SURE_DIVISOR = 0.5
EXACT_MANTISSAS = (0.0, 0.5)
INTEGER_TO_FLOAT, FLOAT_TO_FLOAT = "IntegralToFloating", "FloatingCast"
READ_AGAIN = CASTS | {
    REFERENCE, MEMBER, PARENTHESES, SUBSCRIPT, BINARY_OPERATOR, UNARY_OPERATOR, UNEVALUATED, "ConditionalOperator", "IntegerLiteral", "CharacterLiteral",
}
EFFECTS = STEPS | {"="}
VECTOR = "vector"
UNSURE_QUOTIENT = (
    "CBMC may round this quotient wrongly: the dividend can be a subnormal number (nearer to 0 than the smallest normal one) while the "
    "divisor lies between -0.5 and 0.5"
)
DIVIDED_IN_PLACE = (
    "CBMC may round the quotient of `{code}` wrongly (subnormal dividend, divisor between -0.5 and 0.5), and Lean C cannot check it in place; "
    "write `x = x / y` instead of `x /= y`"
)
DIVIDED_VECTORS = (
    "`{code}` divides vectors: CBMC may round an element wrongly (subnormal dividend, divisor between -0.5 and 0.5), and Lean C checks only the "
    "quotients of single numbers; divide the elements one by one"
)
RESERVED_NAME = f"the text holds a name that Lean C uses to check a quotient ({DIVIDEND}, {DIVISOR}, {QUOTIENT})"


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


def _divisions(code: EvaluatedCode) -> Iterator[tuple[dict, str]]:
    for node in code.executed:
        in_place = node["kind"] == COMPOUND_ASSIGNMENT and node["opcode"] == "/="
        if in_place or (node["kind"] == BINARY_OPERATOR and node["opcode"] == "/"):
            kind = spelled_type(node.get("computeResultType") or node.get("type"))
            if VECTOR in kind and any(name in kind for name in SMALLEST_NORMAL):
                raise code.refusal(DIVIDED_VECTORS, node)
            if kind in SMALLEST_NORMAL:
                yield node, kind


def _assertion(dividend: str, kind: str) -> str:
    suffix = SUFFIX[kind]
    is_subnormal = f"{dividend} != 0 && __CPROVER_fabs{suffix}({dividend}) < {SMALLEST_NORMAL[kind]}"
    is_small = f"{DIVISOR} != 0 && __CPROVER_fabs{suffix}({DIVISOR}) < {SURE_DIVISOR}{suffix}"
    return f'__CPROVER_assert(!({is_subnormal} && {is_small}), "{UNSURE_QUOTIENT}")'


def _may_be_read_again(place: dict) -> bool:
    return all(node["kind"] in READ_AGAIN and node.get("opcode") not in EFFECTS for node in nodes(place))


def _read_again(text: str, place: dict, inserted: tuple[Wrap, ...]) -> str:
    begin, end = source_offset(place), end_offset(place)
    inside = [replace(wrap, begin=wrap.begin - begin, end=wrap.end - begin) for wrap in inserted if begin <= wrap.begin and wrap.end <= end]
    return wrapped(text.encode("utf-8")[begin:end].decode("utf-8"), inside).replace("\n", " ")


def _in_place(code: EvaluatedCode, node: dict, kind: str, inserted: tuple[Wrap, ...]) -> Wrap:
    target, divisor = children(node)
    if not _may_be_read_again(target):
        raise code.refusal(DIVIDED_IN_PLACE, node)
    dividend = f"({kind})({_read_again(code.text, target, inserted)})"
    return Wrap(
        source_offset(divisor), end_offset(divisor), f"({{ {kind} {DIVISOR} = (", f"); {_assertion(dividend, kind)}; {DIVISOR}; }})"
    )


def _between(node: dict, kind: str) -> tuple[Wrap, Wrap]:
    dividend, divisor = children(node)
    return (
        Wrap(source_offset(dividend), end_offset(dividend), f"({{ {kind} {DIVIDEND} = (", f"), {DIVISOR}, {QUOTIENT} = {DIVIDEND}"),
        Wrap(source_offset(divisor), end_offset(divisor), f"({DIVISOR} = (", f")); {_assertion(DIVIDEND, kind)}; {QUOTIENT}; }})"),
    )


def quotient_checks(code: EvaluatedCode, inserted: tuple[Wrap, ...]) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    for node, kind in _divisions(code):
        dividend, divisor = children(node)
        if _is_never_subnormal(code, dividend, kind) or _is_a_sure_divisor(code, divisor):
            continue
        if node["kind"] == COMPOUND_ASSIGNMENT:
            checks.append(_in_place(code, node, kind, inserted))
        else:
            checks += _between(node, kind)
    if checks and any(name in code.text for name in (DIVIDEND, DIVISOR, QUOTIENT)):
        raise RefusedCode(RESERVED_NAME)
    return tuple(checks)
