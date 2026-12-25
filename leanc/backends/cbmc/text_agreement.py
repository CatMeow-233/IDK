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
from leanc.rules.asm_names import OtherName, names_bound_differently
from leanc.rules.enum_operands import differing_function
from leanc.rules.include_trace import without_directive_trace
from leanc.rules.outside_macros import MacroRead, UnitFiles, project_macro_read
from leanc.rules.project_tokens import (
    TokenDifference, first_difference, inline_bodies_clang_may_omit, project_tokens, with_iso_asserts,
)
from leanc.specs.unapplied_flags import without_tool_output
from leanc.toolchain.context import BackendContext

__all__ = [
    "CLANG_TOOL",
    "ENTERED_FILES_CONSEQUENCE",
    "ENTERED_FILES_RULE_ID",
    "PREPROCESSED_INPUT",
    "PROJECT_TEXT_RULE_ID",
    "Agreement",
    "ClangRun",
    "ClangView",
    "ComparedUnit",
    "TextProblem",
    "clang_text",
    "file_text",
    "macro_read_outside",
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
    "approved file, a trigraph, a library macro the two tools define differently, an assert() or a branch that NDEBUG switches "
    "off, which CBMC never gets, or __LINE__ in a macro call over several lines, where clang gives the last line and gcc the "
    "first; a header can ask __has_builtin and __has_attribute instead of the compiler's version)"
)
PSEUDO_FILE_PREFIX = "<"
NUL = "\0"
SNAPSHOT_TEXT_ERRORS = "replace"
PREPROCESSED_INPUT = ("-fno-trigraphs", "-x", "cpp-output")
STANDARD_OUTPUT = "-"
TRAPPING_SANITIZERS = "undefined,integer,float-divide-by-zero"
WHOLE_CODE_FLAGS = (
    "-O1", "-Xclang", "-disable-llvm-passes", "-fno-strict-aliasing", "-fdiscard-value-names", "-fembed-bitcode=off", "-S", "-emit-llvm",
    "-o", STANDARD_OUTPUT,
)
COMPARED_CODE_FLAGS = (
    f"-fsanitize=address,{TRAPPING_SANITIZERS}",
    f"-fsanitize-trap={TRAPPING_SANITIZERS}",
    "-w",
    "-Wno-error",
    "-Wno-implicit-function-declaration",
    "-g0",
    *WHOLE_CODE_FLAGS,
)
INCOMPLETE_TYPE = "leanc_gcc_float_type"
GCC_FLOAT_TYPES = ("_Float32", "_Float64", "_Float32x", "_Float64x", "_Float128")
GCC_FLOAT_DECLARATIONS = f"typedef struct {INCOMPLETE_TYPE} {', '.join(GCC_FLOAT_TYPES)};\n"
SANITIZER_EXEMPTION = "no_sanitize"
CODE_START = "; ModuleID = "
OTHER_CODE = "clang does not compile the two texts to the same code"
NOT_COMPARED = "the code clang compiles from the two texts cannot be compared: "
GCC_ONLY_TYPE = "a project file uses a floating-point type only gcc has"
EXTERNAL_INLINE = "clang can leave out the body of an inline function that is not static"
OPTIMISER_HINTS = frozenset({"alloc_size", "always_inline", "cold", "hot", "leaf", "malloc", "noinline", "returns_nonnull"})
_CODE_FILE_NAME_RE = re.compile(r"^(?:; ModuleID = |source_filename = ).*$", re.MULTILINE)
_LITERAL_OR_ATTRIBUTE_RE = re.compile(
    r"""(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(?P<head>__attribute__\s*\(\()(?P<items>(?:[^()"']|\([^()"']*\))*+)(?=\)\))"""
)
_ATTRIBUTE_ITEM_RE = re.compile(r"(\w+)(?:\s*\([^()]*\))?")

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


def file_text(ctx: BackendContext) -> Callable[[str], str | None]:
    @cache
    def read(name: str) -> str | None:
        path = Path(os.path.abspath(ctx.snapshot_dir), name)
        return path.read_text(encoding="utf-8", errors=SNAPSHOT_TEXT_ERRORS) if path.is_file() else None

    return read


def _without_hint(item: re.Match[str]) -> str:
    return "" if item[1].removeprefix("__").removesuffix("__") in OPTIMISER_HINTS else item.group()


def _without_hints(found: re.Match[str]) -> str:
    return found.group() if found["head"] is None else found["head"] + _ATTRIBUTE_ITEM_RE.sub(_without_hint, found["items"])


def _without_optimiser_hints(text: str) -> str:
    return _LITERAL_OR_ATTRIBUTE_RE.sub(_without_hints, text)


def _compilable_by_clang(gcc_text: str) -> str:
    return GCC_FLOAT_DECLARATIONS + _without_optimiser_hints(gcc_text)


def preprocessed_input_argv(view_argv: list[str], flags: tuple[str, ...], path: str) -> list[str]:
    *options, preprocess_only, _ = view_argv
    if preprocess_only != PREPROCESS_ONLY:
        raise ValueError(f"not a preprocessing command line: {view_argv}")
    return [*without_tool_output(options), *flags, *PREPROCESSED_INPUT, path]


