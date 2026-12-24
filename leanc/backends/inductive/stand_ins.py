from __future__ import annotations

import os
import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass

from leanc.backends.cbmc.output import CBMC_JSON
from leanc.backends.cbmc.symbol_table import LINK_RENAME_RE
from leanc.backends.counterexample.locations import is_cprover_pseudo_file, relative_file
from leanc.foundation.errors import JSON_LOAD_ERRORS
from leanc.foundation.models import Location
from leanc.lang.clang_ast import NAME_KEY
from leanc.rules.clang_nodes import Unit, inner, taken_addresses, variables

__all__ = ["STEPS_HEADING", "LostAccess", "SymexListing", "names_with_an_address", "place_of", "read_listing"]

STEPS_HEADING = "\nProgram constraints:\n"
END_OF_LIST = "]"
POINTER_KEY = "Pointer"
TARGETS_KEY = "PointsToSet"
VALUE_KEY = "Value"
SCOPE = "::"
OBJECT = "object_descriptor("
NUMBER_AS_ADDRESS = f"{OBJECT}integer_address"
STAND_IN_RE = re.compile(r"(?<![\w$:])(?:[\w$]+::)*(?:[\w$]*\$object|invalid_object(?:\$\d+)?)(?![\w$])")
OF_A_POINTER_RE = re.compile(r"(?:\$object)+$")
STAND_IN_OF_A_POINTER_RE = re.compile(r"(?<![\w$])[\w$]+\$object(?![\w$])")
PLACE_RE = re.compile(
    r"// (?P<number>\d+)(?: file (?P<file>.+?))?(?: line (?P<line>\d+))?(?: function (?P<function>\S+))?(?: no location)? ?$"
)
STEP_RE = re.compile(r"\((?P<number>\d+|sliced)\) (?:(?P<target>[\w$]+)[^\s(]* == )?")
SLICED = "sliced"
NOT_DECLARED_RE = re.compile(r"(?:dynamic_object|literal)(?:\$\d+)?")
SYMEX_SUFFIX_RE = re.compile(r"!\d+(?:@\d+)?(?:#\d+)?")
SCOPES_RE = re.compile(r"(?:[\w$]+::)+")
PLAIN_POINTER_RE = re.compile(r"[\w$.\[\]>-]+")
SOME_POINTER = "a pointer"


def _without_scopes(name: str) -> str:
    return SCOPES_RE.sub("", name)


def _as_written(name: str) -> str:
    return LINK_RENAME_RE.sub(r"\g<base>", name)


def _pointer_variable(stand_in: str) -> str:
    return OF_A_POINTER_RE.sub("", stand_in)


def _is_visible(full_name: str, function: str | None) -> bool:
    owner, scope, _ = full_name.partition(SCOPE)
    return not scope or _as_written(owner) == function


@dataclass(frozen=True)
class Place:
    number: str = ""
    file: str | None = None
    line: str | None = None
    function: str | None = None

    @property
    def in_project(self) -> bool:
        return self.file is not None and not is_cprover_pseudo_file(self.file) and not os.path.isabs(self.file)


@dataclass(frozen=True)
class Step:
    place: Place
    in_project: Place
    text: str

    @property
    def target(self) -> str:
        return STEP_RE.match(self.text)["target"] or ""


@dataclass(frozen=True)
class LostAccess:
    kind: str
    pointer: str
    step: Step

    @property
    def location(self) -> Location:
        place = self.step.in_project
        return Location(file=relative_file(place.file), line=int(place.line) if place.line else None, function=place.function)

    def describe(self) -> str:
        here = self.step.place
        inside = f" in {here.function}()" if here.function and not here.in_project else ""
        return f"{self.location.short()}: a {self.kind} through {self.pointer}{inside}"


