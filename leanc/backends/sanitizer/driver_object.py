from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from leanc.backends.approved_view import dependence_text, editable_file_among
from leanc.backends.cbmc.entered_files import HEADER_INCLUDE_FILE_FLAGS, read_include_list
from leanc.backends.cbmc.preprocess import pinned_build_time
from leanc.backends.sanitizer.build import BUILD_TOOL, driver_object_argv
from leanc.foundation.models import ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

__all__ = ["DriverObject"]

OBJECT_NAME = "driver.o"
HEADER_LIST_NAME = "headers.txt"
LIST_HEADERS_FLAG = "-H"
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
    stage: str
    invocations: list[ToolInvocation]
    linked: _Compiled = field(init=False)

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
            LIST_HEADERS_FLAG,
            *HEADER_INCLUDE_FILE_FLAGS,
            os.path.realpath(self.header_list),
        ]

    def build(self, limits: Limits) -> ProcResult:
        self.directory.mkdir(parents=True, exist_ok=True)
        self.linked = self._compiled(limits)
        return self.linked.proc

    def _compiled(self, limits: Limits, *, approved: bool = False, pinned: bool = False) -> _Compiled:
        self.path.unlink(missing_ok=True)
        self.header_list.unlink(missing_ok=True)
        clock = pinned_build_time(self.ctx) if pinned else None
        if approved:
            proc = self.ctx.run_approved(self.argv, limits=limits, env_extra=clock, written=self.directory)
        else:
            proc = self.ctx.run(self.argv, limits=limits, env_extra=clock)
        label = f"driver object{' approved files only' if approved else ''}{' pinned time' if pinned else ''}"
        self.invocations.append(proc.to_invocation(BUILD_TOOL, self.ctx.run_dir, self.ctx.log_name(self.stage, label)))
        content = self.path.read_bytes() if proc.ok and self.path.is_file() else None
        return _Compiled(proc, content, read_include_list(self.header_list))

    def dependence(self, limits: Limits) -> tuple[Outcome, str] | None:
        beside, alone = self.linked, self._compiled(limits, approved=True)
        if alone.content != beside.content:
            beside, alone = self._compiled(limits, pinned=True), self._compiled(limits, approved=True, pinned=True)
        if beside.proc.timed_out or alone.proc.timed_out:
            return Outcome.TIMEOUT, f"compiling the driver {self.rel} without the editable files timed out after {limits.timeout_s:g}s"
        entered = editable_file_among(self.ctx, self.linked.headers or ())
        if entered or self.linked.headers is None or alone.content is None or alone.content != beside.content:
            return Outcome.ERROR, dependence_text(f"the object of the driver {self.rel}", entered, alone.proc.stderr)
        return None
