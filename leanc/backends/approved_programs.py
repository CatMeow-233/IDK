from __future__ import annotations

import os
import re
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, fields, replace
from pathlib import Path

from leanc.backends.c_interface import TrustedFile, collect_approved_library_facts
from leanc.backends.cbmc.execution import ToolProblem, auxiliary_run_problem, cbmc_limits
from leanc.backends.cbmc.harness_definitions import harness_symbol_table
from leanc.backends.cbmc.shared_definitions import external_definitions
from leanc.backends.cbmc.symbol_table import SymbolTable
from leanc.backends.native_definitions import (
    READABLE_OBJECT_FORMATS,
    DriverSymbols,
    NativeProgram,
    driver_label,
    driver_symbols,
    driver_symbols_argv,
    native_drivers,
)
from leanc.backends.object_tools import NM_CANDIDATES, first_tool, object_format
from leanc.backends.sanitizer.build import driver_object_argv
from leanc.foundation.errors import WorkspaceError
from leanc.foundation.hashing import sha256_bytes
from leanc.foundation.models import ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.rules.c_symbols import library_reasons
from leanc.rules.editable_definitions import (
    CPP_NOT_COMPUTED,
    REVIEW_BUDGET_S,
    REVIEW_STEP_CAP_S,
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

__all__ = [
    "INDUCTIVE_HARNESS_NEVER_READ",
    "ReviewLimits",
    "approved_program_definitions",
    "editable_placeholder",
    "harness_label",
    "inductive_harness_label",
    "stripped_spec",
]

STAGE = "review"
THROWAWAY_PREFIX = "leanc-review-"
RUN_SUBDIR = "run"
MAX_TOOL_OUTPUT_BYTES = 16 * 1024 * 1024
OBJECT_DIR = "review"
OBJECT_SUFFIX = ".o"
MAX_LISTED_PROBLEMS = 3
PLACEHOLDER_MARKER = "leanc-spec-review-editable-file"
HARNESS_GATE = "cbmc"
INDUCTIVE_HARNESS_GATE = "inductive"
NATIVE_PROGRAM_GATES = {NativeProgram.TEST_DRIVER: "sanitizer", NativeProgram.LEAN_VECTOR_DRIVER: "lean"}
NO_CBMC = "cbmc not found"
NO_CLANG = "clang not found"
NO_NM = "nm / llvm-nm not found"
UNREADABLE_LISTING = "nm printed lines Lean C cannot read"
SNAPSHOT_FAILED = "the approved files could not be copied for reading"
PLACEHOLDER_FAILED = "the placeholders for the editable files could not be written"
CLASSIFIER_FAILED = "the library names could not be collected, so no name can be classified"
BUDGET_USED = "the review's time budget of {budget:g} s was used up before this was read"
LIBRARY_BUDGET_USED = "the review's time budget of {budget:g} s was used up before the library names were collected"
INDUCTIVE_HARNESS_NEVER_READ = (
    "the review never reads the inductive harness; read its text for the names it takes from the editable code"
)
EDITABLE_CONSEQUENCE = "what it takes from that file is editable code, so its names cannot be listed"
ANNOUNCEMENT = "Reading the approved programs (compile and inspect only, nothing is run); this takes at most {budget:g} s."


@dataclass(frozen=True)
class ReviewLimits:
    step_s: float = REVIEW_STEP_CAP_S
    total_s: float = REVIEW_BUDGET_S
    clock: Callable[[], float] = time.monotonic


@dataclass(frozen=True)
class _Program:
    label: str
    tool: ProgramTool
    rel: str
    gates: tuple[str, ...]
    never_read: str | None = None


def harness_label(rel: str) -> str:
    return f"the verification harness {rel}"


def inductive_harness_label(rel: str) -> str:
    return f"the inductive harness {rel}"


def editable_placeholder(rel: str) -> str:
    return f'#error {PLACEHOLDER_MARKER} {rel}\n.error "{PLACEHOLDER_MARKER} {rel}"\n'


def _included_editable(output: str, editable: Iterable[str]) -> list[str]:
    if PLACEHOLDER_MARKER not in output:
        return []
    return [rel for rel in editable if re.search(rf"{PLACEHOLDER_MARKER} {re.escape(rel)}[ \t]*$", output, re.MULTILINE)]


def _includes_editable(rel: str) -> str:
    return f"includes the editable file {rel}: {EDITABLE_CONSEQUENCE}"


def _never_read_inductive_harness(rel: str) -> _Program:
    return _Program(
        inductive_harness_label(rel),
        ProgramTool.NEVER_READ,
        rel,
        (INDUCTIVE_HARNESS_GATE,),
        INDUCTIVE_HARNESS_NEVER_READ,
    )


def _programs(spec: Spec) -> list[_Program]:
    programs = []
    if spec.verification is not None and spec.verification.harness:
        harness = spec.verification.harness
        programs.append(_Program(harness_label(harness), ProgramTool.CBMC, harness, (HARNESS_GATE,)))
    if spec.inductive is not None:
        programs.append(_never_read_inductive_harness(spec.inductive.harness))
    for rel, kinds in native_drivers(spec).items():
        gates = tuple(NATIVE_PROGRAM_GATES[kind] for kind in kinds)
        programs.append(_Program(driver_label(rel, kinds), ProgramTool.NATIVE, rel, gates))
    return programs


def stripped_spec(spec: Spec) -> Spec:
    update: dict = {"sources": spec.sources.model_copy(update={"editable": []})}
    if spec.lean is not None:
        update["lean"] = spec.lean.model_copy(update={"proofs": []})
    return spec.model_copy(update=update)


def _write_placeholders(spec: Spec, snapshot: Path) -> None:
    for rel in spec.editable_paths():
        path = snapshot / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(editable_placeholder(rel), encoding="utf-8")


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


def _defined_outside_the_harness_file(table: SymbolTable, harness: str, snapshot: Path) -> frozenset[str]:
    own = os.path.normpath(harness)
    return frozenset(
        name
        for name, symbol in external_definitions(table).items()
        if os.path.normpath(_where(str(symbol.file), None, snapshot)) != own
    )


def _declared_at(table: SymbolTable, snapshot: Path) -> dict[str, str]:
    return {
        name: _where(str(symbol.file), symbol.line, snapshot)
        for name, symbol in table.items()
        if symbol.is_global_name and symbol.real_file
    }


@dataclass
class _ReviewContext(BackendContext):
    deadline: float = 0.0
    budget_s: float = 0.0
    clock: Callable[[], float] = time.monotonic
    editable: tuple[str, ...] = ()
    included: list[str] = field(default_factory=list)
    budget_hit: bool = False

    def remaining(self) -> float:
        return self.deadline - self.clock()

    def budget_used(self) -> str:
        return BUDGET_USED.format(budget=self.budget_s)

    def library_budget_used(self) -> str:
        return LIBRARY_BUDGET_USED.format(budget=self.budget_s)

    def run(self, argv: list[str], *, limits: Limits, **options) -> ProcResult:
        remaining = self.remaining()
        if remaining <= 0:
            self.budget_hit = True
            cwd = str(options.get("cwd") or self.snapshot_dir)
            return ProcResult(list(argv), cwd, None, None, False, False, 0.0, "", "", error=self.budget_used())
        clamped = min(limits.timeout_s, remaining)
        proc = super().run(argv, limits=replace(limits, timeout_s=clamped), **options)
        if proc.timed_out and clamped < limits.timeout_s:
            self.budget_hit = True
        for output in (proc.stderr, proc.stdout):
            self.included.extend(_included_editable(output, self.editable))
        return proc


def _review_context(ctx: BackendContext, editable: list[str], review: ReviewLimits, started: float) -> _ReviewContext:
    shared = {f.name: getattr(ctx, f.name) for f in fields(BackendContext)}
    budget = ctx.timeout(review.total_s)
    return _ReviewContext(
        **shared, deadline=started + budget, budget_s=budget, clock=review.clock, editable=tuple(editable)
    )


class _Reader:
    def __init__(self, ctx: _ReviewContext, review: ReviewLimits) -> None:
        self.ctx = ctx
        self.limits = Limits(timeout_s=ctx.timeout(review.step_s), max_output_bytes=MAX_TOOL_OUTPUT_BYTES)
        self.invocations: list[ToolInvocation] = []
        self.declared_at: dict[str, str] = {}

    def start_step(self) -> int:
        self.ctx.budget_hit = False
        return len(self.ctx.included)

    def included_since(self, first_included: int) -> str | None:
        included = self.ctx.included[first_included:]
        return included[0] if included else None

    def failure(self, reason: str, first_included: int) -> str:
        included = self.included_since(first_included)
        if included is not None:
            return _includes_editable(included)
        return self.ctx.budget_used() if self.ctx.budget_hit else reason

    def read(self, program: _Program) -> ProgramReading:
        if program.never_read is not None:
            return ProgramReading(program.label, program.tool, None, program.never_read)
        if self.ctx.remaining() <= 0:
            return ProgramReading(program.label, program.tool, None, self.ctx.budget_used())
        if not (self.ctx.snapshot_dir / program.rel).is_file():
            return ProgramReading(program.label, program.tool, None, f"{program.rel} is missing")
        first_included = self.start_step()
        found = self.harness(program) if program.tool is ProgramTool.CBMC else self.driver(program)
        if isinstance(found, str):
            return ProgramReading(program.label, program.tool, None, self.failure(found, first_included))
        return ProgramReading(program.label, program.tool, found.needed, replaceable=found.replaceable)

    def harness(self, program: _Program) -> DriverSymbols | str:
        if not self.ctx.tools.cbmc:
            return NO_CBMC
        limits = replace(cbmc_limits(self.ctx), timeout_s=self.limits.timeout_s, busy_until=None)
        table = harness_symbol_table(self.ctx, limits, self.invocations)
        if isinstance(table, ToolProblem):
            return _problem_text(table)
        self.declared_at = _declared_at(table, self.ctx.snapshot_dir)
        shared = _defined_outside_the_harness_file(table, program.rel, self.ctx.snapshot_dir)
        return DriverSymbols(needed=_harness_needs(table), replaceable=shared)

    def run(self, what: str, argv: list[str]) -> str | ToolProblem:
        proc = self.ctx.run(argv, limits=self.limits, cwd=self.ctx.snapshot_dir)
        self.invocations.append(proc.to_invocation(argv[0]))
        problem = auxiliary_run_problem(what, proc, self.limits)
        return proc.stdout if problem is None else problem

    def driver(self, program: _Program) -> DriverSymbols | str:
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
        symbols = driver_symbols(listing, fmt)
        return UNREADABLE_LISTING if symbols is None else symbols

    def library(self, programs: list[_Program], readings: list[ProgramReading]) -> Mapping[str, str] | str:
        if self.ctx.remaining() <= 0:
            return f"{CLASSIFIER_FAILED}: {self.ctx.library_budget_used()}"
        first_included = self.start_step()
        read_files = frozenset(program.rel for program, reading in zip(programs, readings) if reading.read)
        collection = collect_approved_library_facts(
            self.ctx, self.ctx.tools.clang, self.limits, STAGE, read_files, definable_needed_names(readings)
        )
        if not collection.facts_complete:
            included = self.included_since(first_included)
            if included is not None:
                return f"{CLASSIFIER_FAILED}: an approved program {_includes_editable(included)}"
            if self.ctx.budget_hit:
                return f"{CLASSIFIER_FAILED}: {self.ctx.library_budget_used()}"
            problems = [*collection.timeouts, *collection.problems][:MAX_LISTED_PROBLEMS]
            return f"{CLASSIFIER_FAILED}: {'; '.join(problems) or 'incomplete facts'}"
        return library_reasons(
            {},
            collection.trusted.get(TrustedFile.HARNESS, frozenset()),
            collection.trusted.get(TrustedFile.DRIVER, frozenset()),
            frozenset(),
            collection.gnu_builtins or frozenset(),
        )


def _gate_note(program: _Program, reading: ProgramReading, gates: list[str]) -> ProgramReading:
    if reading.read or set(program.gates) & set(gates):
        return reading
    unused = f"no gate in spec.gates uses it (it is read for the {', '.join(program.gates)} gate)"
    return replace(reading, reason=f"{reading.reason}; {unused}")


def _classified(
    spec: Spec, programs: list[_Program], readings: list[ProgramReading], library: Mapping[str, str], declared_at: Mapping[str, str]
) -> EditableDefinitions:
    noted = [_gate_note(program, reading, spec.gates) for program, reading in zip(programs, readings)]
    return classified_definitions(spec.target.function, noted, library, declared_at)


def _unread_all(spec: Spec, reason: str) -> EditableDefinitions:
    programs = _programs(spec)
    placeholders = [ProgramReading(p.label, p.tool, None, p.never_read) for p in programs]
    return _classified(spec, programs, unread(placeholders, reason), {}, {})


def _read_all(
    spec: Spec,
    root: Path,
    shown_hashes: Mapping[str, str],
    options: VerifyOptions,
    run_dir: Path,
    review: ReviewLimits,
    announce: Callable[[str], None] | None,
) -> EditableDefinitions:
    started = review.clock()
    programs = _programs(spec)
    approved_only = stripped_spec(spec)
    try:
        ctx = make_context(approved_only, root, run_dir, options, copied=approved_only.protected_paths())
    except (WorkspaceError, OSError) as exc:
        return _unread_all(spec, f"{SNAPSHOT_FAILED} ({exc})")
    try:
        _write_placeholders(spec, ctx.snapshot_dir)
    except OSError as exc:
        return _unread_all(spec, f"{PLACEHOLDER_FAILED} ({exc})")
    changed = _changed_file(ctx.snapshot_dir, shown_hashes)
    if changed is not None:
        return _unread_all(spec, f"{changed} changed while it was read, or is also an editable path; run again")
    reviewing = _review_context(ctx, spec.editable_paths(), review, started)
    if announce is not None:
        announce(ANNOUNCEMENT.format(budget=ctx.timeout(review.total_s)))
    reader = _Reader(reviewing, review)
    readings = [reader.read(program) for program in programs]
    if not any(reading.read for reading in readings):
        return _classified(spec, programs, readings, {}, reader.declared_at)
    library = reader.library(programs, readings)
    if isinstance(library, str):
        return _classified(spec, programs, unread(readings, library), {}, reader.declared_at)
    return _classified(spec, programs, readings, library, reader.declared_at)


def approved_program_definitions(
    spec: Spec,
    root: Path,
    shown_hashes: Mapping[str, str],
    options: VerifyOptions,
    review: ReviewLimits = ReviewLimits(),
    announce: Callable[[str], None] | None = None,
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
        return _read_all(spec, root, shown_hashes, options, Path(directory) / RUN_SUBDIR, review, announce)
