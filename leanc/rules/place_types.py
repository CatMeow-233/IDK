from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from typing import NamedTuple

from leanc.lang.clang_ast import NAME_KEY
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import BIT_FIELD_MARK, INTEGERS, WIDE_INTEGERS, spelled_type
from leanc.rules.pointer_bytes import UNION, fields_of, records_by_name
from leanc.rules.pointer_checks import VECTOR_LENGTH
from leanc.rules.typeof_types import names_of_types

__all__ = ["BYTES", "FUNCTION", "UNKNOWN_TYPE", "VOID", "PlaceTypes", "Shape", "Shapes", "behind", "element", "has_a_name", "is_a_pointer_type", "is_a_row_of", "is_whole"]

POINTER, UNKNOWN_TYPE, FUNCTION, VOID, LIST_OF_ARGUMENTS = "*", "?", "code", "void", {"__builtin_va_list": {"struct __va_list_tag[1]"}}
BYTES = frozenset({"char", "signed char", "unsigned char", "_Bool"})
FLOATS = frozenset({"float", "double", "long double", "_Float16", "_Float32", "_Float64", "__float128", "_Float128"})
SCALARS = frozenset({VOID, *INTEGERS, *WIDE_INTEGERS, *FLOATS, *(f"_Complex {name}" for name in ("float", "double", "long double"))})
AS_WIDE_AS_A_POINTER = frozenset({"long", "unsigned long", "long long", "unsigned long long", "double"})
RECORDS, ENUM, UNNAMED_ENUM = ("struct ", "union "), "enum ", "enum without a name"
_DECLARATOR_RE, _ARRAY_RE = re.compile(r"\((\*+)((?:\[\d*\])*)\)"), re.compile(r"(.*?)((?:\[[^][]*\])+)")
_UNNAMED_RE = re.compile(r".*\((?:unnamed|anonymous)(?: (?:struct|union|enum))? at (.*)\)")
_NAME_RE, _TYPEOF_RE = re.compile(r"(?:struct )?\w+"), re.compile(r"typeof ?\(\w+\)")
_VECTOR_RE = re.compile(r"__attribute__\(\(__vector_size__\((\d+)[\w ]+\)\)\)\)? (.+)|(.+) __attribute__\(\(ext_vector_type\((\d+)\)\)\)")


def split(place: str) -> tuple[str, str]:
    array = _ARRAY_RE.fullmatch(place)
    return (place, "") if array is None else (array[1], array[2])


def element(place: str) -> str:
    return split(place)[0]


def has_a_name(place: str) -> bool:
    return _NAME_RE.fullmatch(place) is not None


def is_a_row_of(row: str, place: str) -> bool:
    return element(row) == element(place) and split(place)[1].endswith(split(row)[1])


def behind(pointer: str) -> str:
    return pointer.removesuffix(POINTER)


def is_a_pointer_type(place: str) -> bool:
    return element(place).endswith(POINTER)


def is_whole(place: str) -> bool:
    return is_a_pointer_type(place) or element(place) in AS_WIDE_AS_A_POINTER


class Field(NamedTuple):
    name: str | None
    place: str
    is_a_bit_field: bool


class Shape(NamedTuple):
    tag: str
    fields: tuple[Field, ...]


class Shapes:
    def __init__(self) -> None:
        self.known: dict[str, set[Shape]] = {}
        self.answers: dict[tuple[str, str], bool] = {}
        self.numbers_hold_pointers = False

    def carries(self, place: str) -> bool:
        return is_a_pointer_type(place) or (self.numbers_hold_pointers and element(place) in AS_WIDE_AS_A_POINTER)

    def of(self, place: str) -> Shape | None:
        shapes = self.known.get(place, ())
        return next(iter(shapes)) if len(shapes) == 1 else None

    def _any_part(self, question: str, place: str, answer: Callable[[str], bool]) -> bool:
        place, shape = element(place), self.of(element(place))
        if (question, place) not in self.answers:
            self.answers[question, place] = True
            parts = () if shape is None else shape.fields
            self.answers[question, place] = answer(place) or any([self._any_part(question, field.place, answer) for field in parts])
        return self.answers[question, place]

    def holds_a_pointer(self, place: str) -> bool:
        return self._any_part("pointer", place, lambda part: self.of(part) is None and (self.carries(part) or not _is_a_number(part)))

    def is_unknown(self, place: str) -> bool:
        return self._any_part("unknown", place, lambda part: part == UNKNOWN_TYPE or len(self.known.get(part, ())) > 1)

    def first_members(self, place: str) -> Iterator[str]:
        while (shape := self.of(element(place))) is not None and shape.tag != UNION and shape.fields and not shape.fields[0].is_a_bit_field:
            place = shape.fields[0].place
            yield from (place, element(place))

    def is_the_first_member(self, member: str, place: str) -> bool:
        return not self.carries(member) and member in self.first_members(place)

    def are_one_type(self, first: str, second: str) -> bool:
        return element(first) == element(second) or (self.carries(first) and self.carries(second))


