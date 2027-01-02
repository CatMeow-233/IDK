from __future__ import annotations

import json
import os
import posixpath
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import reduce
from operator import or_
from pathlib import Path
from typing import Any

from leanc.backends.approved_view import dependence_diagnostic, text_dependence
from leanc.backends.cbmc.argv import APPROVED_BOUNDS, MODES_WITH_THE_TEXT_SCANS, VACUITY_MODES, Mode
from leanc.backends.cbmc.evaluation_order import OpenOrder, open_order
from leanc.backends.cbmc.execution import STAGE, TOOL, ToolProblem, auxiliary_run_problem, snapshot_cwd
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.insertions import PointerChecks, WholeProgram
from leanc.backends.cbmc.library_models import (
    array_check_model, for_the_probes, hidden_place_model, known_object_model, pointer_parts_model, with_noted_stores,
)
from leanc.backends.cbmc.listed_blocks import without_hidden_zeros
from leanc.backends.cbmc.operand_conversions import ReadUnit, array_length_problem, operands_converted, with_arrays_handed_over
from leanc.backends.cbmc.preprocess import (
    CBMC_BANNER_PREFIX, CPROVER_PRAGMA_IN_TEXT, cprover_pragma_origins, output_problem, pinned_build_time,
    prefixed_literal_problem, preprocess_argv, without_banner,
)
from leanc.backends.cbmc.shell_text import SHELL_TEXT_RULE_ID, shell_text_problem
from leanc.backends.cbmc.silent_words import silent_word_problem
from leanc.backends.cbmc.symbol_table import CPROVER_DECLARATION_RULE, SymbolTable, cprover_declarations
from leanc.backends.cbmc.text_agreement import (
    CLANG_TOOL, Agreement, ClangRun, ClangView, ComparedUnit, TextProblem, clang_text, project_text_agreement, uncompared_text,
)
from leanc.backends.cbmc.vacuity_divergence import (
    DIVERGENCE_RULE, DIVERGENCE_RULE_ID, Divergence, ReachSite, normalised_vacuity_text, reach_sites, vacuity_divergence,
)
from leanc.backends.clang import preprocess_argv as clang_preprocess_argv
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.array_lengths import Lengths, lengths_by_name, uses_of_unknown_objects
from leanc.rules.clang_nodes import Unit as SyntaxTree
from leanc.rules.clang_tree import Wrap
from leanc.rules.named_arrays import has_array_checks
from leanc.rules.pointer_parts import WatchedCode
from leanc.rules.pointer_stores import LostStore
from leanc.rules.preprocessor import has_linemarker_for
from leanc.rules.writable_literals import literal_test
from leanc.toolchain.context import BackendContext

__all__ = [
    "BUILD_SUBDIR",
    "CPROVER_PRAGMA_RULE_ID",
    "PREPROCESSED_SUFFIX",
    "VERIFY_DIR",
    "ProgramInputs",
    "approved_harness_problem",
    "checked_program",
    "checked_unit_path",
    "converted_unit_path",
    "cprover_declaration_problem",
    "linked_in_order",
    "prepare_inputs",
    "preprocessed_harness",
    "record_program",
    "texts_that_note_sizes",
    "with_address_reads",
    "with_exact_stores",
    "with_library_models",
    "with_looks_in_the_harness",
    "with_pointer_checks",
    "with_watched_pointers",
]

