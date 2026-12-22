from __future__ import annotations

import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

from leanc.backends.object_tools import ObjectFormat
from leanc.backends.sanitizer.build import instrumented_compile_flags
from leanc.backends.sanitizer.plan import sanitizer_plan
from leanc.rules.c_rules import parse_macho_nm, parse_nm, strip_leading_underscore
from leanc.rules.symbol_types import UNDEFINED_TYPES, is_defined_global, is_replaceable_definition
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext

__all__ = [
    "DriverSymbols",
    "NATIVE_COMPILE",
    "NATIVE_SYMBOLS",
    "NativeProgram",
    "READABLE_OBJECT_FORMATS",
    "SAVE_TEMPS_PREFIXES",
    "defined_external_names",
    "driver_label",
    "driver_object_argv",
    "driver_symbols",
    "driver_symbols_argv",
    "native_drivers",
]

SAVE_TEMPS_PREFIXES = ("-save-temps", "--save-temps")
NATIVE_COMPILE = "driver object"
NATIVE_SYMBOLS = "driver symbols"
COMPILE_ONLY = "-c"
NM_POSIX_FORMAT = "-P"
NM_MACHO_FORMAT = "-m"
READABLE_OBJECT_FORMATS: frozenset[ObjectFormat] = frozenset({"elf", "macho"})
NM_POSIX_LINE_RE = re.compile(r"^\S+ [A-Za-z?-](?: [0-9a-fA-F]+)?(?: [0-9a-fA-F]+)? *$")


@dataclass(frozen=True)
class DriverSymbols:
    needed: frozenset[str]
    replaceable: frozenset[str]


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


def driver_object_argv(compiler: str, ctx: BackendContext, rel: str, output: Path) -> list[str]:
    flags = instrumented_compile_flags(ctx, sanitizer_plan(ctx.spec.tests.sanitizers))
    return [
        compiler,
        *(flag for flag in flags if not flag.startswith(SAVE_TEMPS_PREFIXES)),
        COMPILE_ONLY,
        rel,
        "-o",
        os.path.realpath(output),
    ]


def driver_symbols_argv(nm: str, output: Path, fmt: ObjectFormat) -> list[str]:
    return [nm, NM_MACHO_FORMAT if fmt == "macho" else NM_POSIX_FORMAT, os.path.realpath(output)]


def _unreadable_lines(listing: str) -> list[str]:
    return [line for line in listing.splitlines() if line.strip() and not NM_POSIX_LINE_RE.match(line)]


def _listed_symbols(listing: str, fmt: ObjectFormat) -> list[tuple[str, str]] | None:
    if fmt == "macho":
        return strip_leading_underscore(parse_macho_nm(listing))
    if _unreadable_lines(listing):
        return None
    return parse_nm(listing)


def defined_external_names(listing: str, fmt: ObjectFormat) -> frozenset[str] | None:
    symbols = _listed_symbols(listing, fmt)
    if symbols is None:
        return None
    return frozenset(name for name, kind in symbols if is_defined_global(kind))


def driver_symbols(listing: str, fmt: ObjectFormat) -> DriverSymbols | None:
    symbols = _listed_symbols(listing, fmt)
    if symbols is None:
        return None
    needed = frozenset(name for name, kind in symbols if kind in UNDEFINED_TYPES)
    replaceable = frozenset(name for name, kind in symbols if is_replaceable_definition(kind))
    return DriverSymbols(needed, replaceable)
