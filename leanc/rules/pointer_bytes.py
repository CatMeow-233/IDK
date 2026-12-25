from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from itertools import chain

from leanc.lang.clang_ast import KIND_KEY, NAME_KEY
from leanc.rules.clang_nodes import (
    ARRAY_DECAY, BINARY_OPERATOR, CALL, CASTS, LOAD, MEMBER, PARENTHESES, Unit, called_function, inner, nodes,
)
from leanc.rules.clang_tree import FIELD_DECL, RECORD_DECL, spelled_type, typedefs_of
from leanc.rules.library_models import MOVING_ALLOCATOR, OWN_ALLOCATORS
from leanc.rules.pointer_checks import VECTOR_LENGTH, is_a_computed_address, points_to_an_object, points_to_data

__all__ = ["copied_pointer_bytes"]

POINTER, VOID, FUNCTION_END, UNION = "*", "void", ")", "union"
RECORD_TYPE, COMPILER_PREFIX = "RecordType", "__builtin_"
OFFSETS = frozenset({"+", "-"})
READS_NO_MORE_THAN_THE_ADDRESS = frozenset({"==", "!=", "<", ">", "<=", ">=", "-", "&&", "||", "!"})
CASTS_TO_A_NUMBER = frozenset({"PointerToBoolean", "PointerToIntegral", "ToVoid"})
STATEMENT_END, RETURN = "Stmt", "ReturnStmt"
COPIERS = frozenset({"memcpy", "memmove"})
RETURNS_ITS_ARGUMENT = COPIERS | {MOVING_ALLOCATOR, "memset"}
COMPARISON, BYTE = "memcmp", "unsigned char"
SEEN_AS = "a pointer that the program also reads or makes as `{name}`"
_TAG_RE, _RECORD_RE = re.compile(r"\b(?:struct|union|enum)\b\s*"), re.compile(r"\b(?:struct|union)\b")

Leaves = tuple[str, ...]


def _fields(record: dict) -> list[dict]:
    return [part for part in inner(record) if part[KIND_KEY] == FIELD_DECL]


class _Layouts:
    def __init__(self, units: Sequence[Unit]) -> None:
        self.typedefs = typedefs_of({KIND_KEY: "", "inner": [declaration for unit in units for declaration in unit.declarations]})
        written = [node for unit in units for node in unit.nodes()]
        names = {node["decl"]["id"]: spelled_type(node["type"]) for node in written if node[KIND_KEY] == RECORD_TYPE}
        self.records: dict[str, list[dict]] = {}
        for record in written:
            if record[KIND_KEY] == RECORD_DECL and _fields(record):
                self.records.setdefault(_TAG_RE.sub("", record.get(NAME_KEY) or names.get(record["id"], "")), []).append(record)
        self.known: dict[str, Leaves] = {}

    def of(self, spelled: str) -> Leaves:
        if spelled not in self.known:
            self.known[spelled] = (spelled,)
            self.known[spelled] = self._read(spelled)
        return self.known[spelled]

    def _read(self, spelled: str) -> Leaves:
        spelled = spelled.replace(VECTOR_LENGTH, "")
        if POINTER in spelled:
            return (POINTER,)
        if spelled == VOID or spelled.endswith(FUNCTION_END):
            return ()
        element, bracket, length = spelled.partition("[")
        name = _TAG_RE.sub("", element).strip()
        meanings = {self.of(named) for named in self.typedefs.get(name, ()) if named not in (spelled, element.strip())}
        meanings |= {self.of_a_record(record) for record in self.records.get(name, ())}
        opaque = f"{POINTER}{name}" if _RECORD_RE.search(element) else name
        return tuple(f"{leaf}{bracket}{length}" for leaf in chain.from_iterable(sorted(meanings) or [(opaque,)]))

    def of_a_record(self, record: dict) -> Leaves:
        fields = [self.of(spelled_type(field["type"])) for field in _fields(record)]
        return ("|".join(map(str, fields)),) if record.get("tagUsed") == UNION else tuple(chain.from_iterable(fields))


def _holds_a_pointer(leaves: Leaves) -> bool:
    return any(POINTER in leaf for leaf in leaves)


def _differ(first: Leaves, second: Leaves) -> bool:
    if _holds_a_pointer(first) and _holds_a_pointer(second):
        return any(one != other for one, other in zip(first, second))
    return _holds_a_pointer(first) or _holds_a_pointer(second)


