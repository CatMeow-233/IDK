from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass

from leanc.lang.clang_ast import INNER_KEY, KIND_KEY, PLACE_KEY
from leanc.rules.clang_nodes import BINARY_OPERATOR, PARENTHESES, UNARY_OPERATOR, Unit, inner
from leanc.rules.clang_tree import CASTS, COMPOUND_ASSIGNMENT, IntegerType, holds, integer_types, spelled_type
from leanc.rules.constant_values import FLOATING_TYPES, FLOAT_TO_INTEGER, Constants
from leanc.rules.enum_operands import enum_types
from leanc.rules.unmodelled_c import UnmodelledCode
from leanc.rules.unused_values import expressions_that_frama_c_drops

__all__ = [
    "DROPPED", "FLOATING_INTO_AN_ENUM", "FROM_AN_ENUM", "INTO_AN_ENUM", "INTO_A_WIDER_UNSIGNED_TYPE", "UNSIGNED_NEGATION",
    "code_without_a_goal",
]

UNSIGNED_OVERFLOW, CONVERSION = "unsigned-overflow", "conversion"
INTEGRAL_CAST = "IntegralCast"
CONDITIONAL = "ConditionalOperator"
POINTER_MARK = "*"
TRUTH_OPERATORS = frozenset({"==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"})
KEEP_THE_SIGN = frozenset({"+", "*", "/", "%", "&", "|", "^", "<<", ">>"})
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
FROM_AN_ENUM = (
    "WP makes no goal for a value of an enum type converted to a type that does not hold every value of it (check conversion of the spec); "
    "convert it to long first, for example (unsigned char)(long)level"
)
FLOATING_INTO_AN_ENUM = (
    "WP makes no goal for a floating-point value converted to an enum type, which is undefined if the value does not fit; convert it to an "
    "integer type first, compare it with the enumerators and assign those"
)
DROPPED = (
    "Frama-C drops this expression, whose value is not used, so WP makes no goal for its errors (a division by zero, an overflow, a read "
    "outside an object); delete it or store its value"
)


def _is_integral(described: object) -> bool:
    spelled = spelled_type(described)
    return spelled not in FLOATING_TYPES and not spelled.endswith(POINTER_MARK)


@dataclass(frozen=True)
class _Conversions:
    constants: Constants
    enum_type: Callable[[str], IntegerType | None]

    @classmethod
    def of(cls, unit: Unit) -> _Conversions:
        root = {KIND_KEY: "TranslationUnitDecl", INNER_KEY: unit.declarations}
        return cls(Constants.of(root, INTEGERS), enum_types(root))

    def type_of(self, described: object) -> IntegerType | None:
        spelled = spelled_type(described)
        return INTEGERS.get(spelled) or self.enum_type(spelled)

    def is_never_negative(self, node: dict) -> bool:
        value, kind, parts = self.constants.value(node), self.type_of(node.get("type")), inner(node)
        if value is not None:
            return value >= 0
        if (kind is not None and not kind.signed) or node.get("opcode") in TRUTH_OPERATORS:
            return True
        if node[KIND_KEY] == BINARY_OPERATOR:
            return node["opcode"] in KEEP_THE_SIGN and all(map(self.is_never_negative, parts))
        if node[KIND_KEY] == CONDITIONAL:
            return all(map(self.is_never_negative, parts[1:]))
        return node[KIND_KEY] in CASTS | {PARENTHESES} and self.keeps_the_value(kind, *parts) and self.is_never_negative(*parts)

    def keeps_the_value(self, kind: IntegerType | None, operand: dict) -> bool:
        source = self.type_of(operand.get("type"))
        return kind is not None and source is not None and holds(kind.values, source.values)

    def values_of(self, operand: dict, kind: IntegerType) -> range:
        value = self.constants.value(operand)
        if isinstance(value, int):
            return range(value, value + 1)
        return range(kind.values.stop) if self.is_never_negative(operand) else kind.values

    def unreported(self, target_type: object, source_type: object, operand: dict | None = None) -> str | None:
        target, source = self.type_of(target_type), self.type_of(source_type)
        if target is not None and source is not None:
            converted = source.values if operand is None else self.values_of(operand, source)
            if holds(target.values, converted):
                return None
        if target is None or target.enum:
            return INTO_AN_ENUM
        if source is None or source.enum:
            return FROM_AN_ENUM
        return INTO_A_WIDER_UNSIGNED_TYPE if source.signed and not target.signed and target.bits > source.bits else None

    def in_place(self, node: dict) -> Iterator[str | None]:
        [changed, _] = inner(node)
        kept, computed, result = node.get("type"), node.get("computeLHSType"), node.get("computeResultType")
        if all(map(_is_integral, (kept, computed, result))):
            yield self.unreported(computed, kept, changed)
            yield self.unreported(kept, result)

    def without_a_goal(self, node: dict) -> Iterator[str | None]:
        if node.get("castKind") == INTEGRAL_CAST:
            [operand] = inner(node)
            yield self.unreported(node.get("type"), operand.get("type"), operand)
        elif node[KIND_KEY] == COMPOUND_ASSIGNMENT:
            yield from self.in_place(node)


def _is_a_floating_value_as_an_enum(node: dict) -> bool:
    is_converted = node.get("castKind") == FLOAT_TO_INTEGER or spelled_type(node.get("computeResultType")) in FLOATING_TYPES
    return is_converted and _is_integral(node.get("type")) and spelled_type(node["type"]) not in INTEGERS


def _found(unit: Unit, checks: Collection[str]) -> Iterator[tuple[dict, str | None]]:
    conversions = _Conversions.of(unit) if CONVERSION in checks else None
    for node in unit.nodes():
        if _is_a_floating_value_as_an_enum(node):
            yield node, FLOATING_INTO_AN_ENUM
        elif conversions is not None:
            yield from ((node, problem) for problem in conversions.without_a_goal(node))
        if node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == "-" and UNSIGNED_OVERFLOW in checks:
            kind = INTEGERS.get(spelled_type(node.get("type")))
            yield node, UNSIGNED_NEGATION if kind is not None and not kind.signed else None
    yield from ((node, DROPPED) for node in expressions_that_frama_c_drops(unit))


def code_without_a_goal(declarations: Mapping[str, list[dict]], checks: Collection[str]) -> list[UnmodelledCode]:
    found = (part for name, declared in declarations.items() for part in _found(Unit(name, declared), checks))
    return sorted({UnmodelledCode(*node[PLACE_KEY], problem) for node, problem in found if problem is not None})
