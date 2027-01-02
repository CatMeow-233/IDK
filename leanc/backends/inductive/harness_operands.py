from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from leanc.backends.cbmc.evaluation_order import OpenOrder, open_order
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.operand_conversions import (
    OPERAND_RULE_ID, ClangRunner, array_length_problem, operands_converted, unit_tree, with_arrays_handed_over,
)
from leanc.backends.cbmc.program_inputs import checked_program
from leanc.backends.cbmc.text_agreement import CLANG_TOOL
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_POINTER_RULE_ID
from leanc.backends.cbmc.vacuity_divergence import normalised_vacuity_text
from leanc.backends.inductive.problems import BuildProblem, of_the_tool, refused
from leanc.backends.inductive.program import BuildMode
from leanc.backends.inductive.steps import ToolSteps
from leanc.foundation.runner import Limits, ProcResult
from leanc.rules.array_flows import concerns, followed_slots
from leanc.rules.array_lengths import lengths_by_name, listed_for
from leanc.rules.bit_field_writes import written_with_their_structs
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import RefusedCode
from leanc.rules.constant_objects import name_in_the_source, without_objects_of
from leanc.rules.loop_callees import functions_loops_may_run
from leanc.rules.pointer_stores import LostStore
from leanc.specs.model import MANDATORY_CHECKS

__all__ = ["ConvertedHarness", "converted_harness", "editable_tree"]

OPERANDS_DIR = "operands"
LITERALS = "literals"
NO_POINTER_CHECKS = "has an access through a pointer that Lean C cannot check"
NOT_TOLD_TO_THE_EDITABLE_CODE = {
    "member_arrays": "the inductive harness has a struct with an array of {parts}, which no unit of the cbmc gate has; Lean C reads "
    "the editable code there and did not learn that its pointers may point into such an array; declare the struct in a header that the cbmc "
    "harness includes too, or, for a struct of a system header, declare an object of it in the cbmc harness",
    LITERALS: "the inductive harness keeps or passes on {parts}, and no unit of the cbmc gate has a string literal or a const object that a "
    "pointer keeps; Lean C puts the checks for writes to them into the editable code there; make it a variable of main() "
    "(`const char text[] = \"...\";` without static)",
    "writers_used_as_values": "the inductive harness uses {parts} as a value, and no unit of the cbmc gate does; Lean C puts the checks for "
    "writes to string literals and const objects into the editable code there; call the library function by its name",
}
BYTES_NOT_TOLD = (
    "the inductive harness passes an object that holds a _Bool, or other bytes, to editable code that may store any byte in the _Bool, and the "
    "harness of the cbmc gate does not; Lean C puts the checks for such a _Bool into the editable code there; pass the same objects there"
)

POINTERS_NOT_TOLD = (
    "a function can be called again while it uses the address of an object of its own that holds a union with pointers, and only the inductive "
    "harness makes these calls; Lean C decides by them how CBMC reads such unions in the editable code; make the same calls in the harness of the "
    "cbmc gate"
)


@dataclass(frozen=True)
class ConvertedHarness:
    texts: Mapping[BuildMode, str]
    tree: Unit
    order: OpenOrder
    literals: frozenset[str] | None
    hands_more_arrays_over: bool = False
    untold_literals: BuildProblem | None = None


def _clang(steps: ToolSteps) -> ClangRunner:
    def run(what: str, argv: list[str], limits: Limits) -> ProcResult:
        return steps.run(CLANG_TOOL, what, argv, dump_limits=limits).proc

    return run


def editable_tree(steps: ToolSteps, root: Path, source: str, text: str) -> Unit | BuildProblem:
    known = lengths_by_name(checked_program(steps.ctx).array_lengths)
    tree = unit_tree(steps.ctx, steps.limits, source, text, root / OPERANDS_DIR, _clang(steps), known)
    return of_the_tool(tree) if isinstance(tree, ToolProblem) else tree


def converted_harness(
    steps: ToolSteps, root: Path, harness: str, with_probes: str, editable: Sequence[Unit] = (), checks: PointerChecks = PointerChecks.NONE,
    lost: Collection[LostStore] = (),
) -> ConvertedHarness | BuildProblem:
    elsewhere = checked_program(steps.ctx)
    lengths = frozenset().union(*(listed_for(unit.declarations, elsewhere.array_lengths) for unit in editable))
    known = lengths_by_name(lengths)
    read = operands_converted(steps.ctx, steps.limits, harness, with_probes, root / OPERANDS_DIR, _clang(steps), MANDATORY_CHECKS, known)
    of_the_lengths = array_length_problem([*editable, read.tree], lengths | read.tells.array_lengths) if isinstance(read.checked, str) else None
    if of_the_lengths is not None:
        return of_the_tool(of_the_lengths)
    [read] = with_arrays_handed_over([read], elsewhere.array_flows)
    program = replace(elsewhere | read.tells, unions_that_start_open=elsewhere.unions_that_start_open)
    only_here = followed_slots(program.array_flows) - followed_slots(elsewhere.array_flows)
    order = OpenOrder(()) if read.tree is None else open_order([*editable, read.tree]).without_a_check(elsewhere.order_checks, harness)
    if read.tree is not None and isinstance(read.checked, str):
        whole_structs = written_with_their_structs(read.tree, functions_loops_may_run([*editable, read.tree], steps.ctx.spec.sources.editable))
        try:
            read = read.with_loop_names(whole_structs, program)
        except RefusedCode as crossing:
            return refused(OPERAND_RULE_ID, f"{harness}: {crossing}")
    read = read.with_order_checks(order.checks_in(harness))
    checked = read.with_pointer_checks(checks)
    if checked is None:
        return refused(UNKNOWN_POINTER_RULE_ID, f"{harness} {NO_POINTER_CHECKS}")
    text = (checked.with_exact_stores(lost) if lost else checked).text_beside(program)
    if isinstance(text, ToolProblem):
        return of_the_tool(text)
    has_literal_checks = bool(elsewhere.literals)
    untold: dict[str, BuildProblem] = {}
    for part, problem in NOT_TOLD_TO_THE_EDITABLE_CODE.items():
        unread = getattr(read.tells, part) - getattr(elsewhere, part)
        if unread and not (part == LITERALS and has_literal_checks):
            untold[part] = refused(OPERAND_RULE_ID, problem.format(parts=", ".join(sorted(map(name_in_the_source, unread)))))
    untold_literals = untold.pop(LITERALS, None)
    if untold:
        return next(iter(untold.values()))
    if elsewhere.names_pointers_in_unions and not program.names_pointers_in_unions:
        return refused(OPERAND_RULE_ID, POINTERS_NOT_TOLD)
    if program.bytes_in_truth_values and not elsewhere.bytes_in_truth_values:
        return refused(OPERAND_RULE_ID, BYTES_NOT_TOLD)
    texts = {BuildMode.VERIFY: normalised_vacuity_text(text), BuildMode.VACUITY: text}
    kept = without_objects_of(steps.ctx.spec.verification.harness, elsewhere.literals) | read.tells.literals
    literals = kept if has_literal_checks or untold_literals else None
    return ConvertedHarness(texts, read.tree, order, literals, concerns(elsewhere.array_flows, only_here), untold_literals)
