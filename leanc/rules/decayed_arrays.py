from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules import clang_nodes
from leanc.rules.clang_nodes import ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, REFERENCE, UNARY_OPERATOR, type_text, without_parentheses
from leanc.rules.clang_tree import IMPLICIT_CAST, POINTER_CAST, Wrap, children, end_offset, nodes, source_offset, spelled_type
from leanc.rules.inserted_checks import instead_of
from leanc.rules.pointer_sources import is_an_array

__all__ = ["decayed_arrays", "whole_arrays"]

CONDITIONAL, WITHOUT_A_MIDDLE, SELECTED_BY_A_CONSTANT = "ConditionalOperator", "BinaryConditionalOperator", "ChooseExpr"
NULL_POINTER, COMMA, ARRAY_END = "NullToPointer", ",", "]"
LIST_OF_ARGUMENTS, LITERALS = "struct __va_list_tag[1]", frozenset({"CompoundLiteralExpr", "StringLiteral"})
_NAME_OF_A_TYPE_RE = re.compile(r"(?:[\w\s*]|\(\*\)|\[\d+\])+")


def _around(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _first_element(array: dict) -> Wrap:
    return _around(array, "(&*(", "))")


def _conversion(node: dict) -> str | None:
    return node.get("castKind") if node["kind"] == IMPLICIT_CAST else None


def _written_out(converted: dict) -> Wrap:
    name = converted["type"]["qualType"]
    if _conversion(converted) == ARRAY_DECAY and _NAME_OF_A_TYPE_RE.fullmatch(name) is None:
        return _first_element(converted)
    return _around(converted, f"(({name})(", "))")


def _found(root: dict) -> Iterator[Wrap]:
    for node in nodes(root):
        parts = children(node)
        if node["kind"] in (CONDITIONAL, WITHOUT_A_MIDDLE):
            arms = parts[node["kind"] == CONDITIONAL :]
            misread = (POINTER_CAST, ARRAY_DECAY) if NULL_POINTER in map(_conversion, arms) else (POINTER_CAST,)
            yield from (_written_out(arm) for arm in arms if _conversion(arm) in misread)
        elif node["kind"] == BINARY_OPERATOR and node["opcode"] == COMMA and _conversion(parts[1]) == ARRAY_DECAY:
            yield _written_out(parts[1])
        elif node["kind"] == SELECTED_BY_A_CONSTANT:
            yield from (_first_element(part) for part in parts[1:] if spelled_type(part["type"]).endswith(ARRAY_END))


def decayed_arrays(root: dict) -> tuple[Wrap, ...]:
    return tuple(_found(root))


def _whole_array(address: dict) -> Iterator[Wrap]:
    [operand] = children(address)
    array, name = without_parentheses(operand), address["type"]["qualType"]
    if not is_an_array(array) or type_text(array) == LIST_OF_ARGUMENTS:
        return
    if array["kind"] == REFERENCE and array["referencedDecl"]["kind"] == VAR_DECL:
        yield _around(address, "((__typeof__(", f")){array['referencedDecl']['name']})")
    elif array["kind"] in LITERALS and _NAME_OF_A_TYPE_RE.fullmatch(name) is not None:
        yield _around(address, "(", ")")
        yield instead_of(source_offset(address), source_offset(operand), f"({name})")


def whole_arrays(root: dict) -> tuple[Wrap, ...]:
    addresses = (node for node in clang_nodes.nodes(root) if node["kind"] == UNARY_OPERATOR and node["opcode"] == ADDRESS_OF)
    return tuple(wrap for address in addresses for wrap in _whole_array(address))
