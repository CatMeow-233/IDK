from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from leanc.backends.cbmc.symbol_table import SOURCE_LOCATION_KEY, Symbol, SymbolTable
from leanc.rules.record_layout import Member, Record, RecordKind, RecordSet, record_label

__all__ = ["cbmc_records"]

RECORD_KINDS = {"struct": RecordKind.STRUCT, "union": RecordKind.UNION}
RECORD_TAG_TYPES = frozenset({"struct_tag", "union_tag"})
TAG_TYPES = frozenset({"struct_tag", "union_tag", "c_enum_tag"})
WIDTH_TYPES = frozenset({"signedbv", "unsignedbv", "bv", "c_bool", "floatbv", "fixedbv", "pointer", "c_bit_field", "bool"})
SEQUENCE_TYPES = frozenset({"array", "vector"})
ENUM_TYPE = "c_enum"
COMPLEX_TYPE = "complex"
BIT_FIELD_TYPE = "c_bit_field"
CONSTANT_ID = "constant"
COMPLEX_PARTS = 2
HEXADECIMAL_BASE = 16
MAX_TYPE_DEPTH = 64


class _Unreadable(ValueError):
    pass


def _named(node: Any, key: str) -> Any:
    named = node.get("namedSub") if isinstance(node, dict) else None
    return named.get(key) if isinstance(named, dict) else None


def _id(node: Any) -> str | None:
    value = node.get("id") if isinstance(node, dict) else None
    return value if isinstance(value, str) else None


def _only_sub(node: Any) -> Any:
    sub = node.get("sub") if isinstance(node, dict) else None
    if not isinstance(sub, list) or len(sub) != 1:
        raise _Unreadable(f"a {_id(node)} type without one element type")
    return sub[0]


def _components(node: Any) -> list[Any]:
    listed = _named(node, "components")
    sub = listed.get("sub") if isinstance(listed, dict) else None
    return list(sub) if isinstance(sub, list) else []


@dataclass
class _Types:
    table: SymbolTable

    def resolved(self, node: Any) -> Any:
        if _id(node) not in TAG_TYPES:
            return node
        identifier = _id(_named(node, "identifier"))
        symbol = self.table.get(identifier or "")
        if symbol is None or not symbol.is_type:
            raise _Unreadable(f"the tag {identifier} that is not in the symbol table")
        return symbol.type_node

    def width(self, node: Any, depth: int = 0) -> int:
        if depth > MAX_TYPE_DEPTH:
            raise _Unreadable("types nested too deep")
        node = self.resolved(node)
        type_id = _id(node)
        if type_id in WIDTH_TYPES:
            width = _id(_named(node, "width"))
            if width is None or not width.isdecimal():
                raise _Unreadable(f"a {type_id} type without a width")
            return int(width)
        if type_id == ENUM_TYPE:
            return self.width(_only_sub(node), depth + 1)
        if type_id in SEQUENCE_TYPES:
            return self.count(node) * self.width(_only_sub(node), depth + 1)
        if type_id == COMPLEX_TYPE:
            return COMPLEX_PARTS * self.width(_only_sub(node), depth + 1)
        if type_id == "struct":
            return sum(self.width(_named(c, "type"), depth + 1) for c in _components(node))
        if type_id == "union":
            return max((self.width(_named(c, "type"), depth + 1) for c in _components(node)), default=0)
        raise _Unreadable(f"the type id {type_id!r}")

    @staticmethod
    def count(node: Any) -> int:
        size = _named(node, "size")
        value = _id(_named(size, "value")) if _id(size) == CONSTANT_ID else None
        if value is None:
            raise _Unreadable(f"a {_id(node)} type without a constant size")
        try:
            return int(value, HEXADECIMAL_BASE)
        except ValueError as error:
            raise _Unreadable(f"a {_id(node)} type whose size {value[:40]!r} is not a number") from error

    def element_bits(self, node: Any) -> int | None:
        element = None
        for _ in range(MAX_TYPE_DEPTH):
            if _id(node) not in SEQUENCE_TYPES:
                return element
            node = self.resolved(_only_sub(node))
            element = self.width(node)
        raise _Unreadable("arrays nested too deep")

    def members(self, node: Any, base: int, path: tuple[str, ...], depth: int = 0) -> list[Member]:
        if depth > MAX_TYPE_DEPTH:
            raise _Unreadable("records nested too deep")
        sequential = _id(node) == "struct"
        found: list[Member] = []
        offset = base
        for component in _components(node):
            member_type = _named(component, "type")
            width = self.width(member_type)
            anonymous = _named(component, "anonymous") is not None
            bit_field = _id(member_type) == BIT_FIELD_TYPE
            if _named(component, "#is_padding") is None and not (anonymous and bit_field):
                name = "" if anonymous else (_id(_named(component, "name")) or "")
                found.extend(self.member(member_type, offset, width, path, name, bit_field, depth))
            if sequential:
                offset += width
        return found

    def member(
        self, member_type: Any, offset: int, width: int, path: tuple[str, ...], name: str, bit_field: bool, depth: int
    ) -> list[Member]:
        target = self.resolved(member_type)
        if _id(target) not in RECORD_KINDS:
            return [Member((*path, name), offset, width, bit_field=bit_field, element_bits=self.element_bits(target))]
        member_path = (*path, name) if name else path
        nested = self.members(target, offset, member_path, depth + 1)
        return [Member(member_path, offset, width, scalar=False), *nested] if name else nested


def _file(symbol: Symbol, cwd: str) -> str | None:
    return os.path.normpath(os.path.join(cwd, symbol.file)) if symbol.file else None


def _line(symbol: Symbol) -> int | None:
    return int(symbol.line) if symbol.line and symbol.line.isdecimal() else None


def _defined(symbol: Symbol, cwd: str) -> tuple[str | None, int | None] | None:
    location = _named(symbol.type_node, SOURCE_LOCATION_KEY)
    file, line = _id(_named(location, "file")), _id(_named(location, "line"))
    if not file or line is None or not line.isdecimal():
        return None
    return (os.path.normpath(os.path.join(cwd, file)), int(line))


def _record(symbol: Symbol, types: _Types, cwd: str) -> Record:
    size: int | None = None
    members: tuple[Member, ...] = ()
    problem: str | None = None
    try:
        members = tuple(types.members(symbol.type_node, 0, ()))
        size = types.width(symbol.type_node)
    except _Unreadable as unreadable:
        problem = str(unreadable)
    tag = _id(_named(symbol.type_node, "tag")) or None
    kind = RECORD_KINDS[symbol.type_id]
    defined = _defined(symbol, cwd) if tag is not None else None
    return Record(kind, tag, _file(symbol, cwd), _line(symbol), size, members, record_label(kind, tag), problem, defined)


def cbmc_records(table: SymbolTable, cwd: str) -> RecordSet:
    types = _Types(table)
    records: dict[str, Record] = {}
    for symbol in table.values():
        if symbol.is_type and symbol.type_id in RECORD_KINDS and _named(symbol.type_node, "incomplete") is None:
            records[symbol.name] = _record(symbol, types, cwd)
    typedefs: dict[str, Record] = {}
    for symbol in table.values():
        if symbol.is_type and symbol.is_global_name and symbol.type_id in RECORD_TAG_TYPES:
            target = records.get(_id(_named(symbol.type_node, "identifier")) or "")
            if target is not None:
                typedefs[symbol.name] = target
    return RecordSet(tuple(records.values()), typedefs)
