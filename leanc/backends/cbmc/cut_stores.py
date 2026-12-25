from __future__ import annotations

import re
import sys
from collections.abc import Collection, Iterable, Iterator
from typing import Any

from leanc.backends.cbmc.library_models import MEMORY_HELPER_PREFIX
from leanc.backends.cbmc.object_sizes import ObjectSizes, cuts_a_member, types_without_a_name
from leanc.backends.cbmc.symbol_records import SEQUENCE_TYPES, TypeSizes, UnreadableType
from leanc.backends.cbmc.symbol_table import CPROVER_PREFIX, IDENTIFIER_KEY, SymbolTable, named_sub, node_id
from leanc.rules.library_models import OWN_ALLOCATORS
from leanc.rules.pointer_stores import UNNAMED_RECORD
from leanc.rules.record_layout import BITS_PER_BYTE

__all__ = ["cut_accesses", "heap_is_bytes", "shortened_records"]

VALUE_KEY, POINTER_KEY = "Value", "Pointer"
HEAP_SCOPE, TRUSTED_SCOPES = "symex_dynamic::", (MEMORY_HELPER_PREFIX, f"{CPROVER_PREFIX}contracts_")
ACCESS_RE = re.compile(r"byte_extract_\w+\((?P<object>[^\s,\"]+), (?P<at>\d+), ")
WHOLE_OBJECT_RE = re.compile(r"[\w:$]+")
LINK_SUFFIX_RE = re.compile(r"\$link\d+")
RENAMING_RE = re.compile(rf"![\d@#]+|{LINK_SUFFIX_RE.pattern}")
SCOPE_RE = re.compile(r"\b(\w+)::")
TAG_PREFIX = "tag-"
TAG_IDS = {"struct": "struct_tag", "union": "union_tag", "c_enum": "c_enum_tag"}
TAG_RE = re.compile(rf"(?P<kind>{'|'.join(TAG_IDS)}) (?P<tag>[\w:$-]+)\)")
SPELLED_RECORD_RE = re.compile(r"(?:struct|union) (?P<tag>\w+)")
SPELLED_NUMBER_RE = re.compile(r"(?:(?:un)?signed |long |short )*(?:char|int|long|short)|float|double|_Bool|.*\*")
WIDTH_RE = re.compile(r"\w+\[(?P<width>\d+)\]\)")
ANOTHER_POINTER_RE = re.compile(r"[^()\s]*(?: [^()\s]*)?\*\)")
SHORTENED_RE = re.compile(r"\bcast\([^\s()]+, struct (?:[\w$]+::)*tag-(?:(?P<tag>\w+)(?:\$link\d+)?|#anon\S*\])\)")
POINTER_BITS = 64
MOST_ELEMENTS = 10_000
CUTS_EVERY_OBJECT = frozenset({(1, sys.maxsize)})


