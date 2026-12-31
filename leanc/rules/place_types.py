from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable, Iterator
from itertools import chain
from typing import NamedTuple

from leanc.lang.clang_ast import FUNCTION_DECL, NAME_KEY, RECORD_DECL, TYPEDEF_DECL
from leanc.rules.clang_nodes import nodes
from leanc.rules.clang_tree import BIT_FIELD_MARK, INTEGERS, WIDE_INTEGERS, spelled_type
from leanc.rules.pointer_bytes import UNION, fields_of, record_name, records_by_name, spelled_name
from leanc.rules.pointer_checks import VECTOR_LENGTH
from leanc.rules.typeof_types import names_of_types

__all__ = [
    "BYTES", "FUNCTION", "UNKNOWN_TYPE", "VOID", "PlaceTypes", "Shape", "Shapes", "TypesOfAFile", "behind", "bytes_of_a_number", "element", "is_a_pointer_type", "is_whole", "lies_in_the_rows_of",
    "members_of", "shown",
]

POINTER, UNKNOWN_TYPE, FUNCTION, VOID, LIST_OF_ARGUMENTS = "*", "?", "code", "void", {"__builtin_va_list": {"struct __va_list_tag[1]"}}
BITS_OF_A_BYTE = 8
BYTES = frozenset({"char", "signed char", "unsigned char", "_Bool"})
FLOATS = frozenset({"float", "double", "long double", "_Float16", "_Float32", "_Float64", "__float128", "_Float128"})
SCALARS = frozenset({VOID, *INTEGERS, *WIDE_INTEGERS, *FLOATS, *(f"_Complex {name}" for name in ("float", "double", "long double"))})
AS_WIDE_AS_A_POINTER = frozenset({"long", "unsigned long", "long long", "unsigned long long", "double"})
ENUM, UNNAMED_ENUM, QUALIFIED_TYPE = "enum ", "enum without a name", "qualType"
UNNAMED_RECORD, WITHOUT_MEMBERS = "Shape(", "without members: "
SHOWN = {UNKNOWN_TYPE: "a type that Lean C cannot read", FUNCTION: "a function", UNNAMED_RECORD: "a record without a name"}
_DECLARATOR_RE, _ARRAY_RE = re.compile(r"\((\*+)((?:\[\d*\])*)\)"), re.compile(r"(.*?)((?:\[[^][]*\])+)")
_UNNAMED_RE = re.compile(r".*\((?:unnamed|anonymous)(?: (?:struct|union|enum))? at (.*)\)")
_SCOPE_RE, _NAME_RE, _ATOMIC_RE = re.compile(r"@\w+"), re.compile(r"(?:struct )?\w+"), re.compile(r"_Atomic\((.+)\)")
_RECORD_RE = re.compile(r"(?:struct|union) [\w$]+")
_WRITTEN_WITH_PARENTHESES_RE = re.compile(r"(?:.*\W)?(?:_Atomic|_BitInt|typeof|__attribute__) ?")
_VECTOR_RE = re.compile(r"__attribute__\(\(__vector_size__\((\d+)[\w ]+\)\)\)\)? (.+)|(.+) __attribute__\(\(ext_vector_type\((\d+)\)\)\)")


def split(place: str) -> tuple[str, str]:
    array = _ARRAY_RE.fullmatch(place)
    return (place, "") if array is None else (array[1], array[2])


def element(place: str) -> str:
    return split(place)[0]


def lies_in_the_rows_of(row: str, place: str) -> bool:
    return split(place)[1].endswith(split(row)[1])


def behind(pointer: str) -> str:
    return pointer.removesuffix(POINTER)


def is_a_pointer_type(place: str) -> bool:
    return element(place).endswith(POINTER)


def is_whole(place: str) -> bool:
    return is_a_pointer_type(place) or element(place) in AS_WIDE_AS_A_POINTER


