from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.argv import compile_translation
from leanc.backends.cbmc.execution import STAGE, TOOL, ToolProblem, auxiliary_run_problem, messages_excerpt, snapshot_cwd
from leanc.backends.cbmc.output import interpret_output
from leanc.backends.cbmc.program_inputs import BUILD_SUBDIR, VERIFY_DIR, ProgramInputs
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, Agreement, ClangView, TextProblem, preprocessed_input_argv, snapshot_file
from leanc.backends.clang import sandbox_visible_path
from leanc.foundation.models import Diagnostic, Location, ToolInvocation
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.constant_sites import (
    DISCOVERY_MARK,
    ConstantSite,
    SiteScanError,
    checked_constant,
    constant_sites,
    discovered_constant,
    rewritten,
    shown_constant,
    shown_difference,
)
from leanc.toolchain.context import BackendContext

__all__ = ["CLANG_FLAGS", "CONSTANT_RULE_ID", "KINDS", "NO_VERDICT", "ClangConstants", "check_constants"]

CONSTANT_RULE_ID = "constant-agreement"
CONSTANTS_DIR = "constants"
KINDS = "sizeof, _Alignof and offsetof expressions"
CLANG_FLAGS = (
    "-Wno-everything",
    "-Wno-fatal-errors",
    "-fsyntax-only",
    "-ferror-limit=0",
    "-fmessage-length=0",
    "-fno-color-diagnostics",
    "-fno-caret-diagnostics",
)
CBMC_FRONT_END_ONLY = ("--show-loops", "--json-ui")
NO_VERDICT = "no verdict is possible"
CONSEQUENCE = f"so CBMC checked the program with other constants than the compiled code has; {NO_VERDICT}"
_VALUE_RE = re.compile(
    rf"{DISCOVERY_MARK}:(?P<number>[0-9]+)[^\n]*\n[^\n]*expression evaluates to '(?P<value>[0-9]+) == "
)
_CLANG_ERROR_RE = re.compile(rf"^(?!.*{DISCOVERY_MARK}:).*\berror: .*$", re.MULTILINE)
_COLUMN_OF_THE_REWRITTEN_TEXT_RE = re.compile(r"(?<=\d):\d+(?=: error: )")
_NEGATIVE_SIZE_RE = re.compile(r"array size must not be negative, but got (-[0-9]+)")

Sites = Mapping[int, ConstantSite]
Values = Mapping[int, int]


@dataclass(frozen=True)
class _CertifiedConstants:
    certified: int = 0
    not_compared: tuple[str, ...] = ()

    def detail(self) -> dict[str, Any]:
        return {"certified": self.certified, "not_compared": list(self.not_compared)}


@dataclass
class _Unit:
    ctx: BackendContext
    limits: Limits
    view: ClangView
    target: Path
    invocations: list[ToolInvocation]

    @property
    def source(self) -> str:
        return self.view.unit.source

    @property
    def constants(self) -> ClangConstants:
        return ClangConstants(TOOL, self.source, self.limits, self.clang)

    def problem(self, why: str, location: Location | None = None) -> ToolProblem:
        return self.constants.problem(why, location)

    def run(self, tool: str, what: str, text: str, argv: Callable[[str], list[str]]) -> ProcResult:
        path = Path(os.path.abspath(self.ctx.build_dir)) / BUILD_SUBDIR / CONSTANTS_DIR / what.replace(" ", "_") / self.target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        proc = self.ctx.run(argv(sandbox_visible_path(path)), limits=self.limits, cwd=snapshot_cwd(self.ctx))
        log_name = self.ctx.log_name(STAGE, f"constants {what} {self.source}")
        self.invocations.append(proc.to_invocation(tool, self.ctx.run_dir, log_name))
        return proc

    def clang(self, what: str, text: str) -> ProcResult:
        return self.run(CLANG_TOOL, what, text, lambda path: preprocessed_input_argv(self.view.unit.view_argv, CLANG_FLAGS, path))

    def cbmc(self, what: str, text: str) -> ProcResult:
        semantic = compile_translation(self.ctx.spec).semantic_args
        return self.run(TOOL, what, text, lambda path: [str(self.ctx.tools.cbmc), path, *semantic, *CBMC_FRONT_END_ONLY])

    def certified(self, agreement: Agreement | TextProblem, cbmc_text: str) -> _CertifiedConstants | ToolProblem:
        project_file = snapshot_file(self.ctx)
        try:
            by_cbmc = constant_sites(cbmc_text, project_file)
            if not by_cbmc:
                return _CertifiedConstants()
            clang_text = self.view.text_with_the_meaning_of_the_build(agreement)
            if isinstance(clang_text, ToolProblem):
                return clang_text
            by_clang = constant_sites(clang_text, project_file)
        except SiteScanError as unreadable:
            return self.problem(f"the {KINDS} of {self.source} cannot be located: {unreadable}; {NO_VERDICT}")
        if [site.word for site in by_clang] != [site.word for site in by_cbmc]:
            return self.problem(
                f"the texts of {self.source} that clang and CBMC read do not hold the same {KINDS} "
                f"(clang: {len(by_clang)}, CBMC: {len(by_cbmc)}); {NO_VERDICT}"
            )
        not_compared = tuple(site.show() for site in by_clang if site.computed_index)
        left = {number: site for number, site in enumerate(by_clang) if not site.computed_index}
        right = {number: by_cbmc[number] for number in left}
        if not left:
            return _CertifiedConstants(0, not_compared)
        values = self.constants.values(clang_text, left)
        if isinstance(values, ToolProblem):
            return values
        return self.disagreement(cbmc_text, right, values) or _CertifiedConstants(len(left), not_compared)

    def disagreement(self, cbmc_text: str, right: Sites, values: Values) -> ToolProblem | None:
        by_cbmc = self.cbmc("cbmc check", rewritten(cbmc_text, right, checked_constant(values)))
        refused = auxiliary_run_problem(f"the CBMC run that confirms the constants of {self.source}", by_cbmc, self.limits)
        if refused is None or not _ran_to_its_end(by_cbmc):
            return refused
        shown = self.cbmc("cbmc values", rewritten(cbmc_text, right, shown_constant(values)))
        negative = _NEGATIVE_SIZE_RE.search(shown.stdout)
        number, value = shown_difference(int(negative.group(1))) if negative else (None, None)
        if number not in right or value == values[number]:
            excerpt = messages_excerpt(interpret_output(by_cbmc.stdout), by_cbmc.stderr)
            return self.problem(f"CBMC does not accept the constants clang computes for {self.source} ({excerpt}); {NO_VERDICT}")
        site = right[number]
        return self.problem(
            f"clang and CBMC do not agree on a constant of {self.source}: {site.show()} is {value} for CBMC and "
            f"{values[number]} for clang, {CONSEQUENCE}",
            _location(site),
        )


