from __future__ import annotations

import re
from collections.abc import Iterator

from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, SUBSCRIPT, UNARY_OPERATOR, called_function, evaluated_nodes, inner, nodes,
    parts_of_the_object, type_text,
)
from leanc.rules.clang_tree import CASTS, PARENTHESES, RefusedCode, Wrap, end_offset, source_offset
from leanc.rules.harness_assumptions import ASSUME_BUILTINS

__all__ = ["compares_objects", "pointer_checks"]

INSERTED_NAMES = "lean_c_pointer"
FIRST, SECOND = f"{INSERTED_NAMES}_first", f"{INSERTED_NAMES}_second"
RESULT, ANY_RESULT = f"{INSERTED_NAMES}_result", f"{INSERTED_NAMES}_any"
EQUALITIES = frozenset({"==", "!="})
NUMBERS_AS_POINTERS = frozenset({"NullToPointer", "IntegralToPointer"})
INTEGER_LITERAL = "IntegerLiteral"
NAME_IN_USE = f"the text holds a name that starts with {INSERTED_NAMES}, which Lean C uses to compare pointers"
_FUNCTION_POINTER_RE = re.compile(r"\(\*(?:\s*(?:const|volatile|restrict))*\)\(")


def _end_meets_start(end: str, start: str) -> str:
    offset = f"__CPROVER_POINTER_OFFSET({end})"
    return f"{offset} != 0 && {offset} == __CPROVER_OBJECT_SIZE({end}) && __CPROVER_POINTER_OFFSET({start}) == 0"


OPERAND = "({name} = (const void *)("
OPENING = f"({{ const void *{FIRST}, *{SECOND}; int {ANY_RESULT}, {RESULT} = ("
CLOSING = (
    f"); !__CPROVER_same_object({FIRST}, {SECOND}) && {FIRST} && {SECOND} && "
    f"(({_end_meets_start(FIRST, SECOND)}) || ({_end_meets_start(SECOND, FIRST)})) ? {ANY_RESULT} != 0 : {RESULT}; }})"
)


def _wrap(node: dict, opening: str, closing: str) -> Wrap:
    return Wrap(source_offset(node), end_offset(node), opening, closing)


def _is_a_number(pointer: dict) -> bool:
    while pointer.get("castKind") not in NUMBERS_AS_POINTERS and pointer["kind"] in (PARENTHESES, *CASTS):
        [pointer] = inner(pointer)
    return pointer.get("castKind") in NUMBERS_AS_POINTERS


def _points_to_an_object(operand: dict) -> bool:
    spelled = type_text(operand)
    return "*" in spelled and _FUNCTION_POINTER_RE.search(spelled) is None and not _is_a_number(operand)


def compares_objects(node: dict) -> bool:
    return node["kind"] == BINARY_OPERATOR and node["opcode"] in EQUALITIES and all(map(_points_to_an_object, inner(node)))


def _comparison(node: dict) -> tuple[Wrap, ...]:
    first, second = inner(node)
    return _wrap(node, OPENING, CLOSING), _wrap(first, OPERAND.format(name=FIRST), "))"), _wrap(second, OPERAND.format(name=SECOND), "))")


def _indexed_arrays(address: dict) -> Iterator[dict]:
    [place] = inner(address)
    for part in parts_of_the_object(place):
        if part["kind"] == SUBSCRIPT:
            for operand in inner(part):
                if operand.get("castKind") == ARRAY_DECAY and all(index["kind"] != INTEGER_LITERAL for index in inner(part)):
                    yield operand


def _takes_an_address(node: dict, subscripted: set[int]) -> bool:
    return node.get("opcode") == ADDRESS_OF if node["kind"] == UNARY_OPERATOR else node.get("castKind") == ARRAY_DECAY and id(node) not in subscripted


def pointer_checks(root: dict, text: str) -> tuple[Wrap, ...]:
    checks: list[Wrap] = []
    subscripted: set[int] = set()
    assumed: set[int] = set()
    for node, is_constant in evaluated_nodes(root):
        if node["kind"] == SUBSCRIPT:
            subscripted |= {id(operand) for operand in inner(node)}
        elif node["kind"] == CALL and called_function(node) in ASSUME_BUILTINS:
            assumed |= {id(part) for part in nodes(node)}
        if is_constant:
            continue
        if id(node) not in assumed and compares_objects(node):
            checks += _comparison(node)
        elif _takes_an_address(node, subscripted):
            checks += [_wrap(array, "(", " + 0)") for array in _indexed_arrays(node)]
    if checks and INSERTED_NAMES in text:
        raise RefusedCode(NAME_IN_USE)
    return tuple(checks)
