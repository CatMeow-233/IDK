from __future__ import annotations

from collections.abc import Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_BODY_KIND, FUNCTION_DECL, STATIC_STORAGE, STORAGE_CLASS_KEY
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import ARRAY_DECAY, BINARY_OPERATOR, CALL, functions_of_several_units, inner, nodes
from leanc.rules.clang_tree import IMPLICIT_CAST, Wrap, end_offset, source_offset
from leanc.rules.function_calls import ANY_FUNCTION, callees, function_calls, runs_inside_itself
from leanc.rules.object_lifetimes import DECLARATION, DO, FOR, STATEMENTS_THAT_ARE_BLOCKS, header_and_bodies, statement_end
from leanc.rules.skipped_variables import BLOCK, LABELS, keeps_a_literal, moved_declarations, own_types

__all__ = ["RecursiveCode", "recursive_code"]

ENTRY_POINT = "main"
OUTSIDE_THE_PROGRAM = ("__builtin_", "__CPROVER_", "__VERIFIER_", "nondet_")
CONDITIONAL, SHORT_CONDITIONAL, LOGICAL_OPERATORS = "ConditionalOperator", "BinaryConditionalOperator", frozenset({"&&", "||"})
LEFT_AS_WRITTEN = LABELS | {FUNCTION_BODY_KIND, DECLARATION}
STEP_OF_A_FOR = 3
VALUE, FIRST_ELEMENT = ("({ ", "; })"), ("({ &(", ")[0]; })")


class RecursiveCode(NamedTuple):
    values: tuple[Wrap, ...]
    statements: tuple[Wrap, ...]


def _is_another_unit_s(name: str) -> bool:
    return name not in LIBC_NAMES and not name.startswith(OUTSIDE_THE_PROGRAM)


def _functions_that_may_call_themselves(root: dict) -> list[dict]:
    declared = [node for node in inner(root) if node["kind"] == FUNCTION_DECL]
    functions = {node["name"]: node for node in declared if any(part["kind"] == FUNCTION_BODY_KIND for part in inner(node))}
    named_elsewhere = {name for name, node in functions.items() if node.get(STORAGE_CLASS_KEY) != STATIC_STORAGE}
    called = callees(function_calls(root))
    for name in set().union(*(called[function] for function in functions)) - {ANY_FUNCTION, *functions}:
        called[name] = {ANY_FUNCTION} if _is_another_unit_s(name) else set()
    called[ANY_FUNCTION] = (called[ANY_FUNCTION] | named_elsewhere) - {ENTRY_POINT}
    in_several_units = {id(node) for node in functions_of_several_units(root)}
    return [node for name, node in functions.items() if id(node) in in_several_units or runs_inside_itself(name, called)]


def _holds_a_call(node: dict) -> bool:
    return any(part["kind"] == CALL for part in nodes(node))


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


def _skipped_statements(code: list[dict], has_labels: bool) -> Iterator[dict]:
    for node in code:
        if node["kind"] in STATEMENTS_THAT_ARE_BLOCKS:
            yield from header_and_bodies(node)[1]
        elif node["kind"] in LABELS:
            yield from inner(node)[-1:]
        elif node["kind"] == FUNCTION_BODY_KIND and has_labels:
            yield from (statement for statement in inner(node) if not keeps_a_literal(statement))


def _value_in_a_block(value: dict) -> Wrap:
    written, is_an_array = value, False
    while written["kind"] == IMPLICIT_CAST:
        is_an_array |= written.get("castKind") == ARRAY_DECAY
        [written] = inner(written)
    return Wrap(source_offset(value), end_offset(value), *(FIRST_ELEMENT if is_an_array else VALUE))


def recursive_code(root: dict, text: str) -> RecursiveCode:
    data, typedefs = text.encode("utf-8"), own_types(root)
    values: list[Wrap] = []
    statements: list[Wrap] = []
    for function in _functions_that_may_call_themselves(root):
        code = list(nodes(function))
        has_labels = any(node["kind"] in LABELS for node in code)
        skipped = filter(_holds_a_call, (value for node in code for value in _values_that_may_be_skipped(node)))
        values += [_value_in_a_block(value) for value in skipped if not keeps_a_literal(value)]
        statements += [
            Wrap(source_offset(statement), statement_end(statement, data), *BLOCK)
            for statement in filter(_holds_a_call, _skipped_statements(code, has_labels))
            if statement["kind"] not in LEFT_AS_WRITTEN
        ]
        statements += moved_declarations(function, typedefs, data)
    return RecursiveCode(tuple(values), tuple(statements))
