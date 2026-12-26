from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
from typing import NamedTuple

from leanc.rules.array_indexes import TextArrays
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import ARRAY_DECAY, CALL, PARAMETER_DECL, SUBSCRIPT, UNARY_OPERATOR, called_function
from leanc.rules.clang_tree import children, without_parentheses
from leanc.rules.pointer_sources import POINTER, CastOfAPlace, PointerVariables, Source, is_a_pointer, sources, table_of
from leanc.rules.stored_pointers import comes_from_memory, holder_of

__all__ = [
    "ARRAY", "NOT_A_STRUCT", "OF_ANY_KIND", "CHECKED_PLACE", "CHECKED_CALL", "FIRST_MEMBER", "MEMORY", "RESULT", "STRUCTS_IN_MEMORY", "TEXTS_IN_MEMORY", "Origins", "concerns", "every_slot", "flow", "followed_slots",
    "from_a_first_member", "from_memory", "holders_of", "is_from_memory", "number_of", "slot", "through_a_pointer",
]

ARRAY, FIRST_MEMBER, CHECKED_PLACE, CHECKED_CALL, RESULT = "an array", "a first member", "a checked place", "a checked call", "result"
MEMORY = TEXTS_IN_MEMORY, STRUCTS_IN_MEMORY, OTHERS_IN_MEMORY = tuple(f"a pointer to {kind} in memory" for kind in ("text", "a struct", "something else"))
NO_SLOTS = {ARRAY, FIRST_MEMBER, CHECKED_PLACE, CHECKED_CALL}
TO, DIGITS_OF_A_NUMBER, BITS_OF_A_BYTE, BEGIN_OF_THE_LENGTHS = " -> ", 16, 8, "["
FLOATS = frozenset({"float", "double", "long double"})
ANYTHING, OF_ANY_KIND, NOT_A_STRUCT = "void", "0", "1"


def slot(function: str, place: int | str) -> str:
    return f"{function}:{place}"


def number_of(place: str) -> str:
    return f"0x{sha256(place.encode('utf-8')).hexdigest()[:DIGITS_OF_A_NUMBER]}ul"


def flow(origin: str, destination: str) -> str:
    return f"{origin}{TO}{destination}"


def from_memory(place: str) -> str:
    return f"{place} from memory"


def from_a_first_member(place: str) -> str:
    return f"{place} from {FIRST_MEMBER}"


def through_a_pointer(function: str) -> str:
    return slot(function, f"{RESULT} through a function pointer")


def _reached(steps: Iterable[tuple[str, str]], *starts: str) -> set[str]:
    behind: defaultdict[str, set[str]] = defaultdict(set)
    for origin, destination in steps:
        behind[origin].add(destination)
    reached, pending = set(starts), list(starts)
    while pending:
        new = behind[pending.pop()] - reached
        reached |= new
        pending += new
    return reached


def _backwards(steps: Iterable[tuple[str, str]]) -> list[tuple[str, str]]:
    return [(destination, origin) for origin, destination in steps]


def _steps(flows: Collection[str]) -> list[tuple[str, str]]:
    return [(origin, destination) for origin, _, destination in (step.partition(TO) for step in flows)]


def followed_slots(flows: Collection[str]) -> frozenset[str]:
    steps = _steps(flows)
    outside_memory = [step for step in steps if step[0] not in MEMORY]
    to_a_call = _reached(_backwards(steps), CHECKED_CALL)
    from_an_array = _reached(outside_memory, ARRAY)
    followed = from_an_array & (_reached(_backwards(outside_memory), CHECKED_PLACE, CHECKED_CALL) | to_a_call)
    lost = _reached(steps, *followed.intersection(MEMORY)) & to_a_call - NO_SLOTS
    first_members = map(from_a_first_member, _reached(outside_memory, FIRST_MEMBER) & followed - NO_SLOTS - {*MEMORY})
    return frozenset(followed.union(lost.intersection(MEMORY), map(from_memory, lost.difference(MEMORY)), first_members)) - NO_SLOTS


def every_slot(flows: Collection[str]) -> frozenset[str]:
    steps = _steps(flows)
    to_a_call = _reached(_backwards(steps), CHECKED_CALL) - NO_SLOTS
    places = {place for step in steps for place in step} - NO_SLOTS
    return frozenset(places.union(map(from_memory, to_a_call), map(from_a_first_member, places)))


def is_from_memory(place: str, followed: Collection[str]) -> bool:
    return (place if place in MEMORY else from_memory(place)) in followed


def concerns(flows: Collection[str], followed: Collection[str]) -> bool:
    places = {place for step in _steps(flows) for place in step}
    return not places.union(map(from_memory, places)).isdisjoint(followed)


class _Reached(NamedTuple):
    places: frozenset[str] = frozenset()
    with_tables: frozenset[str] = frozenset()
    holders: frozenset[str] = frozenset()
    passes_a_struct: bool = False
    may_be_a_row: bool = False


