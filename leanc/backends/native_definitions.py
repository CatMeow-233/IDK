from __future__ import annotations

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from leanc.backends.object_tools import ObjectFormat
from leanc.rules.c_rules import parse_macho_nm, strip_leading_underscore
from leanc.rules.symbol_types import LOCAL_TYPES, UNDEFINED_TYPES, is_defined_global, is_replaceable_definition
from leanc.specs.model import Spec

__all__ = [
    "DriverSymbols",
    "NATIVE_COMPILE",
    "NATIVE_SYMBOLS",
    "NativeProgram",
    "READABLE_OBJECT_FORMATS",
    "SymbolPlace",
    "driver_label",
    "driver_symbols",
    "driver_symbols_argv",
    "native_drivers",
]

NATIVE_COMPILE = "driver object"
NATIVE_SYMBOLS = "driver symbols"
NM_SECTION_FORMAT = ("-f", "sysv")
NM_MACHO_FORMAT = ("-m",)
READABLE_OBJECT_FORMATS: frozenset[ObjectFormat] = frozenset({"elf", "macho"})
NM_HEADER_RE = re.compile(r"^Name +Value +Class +Type +Size +Line +Section *$", re.MULTILINE)
NM_ROW_RE = re.compile(
    r"^(?P<name>\S+) *\| *(?P<offset>[0-9a-fA-F]*) *\| +(?P<kind>[A-Za-z?-]) +\|[^|]*\|[^|]*\|[^|]*\|(?P<section>.*)$"
)
HEXADECIMAL = 16


@dataclass(frozen=True)
class SymbolPlace:
    section: str = ""
    offset: int = 0


@dataclass(frozen=True)
class DriverSymbols:
    needed: frozenset[str]
    replaceable: frozenset[str]
    defined: frozenset[str] = frozenset()
    placed: Mapping[str, SymbolPlace] = field(default_factory=dict)


class NativeProgram(Enum):
    TEST_DRIVER = "test driver"
    LEAN_VECTOR_DRIVER = "Lean vector driver"


def native_drivers(spec: Spec) -> dict[str, tuple[NativeProgram, ...]]:
    drivers: dict[str, list[NativeProgram]] = {}
    if spec.tests.driver:
        drivers.setdefault(spec.tests.driver, []).append(NativeProgram.TEST_DRIVER)
    if spec.lean is not None and spec.lean.vectors is not None:
        drivers.setdefault(spec.lean.vectors.driver, []).append(NativeProgram.LEAN_VECTOR_DRIVER)
    return {rel: tuple(programs) for rel, programs in drivers.items()}


def driver_label(rel: str, programs: tuple[NativeProgram, ...]) -> str:
    return f"the {' and '.join(program.value for program in programs)} {rel}"


def driver_symbols_argv(nm: str, output: Path, fmt: ObjectFormat) -> list[str]:
    return [nm, *(NM_MACHO_FORMAT if fmt == "macho" else NM_SECTION_FORMAT), os.path.realpath(output)]


def _listed_symbols(listing: str, fmt: ObjectFormat) -> list[tuple[str, str, SymbolPlace]] | None:
    if fmt == "macho":
        return [(name, kind, SymbolPlace()) for name, kind in strip_leading_underscore(parse_macho_nm(listing))]
    header = NM_HEADER_RE.search(listing)
    if header is None:
        return None
    rows = [NM_ROW_RE.match(line) for line in listing[header.end() :].splitlines() if line.strip()]
    if any(row is None for row in rows):
        return None
    return [
        (row["name"], row["kind"], SymbolPlace(row["section"].strip(), int(row["offset"] or "0", HEXADECIMAL)))
        for row in rows
        if row is not None
    ]


def driver_symbols(listing: str, fmt: ObjectFormat) -> DriverSymbols | None:
    symbols = _listed_symbols(listing, fmt)
    if symbols is None:
        return None
    return DriverSymbols(
        needed=frozenset(name for name, kind, _ in symbols if kind in UNDEFINED_TYPES),
        replaceable=frozenset(name for name, kind, _ in symbols if is_replaceable_definition(kind)),
        defined=frozenset(name for name, kind, _ in symbols if is_defined_global(kind)),
        placed={name: place for name, kind, place in symbols if kind not in UNDEFINED_TYPES | LOCAL_TYPES},
    )
