from __future__ import annotations

from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass

from leanc.lang.clang_ast import INNER_KEY, KIND_KEY, PLACE_KEY
from leanc.rules.clang_nodes import BINARY_OPERATOR, PARENTHESES, UNARY_OPERATOR, Unit, inner
from leanc.rules.clang_tree import CASTS, COMPOUND_ASSIGNMENT, IntegerType, holds, integer_types, spelled_type
from leanc.rules.constant_values import FLOATING_TYPES, Constants
from leanc.rules.enum_operands import enum_types
from leanc.rules.gap_kinds import GapKind
from leanc.rules.unmodelled_c import UnmodelledCode

__all__ = [
    "FROM_AN_ENUM", "INTO_AN_ENUM", "INTO_A_WIDER_UNSIGNED_TYPE", "UNSIGNED_NEGATION",
    "code_without_a_goal",
]

UNSIGNED_OVERFLOW, CONVERSION = "unsigned-overflow", "conversion"
INTEGRAL_CAST = "IntegralCast"
CONDITIONAL = "ConditionalOperator"
POINTER_MARK = "*"
TRUTH_OPERATORS = frozenset({"==", "!=", "<", ">", "<=", ">=", "&&", "||", "!"})
KEEP_THE_SIGN = frozenset({"+", "*", "/", "%", "&", "|", "^", "<<", ">>"})
INTEGERS = integer_types(char_is_unsigned=False)
UNSIGNED_NEGATION = GapKind(
    "WP makes no goal for the wrap-around of this unsigned negation (check unsigned-overflow of the spec); write a subtraction, for example "
    "`0u - x`",
    rule_id="unsigned-negation",
)
INTO_A_WIDER_UNSIGNED_TYPE = GapKind(
    "WP makes no goal for a negative value converted to a wider unsigned type (check conversion of the spec); convert it to the unsigned "
    "type of its own size first, for example (size_t)(unsigned int)n",
    rule_id="widened-negative-value",
)
INTO_AN_ENUM = GapKind(
    "WP makes no goal for a value converted to an enum type (check conversion of the spec); compare the value with the enumerators and "
    "assign those",
    rule_id="conversion-to-an-enum",
)
FROM_AN_ENUM = GapKind(
    "WP makes no goal for a value of an enum type converted to a type that does not hold every value of it (check conversion of the spec); "
    "convert it to long first, for example (unsigned char)(long)level",
    rule_id="conversion-from-an-enum",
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

    def unreported(self, target_type: object, source_type: object, operand: dict | None = None) -> GapKind | None:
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

    def in_place(self, node: dict) -> Iterator[GapKind | None]:
        [changed, _] = inner(node)
        kept, computed, result = node.get("type"), node.get("computeLHSType"), node.get("computeResultType")
        if all(map(_is_integral, (kept, computed, result))):
            yield self.unreported(computed, kept, changed)
            yield self.unreported(kept, result)

    def without_a_goal(self, node: dict) -> Iterator[GapKind | None]:
        if node.get("castKind") == INTEGRAL_CAST:
            [operand] = inner(node)
            yield self.unreported(node.get("type"), operand.get("type"), operand)
        elif node[KIND_KEY] == COMPOUND_ASSIGNMENT:
            yield from self.in_place(node)


def _found(unit: Unit, checks: Collection[str]) -> Iterator[tuple[dict, GapKind | None]]:
    conversions = _Conversions.of(unit) if CONVERSION in checks else None
    for node in unit.nodes():
        if conversions is not None:
            yield from ((node, kind) for kind in conversions.without_a_goal(node))
        if node[KIND_KEY] == UNARY_OPERATOR and node["opcode"] == "-" and UNSIGNED_OVERFLOW in checks:
            kind = INTEGERS.get(spelled_type(node.get("type")))
            yield node, UNSIGNED_NEGATION if kind is not None and not kind.signed else None


def code_without_a_goal(declarations: Mapping[str, list[dict]], checks: Collection[str]) -> list[UnmodelledCode]:
    found = (part for name, declared in declarations.items() for part in _found(Unit(name, declared), checks))
    return sorted({UnmodelledCode(*node[PLACE_KEY], *kind) for node, kind in found if kind is not None})
