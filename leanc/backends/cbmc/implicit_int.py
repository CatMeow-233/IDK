from __future__ import annotations

import os
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.compile_flags import (
    CBMC_DEFAULT_MODE,
    CBMC_PREPROCESSOR_STANDARDS,
    STANDARD_FLAG_PREFIX,
    cbmc_host_profile,
    gcc_char_signedness_args,
)
from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, STAGE, ToolProblem, snapshot_cwd
from leanc.backends.cbmc.program_inputs import BUILD_SUBDIR, VERIFY_DIR, ProgramInputs
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.assigned_conditions import AssignedCondition
from leanc.rules.hidden_shifts import shifts_in_operand_enums
from leanc.rules.preprocessor import origin_lines
from leanc.toolchain.context import BackendContext
from leanc.toolchain.tools import find_tool

__all__ = [
    "GCC",
    "GCC_TOOL",
    "LOG_NAME",
    "PLAIN_LOCALE",
    "GccRunner",
    "IMPLICIT_INT_CONSEQUENCE",
    "IMPLICIT_INT_RULE_ID",
    "SHIFT_COUNT_CONSEQUENCE",
    "SHIFT_COUNT_RULE_ID",
    "UNPARSED_RULE_ID",
    "CheckedText",
    "ImplicitInt",
    "ImplicitIntCheck",
    "check_implicit_int",
    "check_implicit_int_texts",
    "gcc_check_text",
    "implicit_int_argv",
    "implicit_int_reason",
    "unparsed_reason",
    "parse_gcc_diagnostics",
]

GCC = "gcc"
GCC_TOOL = "gcc"
IMPLICIT_INT_RULE_ID = "implicit-int"
UNPARSED_RULE_ID = "implicit-int-unchecked"
SHIFT_COUNT_RULE_ID = "shift-count"
CHECK_SUBDIR = "implicit_int"
LOG_NAME = "gcc implicit-int check"
PLAIN_LOCALE = {"LC_ALL": "C"}
GCC_ERRORS_EXIT_CODE = 1
WARNING_SEVERITY = "warning"
UNRECOVERABLE_MARKERS = ("fatal error:", "internal compiler error", "compilation terminated")
SYSTEM_HEADER_FLAGS = frozenset({"3", "4"})
CHECK_OPTIONS = (
    "-fsyntax-only",
    "-fpermissive",
    "-Wimplicit-int",
    "-Wmissing-parameter-type",
    "-Wparentheses",
    "-fdiagnostics-plain-output",
    "-fno-diagnostics-color",
)
ASSIGNED_CONDITION_TEXT = "an assignment used as a truth value or converted to _Bool (gcc -Wparentheses)"
IMPLICIT_INT_CONSEQUENCE = (
    "CBMC 5.95.1 accepts a declaration without a type specifier silently and types it as int, so a nondet_* input "
    "or a local declared this way covers only int values; give every declaration an explicit type"
)
UNPARSED_CONSEQUENCE = (
    "gcc rejected part of the verified program (CBMC-only syntax or code gcc cannot parse) and skips text after "
    "each error up to the end of the next function body or further, so implicit-int declarations there, which "
    "CBMC types as int, are unchecked"
)
SHIFT_COUNT_CONSEQUENCE = (
    "a shift by a negative count or by the width of the type or more is undefined; in an enumerator, an array size, a case label or an "
    "initialiser CBMC checks nothing and gives it another value than clang (1 << 33 is 0 for CBMC and INT_MIN for clang)"
)
SHIFT_NOT_CHECKED = "note: an enum defined inside an operand has a shift, whose count gcc does not check there; define the enum before"
GCC_NOT_FOUND = (
    "gcc not found: the CBMC gate cannot check the preprocessed program for implicit-int declarations "
    "(install gcc); no verdict is possible"
)

