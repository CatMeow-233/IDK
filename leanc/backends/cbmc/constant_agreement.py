from __future__ import annotations

import os
import re
from collections.abc import Callable, Mapping, Sequence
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
    OFFSET_WORD,
    ConstantSite,
    SiteScanError,
    checked_constant,
    constant_sites,
    discovered_constant,
    rewritten,
    shown_constant,
    shown_difference,
)
from leanc.rules.inserted_checks import without_inserted_sizes
from leanc.toolchain.context import BackendContext

__all__ = [
    "CLANG_FLAGS",
    "CONSTANTS_DIR",
    "CONSTANT_RULE_ID",
    "KINDS",
    "NO_CONSTANT_AGREEMENT",
    "NO_VERDICT",
    "ClangConstants",
    "ConstantsOfAUnit",
    "check_constants",
    "ran_to_its_end",
]

CONSTANT_RULE_ID = "constant-agreement"
CONSTANTS_DIR = "constants"
KINDS = "sizeof, _Alignof and offsetof expressions"
CLANG_FLAGS = (
    "-Wno-everything",
    "-Wno-fatal-errors",
    "-fsyntax-only",
    "-ferror-limit=0",
    "-fmessage-length=0",
    "-fno-caret-diagnostics",
)
CBMC_FRONT_END_ONLY = ("--show-loops", "--json-ui")
NO_CONSTANT_AGREEMENT = "the size constants of clang and CBMC are not shown to agree, so this gate cannot pass"
NO_VERDICT = "no verdict is possible"
CONSEQUENCE = f"so CBMC checked the program with other constants than the compiled code has; {NO_VERDICT}"
_VALUE_RE = re.compile(
    rf"{DISCOVERY_MARK}:(?P<number>[0-9]+)[^\n]*\n[^\n]*expression evaluates to '(?P<value>[0-9]+) == "
)
_NEGATIVE_SIZE_RE = re.compile(r"array size must not be negative, but got (-[0-9]+)")

Sites = Mapping[int, ConstantSite]
Values = Mapping[int, int]


@dataclass(frozen=True)
class _CertifiedConstants:
    certified: int = 0
    not_compared: tuple[str, ...] = ()

    def detail(self) -> dict[str, Any]:
        return {"certified": self.certified, "not_compared": list(self.not_compared)}