def _pointee(pointer: dict) -> str:
    spelled = spelled_type(pointer["type"])
    return spelled[: spelled.rindex(POINTER)].strip()


def _library_name(call: dict) -> str:
    return (called_function(call) or "").removeprefix(COMPILER_PREFIX)


def _before(pointer: dict) -> dict | None:
    if pointer["kind"] == CALL:
        return inner(pointer)[1] if _library_name(pointer) in RETURNS_ITS_ARGUMENT else None
    is_a_cast = pointer["kind"] in (PARENTHESES, *CASTS) and pointer.get("castKind") not in (LOAD, ARRAY_DECAY)
    is_moved = pointer["kind"] == BINARY_OPERATOR and pointer["opcode"] in OFFSETS
    return next(filter(points_to_data, inner(pointer)), None) if is_a_cast or is_moved else None


def _start_of(pointer: dict) -> dict:
    while (before := _before(pointer)) is not None:
        pointer = before
    return pointer


def _keeps_no_pointer(user: dict, pointer: dict) -> bool:
    is_a_number = user.get("opcode") in READS_NO_MORE_THAN_THE_ADDRESS or user.get("castKind") in CASTS_TO_A_NUMBER
    is_a_result_nobody_uses = pointer["kind"] == CALL and user["kind"].endswith(STATEMENT_END) and user["kind"] != RETURN
    return is_a_number or is_a_result_nobody_uses


class _Views:
    def __init__(self, units: Sequence[Unit]) -> None:
        self.layouts = _Layouts(units)
        self.functions = {None, *(name for unit in units for name in unit.functions)}
        self.found: set[str] = set()
        self.behind_void: dict[bool, set[str]] = {True: set(), False: set()}

    def compare(self, first: str, second: str) -> None:
        leaves = {name: self.layouts.of(name) for name in (first, second)}
        named = list(filter(leaves.get, leaves))
        if len(named) == 2 and _differ(*leaves.values()):
            self.found.add(min(named, key=lambda name: _holds_a_pointer(leaves[name])))
        elif len(named) < len(leaves):
            for name in named:
                self.behind_void[_holds_a_pointer(leaves[name])].add(name)

    def _is_only_read(self, user: dict, pointer: dict) -> bool:
        is_given_to_the_library = user["kind"] == CALL and called_function(user) not in self.functions
        return _keeps_no_pointer(user, pointer) or (is_given_to_the_library and _pointee(pointer) == VOID)

    def _look_at_the_memory_of(self, call: dict) -> None:
        name = _library_name(call)
        if name in COPIERS or name == COMPARISON:
            first, second = (_pointee(_start_of(argument)) for argument in inner(call)[1:3])
            for one, other in [(first, second)] if name in COPIERS else [(first, BYTE), (second, BYTE)]:
                self.compare(one, other)

    def look_at(self, user: dict) -> None:
        if user["kind"] == CALL:
            self._look_at_the_memory_of(user)
        if is_a_computed_address(user):
            self.found.add(spelled_type(inner(user)[0]["type"]))
        before = _before(user) if points_to_data(user) else None
        for pointer in filter(points_to_an_object, inner(user)):
            start = _start_of(pointer)
            is_new = start["kind"] == CALL and _library_name(start) in OWN_ALLOCATORS
            if pointer is not before and start is not pointer and not is_new and not self._is_only_read(user, pointer):
                self.compare(_pointee(start), _pointee(pointer))


def _members_beside_a_pointer(layouts: _Layouts) -> Iterator[str]:
    for record in chain.from_iterable(layouts.records.values()):
        if record.get("tagUsed") == UNION:
            leaves = {field["id"]: layouts.of(spelled_type(field["type"])) for field in _fields(record)}
            pointers = [found for found in leaves.values() if _holds_a_pointer(found)]
            yield from (member for member, found in leaves.items() if any(_differ(found, pointer) for pointer in pointers))


def copied_pointer_bytes(units: Sequence[Unit]) -> list[str]:
    views = _Views(units)
    members = frozenset(_members_beside_a_pointer(views.layouts))
    for node in chain.from_iterable(unit.nodes() for unit in units):
        views.look_at(node)
        if node["kind"] == MEMBER and node.get("referencedMemberDecl") in members:
            views.found.add(spelled_type(node["type"]))
    behind_void = views.behind_void[False] if views.behind_void[True] else set()
    return sorted(SEEN_AS.format(name=name) for name in views.found | behind_void)