def _code(limits: Limits, unit: ComparedUnit, run: ClangRun, what: str, text: str) -> str | ToolProblem:
    unit.ir_input.parent.mkdir(parents=True, exist_ok=True)
    unit.ir_input.write_text(text, encoding="utf-8")
    proc = run(what, preprocessed_input_argv(unit.view_argv, COMPARED_CODE_FLAGS, str(unit.ir_input)))
    problem = auxiliary_run_problem(what, proc, limits)
    if problem is None and not proc.stdout.startswith(CODE_START):
        return ToolProblem(Outcome.ERROR, f"{what} printed no LLVM module")
    return problem or _CODE_FILE_NAME_RE.sub("", proc.stdout)


def _code_difference(limits: Limits, unit: ComparedUnit, by_clang: str, by_cbmc: str, run: ClangRun) -> str | ToolProblem | None:
    code: list[str] = []
    for what, text in (
        (f"clang code of {unit.source}", _without_optimiser_hints(by_clang)),
        (f"clang code of the CBMC text of {unit.source}", _compilable_by_clang(by_cbmc)),
    ):
        compiled = _code(limits, unit, run, what, text)
        if isinstance(compiled, ToolProblem):
            return compiled if compiled.outcome is Outcome.TIMEOUT else NOT_COMPARED + compiled.summary
        code.append(compiled)
    function = differing_function(*code)
    return None if function is None else f"{OTHER_CODE}{f', first in {function}()' if function else ''}"


def _macro_problem(source: str, found: MacroRead, why: str) -> TextProblem:
    location = Location(file=found.changed.file, line=found.changed.line)
    reason = (
        f"{found.reader}, which is outside the project and not compared, reads the macro {found.macro} that {location.short()} "
        f"defines or undefines (possibly in a branch neither tool enters), so clang -E and {CBMC_PREPROCESS} of {source} may "
        f"hold different declarations ({why}); define it below the #include; no verified verdict"
    )
    return TextProblem(source, reason, location)


def _text_problem(source: str, difference: TokenDifference, why: str) -> TextProblem:
    location = Location(file=difference.origin.file, line=difference.origin.line)
    reason = (
        f"clang -E and {CBMC_PREPROCESS} of {source} print different project text at {location.short()} "
        f"(clang: {difference.by_clang!r}; CBMC: {difference.by_verifier!r}), {PROJECT_TEXT_CONSEQUENCE}; {why}; no verified verdict"
    )
    return TextProblem(source, reason, location)


def _name_problem(source: str, found: OtherName, why: str) -> TextProblem:
    reason = (
        f"{found.name}() of {source} is the library function {found.by_clang} to clang and {found.by_cbmc} to CBMC, so CBMC checked "
        f"a call of another function than the build makes ({why}); a feature-test macro such as _GNU_SOURCE is defined for one of "
        "the tools only: define it in compile.defines, for both; no verified verdict"
    )
    return TextProblem(source, reason, Location(file=source))


def uncompared_text(source: str, why: str) -> TextProblem:
    reason = f"the project text clang reads for {source} cannot be compared with the text CBMC checked: {why}"
    return TextProblem(source, reason, Location(file=source))


def macro_read_outside(ctx: BackendContext, files: UnitFiles, *texts: str) -> MacroRead | None:
    values = " ".join(entry.partition("=")[2] for entry in (*ctx.spec.compile.flags, *ctx.spec.compile.defines))
    return next(filter(None, (project_macro_read(text, files, values) for text in texts)), None)


def project_text_agreement(
    ctx: BackendContext, limits: Limits, unit: ComparedUnit, clang_view: str, run: ClangRun
) -> Agreement | TextProblem | ToolProblem:
    project_file = snapshot_file(ctx)
    texts = (without_directive_trace(clang_view), unit.checked_text)
    by_clang, by_cbmc = (project_tokens(text, project_file) for text in texts)
    difference = first_difference(by_clang, by_cbmc)
    outside = macro_read_outside(ctx, UnitFiles(project_file, file_text(ctx)), *texts)
    other_name = names_bound_differently(*texts, {token.text for token in (*by_clang, *by_cbmc)})
    same_library = outside is None and other_name is None
    if difference is None and same_library:
        return Agreement.SAME_TOKENS
    whole_units = (by_clang, by_cbmc) if same_library else tuple(project_tokens(text, str) for text in texts)
    if INCOMPLETE_TYPE in unit.checked_text or any(token.text in GCC_FLOAT_TYPES for token in by_cbmc):
        why = f"{NOT_COMPARED}{GCC_ONLY_TYPE}"
    elif any(SANITIZER_EXEMPTION in text for text in texts):
        why = f"{NOT_COMPARED}{SANITIZER_EXEMPTION} hides undefined behaviour"
    elif any(map(inline_bodies_clang_may_omit, (by_clang, by_cbmc), whole_units)):
        why = f"{NOT_COMPARED}{EXTERNAL_INLINE}"
    else:
        why = _code_difference(limits, unit, *(with_iso_asserts(text, project_file) for text in texts), run)
    if why is None:
        return Agreement.SAME_IR
    if isinstance(why, ToolProblem):
        return why
    if difference is not None:
        return _text_problem(unit.source, difference, why)
    return _name_problem(unit.source, other_name, why) if outside is None else _macro_problem(unit.source, outside, why)
