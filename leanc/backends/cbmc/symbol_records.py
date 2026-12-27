from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, NamedTuple

from leanc.backends.cbmc.symbol_table import SOURCE_LOCATION_KEY, Symbol, SymbolTable, named_sub, node_id
from leanc.rules.record_layout import BITS_PER_BYTE, Member, Record, RecordKind, RecordSet, record_label
from leanc.rules.union_arrays import ADDED_MEMBER, MARK_OF_AN_ADDED_RECORD, START_OF_A_STRUCT

__all__ = [
    "BIT_FIELD_TYPE", "COMPLEX_TYPE", "RECORD_TAG_TYPES", "SEQUENCE_TYPES", "TypeSizes", "UnreadableType", "cbmc_records", "components",
    "misread_unions",
]

STRUCT, UNION = "struct", "union"
RECORD_KINDS = {STRUCT: RecordKind.STRUCT, UNION: RecordKind.UNION}
RECORD_TAG_TYPES = frozenset({"struct_tag", "union_tag"})
TAG_TYPES = RECORD_TAG_TYPES | {"c_enum_tag"}
WIDTH_TYPES = frozenset({"signedbv", "unsignedbv", "bv", "c_bool", "floatbv", "fixedbv", "pointer", "c_bit_field", "bool"})
SEQUENCE_TYPES = frozenset({"array", "vector"})
ENUM_TYPE = "c_enum"
COMPLEX_TYPE = "complex"
BIT_FIELD_TYPE = "c_bit_field"
CONSTANT_ID, POINTER, COMMENT = "constant", "pointer", "#"
COMPLEX_PARTS = 2
HEXADECIMAL_BASE = 16
MAX_TYPE_DEPTH = 64
POINTER_BITS = 64


class UnreadableType(ValueError):
    pass


class _Place(NamedTuple):
    kind: str | None
    begin: int
    type: Any
    is_named: bool
    in_an_array: bool

    def is_read_as(self, other: _Place) -> bool:
        return self[:3] != other[:3] and abs(self.begin - other.begin) < POINTER_BITS


def _only_sub(node: Any) -> Any:
    sub = node.get("sub") if isinstance(node, dict) else None
    if not isinstance(sub, list) or len(sub) != 1:
        raise UnreadableType(f"a {node_id(node)} type without one element type")
    return sub[0]


def _all_components(node: Any) -> list[Any]:
    listed = named_sub(node, "components")
    sub = listed.get("sub") if isinstance(listed, dict) else None
    return list(sub) if isinstance(sub, list) else []


def _is_named(component: Any, prefix: str) -> bool:
    return (node_id(named_sub(component, "name")) or "").startswith(prefix)


def components(node: Any) -> list[Any]:
    return [component for component in _all_components(node) if not _is_named(component, ADDED_MEMBER)]


def _without_comments(node: Any) -> Any:
    if isinstance(node, list):
        return [_without_comments(part) for part in node]
    if not isinstance(node, dict):
        return node
    named = {key: _without_comments(value) for key, value in (node.get("namedSub") or {}).items() if not key.startswith(COMMENT)}
    return {"id": node.get("id"), "namedSub": named, "sub": _without_comments(node.get("sub") or [])}


def _reads_another_place(places: list[_Place]) -> bool:
    named = [place for place in places if place.is_named]
    pointers = [place for place in places if place.kind == POINTER]
    if any(place.kind in SEQUENCE_TYPES for place in places) and (
        any(place.kind != POINTER for place in named) or (named and any(place.in_an_array for place in pointers))
    ):
        return True
    return any(place.is_read_as(pointer) for place in named if place.kind == POINTER for pointer in pointers)


def _is_padding(component: Any) -> bool:
    return named_sub(component, "#is_padding") is not None


def _holds_a_mark(record: Any) -> bool:
    return any(_is_named(component, MARK_OF_AN_ADDED_RECORD) for component in _all_components(record))