def bytes_of_a_number(place: str) -> int | None:
    kind = INTEGERS.get(place)
    return None if kind is None else max(1, kind.bits // BITS_OF_A_BYTE)


def shown(place: str) -> str:
    name = _SCOPE_RE.sub("", place).removeprefix(WITHOUT_MEMBERS)
    unnamed = next((text for start, text in SHOWN.items() if name.startswith(start)), None)
    return f"`{name}`" if unnamed is None else f"{'a pointer to ' * is_a_pointer_type(name)}{unnamed}"


def members_of(record: dict) -> list[dict]:
    return [field for field in fields_of(record) if NAME_KEY in field or BIT_FIELD_MARK not in field]


class Field(NamedTuple):
    name: str | None
    place: str
    shape: Shape | None


class Shape(NamedTuple):
    tag: str
    fields: tuple[Field, ...]


class Shapes:
    def __init__(self) -> None:
        self.known: dict[str, set[Shape]] = {}
        self.answers: dict[tuple[str, str], bool] = {}
        self.numbers_hold_pointers = False

    def is_another_in_each_scope(self, name: str) -> bool:
        return len(self.known.get(name, ())) > 1

    def carries(self, place: str) -> bool:
        return is_a_pointer_type(place) or (self.numbers_hold_pointers and element(place) in AS_WIDE_AS_A_POINTER)

    def of(self, place: str) -> Shape | None:
        shapes = self.known.get(place, ())
        return next(iter(shapes)) if len(shapes) == 1 else None

    def _any_part(self, question: str, place: str, answer: Callable[[str, Shape | None], bool]) -> bool:
        def holds(part: str, shape: Shape | None) -> bool:
            return answer(part, shape) or any(holds(element(field.place), field.shape) for field in (shape.fields if shape else ()))

        place = element(place)
        if (question, place) not in self.answers:
            self.answers[question, place] = holds(place, self.of(place))
        return self.answers[question, place]

    def holds_a_pointer(self, place: str) -> bool:
        return self._any_part("pointer", place, lambda part, shape: shape is None and (self.carries(part) or not _is_a_number(part)))

    def is_unknown(self, place: str) -> bool:
        return self._any_part("unknown", place, lambda part, _: part == UNKNOWN_TYPE)

    def first_members(self, place: str) -> Iterator[str]:
        shape = self.of(element(place))
        while shape is not None and shape.tag != UNION and shape.fields:
            place, shape = shape.fields[0].place, shape.fields[0].shape
            yield from (place, element(place))

    def is_the_first_member(self, member: str, place: str) -> bool:
        return not self.carries(member) and member in self.first_members(place)

    def are_one_type(self, first: str, second: str) -> bool:
        return element(first) == element(second) or (self.carries(first) and self.carries(second))


def _is_a_number(place: str) -> bool:
    return place in SCALARS or place == FUNCTION or place.startswith(ENUM) or _VECTOR_RE.fullmatch(place) is not None


def _is_a_function(spelled: str) -> bool:
    depth = 0
    for at in range(len(spelled) - 1, -1, -1):
        depth += (spelled[at] == ")") - (spelled[at] == "(")
        if depth == 0:
            return spelled.endswith(")") and at > 0 and _WRITTEN_WITH_PARENTHESES_RE.fullmatch(spelled[:at]) is None
    return False


def _types_without_members(declarations: list[dict]) -> dict[str, str]:
    written = [node for node in chain.from_iterable(map(nodes, declarations)) if NAME_KEY in node]
    typedefs = {node[NAME_KEY]: spelled_type({QUALIFIED_TYPE: node["type"][QUALIFIED_TYPE]}) for node in written if node["kind"] == TYPEDEF_DECL and spelled_type(node["type"]) == node[NAME_KEY]}
    return typedefs | {name: name for name in (spelled_name(node) for node in written if node.get("completeDefinition") and not fields_of(node))}


class PlaceTypes:
    def __init__(self, declarations: list[dict], shapes: Shapes, scope: str) -> None:
        self.names, self.shapes, self.scope = names_of_types({"kind": "", "inner": declarations}) | LIST_OF_ARGUMENTS, shapes, scope
        listed = [(name, record) for name, records in records_by_name([declarations]).items() for record in records]
        self.unnamed = {at[1]: record for name, record in listed if (at := _UNNAMED_RE.fullmatch(name)) is not None}
        self.named: dict[str, list[dict]] = {}
        self.known: dict[str, str] = {}
        self.own: dict[str, Shape] = {}
        for name, record in listed:
            if NAME_KEY in record or _UNNAMED_RE.fullmatch(name) is None:
                self.named.setdefault(spelled_name(record) if NAME_KEY in record else name, []).append(record)
        self.without_members = _types_without_members(declarations)
        own = {name: self._shape(records[0]) for name, records in self.named.items() if len(records) == 1}
        for name, shape in own.items():
            shapes.known.setdefault(name, set()).add(shape)
        self.own.update(own)
        self.known.clear()

    def place_of(self, record: dict) -> str:
        name = next((name for name, records in self.named.items() if any(record is one for one in records)), None)
        return self._of_an_unnamed_record(record) if name is None else self._of_a_record(name)

    def _shape(self, record: dict) -> Shape:
        return Shape(record["tagUsed"], tuple(map(self._field, members_of(record))))

    def _field(self, field: dict) -> Field:
        place, name = _SCOPE_RE.sub("", self.of(spelled_type(field["type"]))), element(spelled_type(field["type"]).strip())
        records = self.named.get(element(place), ())
        at = _UNNAMED_RE.fullmatch(name)
        record = self.unnamed.get(at[1]) if at is not None else records[0] if len(records) == 1 else None
        return Field(field.get(NAME_KEY), place, None if record is None else self._shape(record))

    def members_inside(self, place: str) -> Iterator[tuple[str | None, str]]:
        shape = self.shapes.of(place)
        return ((field.name, field.place if field.place.startswith(UNNAMED_RECORD) else self.of(field.place)) for field in (shape.fields if shape else ()))

    def _of_a_record(self, name: str) -> str:
        if len(self.named.get(name, ())) > 1:
            return UNKNOWN_TYPE
        if name in self.without_members and name not in self.named:
            return f"{WITHOUT_MEMBERS}{self.without_members[name]}"
        if name not in self.own or not self.shapes.is_another_in_each_scope(name):
            return name
        self.shapes.known[f"{name}@{self.scope}"] = {self.own[name]}
        return f"{name}@{self.scope}"

    def of(self, spelled: str) -> str:
        if spelled not in self.known:
            self.known[spelled] = UNKNOWN_TYPE
            self.known[spelled] = self._read(spelled.replace(VECTOR_LENGTH, ""))
        return self.known[spelled]

    def _read(self, spelled: str) -> str:
        declarator, unnamed, array = _DECLARATOR_RE.search(spelled), _UNNAMED_RE.fullmatch(spelled), _ARRAY_RE.fullmatch(spelled)
        if unnamed is not None:
            unknown = UNNAMED_ENUM if spelled.startswith(ENUM) else UNKNOWN_TYPE
            return self._of_an_unnamed_record(self.unnamed[unnamed[1]]) if unnamed[1] in self.unnamed else unknown
        if declarator is not None:
            start, end = spelled[: declarator.start()].strip(), spelled[declarator.end() :]
            return f"{FUNCTION if end.startswith('(') else self.of(f'{start}{end}')}{declarator[1]}{declarator[2]}"
        if array is not None:
            inside, lengths = split(self.of(array[1].strip()))
            return f"{inside}{array[2]}{lengths}"
        if spelled.endswith(POINTER):
            return f"{self.of(spelled.removesuffix(POINTER).strip())}{POINTER}"
        return self._of_a_name(spelled)

    def _of_an_unnamed_record(self, record: dict) -> str:
        shape = self._shape(record)
        self.shapes.known.setdefault(str(shape), set()).add(shape)
        return str(shape)

    def _of_a_name(self, name: str) -> str:
        vector, atomic = _VECTOR_RE.fullmatch(name), _ATOMIC_RE.fullmatch(name)
        if vector is not None:
            return name if self.of(vector[2] or vector[3]) in SCALARS else UNKNOWN_TYPE
        if atomic is not None:
            return self.of(atomic[1])
        if name in SCALARS or name.startswith((ENUM, WITHOUT_MEMBERS)):
            return name
        if _RECORD_RE.fullmatch(name) is not None:
            return self._of_a_record(name)
        meanings = {self._of_a_record(name) if meaning == name else self.of(meaning) for meaning in self.names.get(name, ())}
        if meanings:
            return meanings.pop() if len(meanings) == 1 else UNKNOWN_TYPE
        return FUNCTION if _is_a_function(name) else UNKNOWN_TYPE


def _names_a_type(node: dict) -> bool:
    return NAME_KEY in node and (node["kind"] == TYPEDEF_DECL or (node["kind"] == RECORD_DECL and bool(fields_of(node))))


def _types_named_in(function: dict) -> set[str]:
    return {node[NAME_KEY] for node in nodes(function) if _names_a_type(node)}


class TypesOfAFile:
    def __init__(self, declarations: list[dict], shapes: Shapes, number: int) -> None:
        self.records = records_by_name([declarations])
        inside = {id(node): _types_named_in(node) for node in declarations if node["kind"] == FUNCTION_DECL}
        at_file_scope = {node[NAME_KEY] for node in declarations if _names_a_type(node)}
        scopes = Counter(chain(at_file_scope, *inside.values()))
        own = {declaration for declaration, names in inside.items() if any(scopes[name] > 1 for name in names)}
        shared = [node for node in declarations if id(node) not in own]
        self.at_file_scope = PlaceTypes(shared, shapes, str(number))
        self.inside = {id(node): PlaceTypes([*shared, node], shapes, f"{number}_{node[NAME_KEY]}") for node in declarations if id(node) in own}

    def seen_from(self, declaration: dict) -> PlaceTypes:
        return self.inside.get(id(declaration), self.at_file_scope)

    def is_one_named_record(self, place: str) -> bool:
        name = _SCOPE_RE.sub("", place)
        return _NAME_RE.fullmatch(name) is not None and len(self.records.get(record_name(name), ())) == 1