BUILD_SUBDIR = "cbmc"
PREPROCESSED_SUFFIX = ".i"
WITH_DEFINE = " with LEANC_VACUITY_CHECK"
VERIFY_DIR = "verify"
VACUITY_DIR = "vacuity"
CONVERTED_SUFFIX = "_converted"
POINTERS_SUFFIX, STORES_SUFFIX, ARRAYS_SUFFIX, NUMBERED_SUFFIX = "_pointers", "_stores", "_arrays", "_numbered"
OPERANDS_DIR, ADDRESS_READS_DIR = "operands", "address_reads"
WHOLE_PROGRAM_FILE = "whole_program.json"
PARENT_DIR = ".."
EDITABLE_ROLE = "editable source"
HARNESS_ROLE = "harness"
CPROVER_DECLARATION_RULE_ID = "cprover-declaration"
MAX_LISTED_DECLARATIONS = 5
APPROVED_LOG = "preprocess approved files only"
CPROVER_PRAGMA_RULE_ID = "cprover-pragma"
MAX_LISTED_PRAGMAS = 3
INCLUDE_LIST_DIR = "includes"
IR_INPUT_DIR = "project_text"
LIBRARY_UNIT, LITERAL_TEST_UNIT, KNOWN_OBJECT_UNIT = "+library_models.i", "+literal_test.i", "+known_object.i"
OF_THE_PROBES_SUFFIX, KNOWN_ZEROS_DIR = "_of_the_probes", "known_zeros"
LIBRARY_THAT_NOTES_SIZES_UNIT = "+library_models_that_note_sizes.i"
HIDDEN_PLACE_UNIT = "+hidden_place.i"
ARRAY_CHECKS_UNIT = "+array_checks.i"
WATCHED_DIR, POINTER_PARTS_UNIT = "watched", "+pointer_parts.i"
NATIVE_PATHS_DIR, NATIVE_RUNS_UNIT = "native_paths", "+native_runs.i"
CLANG_NOT_FOUND = "clang is not available to compare the program text it compiles with the text CBMC checks"


@dataclass(frozen=True)
class ProgramInputs:
    as_preprocessed: tuple[str, ...]
    verify: tuple[str, ...]
    vacuity: tuple[str, ...]
    sites: tuple[ReachSite, ...]
    editable: tuple[tuple[str, str], ...] = ()
    project_text: tuple[tuple[str, Agreement | TextProblem], ...] = ()
    clang_views: tuple[ClangView, ...] = ()
    unconverted: ToolProblem | None = None
    trees: tuple[SyntaxTree, ...] | None = None
    order: OpenOrder | None = None
    library: tuple[str, ...] = ()
    read_by_the_probes: Mapping[str, str] = field(default_factory=dict)
    with_known_zeros: Mapping[str, str] = field(default_factory=dict)
    zeros_are_known: bool | None = None
    smaller_bounds: Mapping[str, int] = field(default_factory=lambda: APPROVED_BOUNDS)
    read: tuple[tuple[_Unit, ReadUnit], ...] = ()
    program: WholeProgram = WholeProgram()

    @property
    def declaring_units(self) -> tuple[str, ...]:
        return self.vacuity or self.verify

    @property
    def need_every_check(self) -> bool:
        return self.unconverted is not None or bool(self.program.objects_that_change_unseen)

    def for_mode(self, mode: Mode) -> tuple[str, ...]:
        models = self.with_known_zeros if self.zeros_are_known else {}
        library = tuple(models.get(path, path) for path in self.library)
        if mode in MODES_WITH_THE_TEXT_SCANS:
            return self.verify + library
        library = tuple(self.read_by_the_probes.get(path, path) for path in library)
        if mode not in VACUITY_MODES:
            return self.verify + library
        if not self.vacuity:
            raise ValueError("the vacuity run was not prepared: no vacuity translation units")
        return self.vacuity + library


@dataclass(frozen=True)
class _Unit:
    role: str
    source: str
    target: str
    verify: str
    vacuity: str | None
    clang_view: str | None = None


def _what(source: str, vacuity: bool) -> str:
    return f"cbmc --preprocess of {source}{WITH_DEFINE if vacuity else ''}"


def _cprover_pragma_problem(source: str, what: str, text: str) -> ToolProblem | None:
    found = cprover_pragma_origins(text)
    if not found:
        return None
    locations = [Location(file=source) if origin is None else Location(file=origin.file, line=origin.line) for origin in found]
    shown = ", ".join(location.short() for location in locations[:MAX_LISTED_PRAGMAS])
    more = f" (+{len(locations) - MAX_LISTED_PRAGMAS} more)" if len(locations) > MAX_LISTED_PRAGMAS else ""
    summary = f"{what} {CPROVER_PRAGMA_IN_TEXT} ({shown}{more})"
    return ToolProblem(
        Outcome.ERROR,
        summary,
        [Diagnostic(tool=TOOL, rule_id=CPROVER_PRAGMA_RULE_ID, severity="error", message=summary, location=location) for location in locations],
    )


