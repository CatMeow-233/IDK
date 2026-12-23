from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.approved_view import CHANGED_WITHOUT_EDITABLE_FILES, dependence_text, unapproved_entry
from leanc.backends.cbmc.entered_files import HEADER_INCLUDE_FILE_FLAGS, read_include_list
from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.native_definitions import (
    NATIVE_SYMBOLS,
    READABLE_OBJECT_FORMATS,
    DriverSymbols,
    driver_symbols,
    driver_symbols_argv,
)
from leanc.backends.object_tools import NM_CANDIDATES, first_tool, object_format
from leanc.backends.sanitizer.build import BUILD_BUDGET, driver_object_argv
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.foundation.text import safe_name
from leanc.toolchain.context import BackendContext
from leanc.toolchain.tools import find_tool

__all__ = ["DriverObject", "StepRun", "driver_object"]

StepRun = Callable[..., ProcResult]
OBJECTS_DIR = "drivers"
OBJECT_NAME = "driver.o"
HEADER_LIST_NAME = "headers.txt"
NM_NAME = "nm"
LIST_SYSTEM_HEADERS_FLAGS = ("-Xclang", "-sys-header-deps")
COMPILATION_DIR_FLAG = "-ffile-compilation-dir="
LINK_OPTIONS_MAY_BE_UNUSED = "-Wno-unused-command-line-argument"


@dataclass(frozen=True)
class _Compiled:
    proc: ProcResult
    content: bytes | None


@dataclass
class DriverObject:
    ctx: BackendContext
    compiler: str
    rel: str
    directory: Path
    linked: _Compiled | None = None
    headers: list[str] | None = None
    symbols: DriverSymbols | None = None

    @property
    def path(self) -> Path:
        return self.directory / OBJECT_NAME

    @property
    def header_list(self) -> Path:
        return self.directory / HEADER_LIST_NAME

    @property
    def argv(self) -> list[str]:
        return [
            *driver_object_argv(self.compiler, self.ctx, self.rel, self.path),
            LINK_OPTIONS_MAY_BE_UNUSED,
            f"{COMPILATION_DIR_FLAG}{os.path.realpath(self.ctx.snapshot_dir)}",
            *LIST_SYSTEM_HEADERS_FLAGS,
            *HEADER_INCLUDE_FILE_FLAGS,
            os.path.realpath(self.header_list),
        ]

    def build(self, run: StepRun) -> ProcResult:
        if self.linked is None:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.linked = self._compiled(run)
            self.headers = read_include_list(self.header_list)
        return self.linked.proc

    def read_symbols(self, run: StepRun) -> DriverSymbols | None:
        nm, fmt = first_tool(NM_CANDIDATES, find_tool), object_format(str(self.path))
        if nm is None or fmt not in READABLE_OBJECT_FORMATS:
            return None
        proc = run(NATIVE_SYMBOLS, driver_symbols_argv(nm, self.path, fmt), tool=NM_NAME)
        self.symbols = driver_symbols(proc.stdout, fmt) if proc.ok and not proc.output_truncated else None
        return self.symbols

    def _compiled(self, run: StepRun, *, approved: bool = False, pinned: bool = False) -> _Compiled:
        self.path.unlink(missing_ok=True)
        label = f"driver object{' approved files only' if approved else ''}{' pinned time' if pinned else ''}"
        proc = run(
            label,
            self.argv,
            env_extra=pinned_build_time(self.ctx) if pinned else None,
            approved_only=self.directory if approved else None,
        )
        content = self.path.read_bytes() if proc.ok and self.path.is_file() else None
        return _Compiled(proc, content)

    def dependence(self, run: StepRun) -> tuple[Outcome, str] | None:
        linked = self.linked
        assert linked is not None
        beside, alone = linked, self._compiled(run, approved=True)
        if alone.content != beside.content:
            beside, alone = self._compiled(run, pinned=True), self._compiled(run, approved=True, pinned=True)
        if linked.content is not None:
            self.path.write_bytes(linked.content)
        if beside.proc.timed_out or alone.proc.timed_out:
            return Outcome.TIMEOUT, f"compiling the driver {self.rel} without the editable files did not finish within the time left of {BUILD_BUDGET}"
        if self.headers is None:
            return Outcome.ERROR, f"clang left no list of the files the driver {self.rel} enters; no verdict is possible"
        entry = unapproved_entry(self.ctx, self.headers)
        if entry is None and alone.content is not None and alone.content == beside.content:
            return None
        how = entry or CHANGED_WITHOUT_EDITABLE_FILES
        return Outcome.ERROR, dependence_text(f"the object of the driver {self.rel}", how, alone.proc.stderr)


def driver_object(ctx: BackendContext, compiler: str, rel: str) -> DriverObject:
    directory = ctx.build_dir / OBJECTS_DIR / f"{len(ctx.driver_objects):02d}-{safe_name(rel)}"
    return ctx.driver_objects.setdefault(rel, DriverObject(ctx, compiler, rel, directory))
