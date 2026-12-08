from __future__ import annotations

import os
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.c_interface import TrustedFile, collect_approved_library_facts
from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem, cbmc_limits
from leanc.backends.cbmc.harness_definitions import harness_symbol_table
from leanc.backends.cbmc.symbol_table import SymbolTable
from leanc.backends.native_definitions import (
    READABLE_OBJECT_FORMATS,
    NativeProgram,
    driver_label,
    driver_object_argv,
    driver_symbols_argv,
    native_drivers,
    undefined_external_names,
)
from leanc.backends.object_tools import NM_CANDIDATES, first_tool, object_format
from leanc.foundation.errors import WorkspaceError
from leanc.foundation.hashing import sha256_bytes
from leanc.foundation.models import ToolInvocation
from leanc.foundation.runner import Limits
from leanc.rules.c_symbols import library_reasons
from leanc.rules.editable_definitions import (
    CPP_NOT_COMPUTED,
    EditableDefinitions,
    ProgramReading,
    ProgramTool,
    classified_definitions,
    definable_needed_names,
    not_computed_definitions,
    unread,
)
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context
from leanc.toolchain.tools import find_tool

__all__ = ["approved_program_definitions", "harness_label"]

STAGE = "review"
THROWAWAY_PREFIX = "leanc-review-"
RUN_SUBDIR = "run"
TOOL_TIMEOUT_S = 60
MAX_TOOL_OUTPUT_BYTES = 16 * 1024 * 1024
OBJECT_DIR = "review"
OBJECT_SUFFIX = ".o"
MAX_LISTED_PROBLEMS = 3
NO_CBMC = "cbmc not found"
NO_CLANG = "clang not found"
NO_NM = "nm / llvm-nm not found"
UNREADABLE_LISTING = "nm printed lines Lean C cannot read"
SNAPSHOT_FAILED = "the approved files could not be copied for reading"
CLASSIFIER_FAILED = "the library names could not be collected, so no name can be classified"


@dataclass(frozen=True)
class _Program:
    label: str
    tool: ProgramTool
    rel: str


def harness_label(rel: str) -> str:
    return f"the verification harness {rel}"


def _programs(spec: Spec) -> list[_Program]:
    programs = []
    if spec.verification is not None and spec.verification.harness:
        programs.append(_Program(harness_label(spec.verification.harness), ProgramTool.CBMC, spec.verification.harness))
    for rel, kinds in native_drivers(spec).items():
        programs.append(_Program(driver_label(rel, kinds), ProgramTool.NATIVE, rel))
    return programs


def _approved_only(spec: Spec) -> Spec:
    return spec.model_copy(update={"sources": spec.sources.model_copy(update={"editable": []})})


def _remove_editable(spec: Spec, snapshot: Path) -> None:
    for rel in spec.editable_paths():
        (snapshot / rel).unlink(missing_ok=True)


def _changed_file(snapshot: Path, shown_hashes: Mapping[str, str]) -> str | None:
    for rel, digest in shown_hashes.items():
        path = snapshot / rel
        if not path.is_file() or sha256_bytes(path.read_bytes()) != digest:
            return rel
    return None


def _problem_text(problem: ToolProblem) -> str:
    return f"{problem.outcome.value}: {problem.summary}"


def _harness_needs(table: SymbolTable) -> frozenset[str]:
    referenced = frozenset().union(*(symbol.value_symbols for symbol in table.values() if symbol.defines))
    needed = set()
    for name in referenced:
        symbol = table.get(name)
        if symbol is None:
            needed.add(name)
        elif symbol.is_global_name and not symbol.file_local and not symbol.is_type and not symbol.defines:
            needed.add(name)
    return frozenset(needed)


def _where(file: str, line: str | None, snapshot: Path) -> str:
    root = os.path.realpath(snapshot)
    if os.path.isabs(file) and file.startswith(root + os.sep):
        file = os.path.relpath(file, root)
    return f"{file}:{line}" if line else file


def _declared_at(table: SymbolTable, snapshot: Path) -> dict[str, str]:
    return {
        name: _where(str(symbol.file), symbol.line, snapshot)
        for name, symbol in table.items()
        if symbol.is_global_name and symbol.real_file
    }


