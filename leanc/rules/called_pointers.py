from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.clang_nodes import CALL, DEREFERENCE, PARENTHESES, REFERENCE, UNARY_OPERATOR, evaluated_nodes, inner, nodes, type_text
from leanc.rules.clang_tree import TYPEDEF_DECL, Wrap, end_offset, source_offset
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.object_lifetimes import COMPOUND_LITERAL

__all__ = ["CALLED_POINTER", "called_pointers"]

CALLED_POINTER = f"{INSERTED_PREFIX}called"
HOLDS_A_POINTER = (f"({{ __auto_type {CALLED_POINTER} = (", f"); {CALLED_POINTER}; }})")
FUNCTION_DECAY = "FunctionToPointerDecay"
CONSTANT, TYPE_OF_CODE, POINTER = "const", "typeof", "*"
_FUNCTION_POINTER_RE = re.compile(r"\((\*[^()]*)\)\(")
_WORD_RE = re.compile(r"\w+")


def _called_pointer(call: dict) -> dict:
    pointer = inner(call)[0]
    while pointer.get("castKind") == FUNCTION_DECAY:
        [function] = inner(pointer)
        while function["kind"] == PARENTHESES:
            [function] = inner(function)
        if function["kind"] != UNARY_OPERATOR or function["opcode"] != DEREFERENCE:
            return function
        [pointer] = inner(function)
        while pointer["kind"] == PARENTHESES and inner(pointer)[0].get("castKind") == FUNCTION_DECAY:
            [pointer] = inner(pointer)
    return pointer


def _may_be_constant(node: dict, constant_types: set[str]) -> bool:
    spelled = type_text(node)
    function_pointer = _FUNCTION_POINTER_RE.search(spelled)
    own_qualifiers = (spelled if function_pointer is None else function_pointer[1]).rpartition(POINTER)[2]
    return TYPE_OF_CODE in spelled or not constant_types.isdisjoint(_WORD_RE.findall(own_qualifiers))


def _types_that_may_be_constant(root: dict) -> set[str]:
    found = {CONSTANT}
    for node in nodes(root):
        if node["kind"] == TYPEDEF_DECL and _may_be_constant(node, found):
            found.add(node["name"])
    return found


def _constants_named_in(pointer: dict, constant_types: set[str]) -> Iterator[dict]:
    for node in nodes(pointer):
        named = node["referencedDecl"] if node["kind"] == REFERENCE else node
        if named["kind"] in (VAR_DECL, COMPOUND_LITERAL) and _may_be_constant(named, constant_types):
            yield named


def called_pointers(root: dict) -> tuple[Wrap, ...]:
    constant_types = _types_that_may_be_constant(root)
    called = (_called_pointer(node) for node, is_constant in evaluated_nodes(root) if node["kind"] == CALL and not is_constant)
    held = (pointer for pointer in called if any(_constants_named_in(pointer, constant_types)))
    return tuple(Wrap(source_offset(pointer), end_offset(pointer), *HOLDS_A_POINTER) for pointer in held)
