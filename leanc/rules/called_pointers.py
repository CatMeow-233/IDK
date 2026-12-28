from __future__ import annotations

import re
from collections.abc import Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL, RECORD_DECL, VAR_DECL
from leanc.rules.clang_nodes import (
    ARRAY_DECAY, BINARY_OPERATOR, CALL, CONSTANT, DEREFERENCE, REFERENCE, SUBSCRIPT, UNARY_OPERATOR, inner, nodes, own_qualifiers, type_text,
)
from leanc.rules.clang_tree import (
    BIT_FIELD_MARK, FIELD_DECL, INITIALISER_LIST, MEMBER, PARENTHESES, TYPEDEF_DECL, Wrap, as_written, end_offset, source_offset, without_casts,
)
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import INSERTED_PREFIX
from leanc.rules.object_lifetimes import COMPOUND_LITERAL

__all__ = ["CALLED_POINTER", "called_pointers"]

CALLED_POINTER = f"{INSERTED_PREFIX}called"
HOLDS_A_POINTER = (f"({{ __auto_type {CALLED_POINTER} = (", f"); {CALLED_POINTER}; }})")
FUNCTION_DECAY, FILLER = "FunctionToPointerDecay", "array_filler"
STAYS_OPEN_BESIDE_MORE_THAN = {"+": float("-inf"), "-": float("-inf"), "&": 0, "%": 1}
CHOSEN_AT_RUN_TIME = frozenset({REFERENCE, MEMBER, SUBSCRIPT, CALL})
_WORD_RE = re.compile(r"\w+")


class _Entries(NamedTuple):
    values: list[dict]
    are_chosen_at_run_time: bool = False


def _called_pointer(call: dict) -> dict:
    pointer = inner(call)[0]
    while pointer.get("castKind") == FUNCTION_DECAY:
        [function] = inner(pointer)
        while function["kind"] == PARENTHESES:
            [function] = inner(function)
        if function["kind"] != UNARY_OPERATOR or function["opcode"] != DEREFERENCE:
            return function
        [pointer] = inner(function)
    return pointer


def _entry_at(values: dict, at: int) -> list[dict]:
    listed = inner(values)
    if FILLER not in values:
        return listed[at : at + 1] if at >= 0 else []
    [filler, *listed] = listed
    return [listed[at] if 0 <= at < len(listed) else filler]


def _is_a_named_field(field: dict) -> bool:
    return field["kind"] == FIELD_DECL and ("name" in field or BIT_FIELD_MARK not in field)


def _function_in(value: dict) -> str | None:
    value = without_casts(value)
    named = (without_casts(inner(value)[0]) if value["kind"] == UNARY_OPERATOR else value).get("referencedDecl", {})
    return named["name"] if named.get("kind") == FUNCTION_DECL else None


class _Tables:
    def __init__(self, code: EvaluatedCode) -> None:
        self.code, declared = code, list(nodes(code.root))
        self.constant_types = {CONSTANT}
        for node in declared:
            if node["kind"] == TYPEDEF_DECL and self.may_be_constant(node):
                self.constant_types.add(node["name"])
        self.values = {node["id"]: inner(node)[-1] for node in declared if node["kind"] == VAR_DECL and "init" in node}
        records = (node for node in declared if node["kind"] == RECORD_DECL)
        self.positions = {field["id"]: at for record in records for at, field in enumerate(filter(_is_a_named_field, inner(record)))}

    def may_be_constant(self, node: dict) -> bool:
        spelled = type_text(node)
        begin, end = own_qualifiers(spelled)
        return not self.constant_types.isdisjoint(_WORD_RE.findall(spelled[begin:end]))

    def names_a_constant(self, expression: dict) -> bool:
        named = (node["referencedDecl"] if node["kind"] == REFERENCE else node for node in nodes(expression))
        return any(node["kind"] in (VAR_DECL, COMPOUND_LITERAL) and self.may_be_constant(node) for node in named)

    def stays_open(self, index: dict) -> bool:
        index = without_casts(index)
        if index["kind"] == BINARY_OPERATOR and index["opcode"] in STAYS_OPEN_BESIDE_MORE_THAN:
            left, number = inner(index)
            value = self.code.value(number)
            return value is not None and value > STAYS_OPEN_BESIDE_MORE_THAN[index["opcode"]] and self.stays_open(left)
        is_chosen = index["kind"] in CHOSEN_AT_RUN_TIME or index.get("opcode") == DEREFERENCE
        return is_chosen and not self.names_a_constant(index) and self.code.value(index) is None

    def entries(self, place: dict) -> _Entries:
        place = as_written(place)
        if place["kind"] == REFERENCE and place["referencedDecl"]["id"] in self.values:
            return _Entries([self.values[place["referencedDecl"]["id"]]])
        if place["kind"] == MEMBER:
            tables, at = self.entries(inner(place)[0]), self.positions.get(place["referencedMemberDecl"])
        elif place["kind"] == SUBSCRIPT and (table := next((part for part in inner(place) if part.get("castKind") == ARRAY_DECAY), None)):
            [index] = (part for part in inner(place) if part is not table)
            tables, at = self.entries(table), self.code.value(index)
            if at is None and self.stays_open(index):
                return _Entries([entry for table in tables.values for entry in inner(table)], True)
        else:
            return _Entries([])
        found = [entry for table in tables.values if at is not None and table["kind"] == INITIALISER_LIST for entry in _entry_at(table, at)]
        return _Entries(found, tables.are_chosen_at_run_time)

    def loses_no_check(self, pointer: dict) -> bool:
        entries = self.entries(pointer)
        functions = [_function_in(entry) for entry in entries.values]
        return len({*functions} - {None}) > 1 if entries.are_chosen_at_run_time else len(functions) == 1 and None not in functions


def called_pointers(code: EvaluatedCode) -> tuple[Wrap, ...]:
    tables = _Tables(code)
    called = (_called_pointer(call) for call in code.executed if call["kind"] == CALL)
    held = (pointer for pointer in called if tables.names_a_constant(pointer) and not tables.loses_no_check(pointer))
    return tuple(Wrap(source_offset(pointer), end_offset(pointer), *HOLDS_A_POINTER) for pointer in held)
