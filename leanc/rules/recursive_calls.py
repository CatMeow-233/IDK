from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import (
    ARRAY_DECAY, BINARY_OPERATOR, CALL, LOAD, REFERENCE, called_function, functions_of_several_units, inner, is_automatic, nodes,
    parts_of_the_object,
)
from leanc.rules.clang_tree import IMPLICIT_CAST, INITIALISER_LIST, Wrap, end_offset, source_offset
from leanc.rules.object_lifetimes import (
    COMPOUND_LITERAL, DECLARATION, DO, FOR, STATEMENTS_THAT_ARE_BLOCKS, header_and_bodies, statement_end,
)
from leanc.rules.skipped_variables import BLOCK, LABELS, blocks_of_skipped_variables

__all__ = ["RecursiveCode", "recursive_code"]

ENTRY_POINT, ANY_FUNCTION = "main", ""
OUTSIDE_THE_PROGRAM = ("__builtin_", "__CPROVER_", "__VERIFIER_", "nondet_")
CONDITIONAL, SHORT_CONDITIONAL, LOGICAL_OPERATORS = "ConditionalOperator", "BinaryConditionalOperator", frozenset({"&&", "||"})
LEFT_AS_WRITTEN = LABELS | {FUNCTION_BODY_KIND, DECLARATION}
STEP_OF_A_FOR = 3
VALUE, FIRST_ELEMENT = ("({ ", "; })"), ("({ &(", ")[0]; })")


class RecursiveCode(NamedTuple):
    values: tuple[Wrap, ...]
    statements: tuple[Wrap, ...]


def _functions_used_by(code: dict) -> Iterator[str]:
    for node in nodes(code):
        if node["kind"] == REFERENCE and node["referencedDecl"]["kind"] == FUNCTION_DECL:
            yield node["referencedDecl"]["name"]
        elif node["kind"] == CALL and called_function(node) is None:
            yield ANY_FUNCTION


def _used_as_values(root: dict) -> set[str]:
    called = {id(part) for node in nodes(root) if node["kind"] == CALL and called_function(node) for part in nodes(inner(node)[0])}
    return {node["referencedDecl"].get("name") for node in nodes(root) if node["kind"] == REFERENCE and id(node) not in called}


def _is_another_unit_s(name: str) -> bool:
    return name not in LIBC_NAMES and not name.startswith(OUTSIDE_THE_PROGRAM)


def _functions_that_may_call_themselves(root: dict) -> list[dict]:
    declared = [node for node in inner(root) if node["kind"] == FUNCTION_DECL]
    functions = {node["name"]: node for node in declared if any(part["kind"] == FUNCTION_BODY_KIND for part in inner(node))}
    named_elsewhere = {name for name, node in functions.items() if node.get(STORAGE_CLASS_KEY) != STATIC_STORAGE} | _used_as_values(root)
    calls: defaultdict[str, set[str]] = defaultdict(set, {ANY_FUNCTION: named_elsewhere - {ENTRY_POINT}})
    for name, function in functions.items():
        calls[name] = {ANY_FUNCTION if used not in functions and _is_another_unit_s(used) else used for used in _functions_used_by(function)}

    def may_call_itself(name: str) -> bool:
        reached: set[str] = set()
        pending = list(calls[name])
        while pending and name not in reached:
            called = pending.pop()
            if called not in reached:
                reached.add(called)
                pending += calls[called]
        return name in reached

    in_several_units = {id(node) for node in functions_of_several_units(root)}
    return [node for name, node in functions.items() if id(node) in in_several_units or may_call_itself(name)]


def _holds_a_call(node: dict) -> bool:
    return any(part["kind"] == CALL for part in nodes(node))


def _keeps_a_literal(node: dict) -> bool:
    parts = list(nodes(node))
    loaded = (parts_of_the_object(inner(part)[0]) for part in parts if part.get("castKind") == LOAD)
    read_at_once = {id(next((part for part in place if part["kind"] == COMPOUND_LITERAL), None)) for place in loaded}
    return any(part["kind"] == COMPOUND_LITERAL and id(part) not in read_at_once for part in parts)


def _values_that_may_be_skipped(node: dict) -> list[dict]:
    if node["kind"] == CONDITIONAL or (node["kind"] == BINARY_OPERATOR and node["opcode"] in LOGICAL_OPERATORS):
        return inner(node)[1:]
    if node["kind"] == SHORT_CONDITIONAL:
        return inner(node)[-1:]
    if node["kind"] == DO:
        return header_and_bodies(node)[0]
    if node["kind"] == FOR:
        return [step for step in node["inner"][STEP_OF_A_FOR : STEP_OF_A_FOR + 1] if step.get("kind")]
    return []


def _initial_values(declaration: dict) -> Iterator[dict]:
    for variable in inner(declaration):
        if variable["kind"] == VAR_DECL and is_automatic(variable) and "init" in variable and inner(variable)[-1]["kind"] != INITIALISER_LIST:
            yield inner(variable)[-1]


def _skipped_values(code: list[dict], has_labels: bool) -> Iterator[dict]:
    for node in code:
        yield from _values_that_may_be_skipped(node)
        if has_labels and node["kind"] == DECLARATION:
            yield from _initial_values(node)


def _skipped_statements(code: list[dict], has_labels: bool) -> Iterator[dict]:
    for node in code:
        if node["kind"] in STATEMENTS_THAT_ARE_BLOCKS:
            yield from header_and_bodies(node)[1]
        elif node["kind"] in LABELS:
            yield from inner(node)[-1:]
        elif node["kind"] == FUNCTION_BODY_KIND and has_labels:
            yield from (statement for statement in inner(node) if not _keeps_a_literal(statement))


def _value_in_a_block(value: dict) -> Wrap:
    written, is_an_array = value, False
    while written["kind"] == IMPLICIT_CAST:
        is_an_array |= written.get("castKind") == ARRAY_DECAY
        [written] = inner(written)
    return Wrap(source_offset(value), end_offset(value), *(FIRST_ELEMENT if is_an_array else VALUE))


def recursive_code(root: dict, text: str) -> RecursiveCode:
    data = text.encode("utf-8")
    values: list[Wrap] = []
    statements: list[Wrap] = []
    for function in _functions_that_may_call_themselves(root):
        code = list(nodes(function))
        has_labels = any(node["kind"] in LABELS for node in code)
        skipped = filter(_holds_a_call, _skipped_values(code, has_labels))
        values += [_value_in_a_block(value) for value in skipped if not _keeps_a_literal(value)]
        statements += [
            Wrap(source_offset(statement), statement_end(statement, data), *BLOCK)
            for statement in filter(_holds_a_call, _skipped_statements(code, has_labels))
            if statement["kind"] not in LEFT_AS_WRITTEN
        ]
        statements += blocks_of_skipped_variables(function, data)
    return RecursiveCode(tuple(values), tuple(statements))