@dataclass(frozen=True)
class ConstantsOfAUnit:
    ctx: BackendContext
    limits: Limits
    view: ClangView
    directory: Path
    target: Path
    layouts_are_compared: bool
    invoke: Callable[[str, str, list[str]], ProcResult]

    @property
    def source(self) -> str:
        return self.view.unit.source

    @property
    def constants(self) -> ClangConstants:
        return ClangConstants(TOOL, self.source, self.limits, self.layouts_are_compared, self.clang)

    def problem(self, why: str, location: Location | None = None) -> ToolProblem:
        return self.constants.problem(why, location)

    def run(self, tool: str, what: str, text: str, argv: Callable[[str], list[str]]) -> ProcResult:
        path = self.directory / what.replace(" ", "_") / self.target
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return self.invoke(tool, f"constants {what} {self.source}", argv(sandbox_visible_path(path)))

    def clang(self, what: str, text: str) -> ProcResult:
        return self.run(CLANG_TOOL, what, text, lambda path: preprocessed_input_argv(self.view.unit.view_argv, CLANG_FLAGS, path))

    def cbmc(self, what: str, text: str) -> ProcResult:
        semantic = compile_translation(self.ctx.spec).semantic_args
        return self.run(TOOL, what, text, lambda path: [str(self.ctx.tools.cbmc), path, *semantic, *CBMC_FRONT_END_ONLY])

    def certified(self, agreement: Agreement | TextProblem, cbmc_text: str) -> _CertifiedConstants | ToolProblem:
        project_file = snapshot_file(self.ctx)
        try:
            by_cbmc = constant_sites(without_inserted_sizes(cbmc_text), project_file, before_conversion=self.view.unit.checked_text)
            if not by_cbmc:
                return _CertifiedConstants()
            clang_text = self.view.text_with_the_meaning_of_the_build(agreement)
            by_clang = constant_sites(clang_text, project_file)
        except SiteScanError as unreadable:
            return self.problem(f"the {KINDS} of {self.source} cannot be located: {unreadable}; {NO_VERDICT}")
        if [site.word for site in by_clang] != [site.word for site in by_cbmc]:
            return self.problem(
                f"the texts of {self.source} that clang and CBMC read do not hold the same {KINDS} "
                f"(clang: {len(by_clang)}, CBMC: {len(by_cbmc)}); {NO_VERDICT}"
            )
        values = self.constants.values(clang_text, dict(enumerate(by_clang)))
        if isinstance(values, ToolProblem):
            return values
        not_compared = tuple(site.show() for number, site in enumerate(by_clang) if number not in values)
        right = {number: by_cbmc[number] for number in values}
        return self.disagreement(cbmc_text, by_clang, right, values) or _CertifiedConstants(len(values), not_compared)

    def disagreement(
        self, cbmc_text: str, clang_sites: Sequence[ConstantSite], right: Sites, values: Values
    ) -> ToolProblem | None:
        by_cbmc = self.cbmc("cbmc check", rewritten(cbmc_text, right, checked_constant(values)))
        refused = auxiliary_run_problem(f"the CBMC run that confirms the constants of {self.source}", by_cbmc, self.limits)
        if refused is None or not ran_to_its_end(by_cbmc):
            return refused
        shown = self.cbmc("cbmc values", rewritten(cbmc_text, right, shown_constant(values)))
        negative = _NEGATIVE_SIZE_RE.search(shown.stdout)
        number, value = shown_difference(int(negative.group(1))) if negative else (None, None)
        if number not in right or value == values[number]:
            excerpt = messages_excerpt(interpret_output(by_cbmc.stdout), by_cbmc.stderr)
            return self.problem(f"CBMC does not accept the constants clang computes for {self.source} ({excerpt}); {NO_VERDICT}")
        site = clang_sites[number]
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
    layouts_are_compared: bool
    run: Callable[[str, str], ProcResult]

    def problem(self, why: str, location: Location | None = None) -> ToolProblem:
        at = location or Location(file=self.source)
        found = Diagnostic(tool=self.tool, rule_id=CONSTANT_RULE_ID, severity="error", message=why, location=at)
        return ToolProblem(Outcome.ERROR, why, [found], self.source)

    def values(self, text: str, sites: Sites) -> dict[int, int] | ToolProblem:
        values = self._proposed(text, sites)
        if isinstance(values, ToolProblem):
            return values
        confirmed = self.run("clang check", rewritten(text, {number: sites[number] for number in values}, checked_constant(values)))
        what = f"the clang run that confirms the constants of {self.source}"
        return auxiliary_run_problem(what, confirmed, self.limits) or values

    def _proposed(self, text: str, sites: Sites) -> dict[int, int] | ToolProblem:
        proc = self.run("clang values", rewritten(text, sites, discovered_constant))
        stopped = auxiliary_run_problem(f"the clang run that computes the constants of {self.source}", proc, self.limits)
        if stopped is not None and not ran_to_its_end(proc):
            return stopped
        found = {int(match["number"]): int(match["value"]) for match in _VALUE_RE.finditer(proc.stderr)}
        missing = [site for number, site in sites.items() if number not in found]
        refused = [site for site in missing if not (self.layouts_are_compared and site.word == OFFSET_WORD)]
        if not refused:
            return found
        return self.problem(
            f"clang computes no constant for {refused[0].show()} (the size of a variable-length array, an offset with a variable "
            f"index, or an operand it rejects), so it cannot be compared with the value the verifier used; {NO_VERDICT}",
            _location(refused[0]),
        )


def ran_to_its_end(proc: ProcResult) -> bool:
    return not (proc.error or proc.timed_out or proc.output_truncated)


def _location(site: ConstantSite) -> Location:
    return Location(file=site.origin.file, line=site.origin.line)


def check_constants(
    ctx: BackendContext, limits: Limits, inputs: ProgramInputs, invocations: list[ToolInvocation]
) -> dict[str, dict[str, Any]] | ToolProblem:
    def invoke(tool: str, label: str, argv: list[str]) -> ProcResult:
        proc = ctx.run(argv, limits=limits, cwd=snapshot_cwd(ctx))
        invocations.append(proc.to_invocation(tool, ctx.run_dir, ctx.log_name(STAGE, label)))
        return proc

    build = Path(os.path.abspath(ctx.build_dir)) / BUILD_SUBDIR
    directory = build / CONSTANTS_DIR
    editable = {source for source, _ in inputs.editable}
    details: dict[str, dict[str, Any]] = {}
    units = list(zip(inputs.as_preprocessed, inputs.verify, inputs.clang_views, inputs.project_text, strict=True))
    for as_preprocessed, checked, view, (source, agreement) in reversed(units):
        target = Path(as_preprocessed).relative_to(build / VERIFY_DIR)
        unit = ConstantsOfAUnit(ctx, limits, view, directory, target, source in editable, invoke)
        found = unit.certified(agreement, Path(checked).read_bytes().decode("utf-8"))
        if isinstance(found, ToolProblem):
            return found
        details[source] = found.detail()
    return details
