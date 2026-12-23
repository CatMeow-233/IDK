from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import Enum
from functools import cache
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.entered_files import Verifier, compare_includes, entered_files_summary, include_trace_argv, read_include_list
from leanc.backends.cbmc.execution import TOOL, ToolProblem, auxiliary_run_problem
from leanc.backends.cbmc.harness_view import PREPROCESS_ONLY
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.include_trace import without_directive_trace
from leanc.rules.outside_macros import MacroRead, UnitFiles, project_macro_read
from leanc.rules.project_tokens import (
    Token, TokenDifference, first_difference, names_external_inline, names_sanitizer_exemption, project_tokens,
)
from leanc.toolchain.context import BackendContext

__all__ = [
    "CLANG_TOOL",
    "ENTERED_FILES_CONSEQUENCE",
    "ENTERED_FILES_RULE_ID",
    "PROJECT_TEXT_RULE_ID",
    "Agreement",
    "ClangRun",
    "ClangView",
    "ComparedUnit",
    "TextProblem",
    "clang_text",
    "preprocessed_input_argv",
    "project_text_agreement",
    "snapshot_file",
    "uncompared_text",
]

CLANG_TOOL = "clang"
ENTERED_FILES_RULE_ID = "entered-files"
PROJECT_TEXT_RULE_ID = "project-text"
CBMC_PREPROCESS = "cbmc --preprocess"
CBMC_LABEL = "cbmc"
ENTERED_FILES_CONSEQUENCE = (
    "so CBMC would check other header text than clang compiles (an include-search or forced-include option of "
    "compile.flags CBMC does not apply, a header map, a module map, or a file gcc skips as a #pragma once twin); "
    "no verdict is possible"
)
PROJECT_TEXT_CONSEQUENCE = (
    "so CBMC checked another program text than clang reads (a branch on a compiler, standard or verifier macro in an "
    "approved file, a trigraph, a library macro the two tools define differently, or __LINE__ in a macro call over several "
    "lines, where clang gives the last line and gcc the first); no verified verdict"
)
PSEUDO_FILE_PREFIX = "<"
NUL = "\0"
SNAPSHOT_TEXT_ERRORS = "replace"
PREPROCESSED_INPUT = ("-fno-trigraphs", "-x", "cpp-output")
STANDARD_OUTPUT = "-"
TRAPPING_SANITIZERS = "undefined,integer,float-divide-by-zero"
UNOPTIMISED_IR_FLAGS = (
    f"-fsanitize=address,{TRAPPING_SANITIZERS}",
    f"-fsanitize-trap={TRAPPING_SANITIZERS}",
    "-w",
    "-Wno-error",
    "-Wno-implicit-function-declaration",
    "-g0",
    "-S",
    "-emit-llvm",
    "-Xclang",
    "-disable-llvm-passes",
    "-o",
    STANDARD_OUTPUT,
)
INCOMPLETE_TYPE = "leanc_gcc_float_type"
GCC_FLOAT_TYPES = ("_Float32", "_Float64", "_Float32x", "_Float64x", "_Float128")
GCC_FLOAT_DECLARATIONS = f"typedef struct {INCOMPLETE_TYPE} {', '.join(GCC_FLOAT_TYPES)};\n"
IR_START = "; ModuleID = "
_IR_FILE_NAME_RE = re.compile(r"^(?:; ModuleID = |source_filename = ).*$", re.MULTILINE)
_LITERAL_OR_GCC_ONLY_ATTRIBUTE_RE = re.compile(
    r"""("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')"""
    r"|__attribute__ \(\(__malloc__ \(\w+, \d+\)\)\)"
    r"|(?<=__nothrow__) , __leaf__(?=\)\))"
)

ClangRun = Callable[[str, list[str]], ProcResult]


class Agreement(str, Enum):
    SAME_TOKENS = "same tokens"
    SAME_IR = "same clang IR"


@dataclass(frozen=True)
class ComparedUnit:
    source: str
    view_argv: list[str]
    checked_text: str
    include_list: Path
    ir_input: Path


