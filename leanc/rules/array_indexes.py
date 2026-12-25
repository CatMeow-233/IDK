from __future__ import annotations

import re
from dataclasses import dataclass
from typing import NamedTuple

from leanc.lang.clang_ast import RECORD_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, DEREFERENCE, PARAMETER_DECL, REFERENCE, SUBSCRIPT, UNARY_OPERATOR,
)
from leanc.rules.clang_tree import (
    EXTENSION, FIELD_DECL, IMPLICIT_CAST, MEMBER, PARENTHESES, SELECTIONS, UNSIGNED_INT, Wrap, children, end_offset, nodes, source_offset, spelled_type,
    without_parentheses,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, OUTSIDE_THE_ARRAY, asserted_before, checked_value, size_of_an_element

__all__ = ["array_index_checks"]

OBJECTS = frozenset({REFERENCE, "StringLiteral", "CompoundLiteralExpr", "PredefinedExpr"})
SUMS, VARIABLES = frozenset({"+", "-"}), frozenset({VAR_DECL, PARAMETER_DECL})
LINKS_OF_A_SUM = frozenset({IMPLICIT_CAST, PARENTHESES, "IntegerLiteral"})
LONG = "long"
LONG_BITS = 64
POINTER_BITS, DEFAULT_OBJECT_BITS = 64, 8
OUTSIDE = "`{code}` is a constant address outside the array, which is undefined"
UNKNOWN = "Lean C cannot tell whether the constant address `{code}` lies inside the array; write its index as a number"
_LENGTH_RE = re.compile(r"\[([^\]]*)\]")


class _Place(NamedTuple):
    is_address: bool = False
    may_be_the_end: bool = False


READ, ADDRESS = _Place(), _Place(is_address=True, may_be_the_end=True)


def _array_of(subscript: dict) -> tuple[dict | None, dict]:
    [first, second] = children(subscript)
    base, index = (second, first) if without_parentheses(second).get("castKind") == ARRAY_DECAY else (first, second)
    base = without_parentheses(base)
    return (without_parentheses(*children(base)) if base.get("castKind") == ARRAY_DECAY else None), index


def _last_members(root: dict) -> set[str]:
    members = ([part["id"] for part in children(node) if part["kind"] == FIELD_DECL] for node in nodes(root) if node["kind"] == RECORD_DECL)
    return {listed[-1] for listed in members if listed}


@dataclass(frozen=True)
class _Arrays:
    code: EvaluatedCode
    data: bytes
    last_members: set[str]
    largest_object: int

    def on_one_line(self, node: dict) -> str:
        return " ".join(self.data[source_offset(node) : end_offset(node)].decode("utf-8").split())

    def is_a_link_of_a_sum(self, node: dict) -> bool:
        if node["kind"] == REFERENCE:
            return node["referencedDecl"]["kind"] in VARIABLES and spelled_type(node["type"]) in self.code.integers
        return node["kind"] in LINKS_OF_A_SUM or (node["kind"] == BINARY_OPERATOR and node["opcode"] in SUMS)

    def may_be_flexible(self, member: dict) -> bool:
        while member["kind"] == MEMBER:
            if member.get("referencedMemberDecl") not in self.last_members:
                return False
            if member.get("isArrow"):
                return True
            member = without_parentheses(children(member)[0])
        if member["kind"] == SUBSCRIPT:
            return _array_of(member)[0] is None
        return member["kind"] not in OBJECTS

    def length(self, array: dict) -> int | None:
        may_be_longer = array["kind"] == MEMBER and self.may_be_flexible(array)
        found = _LENGTH_RE.search(spelled_type(array.get("type")))
        return None if may_be_longer or found is None or not found[1].isdigit() else int(found[1])

    def check(self, subscript: dict, place: _Place, is_constant: bool) -> Wrap | None:
        array, index = _array_of(subscript)
        kind = self.code.integers.get(spelled_type(index.get("type")))
        is_narrow = kind is not None and kind.bits < LONG_BITS
        if array is None or (array["kind"] in OBJECTS and not place.is_address and (is_narrow or is_constant)):
            return None
        length, value = self.length(array), self.code.value(index)
        if value is not None and 0 <= value < (UNSIGNED_INT.values.stop if length is None else length + place.may_be_the_end):
            return None
        if is_constant:
            if value is None and array["kind"] == REFERENCE:
                return None
            raise self.code.refusal(UNKNOWN if value is None else OUTSIDE, subscript)
        if length is None and is_narrow and not kind.signed:
            return None
        most = f"{self.largest_object} / {size_of_an_element(self.on_one_line(array))}" if length is None else length
        inside = f"({{value}}) >= 0 && ({{value}}) {'<=' if place.may_be_the_end else '<'} {most}"
        if all(map(self.is_a_link_of_a_sum, nodes(index))):
            return asserted_before(index, inside.format(value=self.on_one_line(index)), OUTSIDE_THE_ARRAY)
        type_name = LONG if kind is None or is_narrow else kind.name
        return checked_value(index, type_name, inside.format(value=CHECKED_VALUE), OUTSIDE_THE_ARRAY)


def array_index_checks(code: EvaluatedCode, object_bits: int | None = None) -> tuple[Wrap, ...]:
    largest_object = 1 << POINTER_BITS - 1 - (object_bits or DEFAULT_OBJECT_BITS)
    arrays = _Arrays(code, code.text.encode("utf-8"), _last_members(code.root), largest_object)
    places: dict[int, _Place | None] = {}
    checks: list[Wrap] = []
    for node, is_constant in code.evaluated:
        place, parts = places.pop(id(node), None), children(node)
        if node["kind"] == PARENTHESES or node["kind"] in SELECTIONS or node.get("opcode") == EXTENSION:
            places |= {id(part): place for part in parts}
        elif node["kind"] == UNARY_OPERATOR and node.get("opcode") == ADDRESS_OF:
            places[id(parts[0])] = place or ADDRESS
        elif node["kind"] == UNARY_OPERATOR and node.get("opcode") == DEREFERENCE:
            places[id(parts[0])] = place or READ
        elif node["kind"] == MEMBER:
            places[id(parts[0])] = (place or READ)._replace(may_be_the_end=False)
        elif node.get("castKind") == ARRAY_DECAY:
            places[id(parts[0])] = place or ADDRESS
        elif node["kind"] == SUBSCRIPT:
            check = arrays.check(node, place or READ, is_constant)
            checks += [] if check is None else [check]
            decayed = (part for part in parts if without_parentheses(part).get("castKind") == ARRAY_DECAY)
            places |= {id(part): (place or READ)._replace(may_be_the_end=False) for part in decayed}
    return tuple(checks)