def _shell_text_tool_problem(summary: str) -> ToolProblem:
    return ToolProblem(Outcome.ERROR, summary, [Diagnostic(tool=TOOL, rule_id=SHELL_TEXT_RULE_ID, severity="error", message=summary)])


def _preprocess_options(ctx: BackendContext, limits: Limits) -> dict[str, Any]:
    return {"limits": limits, "cwd": snapshot_cwd(ctx), "env_extra": pinned_build_time(ctx)}


def _start_preprocessing(ctx: BackendContext, limits: Limits, sources: list[str], modes: tuple[bool, ...]) -> None:
    for argv in [preprocess_argv(ctx, source, vacuity=vacuity) for source in sources for vacuity in modes]:
        if shell_text_problem(argv) is None:
            ctx.ahead(argv, **_preprocess_options(ctx, limits))


def _preprocessed(
    ctx: BackendContext, limits: Limits, source: str, vacuity: bool, invocations: list[ToolInvocation]
) -> str | ToolProblem:
    what = _what(source, vacuity)
    argv = preprocess_argv(ctx, source, vacuity=vacuity)
    shell_text = shell_text_problem(argv)
    if shell_text is not None:
        return _shell_text_tool_problem(f"{what} {shell_text}")
    proc = ctx.run(argv, **_preprocess_options(ctx, limits))
    log_name = ctx.log_name(STAGE, f"preprocess{WITH_DEFINE if vacuity else ''} {source}")
    invocations.append(proc.to_invocation(TOOL, ctx.run_dir, log_name))
    problem = auxiliary_run_problem(what, proc, limits)
    if problem is not None:
        return problem
    rejected = output_problem(proc.stdout, proc.stderr)
    if rejected is not None:
        return ToolProblem(Outcome.ERROR, f"{what} {rejected}")
    text = without_banner(proc.stdout)
    if text is None:
        return ToolProblem(Outcome.ERROR, f"{what} did not start its output with a '{CBMC_BANNER_PREFIX}' line")
    if not has_linemarker_for(source, text):
        return ToolProblem(Outcome.ERROR, f"{what} printed no linemarker for {source} itself")
    prefixed = prefixed_literal_problem(source, text)
    if prefixed is not None:
        return ToolProblem(Outcome.ERROR, f"{what} {prefixed}")
    return _cprover_pragma_problem(source, what, text) or text


def _include_list_path(ctx: BackendContext, source: str) -> Path:
    return ctx.build_dir / BUILD_SUBDIR / INCLUDE_LIST_DIR / f"{posixpath.normpath(source).replace(posixpath.sep, '__')}.txt"


def _clang_run(ctx: BackendContext, limits: Limits, invocations: list[ToolInvocation]) -> ClangRun:
    def run(label: str, argv: list[str]) -> ProcResult:
        proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
        invocations.append(proc.to_invocation(CLANG_TOOL, ctx.run_dir, ctx.log_name(STAGE, label)))
        return proc

    return run


def _compared_unit(ctx: BackendContext, role: str, source: str, target: str, verify: str) -> ComparedUnit:
    view_argv = harness_view_argv if role == HARNESS_ROLE else clang_preprocess_argv
    ir_input = _build_root(ctx) / IR_INPUT_DIR / target
    return ComparedUnit(source, view_argv(str(ctx.tools.clang), ctx, source), verify, _include_list_path(ctx, source), ir_input)


def _clang_view(ctx: BackendContext, limits: Limits, unit: _Unit, run: ClangRun) -> ClangView:
    compared = _compared_unit(ctx, unit.role, unit.source, unit.target, unit.verify)
    return ClangView(compared, unit.clang_view or clang_text(ctx, limits, compared, run))


