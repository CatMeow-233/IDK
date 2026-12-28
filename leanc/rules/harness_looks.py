from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from leanc.lang.clang_ast import INLINE_KEY, PLACE_KEY, STATIC_STORAGE, STORAGE_CLASS_KEY
from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, REFERENCE, UNARY_OPERATOR, called_function, inner, nodes, type_text
from leanc.rules.clang_tree import ENUM_CONSTANT_DECL, ENUM_WORD, INTEGERS, Wrap, end_offset, shown_code, source_offset, without_casts, without_parentheses
from leanc.rules.inserted_checks import INSERTED_PREFIX

__all__ = [
    "FLOATS", "FLOAT_INPUT", "INPUT", "LOOKED_AT", "LOOKED_AT_FLOAT", "LOOK_DECLARATIONS", "Look", "input_noted", "looks_at_the_assertions", "number_type",
]

LOOKED_AT, LOOKED_AT_FLOAT = f"{INSERTED_PREFIX}looked_at", f"{INSERTED_PREFIX}looked_at_float"
INPUT, FLOAT_INPUT = f"{INSERTED_PREFIX}input", f"{INSERTED_PREFIX}float_input"
LOOK_DECLARATIONS = (
    f"long long {LOOKED_AT}(unsigned, long long); double {LOOKED_AT_FLOAT}(unsigned, double); "
    f"void {INPUT}(unsigned, long long); void {FLOAT_INPUT}(unsigned, double);"
)
ASSERTION, FAILED_ASSERTION = "__CPROVER_assert", "__assert_fail"
CONDITIONAL, SELECTION = "IfStmt", "ConditionalOperator"
COMPARISONS = frozenset({"==", "!=", "<", ">", "<=", ">="})
JOINS = frozenset({"&&", "||"})
NEGATION = "!"
LITERALS = frozenset({"IntegerLiteral", "CharacterLiteral", "FloatingLiteral", "UnaryExprOrTypeTraitExpr"})
FLOATS = frozenset({"float", "double"})
QUALIFIERS = frozenset({"const", "volatile"})


@dataclass(frozen=True)
class Look:
    begin: int
    end: int
    type: str
    code: str
    file: str = ""
    line: int = 0

    @property
    def is_floating(self) -> bool:
        return self.type in FLOATS

    def wrap(self, number: int) -> Wrap:
        function, seen_as = (LOOKED_AT_FLOAT, "double") if self.is_floating else (LOOKED_AT, "long long")
        return Wrap(self.begin, self.end, f"(({self.type}){function}({number}, ({seen_as})(", ")))")


def input_noted(function: int, type_: str | None) -> str:
    return "" if type_ is None else f"{FLOAT_INPUT if type_ in FLOATS else INPUT}({function}, value); "


def _conditions(function: dict) -> Iterator[dict]:
    for node in nodes(function):
        parts = inner(node)
        if node["kind"] == CALL and called_function(node) == ASSERTION and len(parts) > 1:
            yield parts[1]
        elif node["kind"] in (CONDITIONAL, SELECTION) and any(
            arm["kind"] == CALL and called_function(arm) == FAILED_ASSERTION for arm in map(without_parentheses, parts[1:])
        ):
            yield parts[0]


def _looked_at(condition: dict) -> Iterator[dict]:
    node = without_casts(without_parentheses(condition))
    if node["kind"] == BINARY_OPERATOR and node["opcode"] in COMPARISONS:
        yield from inner(node)
    elif (node["kind"] == BINARY_OPERATOR and node["opcode"] in JOINS) or (node["kind"] == UNARY_OPERATOR and node["opcode"] == NEGATION):
        for operand in inner(node):
            yield from _looked_at(operand)
    else:
        yield condition


def _is_plain_text(node: dict) -> bool:
    return all(isinstance(node["range"][end].get("offset"), int) for end in ("begin", "end"))


def _is_a_constant(node: dict) -> bool:
    value = without_casts(node)
    return value["kind"] in LITERALS or (value["kind"] == REFERENCE and value["referencedDecl"]["kind"] == ENUM_CONSTANT_DECL)


def number_type(node: dict) -> str | None:
    words = [word for word in type_text(node).split() if word not in QUALIFIERS]
    spelled = " ".join(words)
    return spelled if spelled in FLOATS or spelled in INTEGERS or words[:1] == [ENUM_WORD] else None


def looks_at_the_assertions(declarations: Iterable[dict], text: str) -> list[Look]:
    found = []
    own = (function for function in declarations if not function.get(INLINE_KEY) or function.get(STORAGE_CLASS_KEY) == STATIC_STORAGE)
    for condition in (condition for function in own for condition in _conditions(function)):
        for node in _looked_at(condition):
            spelled = number_type(node)
            if spelled is not None and _is_plain_text(node) and not _is_a_constant(node):
                place = node.get(PLACE_KEY, ("", 0))
                found.append(Look(source_offset(node), end_offset(node), spelled, shown_code(text, node), *place))
    return sorted(found, key=lambda look: look.begin)
