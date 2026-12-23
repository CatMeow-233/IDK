from __future__ import annotations

from pathlib import Path

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.harness_view import harness_view_argv
from leanc.backends.cbmc.text_agreement import CLANG_TOOL, Agreement, ComparedUnit, TextProblem, clang_text, project_text_agreement
from leanc.backends.inductive.problems import BuildProblem, timed_out, tool_error
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome

__all__ = ["CLANG_NOT_FOUND", "harness_text_agreement"]

TEXT_SUBDIR = "project_text"
INCLUDE_LIST_NAME = "harness.includes.txt"
IR_INPUT_NAME = "harness.i"
CLANG_NOT_FOUND = "clang is not available to compare the inductive harness text it reads with the text CBMC checks"


def harness_text_agreement(steps: ToolSteps, root: Path, harness: str, text: str) -> Agreement | BuildProblem:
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
        return timed_out(agreement.summary) if agreement.outcome is Outcome.TIMEOUT else tool_error(agreement.summary)
    if isinstance(agreement, TextProblem):
        return BuildProblem(Outcome.ERROR, Reason.PROJECT_TEXT_DIFFERS, agreement.reason, location=agreement.location)
    return agreement