def _project_text(ctx: BackendContext, limits: Limits, view: ClangView, run: ClangRun) -> Agreement | TextProblem:
    compared = view.text if isinstance(view.text, ToolProblem) else project_text_agreement(ctx, limits, view.unit, view.text, run)
    return uncompared_text(view.unit.source, compared.summary) if isinstance(compared, ToolProblem) else compared


def _divergence_problem(role: str, source: str, divergence: Divergence) -> ToolProblem:
    location = Location(file=divergence.origin.file, line=divergence.origin.line) if divergence.origin else Location(file=source)
    summary = f"the {role} {source} {DIVERGENCE_RULE}: {divergence.describe()}"
    return ToolProblem(
        Outcome.ERROR,
        summary,
        [Diagnostic(tool=TOOL, rule_id=DIVERGENCE_RULE_ID, severity="error", message=summary, location=location)],
    )


def _scanned(
    ctx: BackendContext, limits: Limits, source: str, vacuity: bool, invocations: list[ToolInvocation]
) -> str | ToolProblem:
    text = _preprocessed(ctx, limits, source, vacuity, invocations)
    if isinstance(text, ToolProblem):
        return text
    return silent_word_problem(_what(source, vacuity), source, text) or text


def _target(source: str) -> str | None:
    stem = posixpath.splitext(posixpath.normpath(source))[0]
    if posixpath.isabs(stem) or stem == PARENT_DIR or stem.startswith(PARENT_DIR + posixpath.sep):
        return None
    return stem + PREPROCESSED_SUFFIX


def _build_root(ctx: BackendContext) -> Path:
    return Path(os.path.abspath(ctx.build_dir)) / BUILD_SUBDIR


def checked_unit_path(ctx: BackendContext, source: str) -> Path | None:
    target = _target(source)
    return None if target is None else _build_root(ctx) / VERIFY_DIR / target


def converted_unit_path(
    ctx: BackendContext, source: str, pointer_checks: PointerChecks = PointerChecks.NONE, *, every_array: bool = False
) -> Path | None:
    target, directory = _target(source), f"{pointer_checks.in_the_text.value}{ARRAYS_SUFFIX if every_array else ''}"
    return None if target is None else _build_root(ctx) / directory / target


def record_program(root: Path, units: Iterable[ReadUnit], order: OpenOrder | None = None) -> WholeProgram:
    program = reduce(or_, (unit.tells for unit in units), WholeProgram(order_checks=order.inserted if order else frozenset()))
    _write(root, WHOLE_PROGRAM_FILE, json.dumps({part: sorted(values) for part, values in vars(program).items()}))
    return program


def checked_program(ctx: BackendContext) -> WholeProgram:
    listed = _build_root(ctx) / WHOLE_PROGRAM_FILE
    told = json.loads(listed.read_text(encoding="utf-8")) if listed.is_file() else {}
    return WholeProgram(**{part: frozenset(values) for part, values in told.items()})


def _unit(
    ctx: BackendContext, limits: Limits, role: str, source: str, with_vacuity: bool, invocations: list[ToolInvocation]
) -> _Unit | ToolProblem:
    target = _target(source)
    if target is None:
        return ToolProblem(Outcome.ERROR, f"the {role} {source} is outside the project, so its preprocessed text has no place")
    verify = _scanned(ctx, limits, source, False, invocations)
    if isinstance(verify, ToolProblem):
        return verify
    clang_view = None
    if role == EDITABLE_ROLE:
        compared = _compared_unit(ctx, role, source, target, verify)
        clang_view = clang_text(ctx, limits, compared, _clang_run(ctx, limits, invocations))
        if isinstance(clang_view, ToolProblem):
            return clang_view
    if not with_vacuity:
        return _Unit(role, source, target, verify, None, clang_view)
    vacuity = _scanned(ctx, limits, source, True, invocations)
    if isinstance(vacuity, ToolProblem):
        return vacuity
    divergence = vacuity_divergence(verify, vacuity)
    if divergence is not None:
        return _divergence_problem(role, source, divergence)
    return _Unit(role, source, target, verify, vacuity, clang_view)