class _Reader:
    def __init__(self, ctx: BackendContext) -> None:
        self.ctx = ctx
        self.limits = Limits(timeout_s=ctx.timeout(TOOL_TIMEOUT_S), max_output_bytes=MAX_TOOL_OUTPUT_BYTES)
        self.invocations: list[ToolInvocation] = []
        self.declared_at: dict[str, str] = {}

    def read(self, program: _Program) -> ProgramReading:
        if not (self.ctx.snapshot_dir / program.rel).is_file():
            return ProgramReading(program.label, program.tool, None, f"{program.rel} is missing")
        if program.tool is ProgramTool.CBMC:
            needed = self.harness()
        else:
            needed = self.driver(program)
        if isinstance(needed, str):
            return ProgramReading(program.label, program.tool, None, needed)
        return ProgramReading(program.label, program.tool, needed)

    def harness(self) -> frozenset[str] | str:
        if not self.ctx.tools.cbmc:
            return NO_CBMC
        table = harness_symbol_table(self.ctx, cbmc_limits(self.ctx), self.invocations)
        if isinstance(table, ToolProblem):
            return _problem_text(table)
        self.declared_at = _declared_at(table, self.ctx.snapshot_dir)
        return _harness_needs(table)

    def run(self, what: str, argv: list[str]) -> str | ToolProblem:
        proc = self.ctx.run(argv, limits=self.limits, cwd=self.ctx.snapshot_dir)
        self.invocations.append(proc.to_invocation(argv[0]))
        problem = auxiliary_run_problem(what, proc, self.limits)
        return proc.stdout if problem is None else problem

    def driver(self, program: _Program) -> frozenset[str] | str:
        compiler = self.ctx.tools.clang
        if not compiler:
            return NO_CLANG
        nm = first_tool(NM_CANDIDATES, find_tool)
        if nm is None:
            return NO_NM
        output = self.ctx.build_dir / OBJECT_DIR / f"{program.rel.replace('/', '__')}{OBJECT_SUFFIX}"
        output.parent.mkdir(parents=True, exist_ok=True)
        compiled = self.run(f"clang -c of {program.rel}", driver_object_argv(compiler, self.ctx, program.rel, output))
        if isinstance(compiled, ToolProblem):
            return _problem_text(compiled)
        fmt = object_format(str(output))
        if fmt not in READABLE_OBJECT_FORMATS:
            return f"clang -c of {program.rel} wrote {fmt}, not a machine-code object file"
        listing = self.run(f"nm of {program.rel}", driver_symbols_argv(nm, output, fmt))
        if isinstance(listing, ToolProblem):
            return _problem_text(listing)
        needed = undefined_external_names(listing, fmt)
        return UNREADABLE_LISTING if needed is None else needed

    def library(self, readings: list[ProgramReading]) -> Mapping[str, str] | str:
        collection = collect_approved_library_facts(
            self.ctx, self.ctx.tools.clang, self.limits, STAGE, self.ctx.snapshot_dir, definable_needed_names(readings)
        )
        if not collection.facts_complete:
            problems = [*collection.timeouts, *collection.problems][:MAX_LISTED_PROBLEMS]
            return f"{CLASSIFIER_FAILED}: {'; '.join(problems) or 'incomplete facts'}"
        return library_reasons(
            {},
            collection.trusted.get(TrustedFile.HARNESS, frozenset()),
            collection.trusted.get(TrustedFile.DRIVER, frozenset()),
            frozenset(),
            collection.gnu_builtins or frozenset(),
        )


def _unread_all(spec: Spec, reason: str) -> EditableDefinitions:
    placeholders = [ProgramReading(p.label, p.tool, None) for p in _programs(spec)]
    return classified_definitions(spec.target.function, unread(placeholders, reason), {}, {})


def _read_all(spec: Spec, root: Path, shown_hashes: Mapping[str, str], options: VerifyOptions, run_dir: Path) -> EditableDefinitions:
    target = spec.target.function
    programs = _programs(spec)
    try:
        ctx = make_context(_approved_only(spec), root, run_dir, options)
    except (WorkspaceError, OSError) as exc:
        return _unread_all(spec, f"{SNAPSHOT_FAILED} ({exc})")
    _remove_editable(spec, ctx.snapshot_dir)
    changed = _changed_file(ctx.snapshot_dir, shown_hashes)
    if changed is not None:
        return _unread_all(spec, f"{changed} changed while it was read; run again")
    reader = _Reader(ctx)
    readings = [reader.read(program) for program in programs]
    if not any(reading.read for reading in readings):
        return classified_definitions(target, readings, {}, reader.declared_at)
    library = reader.library(readings)
    if isinstance(library, str):
        return classified_definitions(target, unread(readings, library), {}, reader.declared_at)
    return classified_definitions(target, readings, library, reader.declared_at)


def approved_program_definitions(
    spec: Spec, root: Path, shown_hashes: Mapping[str, str], options: VerifyOptions
) -> EditableDefinitions:
    if spec.language.is_cpp:
        return not_computed_definitions(spec.target.function, CPP_NOT_COMPUTED)
    if not _programs(spec):
        return classified_definitions(spec.target.function, [], {}, {})
    try:
        throwaway = tempfile.TemporaryDirectory(prefix=THROWAWAY_PREFIX)
    except OSError as exc:
        return _unread_all(spec, f"{SNAPSHOT_FAILED} ({exc})")
    with throwaway as directory:
        return _read_all(spec, root, shown_hashes, options, Path(directory) / RUN_SUBDIR)
