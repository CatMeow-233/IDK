from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import KIND_KEY, NAME_KEY
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, CASTS, COMPOUND_ASSIGNMENT, PARENTHESES, REFERENCE, UNARY_OPERATOR, Unit, called_function, inner, nodes,
)
from leanc.rules.clang_tree import ENUM_DECL, INTEGERS, WIDE_INTEGERS, IntegerType, enumerators_of, spelled_type

__all__ = [
    "CONDITIONAL_ASSIGNED",
    "FLOAT_TO_NAMED_TYPE",
    "LONG_TO_FLOAT",
    "MAYBE_NAN_WIDENED",
    "MEMSET_VALUE",
    "ROUNDED_AFTER_THE_CHECK",
    "misread_conversions",
]

CONDITIONAL_ASSIGNED = (
    "Frama-C converts each arm of this conditional expression straight to the type of the assigned object and skips the common type "
    "of the two arms, so WP proves another value; give both arms one type, or store the conditional in a new variable of its own type first"
)
FLOAT_TO_NAMED_TYPE = (
    "Frama-C checks that a floating-point value fits an integer type only if the type is written without a typedef, an enum or typeof, so "
    "an overflow here goes unseen; convert to the plain type first, for example (int)x"
)
ROUNDED_AFTER_THE_CHECK = (
    "Frama-C checks that the exact result of this operation fits the integer type, but the program converts the rounded result, which can "
    "be just outside; store the result in a float or double variable first and convert the variable"
)
LONG_TO_FLOAT = (
    "WP rounds a 64-bit integer whose value it knows to double before it rounds it to float, which can give another float than the "
    "compiled program; convert to double, or convert a value of a 32-bit type"
)
MAYBE_NAN_WIDENED = (
    "WP takes the result of a float to double conversion for a number even if the float is a NaN, so a comparison of a NaN looks true; "
    "keep the computation in float (write 0.5f, not 0.5), or convert x * 1.0f, for which WP has to prove that x is a finite number"
)
MEMSET_VALUE = (
    "Frama-C's contract of memset compares every byte, read as a char, with the whole int value, so WP takes a value outside -128..127 for "
    "impossible and proves anything after the call; pass a number of that range or (signed char)value, which sets the same bytes"
)
MEMSET = frozenset({"memset", "__builtin_memset"})
MEMSET_VALUE_INDEX = 2
CHARACTER_VALUES = INTEGERS["signed char"].values
ASSIGNMENT = "="
COMMA = ","
MINUS, PLUS = "-", "+"
CONDITIONAL, SHORT_CONDITIONAL = "ConditionalOperator", "BinaryConditionalOperator"
FLOAT_TO_INTEGER, INTEGER_TO_FLOAT, BETWEEN_FLOATS, BETWEEN_INTEGERS = (
    "FloatingToIntegral", "IntegralToFloating", "FloatingCast", "IntegralCast"
)
CONVERSIONS_OF_NUMBERS = frozenset({INTEGER_TO_FLOAT, BETWEEN_FLOATS, BETWEEN_INTEGERS, FLOAT_TO_INTEGER})
SAME_VALUE = "NoOp"
EXPLICIT_CAST = "CStyleCastExpr"
WITHOUT_A_VARIABLE = frozenset({PARENTHESES, "GenericSelectionExpr", "ChooseExpr", "StmtExpr", "CompoundStmt"})
PASSED_THROUGH = WITHOUT_A_VARIABLE | {"ImplicitCastExpr"}
INTEGER_LITERALS = frozenset({"IntegerLiteral", "CharacterLiteral"})
FLOATING_LITERAL = "FloatingLiteral"
FLOAT = "float"
MANTISSA_BITS = {FLOAT: 24, "double": 53, "long double": 64}
CHECKED_ARITHMETIC = frozenset({"+", "-", "*", "/"})
KNOWN_INTEGERS = {**INTEGERS, **WIDE_INTEGERS}
MAX_EXACT_BITS = MANTISSA_BITS["double"]
QUALIFIERS_RE = re.compile(r"\b(?:const|volatile)\b ?")