_IMPLICIT_INT_TAG_RE = re.compile(r"\[-W(?:error=)?(?:implicit-int|missing-parameter-type)\]\s*$")
_ASSIGNED_CONDITION_RE = re.compile(r"suggest parentheses around assignment used as truth value \[-W(?:error=)?parentheses\]\s*$")
_SHIFT_COUNT_TAG_RE = re.compile(r"\[-W(?:error=)?shift-count-(?:overflow|negative)\]\s*$")
_LOCATED_RE = re.compile(r"^(?P<file>.+?):(?P<line>\d+):(?P<column>\d+): (?P<severity>[A-Za-z ]+?): (?P<message>.*)$")
_ERROR_LINE_RE = re.compile(r"(?:^|:\s*)error:\s")
_SOURCE_ERROR_RE = re.compile(r"^(?P<file>.+?):(?P<line>\d+)(?::(?P<column>\d+))?: error: ")
_PLACE_RE = re.compile(r"^(?P<file>.+?):(?P<line>\d+)(?::(?P<column>\d+))?: ")
_LINEMARKER_RE = re.compile(r'^(?P<marker>#\s*\d+\s+"(?:[^"\\]|\\.)*")(?P<flags>(?:\s+\d+)*)\s*$')
_DIAGNOSTIC_PRAGMA_RE = re.compile(r"^\s*#\s*pragma\s+GCC\s+diagnostic\b")


@dataclass(frozen=True)
class ImplicitInt:
    file: str | None
    line: int | None
    column: int | None
    severity: str
    message: str

    def location(self) -> Location | None:
        return Location(file=self.file, line=self.line, column=self.column) if self.file else None

    def where(self) -> str:
        location = self.location()
        return location.short() if location else "unlocated"

    def detail(self) -> dict[str, object]:
        return {"location": self.where(), "severity": self.severity, "message": self.message}

    def diagnostic(self) -> Diagnostic:
        return Diagnostic(
            tool=GCC_TOOL,
            rule_id=IMPLICIT_INT_RULE_ID,
            severity=WARNING_SEVERITY,
            message=f"{self.message}: {IMPLICIT_INT_CONSEQUENCE}",
            location=self.location(),
        )


@dataclass(frozen=True)
class CheckedText:
    described: str
    log_label: str
    text: str
    copy: Path


@dataclass(frozen=True)
class GccDiagnostics:
    implicit_int: tuple[ImplicitInt, ...]
    assigned_conditions: tuple[AssignedCondition, ...]
    shift_counts: tuple[str, ...]
    errors: tuple[str, ...]
    unrecoverable: bool


@dataclass(frozen=True)
class ImplicitIntCheck:
    gcc: str
    findings: tuple[ImplicitInt, ...]
    accepted_errors: tuple[str, ...]
    assigned_conditions: tuple[AssignedCondition, ...] = ()
    shift_counts: tuple[str, ...] = ()

    def details(self) -> dict[str, object]:
        return {"gcc": self.gcc, "gcc_errors": list(self.accepted_errors), "shift_counts": list(self.shift_counts)}

    def diagnostics(self) -> list[Diagnostic]:
        unparsed = [_gcc_diagnostic(line, UNPARSED_RULE_ID, UNPARSED_CONSEQUENCE) for line in self.accepted_errors]
        shifts = [_gcc_diagnostic(line, SHIFT_COUNT_RULE_ID, SHIFT_COUNT_CONSEQUENCE) for line in self.shift_counts]
        return [item.diagnostic() for item in self.findings] + unparsed + shifts

    def gap_reasons(self) -> list[str]:
        reasons = [implicit_int_reason(self.findings)] if self.findings else []
        reasons += [unparsed_reason(self.accepted_errors)] if self.accepted_errors else []
        return reasons + ([shift_count_reason(self.shift_counts)] if self.shift_counts else [])


def _gcc_location(line: str) -> Location | None:
    located = _PLACE_RE.match(line)
    if located is None:
        return None
    column = located.group("column")
    return Location(file=located.group("file"), line=int(located.group("line")), column=int(column) if column else None)


def _gcc_diagnostic(line: str, rule_id: str, consequence: str) -> Diagnostic:
    return Diagnostic(
        tool=GCC_TOOL,
        rule_id=rule_id,
        severity=WARNING_SEVERITY,
        message=f"gcc: {line}: {consequence}",
        location=_gcc_location(line),
    )


def _strip_system_flags(line: str) -> str:
    match = _LINEMARKER_RE.match(line)
    if match is None:
        return line
    flags = [flag for flag in match.group("flags").split() if flag not in SYSTEM_HEADER_FLAGS]
    return match.group("marker") + "".join(f" {flag}" for flag in flags)


def _check_line(line: str) -> str:
    return "" if _DIAGNOSTIC_PRAGMA_RE.match(line) else _strip_system_flags(line)