def _write(root: Path, target: str, text: str) -> str:
    path = root / target
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def _write_for_every_run(root: Path, target: str, text: str) -> dict[str, str]:
    path, shorter = _write(root, target, text), for_the_probes(text)
    stem, suffix = posixpath.splitext(target)
    return {path: path if shorter == text else _write(root, f"{stem}{OF_THE_PROBES_SUFFIX}{suffix}", shorter)}


def _collision(units: list[_Unit]) -> ToolProblem | None:
    seen: dict[str, str] = {}
    for unit in units:
        if unit.target in seen:
            return ToolProblem(
                Outcome.ERROR,
                f"{seen[unit.target]} and {unit.source} would share the preprocessed file {unit.target}; rename one",
            )
        seen[unit.target] = unit.source
    return None


def _operands_converted(
    ctx: BackendContext, limits: Limits, unit: _Unit, invocations: list[ToolInvocation], lengths: Lengths
) -> ReadUnit:
    def run(what: str, argv: list[str], run_limits: Limits) -> ProcResult:
        proc = ctx.run(argv, limits=run_limits, cwd=snapshot_cwd(ctx))
        invocations.append(proc.to_invocation(CLANG_TOOL))
        return proc

    whole = unit.verify if unit.vacuity is None else unit.vacuity
    directory = _build_root(ctx) / OPERANDS_DIR / unit.target
    return operands_converted(ctx, limits, unit.source, whole, directory, run, ctx.spec.effective_cbmc_checks(), lengths)


def _reads_a_length(listed: Collection[str], unit: SyntaxTree | None) -> bool:
    known = lengths_by_name(listed)
    return unit is not None and any(use["referencedDecl"]["name"] in known for _, use in uses_of_unknown_objects(unit.declarations, listed))


def _read(ctx: BackendContext, limits: Limits, units: Iterable[_Unit], invocations: list[ToolInvocation]) -> list[ReadUnit]:
    read = [(unit, _operands_converted(ctx, limits, unit, invocations, {})) for unit in units]
    listed = frozenset().union(*(once.tells.array_lengths for _, once in read))
    known = lengths_by_name(listed)
    return [_operands_converted(ctx, limits, unit, invocations, known) if _reads_a_length(listed, once.tree) else once for unit, once in read]


def _with_text(unit: _Unit, text: str) -> _Unit:
    if unit.vacuity is None:
        return replace(unit, verify=text)
    return replace(unit, verify=normalised_vacuity_text(text), vacuity=text)


def _inductive_texts(ctx: BackendContext, unit: ReadUnit) -> dict[PointerChecks, ReadUnit]:
    asked = {checks.in_the_text for checks in PointerChecks} if ctx.spec.inductive else {PointerChecks.NONE}
    texts = {checks: unit.with_pointer_checks(checks) for checks in PointerChecks if checks in asked}
    return {checks: read for checks, read in texts.items() if read is not None}


def _write_inductive_texts(ctx: BackendContext, units: Iterable[_Unit], read: Iterable[ReadUnit], program: WholeProgram, suffix: str = "") -> None:
    for unit, with_operands in zip(units, read):
        if isinstance(with_operands.checked, str):
            for checks, checked in _inductive_texts(ctx, with_operands).items():
                text = normalised_vacuity_text(checked.mandatory_checks_beside(program))
                _write(_build_root(ctx) / f"{checks.value}{suffix}", unit.target, text)


def _trees(converted: Iterable[ReadUnit]) -> tuple[SyntaxTree, ...] | None:
    trees = tuple(unit.tree for unit in converted)
    return None if None in trees else trees