def _constants(unit: Unit) -> dict[str, int]:
    return {constant["id"]: value for node in unit.nodes() if node[KIND_KEY] == ENUM_DECL for constant, value in enumerators_of(node)}


def _constant(node: dict, enumerators: dict[str, int]) -> int | None:
    while node[KIND_KEY] == PARENTHESES:
        [node] = inner(node)
    if node[KIND_KEY] in INTEGER_LITERALS:
        return int(node["value"])
    if node[KIND_KEY] == REFERENCE:
        return enumerators.get(node["referencedDecl"]["id"])
    if node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == MINUS:
        value = _constant(inner(node)[0], enumerators)
        return None if value is None else -value
    return None


def _exact_integers(floating: str) -> range:
    limit = 1 << MANTISSA_BITS[floating]
    return range(-limit, limit + 1)


def _holds(kind: IntegerType | str, values: range) -> bool:
    exact = _exact_integers(kind) if isinstance(kind, str) else kind.values
    return exact.start <= values.start and values.stop <= exact.stop


def _kind(name: str) -> IntegerType | str | None:
    return name if name in MANTISSA_BITS else KNOWN_INTEGERS.get(name)


def _same_result(source: str, common: str, target: str, constant: int | None) -> bool:
    before, between, after = map(_kind, (source, common, target))
    if common == target or isinstance(before, str):
        return True
    if constant is not None:
        values = range(constant, constant + 1)
    elif isinstance(before, IntegerType):
        values = before.values
    else:
        return source == target
    if between is not None and _holds(between, values):
        return isinstance(between, IntegerType) or isinstance(after, str) or (after is not None and _holds(after, values))
    return isinstance(between, IntegerType) and isinstance(after, IntegerType) and after.bits <= between.bits


def _arms_assigned(value: dict) -> Iterator[tuple[dict, list[dict]]]:
    pending = [value]
    while pending:
        node = pending.pop()
        kind = node[KIND_KEY]
        if kind in (CONDITIONAL, SHORT_CONDITIONAL):
            yield node, inner(node)[-2:]
        elif kind == BINARY_OPERATOR and node["opcode"] == COMMA:
            pending.append(inner(node)[-1])
        elif kind in PASSED_THROUGH:
            pending += inner(node)


def _source_of(arm: dict) -> dict:
    while arm[KIND_KEY] in CASTS and arm[KIND_KEY] != EXPLICIT_CAST and arm.get("castKind") in CONVERSIONS_OF_NUMBERS:
        [arm] = inner(arm)
    return arm


def _is_misread_conditional(assignment: dict, enumerators: dict[str, int]) -> bool:
    target, value = inner(assignment)
    for conditional, arms in _arms_assigned(value):
        for arm in arms:
            source = _source_of(arm)
            types = [spelled_type(node["type"]) for node in (source, conditional, target)]
            if source is not arm and not _same_result(*types, _constant(source, enumerators)):
                return True
    return False


def _is_floating(described: dict) -> bool:
    return spelled_type(described) in MANTISSA_BITS


def _converts_float_to_a_named_type(node: dict) -> bool:
    return node.get("castKind") == FLOAT_TO_INTEGER and QUALIFIERS_RE.sub("", node["type"]["qualType"]) not in KNOWN_INTEGERS


def _may_be_an_unrounded_result(value: dict) -> bool:
    kind, parts = value[KIND_KEY], inner(value)
    if kind == BINARY_OPERATOR and value["opcode"] == COMMA:
        return _may_be_an_unrounded_result(parts[-1])
    if kind in WITHOUT_A_VARIABLE or value.get("castKind") == SAME_VALUE or (kind == UNARY_OPERATOR and value["opcode"] == PLUS):
        return any(map(_may_be_an_unrounded_result, parts))
    return kind == BINARY_OPERATOR and value["opcode"] in CHECKED_ARITHMETIC