def _is_a_number(place: str) -> bool:
    return place in SCALARS or place == FUNCTION or place.startswith(ENUM) or _VECTOR_RE.fullmatch(place) is not None


class PlaceTypes:
    def __init__(self, unit: Unit, shapes: Shapes) -> None:
        self.names, self.shapes = names_of_types({"kind": "", "inner": unit.declarations}) | LIST_OF_ARGUMENTS, shapes
        records = records_by_name([unit.declarations]).items()
        self.unnamed = {at[1]: record for name, listed in records for record in listed if (at := _UNNAMED_RE.fullmatch(name)) is not None}
        self.known: dict[str, str] = {}
        self.records: dict[str, str] = {}
        for name, record in ((name, record) for name, listed in records for record in listed):
            shape, has_no_name = self._shape(record), _UNNAMED_RE.fullmatch(name) is not None
            place = f"{shape.tag} {record[NAME_KEY]}" if NAME_KEY in record else str(shape) if has_no_name else name
            is_the_second = place in self.records.values() and not has_no_name
            self.records[record["id"]] = place
            shapes.known.setdefault(place, set()).update((shape, Shape("", ())) if is_the_second else (shape,))

    def _shape(self, record: dict) -> Shape:
        listed = (field for field in fields_of(record) if NAME_KEY in field or BIT_FIELD_MARK not in field)
        fields = (Field(field.get(NAME_KEY), self.of(spelled_type(field["type"])), BIT_FIELD_MARK in field) for field in listed)
        return Shape(record["tagUsed"], tuple(fields))

    def of(self, spelled: str) -> str:
        if spelled not in self.known:
            self.known[spelled] = UNKNOWN_TYPE
            self.known[spelled] = self._read(spelled.replace(VECTOR_LENGTH, ""))
        return self.known[spelled]

    def _read(self, spelled: str) -> str:
        declarator, unnamed, array = _DECLARATOR_RE.search(spelled), _UNNAMED_RE.fullmatch(spelled), _ARRAY_RE.fullmatch(spelled)
        if unnamed is not None:
            unknown = UNNAMED_ENUM if spelled.startswith(ENUM) else UNKNOWN_TYPE
            return str(self._shape(self.unnamed[unnamed[1]])) if unnamed[1] in self.unnamed else unknown
        if declarator is not None:
            start, end = spelled[: declarator.start()].strip(), spelled[declarator.end() :]
            return f"{FUNCTION if end.startswith('(') else self.of(f'{start}{end}')}{declarator[1]}{declarator[2]}"
        if array is not None:
            inside, lengths = split(self.of(array[1].strip()))
            return f"{inside}{array[2]}{lengths}"
        if spelled.endswith(POINTER):
            return f"{self.of(spelled.removesuffix(POINTER).strip())}{POINTER}"
        return self._of_a_name(spelled)

    def _of_a_name(self, name: str) -> str:
        vector = _VECTOR_RE.fullmatch(name)
        if vector is not None:
            return name if self.of(vector[2] or vector[3]) in SCALARS else UNKNOWN_TYPE
        if name in SCALARS or name.startswith((ENUM, *RECORDS)):
            return name
        meanings = {name if meaning == name else self.of(meaning) for meaning in self.names.get(name, ())}
        if meanings:
            return meanings.pop() if len(meanings) == 1 else UNKNOWN_TYPE
        return FUNCTION if name.endswith(")") and _TYPEOF_RE.fullmatch(name) is None else UNKNOWN_TYPE