@dataclass(frozen=True)
class ClangView:
    unit: ComparedUnit
    text: str | ToolProblem

    @property
    def own_text(self) -> str:
        if isinstance(self.text, ToolProblem):
            raise ValueError(f"clang printed no text of {self.unit.source}: {self.text.summary}")
        return without_directive_trace(self.text)

    def text_with_the_meaning_of_the_build(self, agreement: Agreement | TextProblem) -> str:
        if agreement is Agreement.SAME_IR:
            return _compilable_by_clang(self.unit.checked_text)
        if agreement is not Agreement.SAME_TOKENS:
            raise ValueError(f"clang and CBMC do not read the same program text for {self.unit.source}")
        return self.own_text


@dataclass(frozen=True)
class TextProblem:
    source: str
    reason: str
    location: Location

    def detail(self) -> dict[str, Any]:
        return {"source": self.source, "location": self.location.model_dump(mode="json"), "reason": self.reason}

    def diagnostic(self) -> Diagnostic:
        return Diagnostic(tool=TOOL, rule_id=PROJECT_TEXT_RULE_ID, severity="warning", message=self.reason, location=self.location)


def clang_text(ctx: BackendContext, limits: Limits, unit: ComparedUnit, run: ClangRun) -> str | ToolProblem:
    source, listed = unit.source, unit.include_list
    listed.parent.mkdir(parents=True, exist_ok=True)
    listed.unlink(missing_ok=True)
    proc = run(f"clang preprocess {source}", include_trace_argv(unit.view_argv, listed))
    problem = auxiliary_run_problem(f"clang -E of {source}", proc, limits)
    if problem is not None:
        return problem
    include_list = read_include_list(listed)
    if include_list is None:
        return ToolProblem(Outcome.ERROR, f"clang -E of {source} wrote no include list, {ENTERED_FILES_CONSEQUENCE}")
    comparison = compare_includes(ctx, source, proc.stdout, include_list, unit.checked_text, verifier=Verifier.CBMC)
    summary = entered_files_summary(source, CBMC_PREPROCESS, CBMC_LABEL, comparison, ENTERED_FILES_CONSEQUENCE)
    if summary is not None:
        return ToolProblem(Outcome.ERROR, summary, [_entered_files_diagnostic(source, summary)])
    return proc.stdout


def _entered_files_diagnostic(source: str, summary: str) -> Diagnostic:
    return Diagnostic(tool=TOOL, rule_id=ENTERED_FILES_RULE_ID, severity="error", message=summary, location=Location(file=source))


@dataclass
class _SnapshotFiles:
    cwd: str
    root: str
    known: dict[str, str | None] = field(default_factory=dict)

    def __call__(self, name: str) -> str | None:
        if name.startswith(PSEUDO_FILE_PREFIX) or NUL in name:
            return name
        if name not in self.known:
            path = os.path.realpath(os.path.join(self.cwd, name))
            self.known[name] = os.path.relpath(path, self.root) if path.startswith(self.root + os.sep) else None
        return self.known[name]


def snapshot_file(ctx: BackendContext) -> Callable[[str], str | None]:
    return _SnapshotFiles(os.path.abspath(ctx.snapshot_dir), os.path.realpath(ctx.snapshot_dir))


def _file_text(ctx: BackendContext) -> Callable[[str], str | None]:
    @cache
    def read(name: str) -> str | None:
        path = Path(os.path.abspath(ctx.snapshot_dir), name)
        return path.read_text(encoding="utf-8", errors=SNAPSHOT_TEXT_ERRORS) if path.is_file() else None

    return read


def _compilable_by_clang(gcc_text: str) -> str:
    return GCC_FLOAT_DECLARATIONS + _LITERAL_OR_GCC_ONLY_ATTRIBUTE_RE.sub(lambda found: found[1] or "", gcc_text)


def _unoptimised_ir(limits: Limits, run: ClangRun, label: str, argv: list[str]) -> str | None:
    proc = run(label, argv)
    if auxiliary_run_problem(label, proc, limits) is not None or not proc.stdout.startswith(IR_START):
        return None
    return _IR_FILE_NAME_RE.sub("", proc.stdout)


