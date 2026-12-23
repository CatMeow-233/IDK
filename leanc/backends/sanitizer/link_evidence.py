from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.native_definitions import DriverSymbols, SymbolPlace

__all__ = ["DriverBindings", "LinkMap", "driver_bindings", "linker_script", "parse_link_map"]

MEMORY_MAP_HEADER = "\nLinker script and memory map\n"
MAP_LINE_RE = re.compile(
    r"^(?: (?P<section>[^\s*(][^\n(]*?)\n? +0x(?P<start>[0-9a-f]+) +0x[0-9a-f]+ (?P<file>\S.*)"
    r"| {16}0x(?P<address>[0-9a-f]+) {16}(?P<symbol>\S+)"
    r"| {16}0x[0-9a-f]+ +(?:\w+ \()?(?P<assigned>\w+) = .*"
    r"|LOAD (?P<loaded>.+))$",
    re.MULTILINE,
)
HEXADECIMAL = 16
ARCHIVE_MEMBER = "("
COMMON_SECTION = "*COM*"
ABSOLUTE_SECTION = "*ABS*"
INSTRUMENTATION_NAMES = frozenset({"___asan_globals_registered"})
LINKER_SCRIPT_PREFIX = "-T"
OBJECT_FILE_MAGICS = (b"\x7fELF", b"!<arch>", b"!<thin>")
SCRIPT_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
LIBRARY_LIST_RE = re.compile(
    r"\s*(?:(?:OUTPUT_FORMAT|INPUT|GROUP)\s*\((?:[\w\s,./+:-]|AS_NEEDED\s*\([\w\s,./+:-]*\))*\)\s*)*", re.ASCII
)
MAX_LISTED = 5
CHOSEN_BY_THE_LINKER = "an address the linker assigns"
NOT_SHOWN = "a place the link map does not show"
OTHER_DRIVER_PLACE = "other code or data of the driver"


@dataclass(frozen=True)
class LinkMap:
    driver: str
    editable: Mapping[str, str]
    libraries: tuple[str, ...]
    symbols: Mapping[str, tuple[str, SymbolPlace]]
    assigned: frozenset[str]

    def is_own(self, name: str, place: SymbolPlace) -> bool:
        if place.section == ABSOLUTE_SECTION:
            return name not in self.symbols and name not in self.assigned
        file, found = self.symbols.get(name, (None, place))
        return file == self.driver and (place.section == COMMON_SECTION or found == place)

    def shown_place(self, name: str) -> str:
        if name in self.assigned:
            return CHOSEN_BY_THE_LINKER
        if name not in self.symbols:
            return NOT_SHOWN
        file, _ = self.symbols[name]
        return OTHER_DRIVER_PLACE if file == self.driver else self.editable.get(file, os.path.basename(file))


@dataclass(frozen=True)
class DriverBindings:
    refused: str | None
    replaced: Mapping[str, str]


def parse_link_map(text: str, driver: str, editable: Sequence[str]) -> LinkMap | None:
    _, _, memory = text.partition(MEMORY_MAP_HEADER)
    file, section, start = "", "", 0
    symbols: dict[str, tuple[str, SymbolPlace]] = {}
    assigned: set[str] = set()
    loaded: list[str] = []
    for line in MAP_LINE_RE.finditer(memory):
        if line["file"] is not None:
            file, section, start = line["file"], line["section"].rstrip(), int(line["start"], HEXADECIMAL)
        elif line["symbol"] is not None:
            symbols[line["symbol"]] = (file, SymbolPlace(section, int(line["address"], HEXADECIMAL) - start))
        elif line["assigned"] is not None:
            assigned.add(line["assigned"])
        else:
            loaded.append(line["loaded"])
    if loaded.count(driver) != 1 or loaded.index(driver) < len(editable):
        return None
    end = loaded.index(driver)
    first = end - len(editable)
    objects = dict(zip(loaded[first:end], editable, strict=True))
    return LinkMap(driver, objects, (*loaded[:first], *loaded[end + 1 :]), symbols, frozenset(assigned))


def _only_names_libraries(path: Path) -> bool:
    if not path.is_file():
        return False
    with path.open("rb") as library:
        if library.read(max(map(len, OBJECT_FILE_MAGICS))).startswith(OBJECT_FILE_MAGICS):
            return True
    text = SCRIPT_COMMENT_RE.sub(" ", path.read_text(encoding="utf-8", errors="replace"))
    return LIBRARY_LIST_RE.fullmatch(text) is not None


def linker_script(flags: Sequence[str], link_map: LinkMap, directory: Path) -> str | None:
    named = (flag for flag in flags if flag.startswith(LINKER_SCRIPT_PREFIX))
    loaded = (file for file in link_map.libraries if not _only_names_libraries(directory / file))
    return next(named, None) or next(loaded, None)


def _from_system_library(link_map: LinkMap, name: str, project_roots: Sequence[str]) -> bool:
    file, _ = link_map.symbols.get(name, ("", None))
    inside = any(os.path.realpath(file).startswith(root + os.sep) for root in project_roots)
    return os.path.isabs(file) and ARCHIVE_MEMBER in file and not inside


def _listed(places: Mapping[str, str]) -> str:
    shown = ", ".join(f"'{name}' ({place})" for name, place in list(places.items())[:MAX_LISTED])
    return shown + (f" and {len(places) - MAX_LISTED} more" if len(places) > MAX_LISTED else "")


def driver_bindings(link_map: LinkMap, symbols: DriverSymbols, project_roots: Sequence[str]) -> DriverBindings:
    moved = {
        name: link_map.shown_place(name)
        for name, place in sorted(symbols.placed.items())
        if name not in INSTRUMENTATION_NAMES and not link_map.is_own(name, place)
    }
    replaced = {
        name: place
        for name, place in moved.items()
        if name in link_map.assigned or _from_system_library(link_map, name, project_roots)
    }
    refused = {name: place for name, place in moved.items() if name not in replaced}
    return DriverBindings(_listed(refused) if refused else None, replaced)
