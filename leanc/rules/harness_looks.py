from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from itertools import islice
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL, INLINE_KEY, NAME_KEY, PLACE_KEY, STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules.clang_nodes import BINARY_OPERATOR, CALL, PARAMETER_DECL, REFERENCE, UNARY_OPERATOR, called_function, inner, nodes
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, ENUM_CONSTANT_DECL, INTEGERS, Wrap, end_offset, shown_code, source_offset, spelled_type, type_or_enum, typedefs_of,
    without_casts, without_parentheses,
)
from leanc.rules.declared_types import members
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.member_arrays import records_by_name, type_name

__all__ = [
    "FLOATS", "FLOAT_INPUT", "INPUT", "LOOKED_AT", "LOOKED_AT_FLOAT", "LOOK_DECLARATIONS", "PROBE_REACHED", "Look", "NamedTypes",
    "input_noted", "looks_in_the_harness", "number_type", "types_named_in",
]

LOOKED_AT, LOOKED_AT_FLOAT = f"{INSERTED_PREFIX}looked_at", f"{INSERTED_PREFIX}looked_at_float"
INPUT, FLOAT_INPUT = f"{INSERTED_PREFIX}input", f"{INSERTED_PREFIX}float_input"
LOOK_DECLARATIONS = (
    f"long long {LOOKED_AT}(unsigned, long long); double {LOOKED_AT_FLOAT}(unsigned, double); "
    f"void {INPUT}(unsigned, long long); void {FLOAT_INPUT}(unsigned, double);"
)
ASSERTION, FAILED_ASSERTION = "__CPROVER_assert", "__assert_fail"
CONDITIONAL, SELECTION = "IfStmt", "ConditionalOperator"
COMPARISONS = frozenset({"==", "!=", "<", ">", "<=", ">="})
JOINS = frozenset({"&&", "||"})
NEGATION = "!"
LITERALS = frozenset({"IntegerLiteral", "CharacterLiteral", "FloatingLiteral", "UnaryExprOrTypeTraitExpr"})
FLOATS = frozenset({"float", "double"})
DECLARATIONS, STRUCT, ENUM, REGISTER_STORAGE = "DeclStmt", "struct", "enum ", "register"
PROBE_REACHED = "leanc_replay_reached"
MOST_ELEMENTS, MOST_NUMBERS_AT_A_PROBE = 8, 32
ARRAY_RE = re.compile(r"(?P<element>[^\[(]*)\[(?P<length>[0-9]+)\](?P<more>(?:\[[0-9]+\])*)")


class NamedTypes(NamedTuple):
    typedefs: Mapping[str, Collection[str]] = {}
    records: Mapping[str | None, Sequence[dict]] = {}


@dataclass(frozen=True)
class Look:
    begin: int
    end: int
    type: str
    code: str
    file: str = ""
    line: int = 0
    is_beside: bool = False

    @property
    def is_floating(self) -> bool:
        return self.type in FLOATS

    def wrap(self, number: int) -> Wrap:
        function, seen_as = (LOOKED_AT_FLOAT, "double") if self.is_floating else (LOOKED_AT, "long long")
        if self.is_beside:
            return Wrap(self.begin, self.end, f"({function}({number}, ({seen_as})({self.code})), ", ")")
        return Wrap(self.begin, self.end, f"(({self.type}){function}({number}, ({seen_as})({self.type})(", ")))")


def input_noted(function: int, type_: str | None) -> str:
    return "" if type_ is None else f"{FLOAT_INPUT if type_ in FLOATS else INPUT}({function}, value); "


def _conditions(function: dict) -> Iterator[dict]:
    for node in nodes(function):
        parts = inner(node)
        if node["kind"] == CALL and called_function(node) == ASSERTION and len(parts) > 1:
            yield parts[1]
        elif node["kind"] in (CONDITIONAL, SELECTION) and any(
            arm["kind"] == CALL and called_function(arm) == FAILED_ASSERTION for arm in map(without_parentheses, parts[1:])
        ):
            yield parts[0]


def _looked_at(condition: dict) -> Iterator[dict]:
    node = without_casts(without_parentheses(condition))
    if node["kind"] == BINARY_OPERATOR and node["opcode"] in COMPARISONS:
        yield from inner(node)
    elif (node["kind"] == BINARY_OPERATOR and node["opcode"] in JOINS) or (node["kind"] == UNARY_OPERATOR and node["opcode"] == NEGATION):
        for operand in inner(node):
            yield from _looked_at(operand)
    else:
        yield condition


