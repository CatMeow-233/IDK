from __future__ import annotations

from collections.abc import Collection, Iterator

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, LIBC_NAMES, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, DEREFERENCE, LOAD, MEMBER, STEPS, SUBSCRIPT, UNARY_OPERATOR,
    called_function, inner, is_automatic, type_text,
)
from leanc.rules.clang_tree import CASTS, INITIALISER_LIST, PARENTHESES, SELECTIONS, children, nodes, without_casts, without_parentheses
from leanc.rules.pointer_sources import (
    ASSIGNMENT, CASTS_OF_A_POINTER, CONDITIONALS, CONDITIONAL_WITHOUT_A_MIDDLE, NULL_POINTER, Source, is_a_pointer, is_an_array, start_value, variable_of,
)

__all__ = [
    "comes_from_memory", "holder_of", "initialisers", "is_a_copy", "is_a_place_without_an_array", "is_static", "moved_pointers", "points_to_an_object",
    "stored_pointers",
]

VALUE, STATEMENT, ASSEMBLY = "prvalue", "Stmt", "GCCAsmStmt"
NO_VALUE, END_OF_A_FUNCTION_TYPE = "ImplicitValueInitExpr", ")"
USED_AT_ONCE = CASTS_OF_A_POINTER | {"ToVoid", "PointerToBoolean"}
PASS_ON_OR_USE = SELECTIONS | CONDITIONALS | {UNARY_OPERATOR, SUBSCRIPT, MEMBER, PARENTHESES, CONDITIONAL_WITHOUT_A_MIDDLE, "OpaqueValueExpr"}
OF_THE_COMPILER, OF_THE_VERIFIER, MORE_ARGUMENTS = "__", ("__CPROVER_", "__VERIFIER_"), "...)"
KEEP_THE_PLACE_THEY_REACH = STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS


def points_to_an_object(node: dict) -> bool:
    return is_a_pointer(node) and not is_an_array(node) and not type_text(node).endswith(END_OF_A_FUNCTION_TYPE)


def is_a_place_without_an_array(source: Source) -> bool:
    return source.array is None and source.node.get("castKind") != NULL_POINTER and source.node["kind"] != NO_VALUE


def comes_from_memory(source: Source, followed: Collection[str]) -> bool:
    node = source.node
    if not is_a_place_without_an_array(source) or source.variable in followed or not points_to_an_object(node):
        return False
    if node["kind"] == CALL:
        return (called_function(node) or OF_THE_COMPILER).startswith(OF_THE_COMPILER)
    return node.get("opcode") != ADDRESS_OF


def is_a_copy(pointer: dict, followed: Collection[str]) -> bool:
    while pointer["kind"] == PARENTHESES or pointer.get("castKind") in CASTS_OF_A_POINTER:
        [pointer] = children(pointer)
    return pointer.get("castKind") == LOAD and variable_of(children(pointer)[0]) not in followed


def holder_of(array: dict) -> dict | None:
    while True:
        array = without_parentheses(array)
        if array["kind"] == MEMBER:
            [part] = children(array)
            if array.get("isArrow"):
                return part
        elif array["kind"] == SUBSCRIPT:
            [part] = filter(is_a_pointer, children(array))
            if part.get("castKind") != ARRAY_DECAY:
                return part
            [part] = children(part)
        else:
            return children(array)[0] if array.get("opcode") == DEREFERENCE else None
        array = part


def _is_kept_by_a_call(call: dict, at: int) -> bool:
    name = called_function(call)
    if name is None or at == 0:
        return at > 0
    if name in KEEP_THE_PLACE_THEY_REACH:
        return at == 1 and any(without_casts(end).get("castKind") != NULL_POINTER for end in children(call)[2:3])
    if name in LIBC_NAMES or name.startswith(OF_THE_VERIFIER):
        return False
    return name.startswith(OF_THE_COMPILER) or type_text(without_casts(children(call)[0])).endswith(MORE_ARGUMENTS)


def _is_kept(user: dict, at: int, followed: Collection[str]) -> bool:
    kind = user["kind"]
    if kind == BINARY_OPERATOR:
        return user["opcode"] == ASSIGNMENT and variable_of(children(user)[0]) not in followed
    if kind == VAR_DECL:
        return user["id"] not in followed
    if kind == CALL:
        return _is_kept_by_a_call(user, at)
    if kind in CASTS:
        return user["castKind"] not in USED_AT_ONCE
    if kind == INITIALISER_LIST:
        return is_an_array(user) or not is_a_pointer(user)
    return kind not in PASS_ON_OR_USE and (kind == ASSEMBLY or not kind.endswith(STATEMENT))


def is_static(node: dict) -> bool:
    return node["kind"] == VAR_DECL and not is_automatic(node)


def stored_pointers(code: dict, followed: Collection[str]) -> Iterator[dict]:
    found: set[str] = set()

    def parts(node: dict) -> list[dict]:
        return [] if is_static(node) else inner(node)

    for user in nodes(code, parts):
        for at, part in enumerate(parts(user)):
            is_a_value = part.get("valueCategory") == VALUE and points_to_an_object(part)
            if is_a_value and _is_kept(user, at, followed) and part["id"] not in found:
                found.add(part["id"])
                yield part


def initialisers(declaration: dict) -> Iterator[dict]:
    for value in start_value(declaration) if declaration["kind"] == VAR_DECL else ():
        if points_to_an_object(declaration):
            yield value
        elif is_an_array(declaration) or not is_a_pointer(declaration):
            yield from stored_pointers(value, ())


def moved_pointers(function: dict, followed: Collection[str]) -> Iterator[dict]:
    for node in nodes(function, inner):
        is_a_step = node["kind"] == UNARY_OPERATOR and node["opcode"] in STEPS
        if (is_a_step or node["kind"] == COMPOUND_ASSIGNMENT) and points_to_an_object(node) and variable_of(children(node)[0]) not in followed:
            yield node
