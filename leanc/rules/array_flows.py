from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256

from leanc.lang.clang_ast import VAR_DECL
from leanc.rules.array_indexes import TextArrays
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL, called_function
from leanc.rules.clang_tree import children
from leanc.rules.pointer_sources import CastOfAPlace, PointerVariables, Source, sources, table_of

__all__ = ["ARRAY", "CHECKED_PLACE", "RESULT", "Origins", "concerns", "flow", "followed_slots", "number_of", "slot"]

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


def concerns(flows: Collection[str], followed: Collection[str]) -> bool:
    return any(place in followed for step in flows for place in step.split(TO))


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
        return None if name is None else slot(name, RESULT)

    def behind(self, read: Iterable[Source], *, with_tables: bool = False) -> Iterator[Source]:
        seen, pending = set(), list(read)
        while pending:
            source = pending.pop()
            yield source
            if source.variable in self.pointers.blocks and source.variable not in seen:
                seen.add(source.variable)
                pending += (given for value in self.pointers.values[source.variable] for given in sources(value))
            pending += table_of(source.array) if source.is_a_row and with_tables else ()

    def of(self, read: Iterable[Source], *, with_tables: bool = False) -> set[str]:
        found = set()
        for source in self.behind(read, with_tables=with_tables):
            if self.names_an_array(source):
                found.add(ARRAY)
            elif source.node["kind"] == CALL and (result := self.of_a_call(source.node)) is not None:
                found.add(result)
            elif source.variable in self.parameters and source.variable in self.pointers.blocks:
                found.add(self.parameter(self.parameters[source.variable]))
        return found

    def of_a_variable(self, name: str) -> set[str]:
        return self.of([Source({"kind": VAR_DECL}, variable=name)])

    def handed_on(self, pointer: dict) -> list[Source]:
        return [source for source in sources(pointer) if not any(self.gives_a_struct(cast) for one in self.behind([source]) for cast in one.casts)]
