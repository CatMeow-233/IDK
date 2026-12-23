from __future__ import annotations

import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.approved_view import CHANGED_WITHOUT_EDITABLE_FILES, dependence_text, unapproved_entry
from leanc.backends.cbmc.entered_files import HEADER_INCLUDE_FILE_FLAGS, read_include_list
from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.native_definitions import DriverSymbols
from leanc.backends.sanitizer.build import BUILD_BUDGET, driver_object_argv
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.foundation.text import safe_name
from leanc.toolchain.context import BackendContext

__all__ = ["DriverObject", "StepRun", "driver_object"]

StepRun = Callable[..., ProcResult]
OBJECTS_DIR = "drivers"
OBJECT_NAME = "driver.o"
HEADER_LIST_NAME = "headers.txt"
LIST_SYSTEM_HEADERS_FLAGS = ("-Xclang", "-sys-header-deps")
COMPILATION_DIR_FLAG = "-ffile-compilation-dir="
LINK_OPTIONS_MAY_BE_UNUSED = "-Wno-unused-command-line-argument"


@dataclass(frozen=True)
class _Compiled:
    proc: ProcResult
    content: bytes | None
    headers: list[str] | None


@dataclass
class DriverObject:
    ctx: BackendContext
    compiler: str
    rel: str
    directory: Path
    linked: _Compiled | None = None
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
        if self.linked is None or not self.linked.proc.ok:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.linked = self._compiled(run)
        return self.linked.proc

    def _compiled(self, run: StepRun, *, approved: bool = False, pinned: bool = False) -> _Compiled:
        self.path.unlink(missing_ok=True)
        self.header_list.unlink(missing_ok=True)
        label = f"driver object{' approved files only' if approved else ''}{' pinned time' if pinned else ''}"
        proc = run(
            label,
            self.argv,
            env_extra=pinned_build_time(self.ctx) if pinned else None,
            approved_only=self.directory if approved else None,
        )
        content = self.path.read_bytes() if proc.ok and self.path.is_file() else None
        return _Compiled(proc, content, read_include_list(self.header_list))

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
        if linked.headers is None:
            return Outcome.ERROR, f"clang left no list of the files the driver {self.rel} enters; no verdict is possible"
        entry = unapproved_entry(self.ctx, linked.headers)
        if entry is None and alone.content is not None and alone.content == beside.content:
            return None
        how = entry or CHANGED_WITHOUT_EDITABLE_FILES
        return Outcome.ERROR, dependence_text(f"the object of the driver {self.rel}", how, alone.proc.stderr)


def driver_object(ctx: BackendContext, compiler: str, rel: str) -> DriverObject:
    directory = ctx.build_dir / OBJECTS_DIR / f"{len(ctx.driver_objects):02d}-{safe_name(rel)}"
    return ctx.driver_objects.setdefault(rel, DriverObject(ctx, compiler, rel, directory))