def prepare_inputs(
    ctx: BackendContext, limits: Limits, invocations: list[ToolInvocation], *, with_vacuity: bool
) -> ProgramInputs | ToolProblem:
    if not ctx.tools.clang:
        return ToolProblem(Outcome.ERROR, CLANG_NOT_FOUND)
    sources = [*((EDITABLE_ROLE, rel) for rel in ctx.spec.sources.editable), (HARNESS_ROLE, ctx.spec.verification.harness)]
    _start_preprocessing(ctx, limits, [source for _, source in sources], (False, True) if with_vacuity else (False,))
    units: list[_Unit] = []
    for role, source in sources:
        unit = _unit(ctx, limits, role, source, with_vacuity, invocations)
        if isinstance(unit, ToolProblem):
            return unit
        units.append(unit)
    collision = _collision(units)
    if collision is not None:
        return collision
    root = _build_root(ctx)
    as_preprocessed = tuple(_write(root / VERIFY_DIR, unit.target, unit.verify) for unit in units)
    run = _clang_run(ctx, limits, invocations)
    views = tuple(_clang_view(ctx, limits, unit, run) for unit in units)
    project_text = tuple((view.unit.source, _project_text(ctx, limits, view, run)) for view in views)
    read_once = _read(ctx, limits, units, invocations)
    converted = with_arrays_handed_over(read_once)
    with_every_array = with_arrays_handed_over(read_once, by_any_harness=True) if ctx.spec.inductive else []
    trees = _trees(converted)
    order = open_order(trees) if trees else None
    if order is not None:
        converted, with_every_array = (
            [read.with_order_checks(order.checks_in(unit.source)) for unit, read in zip(units, texts)] for texts in (converted, with_every_array)
        )
    if any(isinstance(read.checked, ToolProblem) for read in converted):
        converted = [read.beside_a_refused_unit() for read in converted]
    program = record_program(root, converted, order)
    ctx.read_units = {
        (unit.source, every_array): replace(read, tree=None, following=None)
        for every_array, texts in ((False, converted), (True, with_every_array))
        for unit, read in zip(units, texts)
    }
    verify, vacuity, problems, arrays = [], [], [], {}
    _write_inductive_texts(ctx, units, converted, program)
    _write_inductive_texts(ctx, units, with_every_array, program, ARRAYS_SUFFIX)
    for unit, with_operands in zip(units, converted):
        text = with_operands.text_beside(program)
        if isinstance(text, ToolProblem):
            problems.append(text)
            read = unit
        else:
            read = _with_text(unit, text)
            if has_array_checks(text):
                arrays = _write_for_every_run(root, ARRAY_CHECKS_UNIT, array_check_model())
        suffix = "" if read == unit else CONVERTED_SUFFIX
        verify.append(_write(root / f"{VERIFY_DIR}{suffix}", unit.target, read.verify))
        if read.vacuity is not None:
            vacuity.append(_write(root / f"{VACUITY_DIR}{suffix}", unit.target, read.vacuity))
    of_the_lengths = array_length_problem(trees, program.array_lengths) if trees and not problems else None
    problems += [of_the_lengths] if of_the_lengths else []
    literals = [_write(root, LITERAL_TEST_UNIT, literal_test(program.literals))] if program.literals else []
    return ProgramInputs(
        as_preprocessed=as_preprocessed,
        verify=tuple(verify),
        vacuity=tuple(vacuity),
        sites=tuple(site for unit in units if unit.vacuity is not None for site in reach_sites(unit.vacuity)),
        editable=tuple((unit.source, path) for unit, path in zip(units, verify) if unit.role == EDITABLE_ROLE),
        project_text=project_text,
        clang_views=views,
        unconverted=next((problem for problem in problems if problem.outcome is Outcome.INCONCLUSIVE), problems[-1]) if problems else None,
        trees=trees,
        order=order,
        library=(*arrays, *literals),
        read_by_the_probes=arrays,
        read=tuple((unit, replace(read, following=None)) for unit, read in zip(units, converted)),
        program=program,
    )


