from __future__ import annotations

from pathlib import Path

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.text_agreement import (
    CLANG_TOOL, Agreement, ClangRun, ClangView, ComparedUnit, TextProblem, clang_text, project_text_agreement,
)
from leanc.backends.inductive.problems import BuildProblem, timed_out, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome

__all__ = ["CLANG_NOT_FOUND", "clang_view_of_the_harness", "harness_text_agreement"]

TEXT_SUBDIR = "project_text"
INCLUDE_LIST_NAME = "harness.includes.txt"
IR_INPUT_NAME = "harness.i"
CLANG_NOT_FOUND = "clang is not available to compare the inductive harness text it reads with the text CBMC checks"


def _clang_run(steps: ToolSteps) -> ClangRun:
    def run(label: str, argv: list[str]) -> ProcResult:
        return steps.run(CLANG_TOOL, label, argv).proc

    return run


def _as_build_problem(problem: ToolProblem) -> BuildProblem:
    return timed_out(problem.summary) if problem.outcome is Outcome.TIMEOUT else tool_error(problem.summary)


def clang_view_of_the_harness(steps: ToolSteps, root: Path, harness: str, text: str) -> ClangView | BuildProblem:
    ctx = steps.ctx
    if not ctx.tools.clang:
        return tool_error(CLANG_NOT_FOUND)
    directory = root / TEXT_SUBDIR
    view_argv = harness_view_argv(ctx.tools.clang, ctx, harness)
    unit = ComparedUnit(harness, view_argv, text, directory / INCLUDE_LIST_NAME, directory / IR_INPUT_NAME)
    read = clang_text(ctx, steps.limits, unit, _clang_run(steps))
    return _as_build_problem(read) if isinstance(read, ToolProblem) else ClangView(unit, read)


def harness_text_agreement(steps: ToolSteps, view: ClangView) -> Agreement | BuildProblem:
    agreement = project_text_agreement(steps.ctx, steps.limits, view.unit, view.text, _clang_run(steps))
    if isinstance(agreement, ToolProblem):
        return _as_build_problem(agreement)
    if isinstance(agreement, TextProblem):
        return BuildProblem(Outcome.ERROR, Reason.PROJECT_TEXT_DIFFERS, agreement.reason, location=agreement.location)
    return agreement
