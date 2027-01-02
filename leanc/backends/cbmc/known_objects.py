from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import islice
from typing import NamedTuple

from leanc.backends.cbmc.argv import APPROVED_BOUNDS, Mode, build_cbmc_argv
from leanc.backends.cbmc.bounded_runs import SHARE_OF_THE_TIME_LIMIT
from leanc.backends.cbmc.exact_stores import hold_lost_stores
from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, MEMORY_REMEDY, TOOL, CbmcRun, ToolProblem, ran_out_of_memory, snapshot_cwd
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.insertions import PointerChecks
from leanc.backends.cbmc.known_zeros import keep_the_zeros
from leanc.backends.cbmc.output import PROPERTY_HOLDS, parse_cbmc_json
from leanc.backends.cbmc.program_inputs import checked_program, with_pointer_checks
from leanc.backends.cbmc.unknown_pointers import (
    FROM_A_CLEARED_BLOCK, UNKNOWN_POINTERS_DETAIL, Proof, listed, unknown_pointers, unproved_pointers,
)
from leanc.backends.cbmc.verdict_runs import run_for_the_verdict
from leanc.backends.counterexample.locations import location_from_cbmc
from leanc.foundation.models import Location
from leanc.foundation.status import Outcome
from leanc.rules.clang_nodes import Unit
from leanc.rules.cut_pointers import may_cut_a_pointer, ways_to_cut_a_pointer
from leanc.rules.inserted_checks import KNOWN_OBJECT, NOT_NULL
from leanc.rules.known_forms import Doubt
from leanc.rules.pointer_bytes import CopiedPointers, copied_pointers

__all__ = ["SecondRun", "run_with_known_objects", "second_run"]

POINTER_RUN = HeldProblemKind(
    detail_key="pointer_run_problem",
    consequence="the second run, which checks every pointer that the program uses, gave no result, so this gate cannot pass",
)
OUT_OF_MEMORY = f"CBMC (pointers run) ran out of memory (verification.memory_mb={{memory_mb}}); {MEMORY_REMEDY}"
WHY_A_SECOND_RUN = (
    "{problem}. CBMC does not know every object behind {pointers}, so the program needs this second run, which checks every pointer and "
    "takes longer; {first}. Raise timeout_s or memory_mb, or let the harness build a smaller structure"
)
NOT_SHOWN_AGAIN_RULE_ID = "violation-not-shown-again"
NOT_SHOWN_AGAIN = (
    "the first run reported {violations}; a run that proves the object and the element of every pointer finds nothing wrong there, so this is not "
    "shown to be a counterexample"
)
ONLY_SYMEX, BEHIND_THE_SETS = "--program-only", "\nProgram constraints:\n"
SETS_NOTE = "the pointers without a known object at the approved loop bounds; no verdict comes from this run"
NOT_LISTED = "a pointer in the rounds that only the approved loop bounds unroll (CBMC did not list them in time)"
NOTHING_WRONG, MAY_BE_WRONG = "the first run found nothing wrong", "what the first run reports may come from such a pointer"


@dataclass(frozen=True)
class SecondRun:
    ways: tuple[PointerChecks, ...]
    proof: Proof
    ways_to_a_violation: tuple[PointerChecks, ...] = ()
    cut_by: tuple[Doubt, ...] = ()

    @classmethod
    def of(cls, copied: CopiedPointers, *, is_refused: bool, may_be_cut: bool) -> SecondRun:
        is_copied_in_parts = copied.in_bytes or copied.in_parts
        may_be_cut = is_copied_in_parts or may_be_cut
        beside_a_cut_pointer = is_refused and may_be_cut
        if not copied.exist:
            of_all = Proof.OF_WHOLE_NUMBERS if may_be_cut else Proof.OF_EVERY_POINTER
            return cls((PointerChecks.EVERY_ACCESS,), Proof.BESIDE_A_CUT_POINTER if beside_a_cut_pointer else of_all)
        ways = (PointerChecks.COPIED_POINTERS,) if copied.in_parts else (PointerChecks.COPIED_POINTERS, PointerChecks.WITHOUT_OFFSETS)
        if beside_a_cut_pointer:
            to_a_violation = () if is_copied_in_parts else ways
            return cls((PointerChecks.COPIED_BESIDE_AN_OPEN_POINTER,), Proof.BESIDE_A_CUT_POINTER, to_a_violation)
        return cls(ways, Proof.OF_WHOLE_NUMBERS)


def second_run(
    copied: CopiedPointers, messages: Iterable[dict], units: Sequence[Unit] | None, array_flows: Collection[str], *, is_refused: bool = False,
) -> SecondRun:
    is_refused = is_refused or bool(unknown_pointers(messages, units, branches_choose=False))
    cut_by = tuple(islice(ways_to_cut_a_pointer(units or (), array_flows), MAX_LISTED_ITEMS))
    return replace(SecondRun.of(copied, is_refused=is_refused, may_be_cut=bool(cut_by)), cut_by=cut_by)


class _Unproved(NamedTuple):
    places: tuple[Location, ...] = ()
    finds_nothing: CbmcRun | None = None


def _holds(run: CbmcRun) -> bool:
    return all(result.get("status") == PROPERTY_HOLDS for result in run.output.results)