def _is_a_constant(node: dict) -> bool:
    value = without_casts(node)
    return value["kind"] in LITERALS or (value["kind"] == REFERENCE and value["referencedDecl"]["kind"] == ENUM_CONSTANT_DECL)


def _number(spelled: str) -> str | None:
    return spelled if spelled in FLOATS or spelled in INTEGERS else None


def number_type(node: dict) -> str | None:
    return _number(spelled_type(node["type"]))


def _is_a_probe(node: dict) -> bool:
    if node["kind"] != CALL:
        return False
    reports_a_probe = called_function(node) == ASSERTION and any(without_casts(first).get("value") == "0" for first in inner(node)[1:2])
    return reports_a_probe or called_function(node) == PROBE_REACHED


def _probes(function: dict) -> Iterator[tuple[dict, list[dict]]]:
    pending: list[tuple[dict, list[dict]]] = [(function, [])]
    while pending:
        node, known = pending.pop()
        if _is_a_probe(node):
            yield node, known
            continue
        if node["kind"] in (DECLARATIONS, PARAMETER_DECL):
            known += (part for part in (node, *inner(node)) if part["kind"] in (VAR_DECL, PARAMETER_DECL) and part.get(NAME_KEY))
        inside = [*known]
        pending.extend((part, inside) for part in reversed(inner(node)))


def _numbers_in(code: str, spelled: str, types: NamedTypes) -> Iterator[tuple[str, str]]:
    named = types.typedefs.get(spelled, ())
    [spelled] = named if len(named) == 1 else [spelled]
    array, found = ARRAY_RE.fullmatch(spelled), () if spelled.startswith(ENUM) else types.records.get(type_name(spelled), ())
    if (number := _number(spelled)) is not None:
        yield code, number
    elif array is not None:
        for at in range(min(int(array["length"]), MOST_ELEMENTS)):
            yield from _numbers_in(f"{code}[{at}]", f"{array['element'].strip()}{array['more']}", types)
    elif len(found) == 1 and found[0]["tagUsed"] == STRUCT and spelled.count("*") == 0:
        for member in members(found[0]):
            if member.get(NAME_KEY) and not member.get(BIT_FIELD_MARK):
                yield from _numbers_in(f"{code}.{member[NAME_KEY]}", spelled_type(member["type"]), types)


def _looks_at_the_probes(functions: Iterable[dict], types: NamedTypes) -> Iterator[Look]:
    for probe, known in (found for function in functions for found in _probes(function)):
        visible = {variable[NAME_KEY]: variable for variable in known if variable.get(STORAGE_CLASS_KEY) != REGISTER_STORAGE}
        spelled_types = ((name, spelled_type(variable["type"])) for name, variable in reversed(visible.items()))
        numbers = (found for name, spelled in spelled_types for found in _numbers_in(name, spelled, types))
        for code, number in islice(numbers, MOST_NUMBERS_AT_A_PROBE):
            yield Look(source_offset(probe), end_offset(probe), number, code, *probe.get(PLACE_KEY, ("", 0)), is_beside=True)


def _looks_at_the_assertions(functions: Iterable[dict], text: str) -> Iterator[Look]:
    for condition in (condition for function in functions for condition in _conditions(function)):
        for node in _looked_at(condition):
            spelled = number_type(node)
            if spelled is not None and not _is_a_constant(node):
                yield Look(source_offset(node), end_offset(node), spelled, shown_code(text, node), *node.get(PLACE_KEY, ("", 0)))


def types_named_in(root: dict) -> NamedTypes:
    return NamedTypes(typedefs_of(root, type_or_enum), records_by_name(inner(root)))


def looks_in_the_harness(declarations: Sequence[dict], text: str, types: NamedTypes) -> list[Look]:
    functions = [node for node in declarations if node["kind"] == FUNCTION_DECL]
    own = [function for function in functions if not function.get(INLINE_KEY) or function.get(STORAGE_CLASS_KEY) == STATIC_STORAGE]
    looks = [*_looks_at_the_probes(own, types), *_looks_at_the_assertions(own, text)]
    return sorted(looks, key=lambda look: look.begin)
