from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, LIBC_NAMES, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, COMPOUND_ASSIGNMENT, DEREFERENCE, LOAD, MEMBER, STEPS, SUBSCRIPT, UNARY_OPERATOR,
    called_function, inner, is_automatic, type_text,
)
from leanc.rules.clang_tree import CASTS, CONSTANT_EXPR, INITIALISER_LIST, PARENTHESES, SELECTIONS, children, nodes, source_offset, without_casts, without_parentheses
from leanc.rules.pointer_places import ANYWHERE, MEMORY, MemoryPlaces, argument_through_a_pointer, place_in_memory
from leanc.rules.pointer_sources import (
    ASSIGNMENT, CASTS_OF_A_POINTER, CONDITIONALS, CONDITIONAL_WITHOUT_A_MIDDLE, NULL_POINTER, POINTER, RETURNS_ITS_FIRST_ARGUMENT, PointerVariables, Source,
    is_a_pointer, is_an_array, start_value, variable_of,
)

__all__ = [
    "GIVE_BACK_AN_ARGUMENT", "StoredPointer", "comes_from_memory", "holder_of", "initialisers", "is_a_copy", "is_a_place_without_an_array", "is_static", "may_be_jumped_over",
    "moved_pointers", "points_to_an_object", "stored_pointers",
]

VALUE, STATEMENT, ASSEMBLY = "prvalue", "Stmt", "GCCAsmStmt"
NO_VALUE, END_OF_A_FUNCTION_TYPE = "ImplicitValueInitExpr", ")"
USED_AT_ONCE = CASTS_OF_A_POINTER | {"ToVoid", "PointerToBoolean"}
PASS_ON_OR_USE = SELECTIONS | CONDITIONALS | {UNARY_OPERATOR, SUBSCRIPT, MEMBER, PARENTHESES, CONSTANT_EXPR, CONDITIONAL_WITHOUT_A_MIDDLE, "OpaqueValueExpr"}
OF_THE_COMPILER, OF_THE_VERIFIER, MORE_ARGUMENTS = "__", ("__CPROVER_", "__VERIFIER_"), "...)"
LIST_OF_ARGUMENTS, ONLY_LOOK_AT_THE_CODE = "__va_list_tag", frozenset(
    f"__builtin_{name}" for name in ("constant_p", "object_size", "dynamic_object_size")
)
_VECTOR_SIZE_RE = re.compile(r"__vector_size__\((?:[^()]|\([^()]*\))*\)")
SWITCH, LABEL, CASES, JUMPS = "SwitchStmt", "LabelStmt", frozenset({"CaseStmt", "DefaultStmt"}), frozenset({"GotoStmt", "IndirectGotoStmt"})
KEEP_THE_PLACE_THEY_REACH = STRING_TO_NUMBER_FUNCTIONS | C23_STRING_TO_NUMBER_FUNCTIONS
GIVE_BACK_AN_ARGUMENT = KEEP_THE_PLACE_THEY_REACH | RETURNS_ITS_FIRST_ARGUMENT


def points_to_an_object(node: dict) -> bool:
    spelled = _VECTOR_SIZE_RE.sub("", type_text(node))
    return POINTER in spelled and not is_an_array(node) and not spelled.endswith(END_OF_A_FUNCTION_TYPE) and LIST_OF_ARGUMENTS not in spelled


def is_a_place_without_an_array(source: Source) -> bool:
    return source.array is None and source.node.get("castKind") != NULL_POINTER and source.node["kind"] != NO_VALUE


def comes_from_memory(source: Source, followed: Collection[str]) -> bool:
    node = source.node
    if not is_a_place_without_an_array(source) or source.variable in followed or not points_to_an_object(node):
        return False
    if node["kind"] == CALL:
        return (called_function(node) or OF_THE_COMPILER).startswith(OF_THE_COMPILER)
    return node.get("opcode") != ADDRESS_OF


def is_a_copy(pointer: dict, variables: PointerVariables) -> bool:
    pending, seen = [pointer], set()
    while pending:
        pointer = pending.pop()
        while children(pointer) and (pointer["kind"] in (PARENTHESES, INITIALISER_LIST) or pointer.get("castKind") in CASTS_OF_A_POINTER):
            [pointer] = children(pointer)
        name = variable_of(children(pointer)[0]) if pointer.get("castKind") == LOAD else None
        if pointer.get("castKind") not in (LOAD, NULL_POINTER) or (name is not None and name in variables.set_otherwise):
            return False
        if name in variables.blocks and name not in seen:
            seen.add(name)
            pending += variables.values[name]
    return True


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


