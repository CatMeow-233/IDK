from __future__ import annotations

import re
from collections.abc import Collection, Iterator
from dataclasses import dataclass, field
from functools import cached_property
from itertools import permutations

from leanc.lang.clang_ast import RECORD_DECL
from leanc.rules.array_indexes import TextArrays
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import ARRAY_DECAY, CALL, COMPOUND_ASSIGNMENT, MEMBER, STEPS, SUBSCRIPT, called_function, nodes, taken_addresses
from leanc.rules.clang_tree import BIT_FIELD_MARK, CASTS, FIELD_DECL, POINTER_CAST, children, has_source, source_offset, spelled_type, without_casts, without_parentheses
from leanc.rules.library_models import OWN_ALLOCATORS
from leanc.rules.member_arrays import records_by_name, type_name

__all__ = [
    "ANYWHERE", "MAY_STEP_TO_THE_NEXT_MEMBER", "MEMORY", "SEEN_AS_BYTES", "MemoryPlaces", "argument_through_a_pointer", "is_a_place_in_memory",
    "memory_behind", "one_place", "place_in_memory", "steps_within_memory",
]

MEMORY, MEMBER_IN_MEMORY, SEEN_AS_BYTES = "memory", "member ", "a pointer that may be read as one of another type"
ANY_MEMBER, MAY_STEP_TO_THE_NEXT_MEMBER = MEMBER_IN_MEMORY, "a pointer into a struct that holds pointers"
ANYWHERE = frozenset({MEMORY, ANY_MEMBER})
UNION, POINTER, BEGIN_OF_THE_LENGTHS, IN_ANOTHER_FILE = "union", "*", "[", " or one of another file"
NEW_LINE, _UNNAMED_RE = b"\n", re.compile(r":(\d+:\d+)\)$")
INTEGER_TO_POINTER, FROM_A_NUMBER = "IntegralToPointer", ("a number", "a pointer made from a number")
COPIES_WHAT_IT_READS = frozenset({"memcpy", "memmove", "realloc", "qsort", "bsearch"})


def is_a_place_in_memory(place: str) -> bool:
    return place == MEMORY or place.startswith(MEMBER_IN_MEMORY)


def _member(name: str) -> str:
    return f"{MEMBER_IN_MEMORY}{name}"


def argument_through_a_pointer(at: int) -> str:
    return _member(f"{at}")


def place_in_memory(lvalue: dict) -> str:
    lvalue = without_parentheses(lvalue)
    while lvalue["kind"] == SUBSCRIPT:
        array = next((part for part in children(lvalue) if part.get("castKind") == ARRAY_DECAY), None)
        if array is None:
            return MEMORY
        lvalue = without_parentheses(children(array)[0])
    return _member(lvalue["name"]) if lvalue["kind"] == MEMBER else MEMORY


def memory_behind(value: dict) -> str:
    while value["kind"] in CASTS or value.get("opcode") in STEPS or value["kind"] == COMPOUND_ASSIGNMENT:
        value = children(value)[0]
    return place_in_memory(value)


def _places(steps: Collection[tuple[str, str]]) -> set[str]:
    return {place for step in steps for place in step if is_a_place_in_memory(place)}


def one_place(steps: Collection[tuple[str, str]]) -> list[tuple[str, str]]:
    return list(permutations(_places(steps), 2))


def steps_within_memory(steps: Collection[tuple[str, str]]) -> list[tuple[str, str]]:
    kinds = {kind for kind, destination in steps if destination == SEEN_AS_BYTES}
    return one_place(steps) if len(kinds) > 1 else [(ANY_MEMBER, place) for place in _places(steps) - ANYWHERE]