@dataclass
class TypeSizes:
    table: SymbolTable

    def resolved(self, node: Any) -> Any:
        if node_id(node) not in TAG_TYPES:
            return node
        identifier = node_id(named_sub(node, "identifier"))
        symbol = self.table.get(identifier or "")
        if symbol is None or not symbol.is_type:
            raise UnreadableType(f"the tag {identifier} that is not in the symbol table")
        return symbol.type_node

    def is_an_added_union(self, node: Any) -> bool:
        tag = self.table.get(node_id(named_sub(node, "identifier")) or "")
        return tag is not None and tag.type_id == UNION and _holds_a_mark(tag.type_node)

    def is_added(self, record: Any) -> bool:
        parts = _all_components(record)
        holds_an_added_union = node_id(record) == STRUCT and any(self.is_an_added_union(named_sub(part, "type")) for part in parts)
        return _holds_a_mark(record) or holds_an_added_union or (bool(parts) and all(_is_named(part, ADDED_MEMBER) or _is_padding(part) for part in parts))

    def components(self, node: Any) -> list[Any]:
        found = []
        for component in components(node):
            member = named_sub(component, "type")
            found += self.components(self.resolved(member)) if self.is_an_added_union(member) else [component]
        return found

    def places(self, node: Any, begin: int = 0, *, are_named: bool = True, are_added: bool = False, in_an_array: bool = False) -> Iterator[_Place]:
        is_a_struct, end = node_id(node) == STRUCT, None
        for component in _all_components(node):
            begin = begin if end is None or not is_a_struct else begin + self.width(end)
            end = named_sub(component, "type")
            is_added, resolved = _is_named(component, ADDED_MEMBER) or (not is_a_struct and _is_padding(component)), self.resolved(end)
            if is_added and _is_named(component, START_OF_A_STRUCT):
                yield from self.places(resolved, begin, are_added=True)
            elif not is_added and not (are_added and self.is_an_added_union(end)):
                yield from self._places_of(resolved, begin, are_named and not self.is_an_added_union(end), in_an_array)

    def _places_of(self, node: Any, begin: int, is_named: bool, in_an_array: bool) -> Iterator[_Place]:
        kind = node_id(node)
        if kind != STRUCT and is_named or kind not in RECORD_KINDS:
            yield _Place(kind, begin, _without_comments(node), is_named, in_an_array)
        if kind in SEQUENCE_TYPES:
            yield from self._places_of(self.resolved(_only_sub(node)), begin, False, True)
        elif kind in RECORD_KINDS:
            yield from self.places(node, begin, are_named=is_named and kind == STRUCT, in_an_array=in_an_array)

    def _shows_more_than_it_holds(self, union: Any) -> bool:
        shown = [part for part in _all_components(union) if _is_named(part, START_OF_A_STRUCT)]
        return bool(shown) and self._longest(shown) > self._longest([part for part in _all_components(union) if part not in shown])

    def _longest(self, parts: list[Any]) -> int:
        return max((self.width(named_sub(part, "type")) for part in parts), default=0)

    def is_misread(self, union: Any) -> bool:
        if _holds_a_mark(union):
            return any(map(_is_padding, _all_components(union)))
        try:
            return self._shows_more_than_it_holds(union) or _reads_another_place([*self.places(union)])
        except UnreadableType:
            return True

    def width(self, node: Any, depth: int = 0) -> int:
        if depth > MAX_TYPE_DEPTH:
            raise UnreadableType("types nested too deep")
        node = self.resolved(node)
        type_id = node_id(node)
        if type_id in WIDTH_TYPES:
            width = node_id(named_sub(node, "width"))
            if width is None or not width.isdecimal():
                raise UnreadableType(f"a {type_id} type without a width")
            return int(width)
        if type_id == ENUM_TYPE:
            return self.width(_only_sub(node), depth + 1)
        if type_id in SEQUENCE_TYPES:
            return self.count(node) * self.width(_only_sub(node), depth + 1)
        if type_id == COMPLEX_TYPE:
            return COMPLEX_PARTS * self.width(_only_sub(node), depth + 1)
        if type_id == STRUCT:
            return sum(self.width(named_sub(c, "type"), depth + 1) for c in _all_components(node))
        if type_id == UNION:
            return max((self.width(named_sub(c, "type"), depth + 1) for c in _all_components(node)), default=0)
        raise UnreadableType(f"the type id {type_id!r}")

    @staticmethod
    def count(node: Any) -> int:
        size = named_sub(node, "size")
        value = node_id(named_sub(size, "value")) if node_id(size) == CONSTANT_ID else None
        if value is None:
            raise UnreadableType(f"a {node_id(node)} type without a constant size")
        try:
            return int(value, HEXADECIMAL_BASE)
        except ValueError as error:
            raise UnreadableType(f"a {node_id(node)} type whose size {value[:40]!r} is not a number") from error

    def shifted_bit_fields(self, node: Any, begin: int = 0) -> list[tuple[int, int]]:
        node = self.resolved(node)
        if node_id(node) == BIT_FIELD_TYPE:
            end = begin + self.width(node)
            return [(begin, end)] if begin % BITS_PER_BYTE and end > -(-begin // BITS_PER_BYTE) * BITS_PER_BYTE else []
        if node_id(node) in SEQUENCE_TYPES:
            element = _only_sub(node)
            starts = range(begin, begin + self.width(node), self.width(element)) if self.shifted_bit_fields(element) else ()
            return [field for start in starts for field in self.shifted_bit_fields(element, start)]
        found = []
        for component in self.components(node):
            member = named_sub(component, "type")
            found += self.shifted_bit_fields(member, begin)
            begin += self.width(member) if node_id(node) == STRUCT else 0
        return found

    def element_bits(self, node: Any) -> int | None:
        element = None
        for _ in range(MAX_TYPE_DEPTH):
            if node_id(node) not in SEQUENCE_TYPES:
                return element
            node = self.resolved(_only_sub(node))
            element = self.width(node)
        raise UnreadableType("arrays nested too deep")

    def members(self, node: Any, base: int, path: tuple[str, ...], depth: int = 0) -> list[Member]:
        if depth > MAX_TYPE_DEPTH:
            raise UnreadableType("records nested too deep")
        sequential = node_id(node) == STRUCT
        found: list[Member] = []
        offset = base
        for component in self.components(node):
            member_type = named_sub(component, "type")
            width = self.width(member_type)
            anonymous = named_sub(component, "anonymous") is not None
            bit_field = node_id(member_type) == BIT_FIELD_TYPE
            if not _is_padding(component) and not (anonymous and bit_field):
                name = "" if anonymous else (node_id(named_sub(component, "name")) or "")
                found.extend(self.member(member_type, offset, width, path, name, bit_field, depth))
            if sequential:
                offset += width
        return found

    def member(
        self, member_type: Any, offset: int, width: int, path: tuple[str, ...], name: str, bit_field: bool, depth: int
    ) -> list[Member]:
        target = self.resolved(member_type)
        if node_id(target) not in RECORD_KINDS:
            return [Member((*path, name), offset, width, bit_field=bit_field, element_bits=self.element_bits(target))]
        member_path = (*path, name) if name else path
        nested = self.members(target, offset, member_path, depth + 1)
        return [Member(member_path, offset, width, scalar=False), *nested] if name else nested


def _file(symbol: Symbol, cwd: str) -> str | None:
    return os.path.normpath(os.path.join(cwd, symbol.file)) if symbol.file else None


def _line(symbol: Symbol) -> int | None:
    return int(symbol.line) if symbol.line and symbol.line.isdecimal() else None


def _defined(symbol: Symbol, cwd: str) -> tuple[str | None, int | None] | None:
    location = named_sub(symbol.type_node, SOURCE_LOCATION_KEY)
    file, line = node_id(named_sub(location, "file")), node_id(named_sub(location, "line"))
    if not file or line is None or not line.isdecimal():
        return None
    return (os.path.normpath(os.path.join(cwd, file)), int(line))


def _record(symbol: Symbol, types: TypeSizes, cwd: str) -> Record:
    size: int | None = None
    members: tuple[Member, ...] = ()
    problem: str | None = None
    try:
        members = tuple(types.members(symbol.type_node, 0, ()))
        size = types.width(symbol.type_node)
    except UnreadableType as unreadable:
        problem = str(unreadable)
    tag = node_id(named_sub(symbol.type_node, "tag")) or None
    kind = RECORD_KINDS[symbol.type_id]
    defined = _defined(symbol, cwd) if tag is not None else None
    return Record(kind, tag, _file(symbol, cwd), _line(symbol), size, members, record_label(kind, tag), problem, defined)


def cbmc_records(table: SymbolTable, cwd: str) -> RecordSet:
    types = TypeSizes(table)
    records: dict[str, Record] = {}
    for symbol in table.values():
        is_complete = symbol.is_type and symbol.type_id in RECORD_KINDS and named_sub(symbol.type_node, "incomplete") is None
        if is_complete and not types.is_added(symbol.type_node):
            records[symbol.name] = _record(symbol, types, cwd)
    typedefs: dict[str, Record] = {}
    for symbol in table.values():
        if symbol.is_type and symbol.is_global_name and symbol.type_id in RECORD_TAG_TYPES:
            target = records.get(node_id(named_sub(symbol.type_node, "identifier")) or "")
            if target is not None:
                typedefs[symbol.name] = target
    return RecordSet(tuple(records.values()), typedefs)


def misread_unions(table: SymbolTable) -> list[str]:
    types = TypeSizes(table)
    unions = (symbol for symbol in table.values() if symbol.is_type and symbol.type_id == UNION)
    found = (union for union in unions if types.is_misread(union.type_node))
    return sorted(f"{union.where()}: {record_label(RecordKind.UNION, node_id(named_sub(union.type_node, 'tag')))}" for union in found)
