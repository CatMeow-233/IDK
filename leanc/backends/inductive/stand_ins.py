from __future__ import annotations

import os
import re
from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass, field

from leanc.backends.cbmc.library_models import MEMORY_HELPER_PREFIX
from leanc.backends.cbmc.output import CBMC_JSON
from leanc.backends.cbmc.symbol_table import CPROVER_PREFIX, LINK_RENAME_RE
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
SCOPE, SCOPE_IN_A_STEP = "::", "$$"
OBJECT = "object_descriptor("
NUMBER_AS_ADDRESS = f"{OBJECT}integer_address"
STAND_IN_RE = re.compile(r"(?<![\w$:])(?:[\w$]+::)*(?:[\w$]*\$object|invalid_object(?:\$\d+)?)(?![\w$])")
OF_A_POINTER_RE = re.compile(r"(?:\$object)+$")
STAND_IN_OF_A_POINTER_RE = re.compile(r"(?<![\w$])[\w$]+\$object(?![\w$])")
PLACE_RE = re.compile(
    r"// (?P<number>\d+)(?: file (?P<file>.+?))?(?: line (?P<line>\d+))?(?: function (?P<function>\S+))?(?: no location)? ?$"
)
STEP_RE = re.compile(r"\((?P<number>\d+|sliced)\) (?:(?P<target>[\w$]+)[^\s(]* == )?")
STORE_AT_A_KNOWN_PLACE_RE = re.compile(r"\bbyte_update_little_endian\(.*, \d+u?l, ", re.DOTALL)
HAVOC_AT_A_KNOWN_PLACE_RE = re.compile(r", \d+u?l, nondet_symbol<([^>]*)>")
SLICED = "sliced"
NOT_DECLARED_RE = re.compile(r"(?:dynamic_object|literal)(?:\$\d+)?")
SYMEX_SUFFIX_RE = re.compile(r"!\d+(?:@\d+)?(?:#\d+)?")
SCOPES_RE = re.compile(r"(?:[\w$]+::)+")
NAME_RE = re.compile(r"[\w$]+")
PLAIN_POINTER_RE = re.compile(r"[\w$.\[\]>-]+")
SOME_POINTER = "a pointer"
CONTRACTS_LIBRARY = f"{CPROVER_PREFIX}contracts_"
INTERNAL_FUNCTIONS = (CONTRACTS_LIBRARY, MEMORY_HELPER_PREFIX)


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
    shown: Place
    text: str

    @property
    def is_a_check(self) -> bool:
        return (self.place.function or "").startswith(CONTRACTS_LIBRARY)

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
        step = self.step
        where = f"through {self.pointer}" if step.shown == step.in_project else f"in {step.shown.function}()"
        return f"{self.location.short()}: a {self.kind} {where}"


@dataclass
class StandIn:
    pointers: dict[str, str] = field(default_factory=dict)
    uses: int = 0
    is_the_only_object: bool = False

    @property
    def shown(self) -> str:
        return next(iter(self.pointers.values()))

    @property
    def variables(self) -> frozenset[str]:
        plain = (_without_scopes(SYMEX_SUFFIX_RE.sub("", pointer)) for pointer in self.pointers)
        return frozenset(_pointer_variable(name) for text in plain for name in NAME_RE.findall(text))

    def is_tested_before_another_use(self, step: Step) -> bool:
        return self.is_the_only_object and self.uses > 1 and not step.target


