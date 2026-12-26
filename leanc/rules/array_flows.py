from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from functools import cached_property
from hashlib import sha256

from leanc.rules.array_indexes import Arrays
from leanc.rules.clang_nodes import CALL, PARAMETER_DECL, called_function
from leanc.rules.clang_tree import children
from leanc.rules.pointer_sources import PointerVariables, Source, sources, table_of

__all__ = ["ARRAY", "LIBRARY", "RESULT", "Origins", "concerns", "flow", "followed_slots", "number_of", "slot"]

ARRAY, LIBRARY, RESULT = "an array", "a library function", "result"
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
    return frozenset(_reached(steps, ARRAY) & _reached(backwards, LIBRARY)) - {ARRAY, LIBRARY}


def concerns(flows: Collection[str], followed: Collection[str]) -> bool:
    return any(place in followed for step in flows for place in step.split(TO))


@dataclass(frozen=True)
class Origins:
    function: dict
    pointers: PointerVariables
    arrays: Arrays

    @cached_property
    def parameters(self) -> dict[str, int]:
        return {node["id"]: at for at, node in enumerate(node for node in children(self.function) if node["kind"] == PARAMETER_DECL)}

    @property
    def result(self) -> str:
        return slot(self.function["name"], RESULT)

    def names_an_array(self, source: Source) -> bool:
        return source.array is not None and self.arrays.ends_inside_its_object(source.array)

    def of_a_call(self, node: dict) -> str | None:
        name = called_function(node) if node["kind"] == CALL else None
        return None if name is None else slot(name, RESULT)

    def of_a_variable(self, name: str) -> tuple[set[str], list[Source]]:
        given = {slot(self.function["name"], self.parameters[name])} if name in self.parameters else set()
        return given, [source for value in self.pointers.values[name] for source in sources(value)]

    def of(self, read: Iterable[Source], *, with_tables: bool = False) -> set[str]:
        found, seen, pending = set(), set(), list(read)
        while pending:
            source = pending.pop()
            if source.variable in self.pointers.blocks and source.variable not in seen:
                seen.add(source.variable)
                given, assigned = self.of_a_variable(source.variable)
                found |= given
                pending += assigned
            found |= {ARRAY} if self.names_an_array(source) else {self.of_a_call(source.node)} - {None}
            pending += table_of(source.array) if source.is_a_row and with_tables else ()
        return found