def _view_options(unit: ComparedUnit) -> list[str]:
    *options, preprocess_only, _ = unit.view_argv
    if preprocess_only != PREPROCESS_ONLY:
        raise ValueError(f"not a preprocessing command line: {unit.view_argv}")
    return options


def preprocessed_input_argv(unit: ComparedUnit, flags: tuple[str, ...], path: str) -> list[str]:
    return [*_view_options(unit), *flags, *PREPROCESSED_INPUT, path]


def _compiles_to_the_same_ir(limits: Limits, unit: ComparedUnit, run: ClangRun) -> bool:
    if INCOMPLETE_TYPE in unit.checked_text:
        return False
    source = unit.view_argv[-1]
    compiled = _unoptimised_ir(limits, run, f"clang IR of {source}", [*_view_options(unit), *UNOPTIMISED_IR_FLAGS, source])
    if compiled is None:
        return False
    unit.ir_input.parent.mkdir(parents=True, exist_ok=True)
    unit.ir_input.write_text(_compilable_by_clang(unit.checked_text), encoding="utf-8")
    argv = preprocessed_input_argv(unit, UNOPTIMISED_IR_FLAGS, str(unit.ir_input))
    return _unoptimised_ir(limits, run, f"clang IR of the CBMC text of {source}", argv) == compiled


def _hides_code_from_ir(tokens: list[Token]) -> bool:
    return names_external_inline(tokens) or names_sanitizer_exemption(tokens)


def _macro_problem(source: str, found: MacroRead) -> TextProblem:
    location = Location(file=found.changed.file, line=found.changed.line)
    reason = (
        f"{found.reader}, which is outside the project and not compared, reads the macro {found.macro} that {location.short()} "
        f"defines or undefines, and clang does not compile its own text of {source} and the {CBMC_PREPROCESS} text to the same "
        "IR, so the two tools may read different declarations; no verified verdict"
    )
    return TextProblem(source, reason, location)


def _text_problem(source: str, difference: TokenDifference) -> TextProblem:
    location = Location(file=difference.origin.file, line=difference.origin.line)
    reason = (
        f"clang -E and {CBMC_PREPROCESS} of {source} print different project text at {location.short()} "
        f"(clang: {difference.by_clang!r}; CBMC: {difference.by_verifier!r}), {PROJECT_TEXT_CONSEQUENCE}"
    )
    return TextProblem(source, reason, location)


def uncompared_text(source: str, why: str) -> TextProblem:
    reason = f"the project text clang reads for {source} cannot be compared with the text CBMC checked: {why}"
    return TextProblem(source, reason, Location(file=source))


def _macro_read_outside(ctx: BackendContext, project_file: Callable[[str], str | None], *texts: str) -> MacroRead | None:
    files = UnitFiles(project_file, _file_text(ctx))
    values = " ".join(entry.partition("=")[2] for entry in (*ctx.spec.compile.flags, *ctx.spec.compile.defines))
    return next(filter(None, (project_macro_read(text, files, values) for text in texts)), None)


def project_text_agreement(
    ctx: BackendContext, limits: Limits, unit: ComparedUnit, clang_view: str, run: ClangRun
) -> Agreement | TextProblem:
    project_file = snapshot_file(ctx)
    by_clang = project_tokens(clang_view, project_file, directive_lines=True)
    by_cbmc = project_tokens(unit.checked_text, project_file, directive_lines=False)
    difference = first_difference(by_clang, by_cbmc)
    outside = _macro_read_outside(ctx, project_file, clang_view, unit.checked_text)
    if difference is None and outside is None:
        return Agreement.SAME_TOKENS
    names_gcc_type = any(token.text in GCC_FLOAT_TYPES for token in by_cbmc)
    if outside is not None:
        by_clang, by_cbmc = (project_tokens(text, str, directive_lines=False) for text in (clang_view, unit.checked_text))
    hidden = names_gcc_type or _hides_code_from_ir(by_clang) or _hides_code_from_ir(by_cbmc)
    if not hidden and _compiles_to_the_same_ir(limits, unit, run):
        return Agreement.SAME_IR
    return _macro_problem(unit.source, outside) if difference is None else _text_problem(unit.source, difference)