@dataclass(frozen=True)
class SymexListing:
    stand_ins: dict[str, StandIn]
    steps: tuple[Step, ...]
    messages: tuple[dict, ...] = ()

    def _unresolved(self, name: str, function: str | None) -> dict[str, StandIn]:
        same = {full: found for full, found in self.stand_ins.items() if _without_scopes(full) == name}
        visible = {full: found for full, found in same.items() if _is_visible(full, function)}
        named = visible or same or {name: StandIn({name: SOME_POINTER})}
        return {full: found for full, found in named.items() if found.pointers}

    def writes(self) -> Iterator[LostAccess]:
        for step in self.steps:
            if STAND_IN_RE.fullmatch(step.target) is not None:
                for found in self._unresolved(step.target, step.place.function).values():
                    yield LostAccess("write", found.shown, step)

    @property
    def has_a_store_at_a_known_place(self) -> bool:
        return any(STORE_AT_A_KNOWN_PLACE_RE.search(step.text) is not None for step in self.steps)

    @property
    def types_made_arbitrary_at_a_known_place(self) -> frozenset[str]:
        return frozenset(found for step in self.steps for found in HAVOC_AT_A_KNOWN_PLACE_RE.findall(step.text))

    def _read_by(self, step: Step) -> dict[str, StandIn]:
        if STAND_IN_RE.fullmatch(step.target) is not None or step.is_a_check:
            return {}
        names = STAND_IN_OF_A_POINTER_RE.findall(step.text)
        return {full: found for name in names for full, found in self._unresolved(name, step.place.function).items()}

    def repeated_reads(self, with_an_address: Collection[str]) -> Iterator[LostAccess]:
        read: dict[str, frozenset[str]] = {}
        at_two_addresses = {name for name, found in self.stand_ins.items() if len(found.pointers) > 1}
        changed = {name for name in at_two_addresses if not name.startswith(CONTRACTS_LIBRARY)}
        unseen = set(changed)
        for step in self.steps:
            for name, found in self._read_by(step).items():
                if name in changed or found.is_tested_before_another_use(step):
                    yield _read_through(name, step)
                unseen.discard(name)
                read[name] = found.variables
            if _as_written(step.target) in with_an_address or NOT_DECLARED_RE.fullmatch(step.target) is not None:
                changed |= read.keys()
            changed |= {name for name, variables in read.items() if step.target in variables}
        for name in sorted(unseen):
            nowhere = Place(function=name.partition(SCOPE)[0])
            yield _read_through(name, Step(nowhere, nowhere, nowhere, ""))


def _read_through(stand_in: str, step: Step) -> LostAccess:
    return LostAccess("read", _without_scopes(_pointer_variable(stand_in).replace(SCOPE_IN_A_STEP, SCOPE)), step)


def names_with_an_address(units: Iterable[Unit]) -> frozenset[str]:
    taken = [address for unit in units for declaration in unit.declarations for address in taken_addresses(declaration)]
    return frozenset(variable[NAME_KEY] for address in taken for lvalue in inner(address) for variable in variables(lvalue))


def _shown(pointer: str) -> str:
    plain = _without_scopes(SYMEX_SUFFIX_RE.sub("", pointer)).replace("..", ".")
    return plain if PLAIN_POINTER_RE.fullmatch(plain) else SOME_POINTER


def _is_known_object(target: str) -> bool:
    return target.startswith(OBJECT) and not target.startswith(NUMBER_AS_ADDRESS) and STAND_IN_RE.search(target) is None


def _stand_ins(messages: list) -> dict[str, StandIn]:
    stand_ins: dict[str, StandIn] = defaultdict(StandIn)
    for message in messages:
        if TARGETS_KEY not in message:
            continue
        pointer, value = message[POINTER_KEY], message[VALUE_KEY]
        is_resolved = all(map(_is_known_object, message[TARGETS_KEY]))
        for name in STAND_IN_RE.findall(value):
            found = stand_ins[name]
            if not is_resolved:
                found.pointers[pointer] = _shown(pointer)
                found.uses += 1
                found.is_the_only_object |= value == name
    return dict(stand_ins)


def place_of(line: str) -> Place | None:
    found = PLACE_RE.match(line)
    return found and Place(**found.groupdict())


def _steps(text: str) -> Iterator[Step]:
    place = in_project = shown = Place()
    lines: list[str] = []
    number = 0
    for line in text.splitlines():
        located, start = place_of(line), STEP_RE.match(line)
        if lines and (located or start):
            yield Step(place, in_project, shown, "\n".join(lines))
            lines = []
        if located:
            place, in_project = located, located if located.in_project else in_project
            is_known_to_the_user = located.function and not located.function.startswith(INTERNAL_FUNCTIONS)
            shown = located if located.in_project or is_known_to_the_user else shown
        elif start:
            number += 1
            if start["number"] not in (SLICED, str(number)):
                raise ValueError(f"step {start['number']} follows step {number - 1}")
            lines = [line]
        elif lines:
            lines.append(line)
    if lines:
        yield Step(place, in_project, shown, "\n".join(lines))


def read_listing(listing: str) -> SymexListing | str:
    messages, heading, steps = listing.partition(STEPS_HEADING)
    if not heading:
        return f"no line {STEPS_HEADING.strip()!r}"
    try:
        listed = CBMC_JSON.decode(messages + END_OF_LIST)
        return SymexListing(_stand_ins(listed), tuple(_steps(steps)), tuple(listed))
    except (*JSON_LOAD_ERRORS, KeyError, TypeError, AttributeError) as unreadable:
        return f"{type(unreadable).__name__}: {unreadable}"
