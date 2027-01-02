from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass
from itertools import compress
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL, NAME_KEY
from leanc.rules import clang_tree
from leanc.rules.clang_nodes import (
    ADDRESS_OF, ARRAY_DECAY, BINARY_OPERATOR, CALL, CASTS, LOAD, PARAMETER_DECL, PARENTHESES, REFERENCE, SUBSCRIPT, evaluated_nodes, inner, nodes,
)
from leanc.rules.clang_tree import BIT_FIELD_MARK, Wrap, children, end_offset, hides_a_named_type, source_offset, spelled_type, without_parentheses
from leanc.rules.constant_values import EvaluatedCode
from leanc.rules.inserted_checks import CHECKED_VALUE, CUT_POINTER, checked_value, copied
from leanc.rules.member_arrays import ElementKinds
from leanc.rules.pointer_bytes import (
    COPIERS, WRITERS, fields_of, library_name, names_of_other_types, pointee, pointer_before, pointers_in, record_name, records_by_name, start_of,
)
from leanc.rules.pointer_checks import points_to_an_object

__all__ = ["as_a_count", "whole_pointer_checks"]

POINTER, UNION, ENUM, SIZEOF, LENGTH, FIRST, KEEPS_WHOLE_POINTERS = "*", "union", "enum ", "sizeof", "[", "[0]", frozenset({"IntegralCast", "NoOp"})
POINTER_BYTES = 8
SIZE_TYPE, SAME_TYPE = "unsigned long", "__auto_type"
IS_WHOLE, IS_NOTHING, OTHER_ALIGNMENTS = f"% {POINTER_BYTES} == 0", "== 0", frozenset({"PackedAttr", "MaxFieldAlignmentAttr", "AlignedAttr"})
IS_NO_POINTER, IS_NO_RECORD = "!= 5", "< 12"
SCOPES_OF_AN_UNNAMED_TYPE_RE = re.compile(r"(?:\w+::)+(?=\()")
HAS_A_NAME_RE, LENGTHS_OF_AN_ARRAY_RE = re.compile(r"(?:struct )?\w+"), re.compile(r" ?(?:\[[^][]*\])+$")

Records = Mapping[str, list[dict]]


def _listed_name(spelled: str) -> str:
    return SCOPES_OF_AN_UNNAMED_TYPE_RE.sub("", record_name(spelled))


def _records_by_listed_name(root: dict) -> Records:
    records: dict[str, list[dict]] = {}
    for name, found in records_by_name([inner(root)]).items():
        records.setdefault(_listed_name(name), []).extend(found)
    return records


class Writer(NamedTuple):
    places: tuple[int, ...]
    length: int


LIBRARY = {name: Writer((0, 1) if name in COPIERS else (0,), 1 if name == "bzero" else 2) for name in WRITERS}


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


class _Member(NamedTuple):
    path: str
    length: int | None
    dimensions: int = 0


class _Element(NamedTuple):
    spelled: str
    code: str


def _measured_type(length: dict) -> str:
    return spelled_type(length.get("argType") or next(iter(children(length)), {}).get("type")) if length.get("name") == SIZEOF else ""


def as_a_count(length: dict) -> dict:
    while length["kind"] == PARENTHESES or length.get("castKind") in KEEPS_WHOLE_POINTERS:
        [length] = inner(length)
    return length


def _size_that_counts(length: dict, spelled: str, elements: ElementKinds) -> dict | None:
    length = as_a_count(length)
    if length["kind"] == BINARY_OPERATOR and length["opcode"] == "*":
        return next(filter(None, (_size_that_counts(factor, spelled, elements) for factor in inner(length))), None)
    measured = elements.written_out(_measured_type(length))
    counts = measured == spelled or measured.startswith(f"{spelled}{LENGTH}") or (POINTER in spelled and POINTER in measured)
    return length if counts else None


def _is_another_kind(element: str, is_another: str) -> str:
    return f"{copied(f'__builtin_classify_type({element})')} {is_another} || "


def _ends_in_no_member(spelled: str, members: list[_Member], keeps_pointers_whole: str) -> str:
    end = f"({CHECKED_VALUE} % {copied(f'sizeof({spelled})')})"

    def is_no_end_in(member: _Member) -> str:
        start, place = copied(f"__builtin_offsetof({spelled}, {member.path})"), f"(({spelled} *)0)->{member.path}"
        size, one = member.length, POINTER_BYTES
        if size is None:
            size, one = copied(f"sizeof({place})"), copied(f"sizeof({place}{FIRST * member.dimensions})")
        return f"({end} < {start} || {end} - {start} >= {size} || ({end} - {start}) % {one} {keeps_pointers_whole})"

    return " && ".join(map(is_no_end_in, members))


def _is_moved_by_bytes(place: dict, whole_steps: Collection[str]) -> bool:
    pointer: dict | None = place
    while pointer is not None and (pointer["kind"] != BINARY_OPERATOR or pointee(pointer) in whole_steps):
        pointer = pointer_before(pointer)
    return pointer is not None


def _may_lead_behind_the_object(place: dict) -> bool:
    start = start_of(place)
    named = without_parentheses(inner(start)[0]) if start.get("opcode") == ADDRESS_OF else start
    stepped = inner(named) if named["kind"] == SUBSCRIPT else [start] * _is_moved_by_bytes(place, ())
    return bool(stepped) and all(part.get("castKind") != ARRAY_DECAY for part in stepped)


