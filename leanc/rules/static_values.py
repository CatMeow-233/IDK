from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import replace

from leanc.lang.clang_ast import STATIC_STORAGE, STORAGE_CLASS_KEY, VAR_DECL
from leanc.rules import clang_nodes
from leanc.rules.array_lengths import UNKNOWN, length_of
from leanc.rules.clang_nodes import LOAD, REFERENCE, follows_a_pointer, parts_of_the_object, variables
from leanc.rules.clang_tree import (
    ATTRIBUTE_SUFFIX, FIELD_DECL, INITIALISER_LIST, MisreadCode, Wrap, children, end_offset, nodes, shown_code, source_offset, spelled_type, without_parentheses,
)
from leanc.rules.constant_values import EvaluatedCode, Number
from leanc.rules.member_arrays import records_by_name, type_name

__all__ = ["FLEXIBLE_VALUES", "READ_BEHIND_A_POINTER", "READ_TOO_EARLY", "static_values"]

NO_VALUE, NEWLINE, UNNAMED = "ImplicitValueInitExpr", b"\n", ""
MARK_OF_A_CHANGED_NAME, TOO_LARGE_FOR_A_LITERAL = "$", 1 << 63
FLEXIBLE_VALUES = (
    "CBMC gives the last member of `{code}`, an array without a length, no elements, whatever the initialiser says; give the array a length in "
    "the type, or fill a block of malloc in the harness"
)
READ_TOO_EARLY = (
    "the first value of `{name}` is made from `{read}`, which has no value yet in CBMC: it sets the objects of a program in the order of the "
    "alphabet; make the value read from `{read}` an enumeration constant or a macro"
)
READ_BEHIND_A_POINTER = "Lean C cannot tell which object the first value of `{name}` is read from; write the value itself"
_PLACE_RE = re.compile(r":\d+:\d+(?=\))")


def _place_in_a_type_name(record: dict, data: bytes) -> str:
    begin = source_offset(record)
    return f":{data.count(NEWLINE, 0, begin) + 1}:{begin - data.rfind(NEWLINE, 0, begin)}"


def _records_with_an_open_array(root: dict, data: bytes) -> set[str]:
    found: set[str] = set()
    for name, records in records_by_name(children(root)).items():
        for record in records:
            members = [part for part in children(record) if part["kind"] == FIELD_DECL]
            if members and length_of(members[-1]) == UNKNOWN:
                found |= {name or UNNAMED, _place_in_a_type_name(record, data)}
    return found


def _has_values(initialiser: dict) -> bool:
    return bool(children(initialiser)) if initialiser["kind"] == INITIALISER_LIST else initialiser["kind"] != NO_VALUE


def _refuse_values_of_an_open_array(root: dict, text: str) -> None:
    lists = [node for node in nodes(root) if node["kind"] == INITIALISER_LIST and children(node) and length_of(node) is None]
    records = _records_with_an_open_array(root, text.encode("utf-8")) if lists else set()
    for values in lists if records else ():
        spelled = spelled_type(values["type"])
        place = _PLACE_RE.search(spelled)
        if (place[0] if place else type_name(spelled)) in records and _has_values(children(values)[-1]):
            raise MisreadCode(FLEXIBLE_VALUES.format(code=shown_code(text, values)), source_offset(values))


def _known_values(code: EvaluatedCode) -> dict[str, Number]:
    constants, known = code.constants, dict(code.constants.enumerators)
    for node in children(code.root):
        if node["kind"] == VAR_DECL and node.get("init"):
            [initialiser, *_] = (part for part in children(node) if not part["kind"].endswith(ATTRIBUTE_SUFFIX))
            value = replace(constants, enumerators=known).value(initialiser)
            if value is not None and abs(value) < TOO_LARGE_FOR_A_LITERAL:
                known[node["id"]] = value
    return known


def _is_set_before(read: str, name: str) -> bool:
    return MARK_OF_A_CHANGED_NAME not in read + name and read.encode("utf-8") < name.encode("utf-8")


def _written_values(code: EvaluatedCode) -> Iterator[Wrap]:
    outside_functions, known = {node["id"] for node in children(code.root) if node["kind"] == VAR_DECL}, _known_values(code)
    for declared in (node for node in nodes(code.root) if node["kind"] == VAR_DECL and node.get("init")):
        is_outside_functions = declared["id"] in outside_functions
        if not is_outside_functions and declared.get(STORAGE_CLASS_KEY) != STATIC_STORAGE:
            continue
        for load in (node for node in clang_nodes.nodes(declared) if node.get("castKind") == LOAD):
            [place] = children(load)
            if any(map(follows_a_pointer, parts_of_the_object(place))):
                raise MisreadCode(READ_BEHIND_A_POINTER.format(name=declared["name"]), source_offset(load))
            for read in variables(place):
                if is_outside_functions and _is_set_before(read["name"], declared["name"]):
                    continue
                if without_parentheses(place)["kind"] != REFERENCE or read["id"] not in known:
                    raise MisreadCode(READ_TOO_EARLY.format(name=declared["name"], read=read["name"]), source_offset(load))
                number = f"(({spelled_type(load['type'])}){known[read['id']]!r})"
                yield Wrap(source_offset(load), end_offset(load), f"(1 ? {number} : (", "))")


def static_values(code: EvaluatedCode) -> tuple[Wrap, ...]:
    _refuse_values_of_an_open_array(code.root, code.text)
    return tuple(_written_values(code))