def linked_in_order(ctx: BackendContext, inputs: ProgramInputs, order: Sequence[int]) -> ProgramInputs:
    def numbered(position: int, target: str) -> str:
        directory, name = posixpath.split(target)
        return posixpath.join(directory, f"{order.index(position):0{len(str(len(order)))}d}_{name}")

    read = tuple((replace(unit, target=numbered(at, unit.target)), as_read) for at, (unit, as_read) in enumerate(inputs.read))
    verify, vacuity = (
        tuple(
            _write(_build_root(ctx) / f"{directory}{NUMBERED_SUFFIX}", unit.target, Path(path).read_bytes().decode("utf-8"))
            for (unit, _), path in zip(read, paths)
        )
        for directory, paths in ((VERIFY_DIR, inputs.verify), (VACUITY_DIR, inputs.vacuity))
    )
    return replace(inputs, verify=verify, vacuity=vacuity, read=read)


def _written_again(ctx: BackendContext, inputs: ProgramInputs, reads: Iterable[ReadUnit], suffix: str, library: str) -> ProgramInputs:
    root, read = _build_root(ctx), tuple((unit, again) for (unit, _), again in zip(inputs.read, reads))
    units = [_with_text(unit, again.text_beside(inputs.program)) for unit, again in read]
    return replace(
        inputs,
        verify=tuple(_write(root / f"{VERIFY_DIR}{suffix}", unit.target, unit.verify) for unit in units),
        vacuity=tuple(_write(root / f"{VACUITY_DIR}{suffix}", unit.target, unit.vacuity) for unit in units if unit.vacuity is not None),
        library=(*inputs.library, library),
        zeros_are_known=None,
        read=read,
    )


def with_pointer_checks(ctx: BackendContext, inputs: ProgramInputs, checks: PointerChecks) -> ProgramInputs | None:
    checked = [read.with_pointer_checks(checks) for _, read in inputs.read]
    if inputs.unconverted is not None or None in checked:
        return None
    model = known_object_model(checks, inputs.program.literals)
    return _written_again(ctx, inputs, checked, POINTERS_SUFFIX, _write(_build_root(ctx), KNOWN_OBJECT_UNIT, model))


def with_exact_stores(ctx: BackendContext, inputs: ProgramInputs, lost: Collection[LostStore], records: Collection[str]) -> ProgramInputs:
    exact = [read.with_exact_stores(lost, records) for _, read in inputs.read]
    return _written_again(ctx, inputs, exact, STORES_SUFFIX, _write(_build_root(ctx), HIDDEN_PLACE_UNIT, hidden_place_model()))


def with_watched_pointers(ctx: BackendContext, inputs: ProgramInputs, codes: Iterable[WatchedCode]) -> ProgramInputs:
    root, models = _build_root(ctx) / WATCHED_DIR, inputs.for_mode("parts")[len(inputs.verify) :]
    read = tuple((unit, read.with_watched_pointers(code, inputs.program)) for (unit, read), code in zip(inputs.read, codes, strict=True))
    verify = tuple(_write(root, unit.target, watched.text_beside(inputs.program)) for unit, watched in read)
    noted = tuple(_write(root, posixpath.basename(path), with_noted_stores(Path(path).read_text(encoding="utf-8"))) for path in models)
    library = (*noted, _write(root, POINTER_PARTS_UNIT, pointer_parts_model()))
    return replace(inputs, verify=verify, library=library, read_by_the_probes={}, with_known_zeros={}, read=read)


def with_address_reads(ctx: BackendContext, inputs: ProgramInputs) -> tuple[str, ...]:
    texts = ((unit.target, normalised_vacuity_text(read.with_address_reads(inputs.program))) for unit, read in inputs.read)
    models = tuple(inputs.read_by_the_probes.get(path, path) for path in inputs.library)
    return (*(_write(_build_root(ctx) / ADDRESS_READS_DIR, target, text) for target, text in texts), *models)


