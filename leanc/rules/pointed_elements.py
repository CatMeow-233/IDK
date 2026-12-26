from __future__ import annotations

from collections.abc import Collection, Iterable
from typing import NamedTuple

from leanc.rules.array_indexes import Arrays
from leanc.rules.clang_nodes import ADDRESS_OF, ARRAY_DECAY, DEREFERENCE, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, nodes, type_text
from leanc.rules.clang_tree import CASTS, EXTENSION, MEMBER, PARENTHESES, SELECTIONS, children

__all__ = ["Element", "can_be_read_again", "pointed_elements"]

POINTER = "*"


class Element(NamedTuple):
    node: dict
    pointer: dict
    index: dict | None = None


def can_be_read_again(expression: dict, arrays: Arrays) -> bool:
    return all(arrays.is_a_link_of_a_sum(node) or (POINTER in type_text(node) and node["kind"] in (REFERENCE, *CASTS)) for node in nodes(expression))


def _is_the_same_object(node: dict) -> bool:
    return node["kind"] == PARENTHESES or node["kind"] in SELECTIONS or node.get("opcode") == EXTENSION


def _element(node: dict) -> Element | None:
    parts = children(node)
    if node["kind"] == SUBSCRIPT:
        return Element(node, *(parts if POINTER in type_text(parts[0]) else reversed(parts)))
    if (node["kind"] == UNARY_OPERATOR and node["opcode"] == DEREFERENCE) or (node["kind"] == MEMBER and node.get("isArrow")):
        return Element(node, parts[0])
    return None


def pointed_elements(function: dict, assumed: Collection[int], rows_in_use: Collection[str]) -> Iterable[Element]:
    addresses: set[int] = set()
    read_through: set[int] = set()
    seen: set[str | None] = set()
    for node in nodes(function):
        parts, element = children(node), _element(node)
        is_an_address = id(node) in addresses and node["kind"] != MEMBER and node.get("id") not in rows_in_use
        if element is not None and not is_an_address:
            read_through |= {id(part) for part in parts}
            if id(node) not in assumed and node.get("id") not in seen:
                seen.add(node.get("id"))
                yield element
        if node.get("opcode") == ADDRESS_OF or (node.get("castKind") == ARRAY_DECAY and id(node) not in read_through):
            addresses |= {id(part) for part in parts}
        elif id(node) in addresses and _is_the_same_object(node):
            addresses |= {id(part) for part in parts}
