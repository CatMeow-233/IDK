from __future__ import annotations

from collections.abc import Iterator

from leanc.lang.c_identifiers import HARNESS_INPUT_PREFIX
from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.clang_nodes import (
    ADDRESS_OF, BINARY_OPERATOR, CALL, LOAD, UNARY_OPERATOR, Unit, called_function, inner, is_automatic, is_scalar, nodes, type_text, variables,
)
from leanc.rules.clang_tree import as_written
from leanc.rules.harness_assumptions import ASSUME_BUILTINS
from leanc.rules.pointer_checks import compares_objects

__all__ = ["pointers_only_an_assumption_chooses"]

IF, LOGICAL_AND, EQUAL, ASSIGN = "IfStmt", "&&", "==", "="


def _holds_a_pointer(node: dict) -> bool:
    return "*" in type_text(node) or not is_scalar(node)


def _is_an_input(value: dict) -> bool:
    value = as_written(value)
    return value["kind"] == CALL and (called_function(value) or "").startswith(HARNESS_INPUT_PREFIX)


def _is_left_open(node: dict) -> bool:
    return node["kind"] == VAR_DECL and is_automatic(node) and ("init" not in node or _is_an_input(inner(node)[-1]))


def _given_to(call: dict) -> list[dict]:
    parts = [part for argument in inner(call)[1:] for part in nodes(argument)]
    places = [inner(part)[0] for part in parts if part["kind"] == UNARY_OPERATOR and part["opcode"] == ADDRESS_OF]
    return [variable for place in places for variable in variables(place) if _holds_a_pointer(variable)]


def _given_a_value(node: dict) -> list[dict]:
    if node["kind"] == CALL and not _is_an_input(node):
        return _given_to(node)
    if node["kind"] == BINARY_OPERATOR and node["opcode"] == ASSIGN and _holds_a_pointer(node):
        place, value = inner(node)
        return [] if _is_an_input(value) else variables(place)
    return []


def _conditions(assumed: dict) -> Iterator[dict]:
    assumed = as_written(assumed)
    if assumed.get("opcode") != LOGICAL_AND:
        yield assumed
        return
    for part in inner(assumed):
        yield from _conditions(part)


def _is_a_direct_choice(condition: dict) -> bool:
    loads = [node for node in nodes(condition) if node.get("castKind") == LOAD]
    return compares_objects(condition) and condition["opcode"] == EQUAL and len(loads) == 1


def _pointers_read(condition: dict) -> Iterator[dict]:
    for node in nodes(condition):
        if node["kind"] == CALL:
            yield from _given_to(node)
        elif node.get("castKind") == LOAD and "*" in type_text(node):
            yield from variables(inner(node)[0])


def pointers_only_an_assumption_chooses(harness: Unit) -> Iterator[tuple[str, str]]:
    for function, definition in harness.functions.items():
        left_open: set[str] = set()
        open_on_the_other_path: dict[int, frozenset[str]] = {}
        for node in nodes(definition):
            if _is_left_open(node):
                left_open.add(node["id"])
            elif node["kind"] == IF and not node.get("hasElse"):
                open_on_the_other_path |= dict.fromkeys(map(id, nodes(inner(node)[-1])), frozenset(left_open))
            elif node["kind"] == CALL and called_function(node) in ASSUME_BUILTINS:
                for condition in _conditions(inner(node)[1]):
                    read = {variable["id"]: variable["name"] for variable in _pointers_read(condition)}
                    if _is_a_direct_choice(condition):
                        left_open -= read.keys()
                    yield from ((read[variable], function) for variable in read.keys() & left_open)
            else:
                left_open -= {variable["id"] for variable in _given_a_value(node)} - open_on_the_other_path.get(id(node), frozenset())
