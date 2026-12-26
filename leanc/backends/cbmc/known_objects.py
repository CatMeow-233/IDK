from __future__ import annotations

from dataclasses import replace

from leanc.backends.cbmc.execution import MEMORY_REMEDY, CbmcRun, ToolProblem, ran_out_of_memory
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.operand_conversions import PointerChecks
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.program_inputs import with_pointer_checks
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_POINTERS_DETAIL, listed, unknown_pointers
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.pointer_bytes import copied_pointer_bytes

__all__ = ["run_with_known_objects"]

POINTER_RUN = HeldProblemKind(
    detail_key="pointer_run_problem",
    consequence="the second run, which checks every pointer that the program uses, gave no result, so this gate cannot pass",
)
OUT_OF_MEMORY = f"CBMC (pointers run) ran out of memory (verification.memory_mb={{memory_mb}}); {MEMORY_REMEDY}"
WHY_A_SECOND_RUN = (
    "{problem}. CBMC does not know every object behind {pointers}, so the program needs this second run, which checks every pointer and "
    "takes longer; the first run found nothing wrong. Raise timeout_s or memory_mb, or let the harness build a smaller structure"
)


def _checked_run(gate: CbmcGate, checks: PointerChecks) -> CbmcRun | ToolProblem | list[Location]:
    as_written, checked = gate.inputs, with_pointer_checks(gate.ctx, gate.inputs, checks)
    if checked is None:
        return []
    gate.inputs = checked
    run, problem = gate.execute_checked("pointers")
    if problem is None and ran_out_of_memory(run):
        problem = ToolProblem(Outcome.ERROR, OUT_OF_MEMORY.format(memory_mb=gate.limits.memory_mb))
    results = None if problem else gate.results_that_count(run)
    failed = [item for item in results or [] if item.get("description") in (NOT_NULL, KNOWN_OBJECT) and item.get("status") != PROPERTY_HOLDS]
    if results is not None and not failed and not unknown_pointers(run.output.messages, checked.trees, has_checks=True):
        run.output.results = results
        gate.runs["verify"] = run
        return run
    gate.inputs = as_written
    places = [location_from_cbmc(item.get("sourceLocation")) for item in failed]
    return problem or [place for place in places if place is not None]


def run_with_known_objects(gate: CbmcGate, run: CbmcRun) -> CbmcRun:
    holds = all(result.get("status") == PROPERTY_HOLDS for result in run.output.results)
    copied = copied_pointer_bytes(gate.inputs.trees or ()) if gate.inputs.unconverted is None else []
    found = unknown_pointers(run.output.messages, gate.inputs.trees) + copied
    checked = _checked_run(gate, PointerChecks.of(copied)) if (holds and found) or copied else []
    if isinstance(checked, CbmcRun):
        return checked
    if isinstance(checked, ToolProblem):
        gate.details[UNKNOWN_POINTERS_DETAIL] += found
        gate.hold_problem(POINTER_RUN, replace(checked, summary=WHY_A_SECOND_RUN.format(problem=checked.summary, pointers=listed(found))))
    else:
        gate.refuse_pointers(found, checked)
    return run
