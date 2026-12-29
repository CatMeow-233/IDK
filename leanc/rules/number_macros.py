from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules.clang_nodes import CALL, UNARY_OPERATOR, called_function
from leanc.rules.clang_tree import (
    CASTS, PARENTHESES, MisreadCode, Wrap, children, end_offset, shown_code, source_offset, spelled_type,
)
from leanc.rules.constant_values import DOUBLE, FLOAT, SIGNS, EvaluatedCode
from leanc.rules.float_quotients import may_be_read_again
from leanc.rules.inserted_checks import CHECKED_VALUE, LEFT_VALUE, RIGHT_VALUE, instead_of
from leanc.rules.union_arrays import ADDED_MEMBER

__all__ = ["NAN_WITH_OTHER_BITS", "number_macros"]

INFINITE = {"__builtin_inff": "__CPROVER_inff()", "__builtin_huge_valf": "__CPROVER_inff()", "__builtin_huge_val": "__CPROVER_inf()"}
NOT_A_NUMBER = frozenset({"__builtin_nanf", "nanf", "__builtin_nan", "nan"})
IS_FINITE = "__builtin_isfinite"
FINITE = {FLOAT: "__CPROVER_isfinitef", DOUBLE: "__CPROVER_isfinited"}
READ_SEVERAL_TIMES = frozenset({"__builtin_isinf_sign", "__builtin_fpclassify"})
COMPARED = {
    "__builtin_isgreater": f"{LEFT_VALUE} > {RIGHT_VALUE}",
    "__builtin_isgreaterequal": f"{LEFT_VALUE} >= {RIGHT_VALUE}",
    "__builtin_isless": f"{LEFT_VALUE} < {RIGHT_VALUE}",
    "__builtin_islessequal": f"{LEFT_VALUE} <= {RIGHT_VALUE}",
    "__builtin_islessgreater": f"{LEFT_VALUE} < {RIGHT_VALUE} || {LEFT_VALUE} > {RIGHT_VALUE}",
    "__builtin_isunordered": f"{LEFT_VALUE} != {LEFT_VALUE} || {RIGHT_VALUE} != {RIGHT_VALUE}",
}
REWRITTEN = COMPARED.keys() | INFINITE | NOT_A_NUMBER | READ_SEVERAL_TIMES | {IS_FINITE}
BITS, NUMBER = f"{ADDED_MEMBER}bits", f"{ADDED_MEMBER}number"
QUIET_NAN = {FLOAT: ("unsigned int", 0x7FC00000, 32, "U"), DOUBLE: ("unsigned long", 0x7FF8000000000000, 64, "UL")}
NEGATIVE = "-"
NAN_WITH_OTHER_BITS = 'CBMC computes `{code}` as a division by zero, and Lean C knows only the bits of the NaN of an empty text; write NAN or nan("")'
_EMPTY_TEXT_RE = re.compile(r'\w+\s*\(\s*(?:""\s*)*\)')


def _with_these_bits(kind: str, is_negative: bool) -> str:
    integer, bits, width, suffix = QUIET_NAN[kind]
    return f"((union {{ {integer} {BITS}; {kind} {NUMBER}; }}){bits | is_negative << width - 1:#x}{suffix}).{NUMBER}"


def _not_a_number(code: EvaluatedCode, call: dict, around: dict[int, dict]) -> Iterator[Wrap]:
    kind, whole, is_negative, is_computed = spelled_type(call["type"]), call, False, False
    if _EMPTY_TEXT_RE.fullmatch(code.text.encode("utf-8")[source_offset(call) : end_offset(call)].decode("utf-8")) is None:
        raise MisreadCode(NAN_WITH_OTHER_BITS.format(code=shown_code(code.text, call)), source_offset(call))
    while (user := around[id(whole)])["kind"] in CASTS | {PARENTHESES, UNARY_OPERATOR} and spelled_type(user.get("type")) in QUIET_NAN:
        if user["kind"] == UNARY_OPERATOR and user["opcode"] not in SIGNS:
            break
        is_computed |= user["kind"] == UNARY_OPERATOR or spelled_type(user["type"]) != spelled_type(whole["type"])
        whole, is_negative = user, is_negative ^ (user.get("opcode") == NEGATIVE)
    if is_computed:
        result = spelled_type(whole["type"])
        yield Wrap(source_offset(whole), end_offset(whole), f"(1 ? {_with_these_bits(result, is_negative)} : ({result})(", "))")
    yield instead_of(source_offset(call), end_offset(call), _with_these_bits(kind, is_negative=False))


def _name(call: dict, code: str) -> Wrap:
    function = children(call)[0]
    return instead_of(source_offset(function), end_offset(function), code)


def _compared(call: dict, condition: str) -> tuple[Wrap, ...]:
    _, left, right = children(call)
    kind = spelled_type(left["type"])
    return (
        instead_of(source_offset(call), source_offset(left), f"({{ {kind} {LEFT_VALUE} = ("),
        instead_of(end_offset(left), source_offset(right), f"), {RIGHT_VALUE} = ("),
        instead_of(end_offset(right), end_offset(call), f"); (int)({condition}); }})"),
    )


def _read_once(code: EvaluatedCode, call: dict) -> tuple[Wrap, ...]:
    _, *others, number = children(call)
    if may_be_read_again(number):
        return ()
    before, (begin, end) = source_offset(others[0]) if others else source_offset(number), (source_offset(number), end_offset(number))
    given = code.text.encode("utf-8")[before:begin].decode("utf-8").replace("\n", " ")
    return (
        instead_of(source_offset(call), begin, f"({{ {spelled_type(number['type'])} {CHECKED_VALUE} = ("),
        instead_of(end, end_offset(call), f"); {called_function(call)}({given}{CHECKED_VALUE}); }})"),
    )


def number_macros(code: EvaluatedCode) -> tuple[Wrap, ...]:
    calls = [node for node, _ in code.evaluated if node["kind"] == CALL and called_function(node) in REWRITTEN]
    around = {id(part): node for node, _ in code.evaluated for part in children(node)} if calls else {}
    found: list[Wrap] = []
    for call in calls:
        name = str(called_function(call))
        if name in NOT_A_NUMBER:
            found += _not_a_number(code, call, around)
        elif name in INFINITE:
            found.append(instead_of(source_offset(call), end_offset(call), INFINITE[name]))
        elif name == IS_FINITE:
            found += [_name(call, FINITE[kind]) for part in children(call)[1:] if (kind := spelled_type(part["type"])) in FINITE]
        elif name in READ_SEVERAL_TIMES:
            found += _read_once(code, call)
        else:
            found += _compared(call, COMPARED[name])
    return tuple(found)