def with_library_models(ctx: BackendContext, inputs: ProgramInputs, text: str) -> ProgramInputs:
    root = _build_root(ctx)
    models = _write_for_every_run(root, LIBRARY_UNIT, text)
    with_known_zeros = _write_for_every_run(root / KNOWN_ZEROS_DIR, LIBRARY_UNIT, without_hidden_zeros(text))
    return replace(
        inputs,
        library=(*(path for path in inputs.library if path not in models), *models),
        read_by_the_probes={**inputs.read_by_the_probes, **models, **with_known_zeros},
        with_known_zeros=dict(zip(models, with_known_zeros)),
        zeros_are_known=None,
    )


def with_looks_in_the_harness(
    ctx: BackendContext, inputs: ProgramInputs, looks: tuple[Wrap, ...], before: str, behind: str, native_runs: str
) -> tuple[str, ...]:
    root, last = _build_root(ctx) / NATIVE_PATHS_DIR, len(inputs.read) - 1
    unit, read = inputs.read[last]
    harness = _write(root, unit.target, before + read.with_looks(looks, inputs.program) + behind)
    texts = inputs.for_mode("vacuity")
    return (*texts[:last], harness, *texts[last + 1 :], _write(root, NATIVE_RUNS_UNIT, native_runs))


def texts_that_note_sizes(ctx: BackendContext, inputs: ProgramInputs, text: str) -> tuple[str, ...]:
    beside_the_models = (inputs.read_by_the_probes.get(path, path) for path in inputs.library if Path(path).name != LIBRARY_UNIT)
    return (*inputs.verify, *beside_the_models, _write(_build_root(ctx), LIBRARY_THAT_NOTES_SIZES_UNIT, for_the_probes(text)))


def preprocessed_harness(ctx: BackendContext, limits: Limits, invocations: list[ToolInvocation]) -> str | ToolProblem:
    if ctx.spec.verification is None:
        raise ValueError("the spec has no verification harness")
    unit = _unit(ctx, limits, HARNESS_ROLE, ctx.spec.verification.harness, False, invocations)
    if isinstance(unit, ToolProblem):
        return unit
    return _write(_build_root(ctx) / VERIFY_DIR, unit.target, unit.verify)


def approved_harness_problem(
    ctx: BackendContext, limits: Limits, inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> ToolProblem | None:
    harness = ctx.spec.verification.harness
    proc = ctx.run_approved(preprocess_argv(ctx, harness, vacuity=False), limits=limits, env_extra=pinned_build_time(ctx))
    invocations.append(proc.to_invocation(TOOL, ctx.run_dir, ctx.log_name(STAGE, f"{APPROVED_LOG} {harness}")))
    problem = auxiliary_run_problem(f"{_what(harness, False)} without the editable files", proc, limits)
    if problem is not None:
        return problem
    checked = Path(inputs.as_preprocessed[-1]).read_bytes().decode("utf-8")
    what = f"the text of the harness {harness}"
    dependence = text_dependence(ctx, what, checked, without_banner(proc.stdout), proc.stderr)
    if dependence is None:
        return None
    return ToolProblem(Outcome.ERROR, dependence, [dependence_diagnostic(TOOL, harness, dependence)], unit=harness)


def _declaration_problem(declared: list[str]) -> ToolProblem:
    shown = "; ".join(declared[:MAX_LISTED_DECLARATIONS])
    more = f" (+{len(declared) - MAX_LISTED_DECLARATIONS} more)" if len(declared) > MAX_LISTED_DECLARATIONS else ""
    summary = f"the verified program (harness, editable sources, included headers) {CPROVER_DECLARATION_RULE}: {shown}{more}; no verdict is possible"
    return ToolProblem(
        Outcome.ERROR,
        summary,
        [Diagnostic(tool=TOOL, rule_id=CPROVER_DECLARATION_RULE_ID, severity="error", message=item) for item in declared],
    )


def cprover_declaration_problem(tables: Iterable[SymbolTable]) -> ToolProblem | None:
    declared = sorted({item for table in tables for item in cprover_declarations(table)})
    return _declaration_problem(declared) if declared else None