def gcc_check_text(text: str) -> str:
    return "\n".join(_check_line(line) for line in text.split("\n"))


def _implicit_int(line: str) -> ImplicitInt:
    text = _IMPLICIT_INT_TAG_RE.sub("", line).strip()
    located = _LOCATED_RE.match(text)
    if located is None:
        return ImplicitInt(None, None, None, WARNING_SEVERITY, text)
    return ImplicitInt(
        located.group("file"),
        int(located.group("line")),
        int(located.group("column")),
        located.group("severity"),
        located.group("message").strip(),
    )


def parse_gcc_diagnostics(stderr: str) -> GccDiagnostics:
    found: list[ImplicitInt] = []
    assigned: list[AssignedCondition] = []
    shift_counts: list[str] = []
    errors: list[str] = []
    unlocated_errors = False
    for raw in stderr.splitlines():
        line = raw.strip()
        if _IMPLICIT_INT_TAG_RE.search(line):
            found.append(_implicit_int(line))
            continue
        if _ASSIGNED_CONDITION_RE.search(line):
            assigned.append(AssignedCondition(_implicit_int(line).location(), ASSIGNED_CONDITION_TEXT))
            continue
        if _SHIFT_COUNT_TAG_RE.search(line):
            shift_counts.append(_SHIFT_COUNT_TAG_RE.sub("", line).strip())
            continue
        if _SOURCE_ERROR_RE.match(line):
            errors.append(line)
        elif _ERROR_LINE_RE.search(line):
            unlocated_errors = True
    unrecoverable = unlocated_errors or any(marker in stderr for marker in UNRECOVERABLE_MARKERS)
    return GccDiagnostics(tuple(found), tuple(assigned), tuple(shift_counts), tuple(errors), unrecoverable)


def _typing_options(ctx: BackendContext) -> list[str]:
    translation = compile_translation(ctx.spec)
    mode = translation.standard_mode
    standard = STANDARD_FLAG_PREFIX + CBMC_PREPROCESSOR_STANDARDS[mode.flag if mode else CBMC_DEFAULT_MODE]
    return [standard, *gcc_char_signedness_args(translation, cbmc_host_profile())]


def implicit_int_argv(gcc: str, ctx: BackendContext, unit: str) -> list[str]:
    return [gcc, *_typing_options(ctx), *CHECK_OPTIONS, unit]


def _check_copy_path(ctx: BackendContext, unit: str) -> Path:
    root = Path(os.path.abspath(ctx.build_dir)) / BUILD_SUBDIR
    return root / CHECK_SUBDIR / Path(unit).relative_to(root / VERIFY_DIR)


def _write_check_copy(checked: CheckedText) -> str:
    checked.copy.parent.mkdir(parents=True, exist_ok=True)
    checked.copy.write_text(gcc_check_text(checked.text), encoding="utf-8")
    return str(checked.copy)


def _excerpt(stderr: str) -> str:
    lines = [line.strip() for line in stderr.splitlines() if line.strip()]
    return "; ".join(lines[-MAX_LISTED_ITEMS:])


def _run_problem(what: str, proc: ProcResult, limits: Limits, parsed: GccDiagnostics) -> ToolProblem | None:
    if proc.error:
        return ToolProblem(Outcome.ERROR, f"{what} could not be started: {proc.error}; no verdict is possible")
    if proc.timed_out:
        return ToolProblem(Outcome.TIMEOUT, f"{what} timed out after {limits.timeout_s:g}s; no verdict is possible")
    if proc.output_truncated:
        return ToolProblem(Outcome.ERROR, f"{what} output exceeded {limits.max_output_bytes} bytes; no verdict is possible")
    if proc.exit_code == 0 and not parsed.unrecoverable:
        return None
    if proc.exit_code == GCC_ERRORS_EXIT_CODE and (parsed.errors or parsed.implicit_int) and not parsed.unrecoverable:
        return None
    return ToolProblem(
        Outcome.ERROR,
        f"{what} failed (exit code {proc.exit_code}) without a complete parse, so implicit-int declarations "
        f"could go unseen; no verdict is possible: {_excerpt(proc.stderr)}",
    )


GccRunner = Callable[[CheckedText, list[str]], ProcResult]