def _size_in_bytes(types: TypeSizes, node: Any) -> int:
    return -(-types.width(node) // BITS_PER_BYTE)


def _tag_type(kind: str, tag: str) -> Any:
    return {"id": TAG_IDS[kind], "namedSub": {IDENTIFIER_KEY: {"id": tag}}}


def _accessed_type(types: TypeSizes, text: str) -> Any:
    scalar, tagged = WIDTH_RE.match(text), TAG_RE.match(text)
    if scalar or ANOTHER_POINTER_RE.match(text):
        return {"id": "bv", "namedSub": {"width": {"id": scalar["width"] if scalar else str(POINTER_BITS)}}}
    if tagged:
        return _tag_type(tagged["kind"], tagged["tag"])
    kind, _, rest = text.partition(" ")
    unnamed = [name for name, symbol in types.table.items() if symbol.is_type and rest.startswith(f"{name})")]
    if kind not in TAG_IDS or not unnamed:
        raise UnreadableType(f"the type {text!r}")
    return _tag_type(kind, max(unnamed, key=len))


def _parts(types: TypeSizes, node: Any, start: int = 0) -> Iterator[tuple[int, int]]:
    node = types.resolved(node)
    yield start, _size_in_bytes(types, node)
    if node_id(node) in SEQUENCE_TYPES:
        [element], count = node["sub"], types.count(node)
        step = _size_in_bytes(types, element)
        if step > 1 and count > MOST_ELEMENTS:
            raise UnreadableType("an array too long to look at each element")
        for index in range(count if step > 1 else 0):
            yield from _parts(types, element, start + index * step)
    at = 0
    for component in (named_sub(node, "components") or {}).get("sub", ()):
        member = named_sub(component, "type")
        yield from _parts(types, member, start + at // BITS_PER_BYTE)
        at += types.width(member) if node_id(node) == "struct" else 0


def _parts_of(types: TypeSizes, accessed: str) -> frozenset[tuple[int, int]]:
    try:
        return frozenset(_parts(types, _accessed_type(types, accessed)))
    except UnreadableType:
        return CUTS_EVERY_OBJECT


def _accessed_parts(accessed: str, tables: Iterable[SymbolTable]) -> frozenset[tuple[int, int]]:
    readings = {_parts_of(TypeSizes(table), accessed) for table in tables}
    return frozenset().union(*(readings - {CUTS_EVERY_OBJECT} or readings))


def _is_cut(types: TypeSizes, node: Any, at: int, parts: frozenset[tuple[int, int]]) -> bool:
    try:
        size = _size_in_bytes(types, node)
        return size > 0 and any(cuts_a_member(types, node, (at + start) % size, n) for start, n in parts)
    except UnreadableType:
        return True


def _is_in_the_project(name: str, tables: Collection[SymbolTable]) -> bool:
    scope = SCOPE_RE.search(name)
    return scope is not None and any(scope[1] in table and table[scope[1]].has_value for table in tables)


def _objects(name: str, tables: Collection[SymbolTable], *, heap_is_bytes: bool) -> list[tuple[TypeSizes, Any]]:
    named = [(TypeSizes(table), table[name].type_node) for table in tables if name in table]
    may_hold_a_record = not heap_is_bytes if name.startswith(HEAP_SCOPE) else _is_in_the_project(name, tables)
    if named or not may_hold_a_record:
        return named
    return [(TypeSizes(table), node) for table in tables for node in types_without_a_name(table)]


def _is_judged(pointer: str, tables: Collection[SymbolTable]) -> bool:
    scope = SCOPE_RE.search(pointer)
    return scope is None or not scope[1].startswith(TRUSTED_SCOPES) or _is_in_the_project(pointer, tables)


def _tag(identifier: str) -> str:
    return identifier.rpartition(TAG_PREFIX)[2]


def _records_among(spelled_types: Iterable[str], tables: Collection[SymbolTable]) -> frozenset[str] | None:
    tags: set[str] = set()
    for spelled in spelled_types:
        record = SPELLED_RECORD_RE.fullmatch(spelled)
        aliases = [table[spelled].type_node for table in tables if spelled in table and table[spelled].is_type]
        if record is None and not aliases and SPELLED_NUMBER_RE.fullmatch(spelled) is None:
            return None
        tags |= {record["tag"]} if record else {_tag(node_id(named_sub(node, IDENTIFIER_KEY)) or "") for node in aliases}
    return frozenset(tags)


def _may_be_stored(accessed: str, tables: Iterable[SymbolTable], stored: Collection[str] | None) -> bool:
    tagged = TAG_RE.match(accessed)
    if tagged is None:
        return True
    return any(tagged["tag"] in table for table in tables) and (stored is None or _tag(tagged["tag"]) in stored)


def _accesses(messages: Iterable[dict], tables: Collection[SymbolTable]) -> set[tuple[str, int, str]]:
    return {
        (RENAMING_RE.sub("", access["object"]), int(access["at"]), LINK_SUFFIX_RE.sub("", message[VALUE_KEY][access.end() :]))
        for message in messages
        if VALUE_KEY in message and _is_judged(message[POINTER_KEY], tables)
        for access in ACCESS_RE.finditer(message[VALUE_KEY])
    }


def cut_accesses(
    messages: Iterable[dict], tables: Collection[SymbolTable], *, heap_is_bytes: bool, stored_types: Collection[str] | None = None
) -> list[str]:
    stored, found = None if stored_types is None else _records_among(stored_types, tables), set()
    for name, at, accessed in _accesses(messages, tables):
        if not _may_be_stored(accessed, tables, stored):
            continue
        parts, objects = _accessed_parts(accessed, tables), _objects(name, tables, heap_is_bytes=heap_is_bytes)
        if WHOLE_OBJECT_RE.fullmatch(name) is None or any(_is_cut(types, node, at, parts) for types, node in objects):
            found.add(f"byte {at} of {name}")
    return sorted(found)


def shortened_records(messages: Iterable[dict]) -> frozenset[str]:
    values = (message[VALUE_KEY] for message in messages if VALUE_KEY in message)
    return frozenset(found["tag"] or UNNAMED_RECORD for value in values for found in SHORTENED_RE.finditer(value))


def heap_is_bytes(functions: Collection[str], objects: ObjectSizes, *, has_typed_blocks: bool) -> bool:
    return not (has_typed_blocks or objects.other_objects or OWN_ALLOCATORS.isdisjoint(functions))