def _checked_run(gate: CbmcGate, checks: PointerChecks, proof: Proof, *, may_pass: bool = True) -> CbmcRun | ToolProblem | _Unproved:
    as_written, checked = gate.inputs, with_pointer_checks(gate.ctx, gate.inputs, checks)
    if checked is None:
        return _Unproved()
    gate.inputs = checked
    run, problem = run_for_the_verdict(gate, "pointers")
    if problem is None and ran_out_of_memory(run):
        problem = ToolProblem(Outcome.ERROR, OUT_OF_MEMORY.format(memory_mb=gate.limits.memory_mb))
    results = [] if problem else run.output.results
    failed = [item for item in results if item.get("description") in (NOT_NULL, KNOWN_OBJECT) and item.get("status") != PROPERTY_HOLDS]
    is_proved = problem is None and not failed and not unproved_pointers(run.output.messages, checked.trees, proof)
    if is_proved and (may_pass or not _holds(run)):
        gate.runs["verify"] = run
        hold_lost_stores(gate, run)
        return run
    gate.inputs = as_written
    places = (location_from_cbmc(item.get("sourceLocation")) for item in failed)
    return problem or _Unproved(tuple(place for place in places if place is not None), run if is_proved else None)


def _shown_only_at_first(gate: CbmcGate, first: CbmcRun, later: CbmcRun) -> CbmcRun:
    violated = [result for result in first.output.results if result.get("status") != PROPERTY_HOLDS]
    places = (location_from_cbmc(result.get("sourceLocation")) for result in violated)
    shown = [f"{result.get('description')}{f' at {place.short()}' if place else ''}" for result, place in zip(violated, places)]
    gate.gap_reasons.append(NOT_SHOWN_AGAIN.format(violations=listed(shown)))
    gate.warn(NOT_SHOWN_AGAIN_RULE_ID, gate.gap_reasons[-1])
    gate.runs["verify"] = later
    return later


def _sets_at_the_approved_bounds(gate: CbmcGate, mode: Mode) -> list[dict] | None:
    of_the_run = gate.inputs
    gate.use_bounds(APPROVED_BOUNDS)
    keep_the_zeros(gate)
    argv = build_cbmc_argv(gate.ctx, mode=mode, inputs=gate.inputs.for_mode(mode), needs_every_check=gate.inputs.need_every_check)
    gate.inputs = of_the_run
    limits = replace(gate.limits, timeout_s=SHARE_OF_THE_TIME_LIMIT * gate.limits.timeout_s, drops_indentation=True)
    proc = gate.ctx.run([*argv, ONLY_SYMEX], limits=limits, cwd=snapshot_cwd(gate.ctx))
    gate.used_s += proc.cpu_s
    gate.invocations.append(proc.to_invocation(TOOL, note=SETS_NOTE))
    listed, is_complete, _ = proc.stdout.partition(BEHIND_THE_SETS)
    messages, problem = parse_cbmc_json(f"{listed}]")
    return messages if is_complete and problem is None else None


def run_with_known_objects(gate: CbmcGate, run: CbmcRun) -> CbmcRun:
    messages, trees, program = run.output.messages, gate.inputs.trees, checked_program(gate.ctx)
    holds, is_converted, is_listed = _holds(run), gate.inputs.unconverted is None, True
    copied = copied_pointers(trees or ()) if is_converted else CopiedPointers()
    if run.smaller and is_converted and (copied.in_bytes or copied.in_parts or may_cut_a_pointer(trees or (), program.array_flows)):
        at_the_approved_bounds = _sets_at_the_approved_bounds(gate, run.mode)
        messages, is_listed = [*messages, *(at_the_approved_bounds or ())], at_the_approved_bounds is not None
    found = copied.listed() + unknown_pointers(messages, trees, through_no_object=copied.exist) + [NOT_LISTED] * (not is_listed)
    is_needed = copied.exist or (found and (holds or (is_converted and program.names_pointers_in_unions)))
    second = second_run(copied, messages, trees, program.array_flows, is_refused=not is_listed) if is_needed else None
    checked: CbmcRun | ToolProblem | _Unproved = _Unproved()
    for checks in second.ways if second else ():
        checked = _checked_run(gate, checks, second.proof)
        if not isinstance(checked, _Unproved):
            break
    for checks in second.ways_to_a_violation if second and isinstance(checked, _Unproved) else ():
        violated = _checked_run(gate, checks, Proof.OF_WHOLE_NUMBERS, may_pass=False)
        if isinstance(violated, CbmcRun):
            return violated
        checked = violated._replace(places=checked.places) if isinstance(violated, _Unproved) and violated.finds_nothing else checked
    if isinstance(checked, CbmcRun):
        return checked
    if isinstance(checked, ToolProblem):
        gate.details[UNKNOWN_POINTERS_DETAIL] += found
        first = NOTHING_WRONG if holds else MAY_BE_WRONG
        why = WHY_A_SECOND_RUN.format(problem=checked.summary, pointers=listed(found), first=first) + FROM_A_CLEARED_BLOCK * gate.clears_blocks_of_any_size
        gate.hold_problem(POINTER_RUN, replace(checked, summary=why))
    else:
        gate.refuse_pointers(found, checked.places, are_copied=copied.exist, cut_by=second.cut_by if second and not checked.places else ())
        if not holds and checked.finds_nothing is not None:
            return _shown_only_at_first(gate, run, checked.finds_nothing)
    return run