def _checked_run(
    ctx: BackendContext, gcc: str, limits: Limits, checked: CheckedText, runner: GccRunner
) -> GccDiagnostics | ToolProblem:
    proc = runner(checked, implicit_int_argv(gcc, ctx, _write_check_copy(checked)))
    parsed = parse_gcc_diagnostics(proc.stderr)
    problem = _run_problem(f"gcc -fsyntax-only -Wimplicit-int of {checked.described}", proc, limits, parsed)
    return parsed if problem is None else problem


def _shifts_gcc_leaves_out(text: str) -> list[str]:
    offsets = list(shifts_in_operand_enums(text))
    origins = origin_lines(text) if offsets else []
    found = [origins[text.count("\n", 0, offset)] for offset in offsets]
    return [f"{origin.file}:{origin.line}: {SHIFT_NOT_CHECKED}" if origin else SHIFT_NOT_CHECKED for origin in found]


def check_implicit_int_texts(
    ctx: BackendContext, limits: Limits, texts: Iterable[CheckedText], runner: GccRunner
) -> ImplicitIntCheck | ToolProblem:
    gcc = find_tool(GCC)
    if not gcc:
        return ToolProblem(Outcome.ERROR, GCC_NOT_FOUND)
    findings: dict[tuple[object, ...], ImplicitInt] = {}
    shift_counts: list[str] = []
    errors: list[str] = []
    assigned: list[AssignedCondition] = []
    for checked in texts:
        parsed = _checked_run(ctx, gcc, limits, checked, runner)
        if isinstance(parsed, ToolProblem):
            return parsed
        for item in parsed.implicit_int:
            findings.setdefault((item.file, item.line, item.column, item.message), item)
        shift_counts.extend([*parsed.shift_counts, *_shifts_gcc_leaves_out(checked.text)])
        errors.extend(parsed.errors)
        assigned.extend(parsed.assigned_conditions)
    return ImplicitIntCheck(gcc, tuple(findings.values()), tuple(dict.fromkeys(errors)), tuple(assigned), tuple(dict.fromkeys(shift_counts)))


def _verify_units(ctx: BackendContext, inputs: ProgramInputs) -> Iterator[CheckedText]:
    for unit in inputs.as_preprocessed:
        yield CheckedText(unit, Path(unit).name, Path(unit).read_text(encoding="utf-8"), _check_copy_path(ctx, unit))


@dataclass(frozen=True)
class _CbmcStageRunner:
    ctx: BackendContext
    limits: Limits
    invocations: list[ToolInvocation]

    def __call__(self, checked: CheckedText, argv: list[str]) -> ProcResult:
        ctx = self.ctx
        proc = ctx.run(argv, limits=self.limits, cwd=snapshot_cwd(ctx), env_extra=PLAIN_LOCALE)
        log_name = ctx.log_name(STAGE, f"{LOG_NAME} {checked.log_label}")
        self.invocations.append(proc.to_invocation(GCC_TOOL, ctx.run_dir, log_name))
        return proc


def check_implicit_int(
    ctx: BackendContext, limits: Limits, inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> ImplicitIntCheck | ToolProblem:
    return check_implicit_int_texts(ctx, limits, _verify_units(ctx, inputs), _CbmcStageRunner(ctx, limits, invocations))


def _listed(lines: tuple[str, ...] | list[str]) -> str:
    more = f" (+{len(lines) - MAX_LISTED_ITEMS} more)" if len(lines) > MAX_LISTED_ITEMS else ""
    return "; ".join(lines[:MAX_LISTED_ITEMS]) + more


def unparsed_reason(errors: tuple[str, ...] | list[str]) -> str:
    return f"gcc reported {len(errors)} error(s) in the verified program ({_listed(errors)}): " + UNPARSED_CONSEQUENCE


def shift_count_reason(shift_counts: tuple[str, ...]) -> str:
    return f"the verified program has {len(shift_counts)} shift(s) with an undefined or unchecked count ({_listed(shift_counts)}): " + SHIFT_COUNT_CONSEQUENCE


def implicit_int_reason(findings: tuple[ImplicitInt, ...] | list[ImplicitInt]) -> str:
    shown = _listed([f"{item.where()}: {item.message}" for item in findings])
    return f"the verified program has {len(findings)} implicit-int declaration(s) ({shown}): " + IMPLICIT_INT_CONSEQUENCE
