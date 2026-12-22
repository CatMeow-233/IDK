from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from leanc.backends.native_definitions import DriverSymbols, SymbolPlace

__all__ = ["DriverBindings", "LinkMap", "driver_bindings", "parse_link_map"]

MEMORY_MAP_HEADER = "\nLinker script and memory map\n"
MAP_LINE_RE = re.compile(
    r"^(?: (?P<section>[^\s*(][^\n(]*?)\n? +0x(?P<start>[0-9a-f]+) +0x(?P<size>[0-9a-f]+) (?P<file>\S.*)"
    r"| {16}0x(?P<address>[0-9a-f]+) {16}(?P<symbol>\S+)"
    r"| {16}(?P<value>\S+) +(?:\w+ \()?(?P<assigned>\S+) = .*"
    r"|LOAD (?P<loaded>.+)"
    r"|(?P<output>\S[^\n]*?)\n? +0x(?P<output_start>[0-9a-f]+) +0x(?P<output_size>[0-9a-f]+)(?: .*)?)$",
    re.MULTILINE,
)
ASSIGNED_VALUE_RE = re.compile(r"\[?0x([0-9a-f]+)\]?")
NOT_PROVIDED = "[!provide]"
ARCHIVE_MEMBER = "("
THREAD_ZERO_SECTION = ".tbss"
HEXADECIMAL = 16
OBJECT_COMMON_SECTION = "*COM*"
MAP_COMMON_SECTIONS = frozenset({"COMMON", "LARGE_COMMON"})
LINKER_NAME_RE = re.compile(r"__\w+|_[A-Z]\w*|_?(?:end|edata|etext)")
INSTRUMENTATION_NAMES = frozenset({"___asan_globals_registered"})
MAX_LISTED = 5
OUTSIDE_EVERY_SECTION = "an address the linker assigns outside every section"
NO_INPUT_FILE = "bytes no input file provides"
NOT_SHOWN = "a place the link map does not show"
OTHER_DRIVER_PLACE = "other code or data of the driver"


class _InputSection(NamedTuple):
    name: str
    start: int
    size: int
    file: str

    def holds(self, address: int) -> bool:
        return self.start <= address < self.start + self.size


@dataclass(frozen=True)
class LinkMap:
    driver: str
    editable: Mapping[str, str]
    inputs: tuple[_InputSection, ...]
    outputs: tuple[tuple[int, int], ...]
    symbols: Mapping[str, tuple[_InputSection, int]]
    assigned: Mapping[str, int | None]

    def is_own_place(self, name: str, place: SymbolPlace) -> bool:
        if name in self.assigned or name not in self.symbols:
            return False
        section, address = self.symbols[name]
        if section.file != self.driver:
            return False
        if place.section == OBJECT_COMMON_SECTION:
            return section.name in MAP_COMMON_SECTIONS
        return section.name == place.section and address == section.start + place.offset

    def sections_overlap(self) -> bool:
        spans = sorted((start, start + size) for start, size in self.outputs if size)
        return any(following < end for (_, end), (following, _) in zip(spans, spans[1:]))

    def outside_every_section(self, name: str) -> bool:
        address = self.assigned.get(name)
        return address is not None and not any(start <= address < start + size for start, size in self.outputs)

    def files(self, name: str) -> list[str]:
        if name not in self.assigned:
            return [self.symbols[name][0].file] if name in self.symbols else []
        address = self.assigned[name]
        return [section.file for section in self.inputs if address is not None and section.holds(address)]

    def shown_place(self, name: str) -> str:
        if self.outside_every_section(name):
            return OUTSIDE_EVERY_SECTION
        files = self.files(name)
        if not files:
            return NO_INPUT_FILE if name in self.assigned else NOT_SHOWN
        if self.driver in files:
            return OTHER_DRIVER_PLACE
        return next((self.editable[file] for file in files if file in self.editable), os.path.basename(files[0]))


@dataclass(frozen=True)
class DriverBindings:
    problems: tuple[str, ...]
    replaced: Mapping[str, str]