def _converts_an_unrounded_result(node: dict) -> bool:
    if node.get("castKind") == FLOAT_TO_INTEGER:
        return _may_be_an_unrounded_result(inner(node)[0])
    return node[KIND_KEY] == COMPOUND_ASSIGNMENT and _is_floating(node["computeResultType"]) and not _is_floating(node["type"])


def _rounds_a_long_to_float(node: dict) -> bool:
    if node.get("castKind") != INTEGER_TO_FLOAT or spelled_type(node["type"]) != FLOAT:
        return False
    source = KNOWN_INTEGERS.get(spelled_type(inner(node)[0]["type"]))
    return source is None or source.bits > MAX_EXACT_BITS


def _is_checked_to_be_finite(node: dict) -> bool:
    kind = node[KIND_KEY]
    if kind == PARENTHESES or node.get("castKind") == SAME_VALUE or (kind == UNARY_OPERATOR and node["opcode"] == PLUS):
        return _is_checked_to_be_finite(inner(node)[0])
    if kind == CONDITIONAL:
        return all(map(_is_checked_to_be_finite, inner(node)[1:]))
    return (
        kind in (FLOATING_LITERAL, COMPOUND_ASSIGNMENT)
        or node.get("castKind") in (INTEGER_TO_FLOAT, BETWEEN_FLOATS)
        or (kind == BINARY_OPERATOR and node["opcode"] in CHECKED_ARITHMETIC)
        or (kind == UNARY_OPERATOR and node["opcode"] == MINUS)
    )


def _widens_a_value_that_may_be_a_nan(node: dict) -> bool:
    if node[KIND_KEY] == COMPOUND_ASSIGNMENT:
        return spelled_type(node["type"]) == FLOAT != spelled_type(node["computeLHSType"])
    if node.get("castKind") != BETWEEN_FLOATS:
        return False
    [value] = inner(node)
    return spelled_type(value["type"]) == FLOAT and not _is_checked_to_be_finite(value)


def _is_a_character(argument: dict, enumerators: dict[str, int]) -> bool:
    value = _source_of(argument)
    constant, kind = _constant(value, enumerators), KNOWN_INTEGERS.get(spelled_type(value["type"]))
    return constant in CHARACTER_VALUES if constant is not None else kind is not None and _holds(INTEGERS["signed char"], kind.values)


def _memset_uses(unit: Unit, enumerators: dict[str, int]) -> Iterator[dict]:
    accepted: set[int] = set()
    for node in unit.nodes():
        if node[KIND_KEY] == CALL and called_function(node) in MEMSET and _is_a_character(inner(node)[MEMSET_VALUE_INDEX], enumerators):
            accepted |= {id(part) for part in nodes(inner(node)[0])}
        elif node[KIND_KEY] == REFERENCE and node["referencedDecl"].get(NAME_KEY) in MEMSET and id(node) not in accepted:
            yield node


def misread_conversions(unit: Unit) -> Iterator[tuple[dict, str]]:
    enumerators = _constants(unit)
    yield from ((node, MEMSET_VALUE) for node in _memset_uses(unit, enumerators))
    for node in unit.nodes():
        if node[KIND_KEY] == BINARY_OPERATOR and node["opcode"] == ASSIGNMENT and _is_misread_conditional(node, enumerators):
            yield node, CONDITIONAL_ASSIGNED
        if _converts_float_to_a_named_type(node):
            yield node, FLOAT_TO_NAMED_TYPE
        if _converts_an_unrounded_result(node):
            yield node, ROUNDED_AFTER_THE_CHECK
        if _rounds_a_long_to_float(node):
            yield node, LONG_TO_FLOAT
        if _widens_a_value_that_may_be_a_nan(node):
            yield node, MAYBE_NAN_WIDENED