@dataclass(frozen=True)
class SymexListing:
    unresolved: dict[str, dict[str, str]]
    steps: tuple[Step, ...]

    def _unresolved(self, name: str, function: str | None) -> dict[str, str]:
        same = {full: list(pointers.values()) for full, pointers in self.unresolved.items() if _without_scopes(full) == name}
        visible = {full: shown for full, shown in same.items() if _is_visible(full, function)}
        return {full: shown[0] for full, shown in ((visible or same) if same else {name: [SOME_POINTER]}).items() if shown}

    def writes(self) -> Iterator[LostAccess]:
        for step in self.steps:
            if STAND_IN_RE.fullmatch(step.target) is not None:
                for pointer in self._unresolved(step.target, step.place.function).values():
                    yield LostAccess("write", pointer, step)

    def repeated_reads(self, with_an_address: Collection[str]) -> Iterator[LostAccess]:
        read: set[str] = set()
        several = {_pointer_variable(name) for name, pointers in self.unresolved.items() if len(pointers) > 1}
        changed = {name for name in self.unresolved if _pointer_variable(name) in several}
        for step in self.steps:
            for name in STAND_IN_OF_A_POINTER_RE.findall(step.text):
                for full, pointer in self._unresolved(name, step.place.function).items():
                    if full in changed:
                        yield LostAccess("read", pointer, step)
                    read.add(full)
            if _as_written(step.target) in with_an_address or NOT_DECLARED_RE.fullmatch(step.target) is not None:
                changed |= read
            changed |= {full for full in read if _without_scopes(_pointer_variable(full)) == step.target}


def names_with_an_address(units: Iterable[Unit]) -> frozenset[str]:
    taken = [address for unit in units for declaration in unit.declarations for address in taken_addresses(declaration)]
    return frozenset(variable[NAME_KEY] for address in taken for lvalue in inner(address) for variable in variables(lvalue))


def _shown(pointer: str) -> str:
    plain = _without_scopes(SYMEX_SUFFIX_RE.sub("", pointer)).replace("..", ".")
    return plain if PLAIN_POINTER_RE.fullmatch(plain) else SOME_POINTER


def _is_known_object(target: str) -> bool:
    return target.startswith(OBJECT) and not target.startswith(NUMBER_AS_ADDRESS) and STAND_IN_RE.search(target) is None


def _unresolved_pointers(messages: list) -> dict[str, dict[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for message in messages:
        if TARGETS_KEY not in message:
            continue
        pointer = message[POINTER_KEY]
        unresolved = {} if all(map(_is_known_object, message[TARGETS_KEY])) else {pointer: _shown(pointer)}
        for name in STAND_IN_RE.findall(message[VALUE_KEY]):
            found[name] = found.get(name, {}) | unresolved
    return found


def place_of(line: str) -> Place | None:
    found = PLACE_RE.match(line)
    return found and Place(**found.groupdict())


def _steps(text: str) -> Iterator[Step]:
    place = in_project = Place()
    lines: list[str] = []
    number = 0
    for line in text.splitlines():
        located, start = place_of(line), STEP_RE.match(line)
        if lines and (located or start):
            yield Step(place, in_project, "\n".join(lines))
            lines = []
        if located:
            place, in_project = located, located if located.in_project else in_project
        elif start:
            number += 1
            if start["number"] not in (SLICED, str(number)):
                raise ValueError(f"step {start['number']} follows step {number - 1}")
            lines = [line]
        elif lines:
            lines.append(line)
    if lines:
        yield Step(place, in_project, "\n".join(lines))


def read_listing(listing: str) -> SymexListing | str:
    messages, heading, steps = listing.partition(STEPS_HEADING)
    if not heading:
        return f"no line {STEPS_HEADING.strip()!r}"
    try:
        return SymexListing(_unresolved_pointers(CBMC_JSON.decode(messages + END_OF_LIST)), tuple(_steps(steps)))
    except (*JSON_LOAD_ERRORS, KeyError, TypeError, AttributeError) as unreadable:
        return f"{type(unreadable).__name__}: {unreadable}"
