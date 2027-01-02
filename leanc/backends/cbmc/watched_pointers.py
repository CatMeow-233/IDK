from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from itertools import chain, islice

from leanc.backends.cbmc.execution import MAX_LISTED_ITEMS, TOOL, ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate, HeldProblemKind
from leanc.backends.cbmc.output import PROPERTY_HOLDS
from leanc.backends.cbmc.program_inputs import checked_program, with_watched_pointers
from leanc.backends.cbmc.unknown_pointers import listed
from leanc.backends.counterexample.trace import library_call_at_failure
from leanc.foundation.models import Diagnostic, Location
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode
from leanc.rules.cut_pointers import ways_to_cut_a_pointer
from leanc.rules.known_forms import Doubt, unknown_forms
from leanc.rules.pointer_parts import watched_code

__all__ = ["PARTS", "cut_pointer_problem"]

PARTS_DETAIL, PARTS_RULE_ID = "pointer_parts", "pointer-part"
WHOLE_POINTERS = "leanc_pointer_check.assertion.1"
PARTS = HeldProblemKind(
    detail_key=PARTS_DETAIL,
    consequence="CBMC goes on with the old pointer, or with another one, where a store writes only a part of it, so this gate cannot pass",
)
READ_IN_PART = (
    "{place} reads a pointer after a store that wrote only a part of it ({why}): the compiled program reads another address there than CBMC does; "
    "write the pointer as a whole before it is read, or read it only where the program stored one"
)
NOT_FOLLOWED = "Lean C cannot show that no store writes only a part of a pointer that is read later: {why}"
NO_RESULT = "the run that looks for pointers written only in part gave no result: {problem}; it is needed because of {why}"


def _problem(summary: str, outcome: Outcome = Outcome.INCONCLUSIVE, place: Location | None = None) -> ToolProblem:
    return ToolProblem(outcome, summary, [Diagnostic(tool=TOOL, rule_id=PARTS_RULE_ID, severity="warning", message=summary, location=place)])


def _shown(doubts: Iterator[Doubt] | list[Doubt]) -> str:
    return listed([doubt.shown() for doubt in doubts])


def _read_in_part(failed: dict, why: str) -> ToolProblem:
    call = library_call_at_failure(failed.get("trace"), failed.get("property"))
    place = call[1] if call else None
    return _problem(READ_IN_PART.format(place=place.short() if place else "the program", why=why), place=place)


def cut_pointer_problem(gate: CbmcGate) -> ToolProblem | None:
    trees, flows, judged = gate.inputs.trees or (), checked_program(gate.ctx).array_flows, gate.inputs
    ways = list(islice(ways_to_cut_a_pointer(trees, flows), MAX_LISTED_ITEMS))
    if not ways:
        return None
    codes = list(map(watched_code, trees))
    open_forms = list(islice(chain(unknown_forms(trees, with_attributes=False), chain.from_iterable(code.doubts for code in codes)), MAX_LISTED_ITEMS))
    if open_forms or not codes:
        return _problem(NOT_FOLLOWED.format(why=_shown(open_forms or ways)))
    try:
        gate.inputs = with_watched_pointers(gate.ctx, judged, codes)
    except RefusedCode as refused:
        return _problem(NOT_FOLLOWED.format(why=refused))
    run, problem = gate.execute_checked("parts", [WHOLE_POINTERS])
    gate.inputs = judged
    if problem is not None:
        return replace(problem, summary=NO_RESULT.format(problem=problem.summary, why=_shown(ways)))
    results = [result for result in run.output.results if result.get("property") == WHOLE_POINTERS]
    failed = [result for result in results if result.get("status") != PROPERTY_HOLDS]
    if results and not failed:
        return None
    return _read_in_part(failed[0], _shown(ways)) if failed else _problem(NOT_FOLLOWED.format(why=_shown(ways)), Outcome.ERROR)
