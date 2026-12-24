from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from leanc.rules.clang_nodes import (
    ARRAY_DECAY, BINARY_OPERATOR, CALL, DEREFERENCE, LOAD, SUBSCRIPT, UNARY_OPERATOR, inner, nodes,
)
from leanc.rules.clang_tree import CASTS, FIELD_DECL, MEMBER, PARENTHESES, IntegerType, Wrap, end_offset, source_offset, spelled_type
from leanc.rules.constant_values import EvaluatedCode

__all__ = ["ElementKinds", "PointerAccess", "pointer_accesses"]

POINTER_KIND = "pointer"
ADDITIONS = frozenset({"+", "-"})
INTEGER_LITERAL = "IntegerLiteral"
STATEMENT_EXPRESSION = "StmtExpr"
ENDS_OF_THE_ARITHMETIC = frozenset({CALL, STATEMENT_EXPRESSION})
ELEMENT, POINTER = ("(*({ &", "; }))"), ("({ ", "; })")
_TAG_WORD_RE = re.compile(r"\b(?:struct|union|enum)\b\s*")


def _name(spelled: str) -> str:
    return _TAG_WORD_RE.sub("", spelled.split("[")[0]).strip()


class ElementKinds:
    def __init__(self, typedefs: dict[str, set[str]], integers: dict[str, IntegerType]) -> None:
        self.typedefs = typedefs
        self.integers = integers

    def of(self, spelled: str) -> frozenset[str]:
        pending, seen, kinds = [spelled], set(), set()
        while pending:
            spelled = pending.pop()
            name = _name(spelled)
            if "*" in spelled:
                kinds.add(POINTER_KIND)
            elif name not in seen:
                seen.add(name)
                aliases = self.typedefs.get(name, {name})
                pending.extend(alias for alias in aliases if _name(alias) != name)
                if any(_name(alias) == name for alias in aliases):
                    kinds.add(self._kind(name))
        return frozenset(kinds)

    def _kind(self, name: str) -> str:
        integer = self.integers.get(name)
        return name if integer is None else f"{'signed' if integer.signed else 'unsigned'} {integer.bits}"

    def in_member_arrays(self, records: Iterable[dict]) -> frozenset[str]:
        members = (spelled_type(node["type"]) for record in records for node in nodes(record) if node["kind"] == FIELD_DECL)
        return frozenset().union(*(self.of(member) for member in members if "[" in member))


def _without_casts(node: dict) -> dict:
    while node["kind"] in (PARENTHESES, *CASTS):
        [node] = inner(node)
    return node


def _is_moved(node: dict) -> bool:
    is_sum = node["kind"] == BINARY_OPERATOR and node["opcode"] in ADDITIONS and "*" in spelled_type(node["type"])
    return (is_sum or node["kind"] == SUBSCRIPT) and all(_without_casts(part)["kind"] != INTEGER_LITERAL for part in inner(node))


def _holds_a_moved_pointer(pointer: dict) -> bool:
    pending = [pointer]
    while pending:
        node = pending.pop()
        if _is_moved(node):
            return True
        if node["kind"] not in ENDS_OF_THE_ARITHMETIC and node.get("castKind") != LOAD:
            pending.extend(inner(node))
    return False


def _accesses(code: EvaluatedCode) -> Iterator[tuple[str, dict, tuple[str, str]]]:
    for node in code.executed:
        if node["kind"] == SUBSCRIPT:
            pointers = [part for part in inner(node) if "*" in spelled_type(part["type"]) and part.get("castKind") != ARRAY_DECAY]
            if pointers and (_is_moved(node) or _holds_a_moved_pointer(pointers[0])):
                yield spelled_type(node["type"]), node, ELEMENT
        elif node["kind"] == MEMBER and node.get("isArrow") or node["kind"] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE:
            [pointer] = inner(node)
            if _holds_a_moved_pointer(pointer):
                accessed = spelled_type(pointer["type"]).rpartition("*")[0] if node["kind"] == MEMBER else spelled_type(node["type"])
                yield accessed, pointer, POINTER


@dataclass(frozen=True)
class PointerAccess:
    kinds: frozenset[str]
    exact: Wrap


def pointer_accesses(code: EvaluatedCode, elements: ElementKinds) -> tuple[PointerAccess, ...]:
    return tuple(
        PointerAccess(elements.of(spelled), Wrap(source_offset(place), end_offset(place), *around))
        for spelled, place, around in _accesses(code)
    )
