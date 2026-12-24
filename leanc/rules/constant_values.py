from __future__ import annotations

import operator
from collections.abc import Iterator
from ctypes import c_float
from dataclasses import dataclass

from leanc.lang.clang_ast import FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import REFERENCE, UNEVALUATED
from leanc.rules.clang_tree import (
    CASTS, CONSTANT_EXPR, ENUM_DECL, PARENTHESES, IntegerType, RefusedCode, children, enumerators_of, nodes, shown_code, source_offset, spelled_type,
)

__all__ = ["DOUBLE", "FLOAT", "FLOATING_TYPES", "FLOAT_TO_INTEGER", "Constants", "EvaluatedCode"]

FLOAT_TO_INTEGER = "FloatingToIntegral"
STATIC_ASSERTION = "StaticAssertDecl"
Number = int | float
LITERALS = {"CharacterLiteral": int, "FloatingLiteral": float, "IntegerLiteral": int}
FLOAT, DOUBLE = "float", "double"
FLOATING_TYPES = ("_Float16", FLOAT, DOUBLE, "long double", "__float128")


def _quotient(left: Number, right: Number) -> Number | None:
    if isinstance(left, float):
        return left / right if right else None
    return left // right if left >= 0 < right else None


OPERATIONS = {"+": operator.add, "-": operator.sub, "*": operator.mul, "/": _quotient}
SIGNS = {"+": operator.pos, "-": operator.neg}


@dataclass(frozen=True)
class Constants:
    integers: dict[str, IntegerType]
    enumerators: dict[str, int]

    @classmethod
    def of(cls, root: dict, integers: dict[str, IntegerType]) -> Constants:
        enums = (node for node in nodes(root) if node["kind"] == ENUM_DECL)
        return cls(integers, {constant["id"]: value for enum in enums for constant, value in enumerators_of(enum)})

    def value(self, node: dict) -> Number | None:
        name, computed = spelled_type(node.get("type")), self.computed(node)
        if computed is None:
            return None
        if name == FLOAT:
            return c_float(computed).value
        if name == DOUBLE:
            return float(computed)
        return computed if name in self.integers and computed in self.integers[name].values else None

    def computed(self, node: dict) -> Number | None:
        if node["kind"] in LITERALS:
            return LITERALS[node["kind"]](node["value"])
        if node["kind"] == REFERENCE:
            return self.enumerators.get(node["referencedDecl"]["id"])
        parts = [self.value(part) for part in children(node)]
        if None in parts or node.get("castKind") == FLOAT_TO_INTEGER:
            return None
        if node["kind"] in CASTS or node["kind"] == PARENTHESES:
            return parts[0]
        operation = {1: SIGNS, 2: OPERATIONS}.get(len(parts), {}).get(node.get("opcode"))
        return None if operation is None else operation(*parts)


def _evaluated(root: dict) -> Iterator[tuple[dict, bool]]:
    pending = [(root, True)]
    while pending:
        node, is_constant = pending.pop()
        if node["kind"] == UNEVALUATED:
            continue
        if node["kind"] == FUNCTION_DECL:
            is_constant = False
        elif node["kind"] in (CONSTANT_EXPR, STATIC_ASSERTION) or (node["kind"] == VAR_DECL and node.get(STORAGE_CLASS_KEY) == STATIC_STORAGE):
            is_constant = True
        yield node, is_constant
        pending.extend((child, is_constant) for child in reversed(children(node)))


@dataclass(frozen=True)
class EvaluatedCode:
    root: dict
    text: str
    constants: Constants
    evaluated: tuple[tuple[dict, bool], ...]
    executed: tuple[dict, ...]

    @classmethod
    def of(cls, root: dict, text: str, integers: dict[str, IntegerType]) -> EvaluatedCode:
        evaluated = tuple(_evaluated(root))
        return cls(root, text, Constants.of(root, integers), evaluated, tuple(node for node, is_constant in evaluated if not is_constant))

    @property
    def integers(self) -> dict[str, IntegerType]:
        return self.constants.integers

    def value(self, node: dict) -> Number | None:
        return self.constants.value(node)

    def refusal(self, why: str, node: dict) -> RefusedCode:
        return RefusedCode(why.format(code=shown_code(self.text, node)), source_offset(node))