@dataclass(frozen=True)
class MemoryPlaces:
    texts: TextArrays
    known: dict[str, bool] = field(default_factory=dict)

    @cached_property
    def records(self) -> dict[str | None, list[dict]]:
        root, data = self.texts.arrays.code.root, self.texts.arrays.data
        records = records_by_name([root])
        for record in filter(has_source, records.get(None, [])):
            before = data[: source_offset(record)]
            records.setdefault(f"{before.count(NEW_LINE) + 1}:{len(before) - before.rfind(NEW_LINE)}", []).append(record)
        return records

    def members(self, spelled: str) -> list[list[dict]]:
        unnamed = _UNNAMED_RE.search(spelled)
        records = self.records.get(unnamed[1] if unnamed else type_name(spelled), ())
        listed = ([part for part in children(record) if part["kind"] == FIELD_DECL] for record in records)
        named = ([part for part in fields if "name" in part or BIT_FIELD_MARK not in part] for fields in listed)
        return list(filter(None, named))

    def places_of_a_list(self, values: dict) -> list[Collection[str]]:
        if "field" in values:
            return [{_member(values["field"]["name"])}]
        known, places = self.members(spelled_type(values["type"])), []
        for at in range(len(children(values))):
            named = {fields[at].get("name") if at < len(fields) else None for fields in known}
            places.append(set(map(_member, named)) if named and None not in named else ANYWHERE)
        return places

    def may_be_a_pointer(self, spelled: str) -> bool:
        element = self.texts.elements.written_out(spelled).partition(BEGIN_OF_THE_LENGTHS)[0].strip()
        return POINTER in element or self.texts.elements.is_unknown(element)

    def may_hold_a_pointer(self, spelled: str) -> bool:
        spelled = self.texts.elements.written_out(spelled).partition(BEGIN_OF_THE_LENGTHS)[0].strip()
        if self.may_be_a_pointer(spelled) or not self.texts.elements.is_a_record(spelled):
            return self.may_be_a_pointer(spelled)
        if spelled not in self.known:
            self.known[spelled] = False
            held = [spelled_type(part["type"]) for fields in self.members(spelled) for part in fields]
            self.known[spelled] = not held or any(map(self.may_hold_a_pointer, held))
        return self.known[spelled]

    def kinds_seen_as_bytes(self, root: dict) -> Iterator[str]:
        arguments = {id(part): called_function(node) for node in nodes(root) if node["kind"] == CALL for part in children(node)[1:]}
        for node in nodes(root):
            if node["kind"] == RECORD_DECL and node.get("tagUsed") == UNION:
                kept = [part for part in children(node) if part["kind"] == FIELD_DECL and self.may_hold_a_pointer(spelled_type(part["type"]))]
                yield from (part["id"] for part in kept if len(kept) > 1)
            elif node.get("castKind") == INTEGER_TO_POINTER:
                yield from FROM_A_NUMBER
            elif node.get("castKind") == POINTER_CAST and arguments.get(id(node)) not in LIBC_NAMES - COPIES_WHAT_IT_READS:
                [pointer], value = children(node), without_casts(node)
                if value["kind"] != CALL or called_function(value) not in OWN_ALLOCATORS:
                    pointed_to = (self.texts.pointed_to(one).partition(BEGIN_OF_THE_LENGTHS)[0].strip() for one in (pointer, node))
                    for kind in filter(self.may_hold_a_pointer, pointed_to):
                        yield from (kind, f"{kind}{IN_ANOTHER_FILE}") if _UNNAMED_RE.search(kind) else (kind,)

    def joined(self, root: dict) -> Iterator[tuple[str, str]]:
        yield from ((kind, SEEN_AS_BYTES) for kind in self.kinds_seen_as_bytes(root))
        for taken in taken_addresses(root):
            [value] = children(taken)
            if (place := place_in_memory(value)) == MEMORY:
                continue
            if self.may_be_a_pointer(spelled_type(value["type"])):
                yield from permutations((place, MEMORY))
            if self.may_hold_a_pointer(spelled_type(value["type"])):
                yield (MEMORY, MAY_STEP_TO_THE_NEXT_MEMBER)
