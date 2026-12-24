from __future__ import annotations

from collections.abc import Collection, Iterator, Mapping

from leanc.lang.clang_ast import KIND_KEY, PLACE_KEY
from leanc.rules.clang_nodes import PARENTHESES, REFERENCE, UNARY_OPERATOR, Unit, inner
from leanc.rules.clang_tree import CASTS, ENUM_CONSTANT_DECL, INT, IntegerType, integer_types, spelled_type
from leanc.rules.unmodelled_c import UnmodelledCode

__all__ = ["INTO_AN_ENUM", "INTO_A_WIDER_UNSIGNED_TYPE", "UNSIGNED_NEGATION", "wraps_and_conversions_without_a_goal"]

UNSIGNED_OVERFLOW, CONVERSION = "unsigned-overflow", "conversion"
INTEGRAL_CAST = "IntegralCast"
LITERALS = frozenset({"IntegerLiteral", "CharacterLiteral"})
INTEGERS = integer_types(char_is_unsigned=False)
UNSIGNED_NEGATION = (
    "WP makes no goal for the wrap-around of this unsigned negation (check unsigned-overflow of the spec); write a subtraction, for example "
    "`0u - x`"
)
INTO_A_WIDER_UNSIGNED_TYPE = (
    "WP makes no goal for a negative value converted to a wider unsigned type (check conversion of the spec); convert it to the unsigned "
    "type of its own size first, for example (size_t)(unsigned int)n"
)
INTO_AN_ENUM = (
    "WP makes no goal for a value converted to an enum type (check conversion of the spec); compare the value with the enumerators and "
    "assign those"
)


def _is_never_negative(node: dict) -> bool:
    if node[KIND_KEY] in LITERALS:
        return int(node["value"]) >= 0
    kind = INTEGERS.get(spelled_type(node.get("type")))
    if kind is not None and not kind.signed:
        return True
    return (node[KIND_KEY] in CASTS or node[KIND_KEY] == PARENTHESES) and _keeps_the_value(node, kind) and _is_never_negative(*inner(node))


def _keeps_the_value(node: dict, kind: IntegerType | None) -> bool:
    [operand] = inner(node)
    source = INTEGERS.get(spelled_type(operand.get("type")))
    return node[KIND_KEY] == PARENTHESES or (kind is not None and source is not None and kind.bits > source.bits)


def _is_an_enumerator(node: dict) -> bool:
    while node[KIND_KEY] in CASTS or node[KIND_KEY] == PARENTHESES:
        [node] = inner(node)
    return node[KIND_KEY] in LITERALS or (
        node[KIND_KEY] == REFERENCE and (node.get("referencedDecl") or {}).get(KIND_KEY) == ENUM_CONSTANT_DECL
    )


def _unreported_conversion(node: dict) -> str | None:
    [operand] = inner(node)
    target, source = INTEGERS.get(spelled_type(node.get("type"))), INTEGERS.get(spelled_type(operand.get("type")), INT)
    if target is None:
        return None if _is_an_enumerator(operand) else INTO_AN_ENUM
    widens = source.signed and not target.signed and target.bits > source.bits
    return INTO_A_WIDER_UNSIGNED_TYPE if widens and not _is_never_negative(operand) else None


def _found(unit: Unit, checks: Collection[str]) -> Iterator[UnmodelledCode]:
    for node in unit.nodes():
        if node.get("castKind") == INTEGRAL_CAST and CONVERSION in checks:
            problem = _unreported_conversion(node)
            if problem is not None:
                yield UnmodelledCode(*node[PLACE_KEY], problem)
        elif node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == "-" and UNSIGNED_OVERFLOW in checks:
            kind = INTEGERS.get(spelled_type(node.get("type")))
            if kind is not None and not kind.signed:
                yield UnmodelledCode(*node[PLACE_KEY], UNSIGNED_NEGATION)


def wraps_and_conversions_without_a_goal(declarations: Mapping[str, list[dict]], checks: Collection[str]) -> list[UnmodelledCode]:
    return sorted({found for name, declared in declarations.items() for found in _found(Unit(name, declared), checks)})
