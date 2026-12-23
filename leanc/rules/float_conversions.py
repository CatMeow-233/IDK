from __future__ import annotations

import operator
import re
from collections.abc import Iterator

from leanc.rules.c_text import FLOAT_CONSTANT, WORD_RE
from leanc.rules.clang_tree import (
    CASTS,
    COMPOUND_ASSIGNMENT,
    CONSTANT_EXPR,
    INTEGERS,
    PARENTHESES,
    WIDE_INTEGERS,
    IntegerType,
    RefusedCode,
    Wrap,
    children,
    end_offset,
    shown_code,
    source_offset,
    spelled_type,
)

__all__ = ["OUT_OF_RANGE", "float_to_integer_checks", "may_convert_a_float"]

FLOAT_TO_INTEGER = "FloatingToIntegral"
FUNCTION_DECL = "FunctionDecl"
VARIABLE = "VarDecl"
STATIC = "static"
SIZE_EXPR = "UnaryExprOrTypeTraitExpr"
LITERALS = frozenset({"FloatingLiteral", "IntegerLiteral"})
FLOATS = frozenset({"float", "double"})
CONVERTED_INTEGERS = INTEGERS | WIDE_INTEGERS
MANTISSA_BITS = 53
CHECKED_VALUE = "lean_c_value"
OUT_OF_RANGE = "arithmetic overflow on float to integer type conversion (the value does not fit the type, or is not a number)"
OPERATIONS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": operator.truediv}
IN_PLACE = "`{code}` converts a floating-point value in place, which Lean C cannot check; write `x = x + y` instead of `x += y`"
OUTSIDE = "`{code}` converts a constant that does not fit the integer type, which is undefined"
UNKNOWN = (
    "Lean C cannot tell whether the value of `{code}` fits the integer type (a constant outside a function, or an unusual type); "
    "write an integer constant"
)
_FLOAT_BUILTIN = r"__builtin_(?!va_|bswap|expect|clz|ctz|popcount|offsetof|free)"
_FLOAT_RE = re.compile(rf"(?<![\w$])(?:(?:float|(?<!long )double|_Float\d+|__float128)(?![\w$])|{_FLOAT_BUILTIN})|{FLOAT_CONSTANT}")
_STATEMENT_RE = re.compile(r"[^;{}]++(?P<closed>;)?")
_EXTERN_RE = re.compile(r"(?<![\w$])extern(?![\w$])(?P<declared>[^(]*)")


def may_convert_a_float(code: str) -> bool:
    declared: list[str] = []

    def without_floats(statement: re.Match[str]) -> str:
        declaration = _EXTERN_RE.search(statement.group())
        if statement["closed"] is None or declaration is None or _FLOAT_RE.search(statement.group()) is None:
            return statement.group()
        declared.append(declaration["declared"].replace("*", " ").replace(";", " "))
        return ";"

    code = _STATEMENT_RE.sub(without_floats, code)
    if _FLOAT_RE.search(code) is not None:
        return True
    names = {"".join(words.split()[-1:]) for words in declared}
    is_plain = all(name.isidentifier() and _FLOAT_RE.fullmatch(name) is None for name in names) and "," not in "".join(declared)
    return not is_plain or not names.isdisjoint(WORD_RE.findall(code))


def _constant(node: dict) -> float | None:
    if node["kind"] in LITERALS:
        return float(node["value"])
    values = [_constant(part) for part in children(node)]
    if None in values or not values:
        return None
    is_float = spelled_type(node.get("type")) in FLOATS
    if node["kind"] == PARENTHESES or (node["kind"] in CASTS and is_float):
        return values[0]
    if len(values) == 1:
        return {"-": -values[0], "+": values[0]}.get(node.get("opcode"))
    return OPERATIONS[node["opcode"]](*values) if is_float and node.get("opcode") in OPERATIONS and values[1:] != [0.0] else None


def _conversions(root: dict) -> Iterator[tuple[dict, bool]]:
    pending = [(root, True)]
    while pending:
        node, is_constant = pending.pop()
        if node["kind"] == SIZE_EXPR:
            continue
        if node["kind"] == FUNCTION_DECL:
            is_constant = False
        elif node["kind"] == CONSTANT_EXPR or (node["kind"] == VARIABLE and node.get("storageClass") == STATIC):
            is_constant = True
        yield node, is_constant
        pending.extend((child, is_constant) for child in reversed(children(node)))


def _is_floating(described: object) -> bool:
    return any(spelled_type(described).endswith(name) for name in ("float", "double", "_Float16", "__float128"))


def _refusal(why: str, text: str, node: dict) -> RefusedCode:
    return RefusedCode(why.format(code=shown_code(text, node)), source_offset(node))


def _range_test(name: str, kind: IntegerType) -> str:
    low, stop = kind.values.start, kind.values.stop
    above = f"> {low - 1}.0" if low == 0 or kind.bits < MANTISSA_BITS else f">= {low}.0"
    return f"{name} {above} && {name} < {stop}.0"


def float_to_integer_checks(root: dict, text: str) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    for node, is_constant in _conversions(root):
        kind = CONVERTED_INTEGERS.get(spelled_type(node.get("type")))
        if node["kind"] == COMPOUND_ASSIGNMENT and _is_floating(node.get("computeResultType")) and not _is_floating(node.get("type")):
            raise _refusal(IN_PLACE, text, node)
        if node.get("castKind") != FLOAT_TO_INTEGER:
            continue
        [operand] = children(node)
        value = _constant(operand)
        if kind is None or (value is None and (is_constant or spelled_type(operand.get("type")) not in FLOATS)):
            raise _refusal(UNKNOWN, text, node)
        if value is None:
            opening = f"({{ double {CHECKED_VALUE} = ("
            closing = f'); __CPROVER_assert({_range_test(CHECKED_VALUE, kind)}, "{OUT_OF_RANGE}"); {CHECKED_VALUE}; }})'
            checks.append(Wrap(source_offset(operand), end_offset(operand), opening, closing))
        elif not kind.values.start - 1 < value < kind.values.stop:
            raise _refusal(OUTSIDE, text, node)
    if checks and CHECKED_VALUE in text:
        raise RefusedCode(f"the text holds the name {CHECKED_VALUE}, which Lean C uses to check a conversion")
    return tuple(checks)