def _takes_more_arguments(call: dict) -> bool:
    return type_text(without_casts(children(call)[0])).endswith(MORE_ARGUMENTS)


def _is_kept_by_a_call(call: dict, at: int) -> bool:
    name = called_function(call)
    if name is None or at == 0:
        return at > 0
    if name in KEEP_THE_PLACE_THEY_REACH:
        return at == 1 and any(without_casts(end).get("castKind") != NULL_POINTER for end in children(call)[2:3])
    if name in LIBC_NAMES | ONLY_LOOK_AT_THE_CODE or name.startswith(OF_THE_VERIFIER):
        return False
    return name.startswith(OF_THE_COMPILER) or _takes_more_arguments(call)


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


class StoredPointer(NamedTuple):
    pointer: dict
    places: Collection[str]


def _places_of(user: dict, at: int) -> Collection[str]:
    if user["kind"] == BINARY_OPERATOR:
        return {place_in_memory(children(user)[0])}
    if user["kind"] == CALL and called_function(user) is None:
        return {argument_through_a_pointer(at - 1), *({MEMORY} if _takes_more_arguments(user) else ())}
    return {MEMORY} if user["kind"] in (VAR_DECL, CALL, *CASTS) else ANYWHERE


def _is_an_empty_list(value: dict) -> bool:
    return value["kind"] == INITIALISER_LIST and not children(value)


def _computed(part: dict) -> dict:
    while part["kind"] == CONSTANT_EXPR:
        [part] = children(part)
    return part


def _without_braces(value: dict) -> dict:
    while value["kind"] == INITIALISER_LIST:
        [value] = children(value)
    return value


def stored_pointers(code: dict, followed: Collection[str], places: MemoryPlaces) -> Iterator[StoredPointer]:
    found: set[str] = set()
    kept_in: dict[int, Collection[str]] = {}

    def parts(node: dict) -> list[dict]:
        return [] if is_static(node) else inner(node)

    for user in nodes(code, parts):
        values, places_of_the_values = list(map(_computed, parts(user))), None
        if user["kind"] == INITIALISER_LIST and is_an_array(user):
            places_of_the_values = [kept_in.get(id(user), {MEMORY})] * len(values)
        elif user["kind"] == INITIALISER_LIST and not is_a_pointer(user):
            places_of_the_values = places.places_of_a_list(user)
        if places_of_the_values is not None:
            kept_in |= {id(part): place for part, place in zip(values, places_of_the_values)}
        for at, part in enumerate(values):
            is_a_value = part.get("valueCategory") == VALUE and points_to_an_object(part) and not _is_an_empty_list(part)
            if is_a_value and _is_kept(user, at, followed) and part["id"] not in found:
                found.add(part["id"])
                yield StoredPointer(_without_braces(part), _places_of(user, at) if places_of_the_values is None else places_of_the_values[at])


def initialisers(declaration: dict, places: MemoryPlaces) -> Iterator[StoredPointer]:
    for value in start_value(declaration) if declaration["kind"] == VAR_DECL else ():
        if points_to_an_object(declaration) and not _is_an_empty_list(value):
            yield StoredPointer(_without_braces(value), {MEMORY})
        yield from stored_pointers(value, (), places)


def may_be_jumped_over(declaration: dict, block: dict, function: dict) -> bool:
    start = source_offset(declaration)

    def outside_later_switches(node: dict) -> list[dict]:
        return [] if node["kind"] == SWITCH and source_offset(node) > start else children(node)

    if any(node["kind"] in CASES and source_offset(node) > start for node in nodes(block, outside_later_switches)):
        return True
    has_a_label_behind = any(node["kind"] == LABEL and source_offset(node) > start for node in nodes(block))
    return has_a_label_behind and any(node["kind"] in JUMPS and source_offset(node) < start for node in nodes(function))


def moved_pointers(function: dict, followed: Collection[str]) -> Iterator[dict]:
    for node in nodes(function, inner):
        is_a_step = node["kind"] == UNARY_OPERATOR and node["opcode"] in STEPS
        if (is_a_step or node["kind"] == COMPOUND_ASSIGNMENT) and points_to_an_object(node) and variable_of(children(node)[0]) not in followed:
            yield node
