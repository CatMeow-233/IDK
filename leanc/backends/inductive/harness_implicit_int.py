from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.implicit_int import GCC_TOOL, LOG_NAME, PLAIN_LOCALE, CheckedText, check_implicit_int_texts
from leanc.backends.inductive.problems import BuildProblem, assigned_conditions_problem, timed_out, tool_error
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome

__all__ = ["CHECK_SUBDIR", "UNCHECKED_HARNESS", "harness_implicit_int_problem", "implicit_int_label"]

CHECK_SUBDIR = "implicit_int"
CHECKED_UNIT_NAME = "harness.i"
UNCHECKED_HARNESS = "is not free of implicit-int declarations as far as gcc can tell, so no inductive verdict is possible"


def implicit_int_label(mode: BuildMode) -> str:
    return f"{LOG_NAME} {mode.value} harness"


@dataclass(frozen=True)
class _StepRunner:
    steps: ToolSteps

    def __call__(self, checked: CheckedText, argv: list[str]) -> ProcResult:
        return self.steps.run(GCC_TOOL, checked.log_label, argv, env_extra=PLAIN_LOCALE).proc


def _checked(root: Path, harness: str, mode: BuildMode, text: str) -> CheckedText:
    return CheckedText(
        described=f"the inductive harness {harness} ({mode.value} build)",
        log_label=implicit_int_label(mode),
        text=text,
        copy=root / CHECK_SUBDIR / mode.value / CHECKED_UNIT_NAME,
    )


def harness_implicit_int_problem(
    steps: ToolSteps, root: Path, harness: str, texts: Mapping[BuildMode, str]
) -> BuildProblem | None:
    checked = [_checked(root, harness, mode, text) for mode, text in texts.items()]
    result = check_implicit_int_texts(steps.ctx, steps.limits, checked, _StepRunner(steps))
    if isinstance(result, ToolProblem):
        return timed_out(result.summary) if result.outcome is Outcome.TIMEOUT else tool_error(result.summary)
    reasons = result.gap_reasons()
    if not reasons:
        return assigned_conditions_problem(steps.ctx.spec, result.assigned_conditions)
    location = result.findings[0].location() if result.findings else None
    return tool_error(f"the inductive harness {harness} {UNCHECKED_HARNESS}", reasons, location)
