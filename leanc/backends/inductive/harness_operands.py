from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from leanc.backends.cbmc.evaluation_order import OpenOrder, open_order
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.operand_conversions import ClangRunner, operands_converted, unit_tree, with_arrays_handed_over
from leanc.backends.cbmc.program_inputs import checked_program
from leanc.backends.cbmc.text_agreement import CLANG_TOOL
from leanc.backends.cbmc.vacuity_divergence import normalised_vacuity_text
from leanc.backends.inductive.problems import BuildProblem, of_the_tool, tool_error
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.runner import Limits, ProcResult
from leanc.rules.array_flows import concerns, followed_slots
from leanc.rules.clang_nodes import Unit
from leanc.specs.model import MANDATORY_CHECKS

__all__ = ["ConvertedHarness", "converted_harness", "editable_tree"]

OPERANDS_DIR = "operands"
LITERALS = "literals"
NO_POINTER_CHECKS = "has an access through a pointer that Lean C cannot check"
NOT_TOLD_TO_THE_EDITABLE_CODE = {
    "member_arrays": "the inductive harness has a struct with an array of {parts}, which no unit of the cbmc gate has; Lean C reads "
    "the editable code there and did not learn that its pointers may point into such an array; declare the struct in a header that the cbmc "
    "harness includes too, or, for a struct of a system header, declare an object of it in the cbmc harness",
    LITERALS: "the inductive harness keeps or passes on {parts}, and no unit of the cbmc gate has a string literal that a pointer keeps; "
    "Lean C puts the checks for writes to string literals into the editable code there; initialise an array with the string "
    "(`const char text[] = \"...\";`)",
    "writers_used_as_values": "the inductive harness uses {parts} as a value, and no unit of the cbmc gate does; Lean C puts the checks for "
    "writes to string literals into the editable code there; call the library function by its name",
}


@dataclass(frozen=True)
class ConvertedHarness:
    texts: Mapping[BuildMode, str]
    tree: Unit
    order: OpenOrder
    literals: frozenset[str]
    hands_more_arrays_over: bool = False


def _clang(steps: ToolSteps) -> ClangRunner:
    def run(what: str, argv: list[str], limits: Limits) -> ProcResult:
        return steps.run(CLANG_TOOL, what, argv, dump_limits=limits).proc

    return run


def editable_tree(steps: ToolSteps, root: Path, source: str, text: str) -> Unit | BuildProblem:
    tree = unit_tree(steps.ctx, steps.limits, source, text, root / OPERANDS_DIR, _clang(steps))
    return of_the_tool(tree) if isinstance(tree, ToolProblem) else tree


def converted_harness(
    steps: ToolSteps, root: Path, harness: str, with_probes: str, editable: Sequence[Unit] = (), *, pointer_checks: bool = False
) -> ConvertedHarness | BuildProblem:
    read = operands_converted(steps.ctx, steps.limits, harness, with_probes, root / OPERANDS_DIR, _clang(steps), MANDATORY_CHECKS)
    elsewhere = checked_program(steps.ctx)
    [read] = with_arrays_handed_over([read], elsewhere.array_flows)
    program = elsewhere | read.tells
    only_here = followed_slots(program.array_flows) - followed_slots(elsewhere.array_flows)
    order = OpenOrder(()) if read.tree is None else open_order([*editable, read.tree]).without_a_check(elsewhere.order_checks, harness)
    read = read.with_order_checks(order.checks_in(harness))
    checked = read.with_pointer_checks if pointer_checks else read
    if checked is None:
        return tool_error(f"{harness} {NO_POINTER_CHECKS}")
    text = checked.text_beside(program)
    if isinstance(text, ToolProblem):
        return of_the_tool(text)
    has_literal_checks = bool(elsewhere.literals)
    for part, problem in NOT_TOLD_TO_THE_EDITABLE_CODE.items():
        unread = getattr(read.tells, part) - getattr(elsewhere, part)
        if unread and not (part == LITERALS and has_literal_checks):
            return tool_error(problem.format(parts=", ".join(sorted(unread))))
    texts = {BuildMode.VERIFY: normalised_vacuity_text(text), BuildMode.VACUITY: text}
    return ConvertedHarness(texts, read.tree, order, program.literals, concerns(elsewhere.array_flows, only_here))