@dataclass(frozen=True)
class _Checks:
    data: bytes
    elements: ElementKinds
    records: Records
    names_of_other_types: Collection[str]
    hides_a_type: bool
    keeps_pointers_whole: str

    def code(self, node: dict) -> str:
        return " ".join(self.data[source_offset(node) : end_offset(node)].decode("utf-8").split())

    def element(self, pointer: dict) -> _Element:
        spelled, code = self.elements.written_out(pointee(pointer)), f"*({self.code(pointer)})"
        lengths = None if POINTER in spelled else LENGTHS_OF_AN_ARRAY_RE.search(spelled)
        return _Element(spelled, code) if lengths is None else _Element(spelled[: lengths.start()], f"({code}){FIRST * lengths[0].count(LENGTH)}")

    def definitions(self, spelled: str) -> list[dict]:
        return [] if POINTER in spelled or spelled.startswith(ENUM) else self.records.get(_listed_name(spelled), [])

    def may_name_two_types(self, spelled: str) -> bool:
        definitions = self.definitions(spelled)
        members = [self.elements.written_out(spelled_type(field["type"])) for record in definitions for field in fields_of(record)]
        holds_a_pointer = any(POINTER in member or self.elements.is_unknown(member) or self.definitions(member) for member in members)
        names_another = self.hides_a_type or spelled in self.names_of_other_types
        return POINTER not in spelled and (names_another or (len(definitions) > 1 and holds_a_pointer))

    def is_unknown(self, spelled: str) -> bool:
        return self.elements.is_unknown(spelled) or (self.elements.is_a_record(spelled) and self.may_name_two_types(spelled))

    def pointer_members(self, spelled: str, path: str = "") -> Iterator[_Member]:
        definitions = self.definitions(spelled) if LENGTH not in spelled else []
        for record in definitions if len(definitions) == 1 else ():
            for field in fields_of(record) if record.get("tagUsed") != UNION else ():
                named, member = f"{path}{field.get(NAME_KEY)}", self.elements.written_out(spelled_type(field["type"]))
                if BIT_FIELD_MARK in field:
                    continue
                if POINTER in member:
                    yield _Member(named, pointers_in(member) * POINTER_BYTES)
                elif self.is_unknown(member.partition(LENGTH)[0].strip()):
                    yield _Member(named, None, member.count(LENGTH))
                else:
                    yield from self.pointer_members(member, f"{named}." if NAME_KEY in field else path)

    def holds_pointers(self, element: _Element) -> bool:
        return POINTER in element.spelled or self.elements.is_unknown(element.spelled)

    def may_hold_pointers(self, element: _Element) -> bool:
        return self.holds_pointers(element) or self.is_unknown(element.spelled) or any(self.pointer_members(element.spelled))

    def unless(self, element: _Element, is_another: str) -> str:
        return _is_another_kind(element.code, is_another) if self.is_unknown(element.spelled) else ""

    def of(self, places: list[dict], length: dict) -> Iterator[Wrap]:
        starts = list(map(start_of, places))
        elements = list(map(self.element, starts))
        written, spelled = elements[0], elements[0].spelled
        moved = [_is_moved_by_bytes(place, (pointee(start), element.spelled)) for place, start, element in zip(places, starts, elements)]
        size = _size_that_counts(length, spelled, self.elements)
        if size is not None and not (any(moved) or self.elements.is_unknown(spelled)):
            if self.may_name_two_types(spelled):
                yield checked_value(length, SIZE_TYPE, f"{copied(self.code(size))} % {copied(f'sizeof({written.code})')} == 0", CUT_POINTER)
            return
        if _may_lead_behind_the_object(places[0]) and not all(map(self.may_hold_pointers, elements)):
            return
        if self.holds_pointers(written):
            yield checked_value(length, SIZE_TYPE, f"{self.unless(written, IS_NO_POINTER)}{CHECKED_VALUE} {IS_WHOLE}", CUT_POINTER)
            for place, element in compress(zip(places, elements), moved):
                if self.holds_pointers(element):
                    others = "".join(self.unless(one, IS_NO_POINTER) for one in dict.fromkeys((written, element)))
                    yield checked_value(place, SAME_TYPE, f"{others}__CPROVER_POINTER_OFFSET({CHECKED_VALUE}) {IS_WHOLE}", CUT_POINTER)
        members, is_unknown = list(self.pointer_members(spelled)), self.is_unknown(spelled)
        if moved[0] or not (members or is_unknown):
            return
        named = spelled if HAS_A_NAME_RE.fullmatch(spelled) else f"__typeof__({written.code})"
        whole = f"{CHECKED_VALUE} % {copied(f'sizeof({written.code})')} {self.keeps_pointers_whole}"
        inside = whole if is_unknown else _ends_in_no_member(named, members, self.keeps_pointers_whole)
        yield checked_value(length, SIZE_TYPE, f"{self.unless(written, IS_NO_RECORD)}{inside}", CUT_POINTER)


def whole_pointer_checks(code: EvaluatedCode, elements: ElementKinds) -> tuple[Wrap, ...]:
    root, hides_a_type = code.root, hides_a_named_type(code.root, code.text)
    may_split_eight_bytes = hides_a_type or any(node["kind"] in OTHER_ALIGNMENTS for node in clang_tree.nodes(root))
    writers, checks = {**LIBRARY, **_writers_of_the_project(root)}, _Checks(
        code.text.encode("utf-8"), elements, _records_by_listed_name(root), names_of_other_types(inner(root)), hides_a_type,
        IS_NOTHING if may_split_eight_bytes else IS_WHOLE,
    )
    found: list[Wrap] = []
    for call, is_constant in evaluated_nodes(root):
        writer = None if is_constant else _writer(call, writers)
        if writer is not None:
            arguments = inner(call)[1:]
            places = [arguments[place] for place in writer.places]
            found += checks.of(places, arguments[writer.length]) if all(map(points_to_an_object, places)) else ()
    return tuple(found)
