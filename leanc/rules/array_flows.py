from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256
from typing import NamedTuple

from leanc.rules.array_indexes import TextArrays
from leanc.rules.c_names import LIBC_NAMES
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL, called_function
from leanc.rules.clang_tree import children
from leanc.rules.pointer_sources import CastOfAPlace, PointerVariables, Source, sources, table_of

__all__ = ["ARRAY", "CHECKED_PLACE", "RESULT", "Origins", "concerns", "every_slot", "flow", "followed_slots", "number_of", "slot"]

ARRAY, CHECKED_PLACE, RESULT = "an array", "a checked place", "result"
TO, DIGITS_OF_A_NUMBER = " -> ", 16


def slot(function: str, place: int | str) -> str:
    return f"{function}:{place}"


def number_of(place: str) -> str:
    return f"0x{sha256(place.encode('utf-8')).hexdigest()[:DIGITS_OF_A_NUMBER]}ul"


def flow(origin: str, destination: str) -> str:
    return f"{origin}{TO}{destination}"


def _reached(steps: Iterable[tuple[str, str]], start: str) -> set[str]:
    behind: defaultdict[str, set[str]] = defaultdict(set)
    for origin, destination in steps:
        behind[origin].add(destination)
    reached, pending = {start}, [start]
    while pending:
        new = behind[pending.pop()] - reached
        reached |= new
        pending += new
    return reached


def followed_slots(flows: Collection[str]) -> frozenset[str]:
    steps = [(origin, destination) for origin, _, destination in (step.partition(TO) for step in flows)]
    backwards = [(destination, origin) for origin, destination in steps]
    return frozenset(_reached(steps, ARRAY) & _reached(backwards, CHECKED_PLACE)) - {ARRAY, CHECKED_PLACE}


def every_slot(flows: Collection[str]) -> frozenset[str]:
    return frozenset(place for step in flows for place in step.split(TO)) - {ARRAY, CHECKED_PLACE}


def concerns(flows: Collection[str], followed: Collection[str]) -> bool:
    return not every_slot(flows).isdisjoint(followed)


class _Reached(NamedTuple):
    places: frozenset[str] = frozenset()
    with_tables: frozenset[str] = frozenset()
    passes_a_struct: bool = False
    may_be_a_row: bool = False


@dataclass(frozen=True)
class Origins:
    function: dict
    pointers: PointerVariables
    texts: TextArrays

    @cached_property
    def parameters(self) -> dict[str, int]:
        return {node["id"]: at for at, node in enumerate(node for node in children(self.function) if node["kind"] == PARAMETER_DECL)}

    def parameter(self, at: int) -> str:
        return slot(self.function["name"], at)

    @property
    def result(self) -> str:
        return slot(self.function["name"], RESULT)

    def names_an_array(self, source: Source) -> bool:
        return source.array is not None and self.texts.arrays.ends_inside_its_object(source.array)

    def gives_a_struct(self, cast: CastOfAPlace) -> bool:
        return self.texts.elements.is_a_record(self.texts.pointed_to(cast.node))

    def of_a_call(self, node: dict) -> str | None:
        name = called_function(node) if node["kind"] == CALL else None
        return None if name is None or name in LIBC_NAMES else slot(name, RESULT)

    @cached_property
    def variables(self) -> dict[str, _Reached]:
        assigned = {name: [source for value in self.pointers.values[name] for source in sources(value)] for name in self.pointers.blocks}
        readers: defaultdict[str | None, set[str]] = defaultdict(set)
        for name, read in assigned.items():
            for source in read:
                for one in (source, *(table_of(source.array) if source.is_a_row else ())):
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
        named = frozenset({ARRAY} if self.names_an_array(source) else {result} - {None})
        tables = [self.behind(table, variables).with_tables for table in (table_of(source.array) if source.is_a_row else ())]
        reached = _Reached(named, named.union(*tables), may_be_a_row=source.is_a_row or result is not None)
        reached = _joined([reached, variables.get(source.variable, _Reached())])
        return reached._replace(passes_a_struct=reached.passes_a_struct or (bool(reached.with_tables) and any(map(self.gives_a_struct, source.casts))))

    def of(self, read: Iterable[Source]) -> frozenset[str]:
        return _joined(self.behind(source, self.variables) for source in read).with_tables

    def may_hold_a_row(self, read: Iterable[Source]) -> bool:
        return _joined(self.behind(source, self.variables) for source in read).may_be_a_row

    def handed_on(self, pointer: dict) -> list[Source]:
        return [source for source in sources(pointer) if not self.behind(source, self.variables).passes_a_struct]


def _joined(reached: Iterable[_Reached]) -> _Reached:
    places, with_tables, passes_a_struct, may_be_a_row = zip(_Reached(), *reached)
    return _Reached(frozenset().union(*places), frozenset().union(*with_tables), any(passes_a_struct), any(may_be_a_row))
