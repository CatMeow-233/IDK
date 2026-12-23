from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from leanc.backends.cbmc.enum_conversions import enum_operands_converted
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.text_agreement import CLANG_TOOL
from leanc.backends.cbmc.vacuity_divergence import normalised_vacuity_text
from leanc.backends.inductive.problems import BuildProblem, timed_out, tool_error
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.rules.enum_operands import may_read_enums_differently

__all__ = ["converted_harness_texts"]

ENUM_OPERANDS_DIR = "enum_operands"


def converted_harness_texts(
    steps: ToolSteps, root: Path, harness: str, with_probes: str
) -> Mapping[BuildMode, str] | BuildProblem:
    def run(what: str, argv: list[str], limits: Limits) -> ProcResult:
        return steps.run(CLANG_TOOL, what, argv, dump_limits=limits).proc

    text: str | ToolProblem = with_probes
    if may_read_enums_differently(with_probes):
        text = enum_operands_converted(steps.ctx, steps.limits, harness, with_probes, root / ENUM_OPERANDS_DIR, run)
    if isinstance(text, ToolProblem):
        return timed_out(text.summary) if text.outcome is Outcome.TIMEOUT else tool_error(text.summary)
    return {BuildMode.VERIFY: normalised_vacuity_text(text), BuildMode.VACUITY: text}