@dataclass(frozen=True)
class ClangConstants:
    tool: str
    source: str
    limits: Limits
    run: Callable[[str, str], ProcResult]

    def problem(self, why: str, location: Location | None = None) -> ToolProblem:
        at = location or Location(file=self.source)
        found = Diagnostic(tool=self.tool, rule_id=CONSTANT_RULE_ID, severity="error", message=why, location=at)
        return ToolProblem(Outcome.ERROR, why, [found])

    def values(self, text: str, sites: Sites) -> dict[int, int] | ToolProblem:
        values = self._proposed(text, sites)
        if isinstance(values, ToolProblem):
            return values
        confirmed = self.run("clang check", rewritten(text, sites, checked_constant(values)))
        what = f"the clang run that confirms the constants of {self.source}"
        return auxiliary_run_problem(what, confirmed, self.limits) or values

    def _proposed(self, text: str, sites: Sites) -> dict[int, int] | ToolProblem:
        proc = self.run("clang values", rewritten(text, sites, discovered_constant))
        stopped = auxiliary_run_problem(f"the clang run that computes the constants of {self.source}", proc, self.limits)
        if stopped is not None and not _ran_to_its_end(proc):
            return stopped
        found = {int(match["number"]): int(match["value"]) for match in _VALUE_RE.finditer(proc.stderr)}
        missing = next((site for number, site in sites.items() if number not in found), None)
        reported = _CLANG_ERROR_RE.search(proc.stderr)
        if missing is None and reported is None:
            return found
        shown = _COLUMN_OF_THE_REWRITTEN_TEXT_RE.sub("", reported.group()) if reported else missing.show()
        return self.problem(
            f"clang does not compute a constant for every one of the {KINDS} of {self.source} (the size of a variable-length array, "
            f"or an operand it rejects): {shown}; {NO_VERDICT}"
        )


def _ran_to_its_end(proc: ProcResult) -> bool:
    return not (proc.error or proc.timed_out or proc.output_truncated)


def _location(site: ConstantSite) -> Location:
    return Location(file=site.origin.file, line=site.origin.line)


def check_constants(
    ctx: BackendContext, limits: Limits, inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> dict[str, dict[str, Any]] | ToolProblem:
    root = Path(os.path.abspath(ctx.build_dir)) / BUILD_SUBDIR / VERIFY_DIR
    details: dict[str, dict[str, Any]] = {}
    for path, view, (source, agreement) in zip(inputs.verify, inputs.clang_views, inputs.project_text, strict=True):
        unit = _Unit(ctx, limits, view, Path(path).relative_to(root), invocations)
        found = unit.certified(agreement, Path(path).read_bytes().decode("utf-8"))
        if isinstance(found, ToolProblem):
            return found
        details[source] = found.detail()
    return details
