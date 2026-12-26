from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL, NAME_KEY
from leanc.rules.clang_nodes import (
    BINARY_OPERATOR, CALL, CASTS, LOAD, PARAMETER_DECL, PARENTHESES, REFERENCE, evaluated_nodes, inner, nodes,
)
from leanc.rules.clang_tree import Wrap, children, spelled_type
from leanc.rules.inserted_checks import CHECKED_VALUE, CUT_POINTER, checked_value, copied
from leanc.rules.pointer_bytes import (
    COPIERS, WRITERS, fields_of, library_name, pointee, pointer_before, pointers_in, record_name, records_by_name, start_of,
)
from leanc.rules.pointer_checks import points_to_an_object

__all__ = ["whole_pointer_checks"]

POINTER, UNION, SIZEOF = "*", "union", "sizeof"
POINTER_BYTES = 8
SIZE_TYPE, SAME_TYPE = "unsigned long", "__auto_type"
IS_WHOLE = f"% {POINTER_BYTES} == 0"
HAS_A_NAME_RE = re.compile(r"(?:struct )?\w+")

Records = Mapping[str, list[dict]]


class Writer(NamedTuple):
    places: tuple[int, ...]
    length: int


LIBRARY = {name: Writer((0, 1) if name in COPIERS else (0,), 2) for name in WRITERS}


def _writer(call: dict, writers: Mapping[str, Writer]) -> Writer | None:
    writer = writers.get(library_name(call)) if call["kind"] == CALL else None
    return writer if writer is not None and max(*writer.places, writer.length) < len(inner(call)) - 1 else None


def _parameter(argument: dict, parameters: list[str]) -> int | None:
    is_read = False
    while argument["kind"] in (PARENTHESES, *CASTS):
        is_read |= argument.get("castKind") == LOAD
        [argument] = inner(argument)
    is_a_name = is_read and argument["kind"] == REFERENCE and argument["referencedDecl"]["id"] in parameters
    return parameters.index(argument["referencedDecl"]["id"]) if is_a_name else None


def _kept_parameters(function: dict) -> list[str]:
    read = [inner(node)[0] for node in nodes(function) if node.get("castKind") == LOAD]
    named = [node["referencedDecl"]["id"] for node in read if node["kind"] == REFERENCE]
    used = [node["referencedDecl"]["id"] for node in nodes(function) if node["kind"] == REFERENCE]
    parameters = [node["id"] for node in inner(function) if node["kind"] == PARAMETER_DECL]
    return [name if named.count(name) == used.count(name) else "" for name in parameters]


def _writers_of_the_project(root: dict) -> dict[str, Writer]:
    writers: dict[str, Writer] = {}
    for function in (node for node in inner(root) if node["kind"] == FUNCTION_DECL):
        for call in nodes(function):
            writer = _writer(call, LIBRARY)
            if writer is not None:
                arguments = [_parameter(argument, _kept_parameters(function)) for argument in inner(call)[1:]]
                places, length = [arguments[place] for place in writer.places], arguments[writer.length]
                if None not in places and length is not None:
                    writers[function[NAME_KEY]] = Writer(tuple(places), length)
    return writers


def _pointer_members(spelled: str, records: Records, path: str = "") -> Iterator[tuple[str, int]]:
    definitions = records.get(record_name(spelled), []) if "[" not in spelled else []
    for record in definitions if len(definitions) == 1 else ():
        for field in fields_of(record) if record.get("tagUsed") != UNION else ():
            named, member = f"{path}{field.get(NAME_KEY)}", spelled_type(field["type"])
            if NAME_KEY in field and POINTER in member:
                yield named, pointers_in(member)
            elif NAME_KEY in field:
                yield from _pointer_members(member, records, f"{named}.")


def _counts_elements(length: dict, spelled: str) -> bool:
    while length["kind"] in (PARENTHESES, *CASTS):
        [length] = inner(length)
    if length["kind"] == BINARY_OPERATOR and length["opcode"] == "*":
        return any(_counts_elements(factor, spelled) for factor in inner(length))
    measured = spelled_type(length.get("argType") or next(iter(children(length)), {}).get("type")) if length.get("name") == SIZEOF else ""
    return measured == spelled or measured.startswith(f"{spelled}[") or (POINTER in spelled and POINTER in measured)


def _ends_in_no_member(spelled: str, members: list[tuple[str, int]]) -> str:
    end = f"({CHECKED_VALUE} % {copied(f'sizeof({spelled})')})"
    starts = [(copied(f"__builtin_offsetof({spelled}, {path})"), count * POINTER_BYTES) for path, count in members]
    return " && ".join(f"({end} < {start} || {end} - {start} >= {size} || ({end} - {start}) {IS_WHOLE})" for start, size in starts)


def _is_moved_by_bytes(place: dict, element: str) -> bool:
    pointer: dict | None = place
    while pointer is not None and (pointer["kind"] != BINARY_OPERATOR or pointee(pointer) == element):
        pointer = pointer_before(pointer)
    return pointer is not None


def _checks(places: list[dict], length: dict, records: Records) -> Iterator[Wrap]:
    types = [pointee(start_of(place)) for place in places]
    moved = [place for place, element in zip(places, types) if _is_moved_by_bytes(place, element)]
    if _counts_elements(length, types[0]) and not moved:
        return
    if all(POINTER in spelled for spelled in types):
        yield checked_value(length, SIZE_TYPE, f"{CHECKED_VALUE} {IS_WHOLE}", CUT_POINTER)
        for place in moved:
            yield checked_value(place, SAME_TYPE, f"__CPROVER_POINTER_OFFSET({CHECKED_VALUE}) {IS_WHOLE}", CUT_POINTER)
    members = [list(_pointer_members(spelled, records)) for spelled in types if HAS_A_NAME_RE.fullmatch(spelled)]
    if len(members) == len(types) and all(members) and not moved:
        yield checked_value(length, SIZE_TYPE, _ends_in_no_member(types[0], members[0]), CUT_POINTER)


def whole_pointer_checks(root: dict) -> tuple[Wrap, ...]:
    writers, records = {**LIBRARY, **_writers_of_the_project(root)}, records_by_name([inner(root)])
    checks: list[Wrap] = []
    for call, is_constant in evaluated_nodes(root):
        writer = None if is_constant else _writer(call, writers)
        if writer is not None:
            arguments = inner(call)[1:]
            places = [arguments[place] for place in writer.places]
            checks += _checks(places, arguments[writer.length], records) if all(map(points_to_an_object, places)) else ()
    return tuple(checks)
