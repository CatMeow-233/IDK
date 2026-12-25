from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.operand_conversions import ClangRunner, operands_converted, unit_tree
from leanc.backends.cbmc.program_inputs import checked_member_arrays
from leanc.backends.cbmc.text_agreement import CLANG_TOOL
from leanc.backends.cbmc.vacuity_divergence import normalised_vacuity_text
from leanc.backends.inductive.problems import BuildProblem, of_the_tool, tool_error
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.runner import Limits, ProcResult
from leanc.rules.clang_nodes import Unit
from leanc.specs.model import MANDATORY_CHECKS

__all__ = ["ConvertedHarness", "converted_harness", "editable_tree"]

OPERANDS_DIR = "operands"
NO_POINTER_CHECKS = "has an access through a pointer that Lean C cannot check"
OWN_MEMBER_ARRAYS = (
    "the inductive harness declares a struct with an array of {kinds}, which no unit of the cbmc gate does; Lean C reads the editable "
    "code there and did not learn that its pointers may point into such an array; declare the struct in a header that the cbmc harness "
    "includes too"
)


@dataclass(frozen=True)
class ConvertedHarness:
    texts: Mapping[BuildMode, str]
    tree: Unit


def _clang(steps: ToolSteps) -> ClangRunner:
    def run(what: str, argv: list[str], limits: Limits) -> ProcResult:
        return steps.run(CLANG_TOOL, what, argv, dump_limits=limits).proc

    return run


def editable_tree(steps: ToolSteps, root: Path, source: str, text: str) -> Unit | BuildProblem:
    tree = unit_tree(steps.ctx, steps.limits, source, text, root / OPERANDS_DIR, _clang(steps))
    return of_the_tool(tree) if isinstance(tree, ToolProblem) else tree


def converted_harness(
    steps: ToolSteps, root: Path, harness: str, with_probes: str, *, pointer_checks: bool = False
) -> ConvertedHarness | BuildProblem:
    read = operands_converted(steps.ctx, steps.limits, harness, with_probes, root / OPERANDS_DIR, _clang(steps), MANDATORY_CHECKS)
    elsewhere = checked_member_arrays(steps.ctx)
    checked = read.with_pointer_checks if pointer_checks else read
    if checked is None:
        return tool_error(f"{harness} {NO_POINTER_CHECKS}")
    text = checked.text_beside(elsewhere | read.member_arrays)
    if isinstance(text, ToolProblem):
        return of_the_tool(text)
    unread = read.member_arrays - elsewhere
    if unread:
        return tool_error(OWN_MEMBER_ARRAYS.format(kinds=", ".join(sorted(unread))))
    return ConvertedHarness({BuildMode.VERIFY: normalised_vacuity_text(text), BuildMode.VACUITY: text}, read.tree)