def parse_link_map(text: str, driver: str, editable: Sequence[str]) -> LinkMap | None:
    _, header, memory = text.partition(MEMORY_MAP_HEADER)
    inputs: list[_InputSection] = []
    outputs: list[tuple[int, int]] = []
    symbols: dict[str, tuple[_InputSection, int]] = {}
    assigned: dict[str, int | None] = {}
    loaded: list[str] = []
    for line in MAP_LINE_RE.finditer(memory):
        if line["file"] is not None:
            inputs.append(
                _InputSection(line["section"].rstrip(), int(line["start"], HEXADECIMAL), int(line["size"], HEXADECIMAL), line["file"])
            )
        elif line["symbol"] is not None and inputs:
            symbols[line["symbol"]] = (inputs[-1], int(line["address"], HEXADECIMAL))
        elif line["assigned"] is not None and line["value"] != NOT_PROVIDED:
            value = ASSIGNED_VALUE_RE.fullmatch(line["value"])
            assigned[line["assigned"]] = int(value[1], HEXADECIMAL) if value else None
        elif line["loaded"] is not None:
            loaded.append(line["loaded"])
        elif line["output"] is not None and not line["output"].startswith(THREAD_ZERO_SECTION):
            outputs.append((int(line["output_start"], HEXADECIMAL), int(line["output_size"], HEXADECIMAL)))
    if not header or loaded.count(driver) != 1 or loaded.index(driver) < len(editable):
        return None
    before = loaded[loaded.index(driver) - len(editable) : loaded.index(driver)]
    allocated = tuple((start, size) for start, size in outputs if start)
    placed = (section.start for section in inputs if section.file == driver and section.start)
    if not any(start <= address < start + size for address in placed for start, size in allocated):
        return None
    return LinkMap(driver, dict(zip(before, editable, strict=True)), tuple(inputs), allocated, symbols, assigned)


def _from_system_library(link_map: LinkMap, name: str, project_roots: Sequence[str]) -> bool:
    if name in link_map.assigned or name not in link_map.symbols:
        return False
    file = link_map.symbols[name][0].file
    inside = any(os.path.realpath(file).startswith(root + os.sep) for root in project_roots)
    return os.path.isabs(file) and ARCHIVE_MEMBER in file and not inside


def _bound_by_a_linker_input(link_map: LinkMap, name: str, needed: bool) -> bool:
    if link_map.outside_every_section(name):
        return False
    files = link_map.files(name)
    if LINKER_NAME_RE.fullmatch(name) is None:
        return needed or bool(files)
    return needed and (not files or any(file == link_map.driver or file in link_map.editable for file in files))


def _listed(places: Mapping[str, str]) -> str:
    shown = ", ".join(f"'{name}' ({place})" for name, place in list(places.items())[:MAX_LISTED])
    return shown + (f" and {len(places) - MAX_LISTED} more" if len(places) > MAX_LISTED else "")


def driver_bindings(link_map: LinkMap, symbols: DriverSymbols, project_roots: Sequence[str]) -> DriverBindings:
    moved = {
        name: link_map.shown_place(name)
        for name, place in sorted(symbols.placed.items())
        if name not in INSTRUMENTATION_NAMES and not link_map.is_own_place(name, place)
    }
    replaced = {
        name: place
        for name, place in moved.items()
        if link_map.outside_every_section(name) or _from_system_library(link_map, name, project_roots)
    }
    refused = {name: place for name, place in moved.items() if name not in replaced}
    bound = {
        name: link_map.shown_place(name)
        for name in sorted(link_map.assigned.keys() - symbols.placed.keys())
        if _bound_by_a_linker_input(link_map, name, name in symbols.needed)
    }
    problems = []
    if link_map.sections_overlap():
        problems.append("a linker script places two sections of the linked program at one address")
    if refused:
        problems.append(f"the linked program does not use the driver's own definition of {_listed(refused)}")
    if bound:
        problems.append(f"a linker input, not a source file, decides where the linked program finds {_listed(bound)}")
    return DriverBindings(tuple(problems), replaced)