@dataclass(frozen=True)
class Origins:
    function: dict
    pointers: PointerVariables
    texts: TextArrays

    @cached_property
    def declared(self) -> list[dict]:
        return [node for node in children(self.function) if node["kind"] == PARAMETER_DECL]

    @cached_property
    def parameters(self) -> dict[str, int]:
        return {node["id"]: at for at, node in enumerate(self.declared)}

    def parameter(self, at: int) -> str:
        return slot(self.function["name"], at)

    @property
    def result(self) -> str:
        return slot(self.function["name"], RESULT)

    def names_an_array(self, source: Source) -> bool:
        return source.array is not None and self.texts.arrays.ends_inside_its_object(source.array)

    def gives_a_struct(self, cast: CastOfAPlace) -> bool:
        return self.texts.elements.is_a_record(self.texts.pointed_to(cast.node))

    def memory(self, pointer: dict) -> str:
        pointed_to = self.texts.pointed_to(pointer)
        element = pointed_to.partition(BEGIN_OF_THE_LENGTHS)[0].strip()
        if self.texts.elements.is_a_record(element):
            return STRUCTS_IN_MEMORY
        integer = self.texts.elements.integers.get(element)
        is_longer = POINTER in pointed_to or element in FLOATS or (integer is not None and integer.bits > BITS_OF_A_BYTE)
        return OTHERS_IN_MEMORY if is_longer else TEXTS_IN_MEMORY

    def comes_from_memory(self, source: Source) -> bool:
        return comes_from_memory(source, self.pointers.blocks)

    def kind(self, pointer: dict) -> str:
        pointed_to = self.texts.pointed_to(pointer).partition(BEGIN_OF_THE_LENGTHS)[0].strip()
        if self.texts.elements.is_a_record(pointed_to):
            return number_of(pointed_to)
        return OF_ANY_KIND if pointed_to == ANYTHING else NOT_A_STRUCT

    def one_kind_of(self, read: Iterable[Source]) -> str:
        read_as = (next((cast.node for cast in source.casts if self.gives_a_struct(cast)), source.node) for source in read)
        kinds = set(map(self.kind, read_as))
        return kinds.pop() if len(kinds) == 1 else OF_ANY_KIND

    def is_a_first_member(self, array: dict) -> bool:
        while array["kind"] == SUBSCRIPT and (base := next(filter(is_a_pointer, children(array)))).get("castKind") == ARRAY_DECAY:
            array = without_parentheses(children(base)[0])
        return array["kind"] in (SUBSCRIPT, UNARY_OPERATOR) or array.get("referencedMemberDecl") in self.texts.arrays.first_members

    def of_a_call(self, node: dict) -> str | None:
        name = called_function(node) if node["kind"] == CALL else None
        return None if name is None or name in LIBC_NAMES else slot(name, RESULT)

    @cached_property
    def variables(self) -> dict[str, _Reached]:
        assigned = {name: [source for value in self.pointers.values[name] for source in sources(value)] for name in self.pointers.blocks}
        readers: defaultdict[str | None, set[str]] = defaultdict(set)
        for name, read in assigned.items():
            for source in read:
                for one in _read_with(source):
                    readers[one.variable].add(name)
        given = {name: frozenset({self.parameter(self.parameters[name])} if name in self.parameters else ()) for name in assigned}
        reached = {name: _Reached(places, places, may_be_a_row=bool(places)) for name, places in given.items()}
        pending = dict.fromkeys(assigned)
        while pending:
            name, _ = pending.popitem()
            found = _joined([reached[name], *(self.behind(source, reached) for source in assigned[name])])
            if found != reached[name]:
                reached[name] = found
                pending |= dict.fromkeys(readers[name])
        return reached

    def behind(self, source: Source, variables: dict[str, _Reached]) -> _Reached:
        result = self.of_a_call(source.node)
        named = frozenset({self.memory(source.node)} if self.comes_from_memory(source) else {result} - {None})
        if self.names_an_array(source):
            named = frozenset({ARRAY, FIRST_MEMBER} if self.is_a_first_member(source.array) else {ARRAY})
        tables = [self.behind(table, variables).with_tables for table in (table_of(source.array) if source.is_a_row else ())]
        holders = [self.behind(holder, variables) for holder in holders_of(source)]
        held_by = frozenset().union(*(reached.with_tables | reached.holders for reached in holders)) - {ARRAY, FIRST_MEMBER}
        reached = _Reached(named, named.union(*tables), held_by, may_be_a_row=source.is_a_row or result is not None)
        reached = _joined([reached, variables.get(source.variable, _Reached())])
        return reached._replace(passes_a_struct=reached.passes_a_struct or (not reached.with_tables <= {*MEMORY} and any(map(self.gives_a_struct, source.casts))))

    def of(self, read: Iterable[Source]) -> frozenset[str]:
        reached = _joined(self.behind(source, self.variables) for source in read)
        return reached.with_tables | reached.holders

    def may_hold_a_row(self, read: Iterable[Source]) -> bool:
        return _joined(self.behind(source, self.variables) for source in read).may_be_a_row

    def handed_on(self, pointer: dict) -> list[Source]:
        return [source for source in sources(pointer) if not self.passes_a_struct(source)]

    def passes_a_struct(self, source: Source) -> bool:
        return self.behind(source, self.variables).passes_a_struct


def holders_of(source: Source) -> list[Source]:
    holder = None if source.array is None else holder_of(source.array)
    return [] if holder is None else list(sources(holder))


def _read_with(source: Source) -> Iterator[Source]:
    yield from (source, *(table_of(source.array) if source.is_a_row else ()))
    for holder in holders_of(source):
        yield from _read_with(holder)


def _joined(reached: Iterable[_Reached]) -> _Reached:
    places, with_tables, holders, passes_a_struct, may_be_a_row = zip(_Reached(), *reached)
    return _Reached(*(frozenset().union(*parts) for parts in (places, with_tables, holders)), any(passes_a_struct), any(may_be_a_row))
