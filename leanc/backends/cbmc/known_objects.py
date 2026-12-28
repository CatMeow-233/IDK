from __future__ import annotations

from dataclasses import dataclass, replace

from leanc.backends.cbmc.exact_stores import hold_lost_stores
from leanc.backends.cbmc.execution import MEMORY_REMEDY, CbmcRun, ToolProblem, ran_out_of_memory
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.program_inputs import checked_program, with_pointer_checks
from leanc.backends.cbmc.unknown_pointers import FROM_A_CLEARED_BLOCK, UNKNOWN_POINTERS_DETAIL, listed, unknown_pointers, unproved_pointers
from leanc.backends.cbmc.verdict_runs import run_for_the_verdict
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.pointer_bytes import CopiedPointers, copied_pointers

__all__ = ["SecondRun", "run_with_known_objects"]

POINTER_RUN = HeldProblemKind(
    detail_key="pointer_run_problem",
    consequence="the second run, which checks every pointer that the program uses, gave no result, so this gate cannot pass",
)
OUT_OF_MEMORY = f"CBMC (pointers run) ran out of memory (verification.memory_mb={{memory_mb}}); {MEMORY_REMEDY}"
WHY_A_SECOND_RUN = (
    "{problem}. CBMC does not know every object behind {pointers}, so the program needs this second run, which checks every pointer and "
    "takes longer; {first}. Raise timeout_s or memory_mb, or let the harness build a smaller structure"
)
NOTHING_WRONG, MAY_BE_WRONG = "the first run found nothing wrong", "what the first run reports may come from such a pointer"


@dataclass(frozen=True)
class SecondRun:
    ways: tuple[PointerChecks, ...]
    may_be_numbers: bool

    @classmethod
    def of(cls, copied: CopiedPointers, *, is_refused: bool) -> SecondRun:
        if not copied.names:
            return cls((PointerChecks.EVERY_ACCESS,), not is_refused)
        if is_refused and (copied.in_bytes or copied.in_parts):
            return cls((PointerChecks.COPIED_BESIDE_AN_OPEN_POINTER,), may_be_numbers=False)
        without_offsets = () if copied.in_parts else (PointerChecks.WITHOUT_OFFSETS,)
        return cls((PointerChecks.COPIED_POINTERS, *without_offsets), may_be_numbers=True)


def _checked_run(gate: CbmcGate, checks: PointerChecks, *, may_be_numbers: bool) -> CbmcRun | ToolProblem | list[Location]:
    as_written, checked = gate.inputs, with_pointer_checks(gate.ctx, gate.inputs, checks)
    if checked is None:
        return []
    gate.inputs = checked
    run, problem = run_for_the_verdict(gate, "pointers")
    if problem is None and ran_out_of_memory(run):
        problem = ToolProblem(Outcome.ERROR, OUT_OF_MEMORY.format(memory_mb=gate.limits.memory_mb))
    results = [] if problem else run.output.results
    failed = [item for item in results if item.get("description") in (NOT_NULL, KNOWN_OBJECT) and item.get("status") != PROPERTY_HOLDS]
    if problem is None and not failed and not unproved_pointers(run.output.messages, checked.trees, may_be_numbers=may_be_numbers):
        gate.runs["verify"] = run
        hold_lost_stores(gate, run)
        return run
    gate.inputs = as_written
    places = [location_from_cbmc(item.get("sourceLocation")) for item in failed]
    return problem or [place for place in places if place is not None]


def run_with_known_objects(gate: CbmcGate, run: CbmcRun) -> CbmcRun:
    messages, trees = run.output.messages, gate.inputs.trees
    holds = all(result.get("status") == PROPERTY_HOLDS for result in run.output.results)
    copied = copied_pointers(trees or ()) if gate.inputs.unconverted is None else CopiedPointers()
    found = unknown_pointers(messages, trees, through_no_object=bool(copied.names)) + copied.listed()
    second = SecondRun.of(copied, is_refused=bool(unknown_pointers(messages, trees, branches_choose=False)))
    checked: CbmcRun | ToolProblem | list[Location] = []
    names_pointers = gate.inputs.unconverted is None and checked_program(gate.ctx).names_pointers_in_unions
    for checks in second.ways if copied.names or (found and (holds or names_pointers)) else ():
        checked = _checked_run(gate, checks, may_be_numbers=second.may_be_numbers)
        if not isinstance(checked, list):
            break
    if isinstance(checked, CbmcRun):
        return checked
    if isinstance(checked, ToolProblem):
        gate.details[UNKNOWN_POINTERS_DETAIL] += found
        first = NOTHING_WRONG if holds else MAY_BE_WRONG
        why = WHY_A_SECOND_RUN.format(problem=checked.summary, pointers=listed(found), first=first) + FROM_A_CLEARED_BLOCK * gate.clears_blocks_of_any_size
        gate.hold_problem(POINTER_RUN, replace(checked, summary=why))
    else:
        gate.refuse_pointers(found, checked, are_copied=bool(copied.names))
    return run
