from __future__ import annotations

from pathlib import Path
from typing import NamedTuple

from leanc.backends.cbmc.constant_agreement import CONSTANTS_DIR, ConstantsOfAUnit
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.text_agreement import (
    CLANG_TOOL, Agreement, ClangView, ComparedUnit, TextProblem, clang_text, project_text_agreement,
)
from leanc.backends.inductive.problems import BuildProblem, timed_out, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome

__all__ = ["CLANG_NOT_FOUND", "ComparedHarness", "harness_constant_problem", "harness_text_agreement"]

TEXT_SUBDIR = "project_text"
INCLUDE_LIST_NAME = "harness.includes.txt"
IR_INPUT_NAME = "harness.i"
CLANG_NOT_FOUND = "clang is not available to compare the inductive harness text it reads with the text CBMC checks"


class ComparedHarness(NamedTuple):
    view: ClangView
    agreement: Agreement


def harness_text_agreement(steps: ToolSteps, root: Path, harness: str, text: str) -> ComparedHarness | BuildProblem:
    ctx = steps.ctx
    if not ctx.tools.clang:
        return tool_error(CLANG_NOT_FOUND)
    directory = root / TEXT_SUBDIR
    view_argv = harness_view_argv(ctx.tools.clang, ctx, harness)
    unit = ComparedUnit(harness, view_argv, text, directory / INCLUDE_LIST_NAME, directory / IR_INPUT_NAME)

    def run(label: str, argv: list[str]) -> ProcResult:
        return steps.run(CLANG_TOOL, label, argv).proc

    view = clang_text(ctx, steps.limits, unit, run)
    agreement = view if isinstance(view, ToolProblem) else project_text_agreement(ctx, steps.limits, unit, view, run)
    if isinstance(agreement, ToolProblem):
        return _stopped(agreement)
    if isinstance(agreement, TextProblem):
        return BuildProblem(Outcome.ERROR, Reason.PROJECT_TEXT_DIFFERS, agreement.reason, location=agreement.location)
    return ComparedHarness(ClangView(unit, view), agreement)


def harness_constant_problem(steps: ToolSteps, root: Path, harness: ComparedHarness, verified_text: str) -> BuildProblem | None:
    def run(tool: str, label: str, argv: list[str]) -> ProcResult:
        return steps.run(tool, label, argv).proc

    directory = root / CONSTANTS_DIR
    unit = ConstantsOfAUnit(steps.ctx, steps.limits, harness.view, directory, Path(IR_INPUT_NAME), layouts_are_compared=False, invoke=run)
    found = unit.certified(harness.agreement, verified_text)
    return _stopped(found) if isinstance(found, ToolProblem) else None


def _stopped(problem: ToolProblem) -> BuildProblem:
    return timed_out(problem.summary) if problem.outcome is Outcome.TIMEOUT else tool_error(problem.summary)
