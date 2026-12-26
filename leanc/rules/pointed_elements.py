from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import NamedTuple

from leanc.rules.clang_nodes import ADDRESS_OF, ARRAY_DECAY, CALL, DEREFERENCE, STEPS, SUBSCRIPT, UNARY_OPERATOR, nodes, type_text
from leanc.rules.clang_tree import COMPOUND_ASSIGNMENT, EXTENSION, MEMBER, PARENTHESES, SELECTIONS, children

__all__ = ["Element", "changes_nothing", "pointed_elements"]

POINTER, ASSIGNMENT = "*", "="
KINDS_THAT_MAY_CHANGE_SOMETHING = frozenset({CALL, COMPOUND_ASSIGNMENT, "StmtExpr", "AtomicExpr"})


class Element(NamedTuple):
    node: dict
    pointer: dict
    index: dict | None = None


def changes_nothing(expression: dict) -> bool:
    parts = nodes(expression)
    return not any(part["kind"] in KINDS_THAT_MAY_CHANGE_SOMETHING or part.get("opcode") in (ASSIGNMENT, *STEPS) for part in parts)


def _is_the_same_object(node: dict) -> bool:
    is_a_member = node["kind"] == MEMBER and not node.get("isArrow")
    return is_a_member or node["kind"] == PARENTHESES or node["kind"] in SELECTIONS or node.get("opcode") == EXTENSION


def _element(node: dict) -> Element | None:
    parts = children(node)
    if node["kind"] == SUBSCRIPT and POINTER in type_text(parts[0]):
        return Element(node, *parts)
    if (node["kind"] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE) or (node["kind"] == MEMBER and node.get("isArrow")):
        return Element(node, parts[0])
    return None


def pointed_elements(function: dict, assumed: Collection[int]) -> Iterable[Element]:
    addresses: set[int] = set()
    read_through: set[int] = set()
    seen: set[str | None] = set()
    for node in nodes(function):
        parts, element = children(node), _element(node)
        is_read_or_written = id(node) not in addresses and id(node) not in assumed
        if element is not None and is_read_or_written and node.get("id") not in seen:
            seen.add(node.get("id"))
            yield element
        if node.get("opcode") == ADDRESS_OF or (node.get("castKind") == ARRAY_DECAY and id(node) not in read_through):
            addresses |= {id(part) for part in parts}
        elif node["kind"] == SUBSCRIPT and id(node) not in addresses:
            read_through.add(id(parts[0]))
        elif id(node) in addresses and _is_the_same_object(node):
            addresses |= {id(part) for part in parts}
