from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import replace

from leanc.backends.cbmc.argv import APPROVED_BOUNDS, Mode
from leanc.backends.cbmc.execution import TOOL, CbmcRun, ToolProblem, stopped_by_a_limit
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.loop_bounds import BoundsSearch, SearchEnd, met_in, open_loops_below_their_bound
from leanc.backends.cbmc.loop_remedies import listed_bounds, remedy_for_the_loops
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, SymbolTable
from leanc.backends.counterexample.properties import is_unwinding_property
from leanc.foundation.models import Diagnostic

__all__ = [
    "LOOP_BOUNDS_RULE", "TriedRun", "begin_another_text", "run_at_the_needed_bounds", "shown_bounds", "told_about_the_loops", "use_the_found_bounds",
]

TriedRun = tuple[CbmcRun, ToolProblem | None]

LOOP_BOUNDS_RULE = "loop-bounds"
SHARE_OF_THE_TIME_LIMIT = 0.1
MAX_LISTED_LOOPS = 5
SMALLER_BOUNDS_USED = (
    "CBMC took long, so Lean C looked for smaller loop bounds and found {bounds}; the runs from here on (the {mode} run first) use them, and CBMC "
    "checks in the runs that decide that no loop needs more"
)
A_LOOP_NEEDS_MORE = (
    "CBMC ({mode} run) found an input for which {loops} needs more than the approved bound, so this run cannot end with a success; the next runs "
    "unroll the other loops only as far as they need: {bounds}"
)
AN_ERROR_WITHIN_FEW_ROUNDS = (
    "CBMC ({mode} run) found an input for which {loops} needs more than the approved bound, so this run cannot end with a success; a run with a few "
    "rounds of that loop shows an error ({bounds})"
)
BOUNDS_DO_NOT_HOLD = (
    "with the smaller loop bounds CBMC did not show in the {mode} run that {loops} ends; that run does not count, and the approved bounds are used again"
)


def _violates_a_property(run: CbmcRun) -> bool:
    results = run.output.results or []
    return any(result.get("status") == PROPERTY_VIOLATED and not is_unwinding_property(result) for result in results)


def _left_a_property_undecided(run: CbmcRun) -> bool:
    return any(result.get("status") not in (PROPERTY_HOLDS, PROPERTY_VIOLATED) for result in run.output.results or [])


def shown_bounds(run: CbmcRun) -> dict[str, int]:
    is_shown = run.output.results is not None and not open_loops_below_their_bound(run.output, run.smaller)
    return dict(run.smaller) if is_shown else {}


def _functions_with_a_shared_name(tables: Iterable[SymbolTable]) -> frozenset[str]:
    defined = Counter(name for table in tables for name, symbol in table.items() if symbol.type_id == CODE_TYPE_ID and symbol.has_value)
    return frozenset(name for name, times in defined.items() if times > 1)


def told_about_the_loops(gate: CbmcGate, run: CbmcRun, problem: ToolProblem | None) -> ToolProblem | None:
    is_undecided = _left_a_property_undecided(run) and not _violates_a_property(run)
    if stopped_by_a_limit(run) and (problem is not None or is_undecided):
        remedy = remedy_for_the_loops(met_in(run.output), gate.search, run.smaller or gate.smaller_bounds, _functions_with_a_shared_name(gate.tables))
        told = [Diagnostic(tool=TOOL, rule_id=LOOP_BOUNDS_RULE, message=remedy)] if remedy else []
        (problem or gate).diagnostics.extend(told)
    return problem


def _search_after_the_limit(gate: CbmcGate, mode: Mode, run: CbmcRun) -> None:
    beside = gate.search_beside(mode)
    if beside is None:
        return
    search = beside.search()
    left_s = SHARE_OF_THE_TIME_LIMIT * gate.limits.timeout_s
    if search.tried or search.start(met_in(run.output)):
        while search.end is None and left_s > 0:
            left_s -= search.one_round(gate.ctx.pool.run, left_s)
        gate.record_search(search, len(gate.invocations))


def _shows_its_bounds(run: CbmcRun, problem: ToolProblem | None) -> bool:
    return problem is not None or stopped_by_a_limit(run) or _violates_a_property(run) or not open_loops_below_their_bound(run.output, run.smaller)


def _back_to_the_approved_bounds(gate: CbmcGate, mode: Mode, run: CbmcRun, search: BoundsSearch) -> None:
    gate.note(BOUNDS_DO_NOT_HOLD.format(mode=mode, loops=", ".join(map(str, open_loops_below_their_bound(run.output, run.smaller)[:MAX_LISTED_LOOPS]))))
    gate.use_bounds(APPROVED_BOUNDS)
    gate.use_search(search)


def _note_the_bounds(gate: CbmcGate, mode: Mode, why: str) -> None:
    gate.note(why.format(mode=mode, bounds=listed_bounds(gate.smaller_bounds), loops=" or ".join(gate.search.needs_more)))


def use_the_found_bounds(gate: CbmcGate, mode: Mode) -> None:
    found = APPROVED_BOUNDS if gate.search is None else gate.search.smaller
    are_new = bool(found) and found != gate.smaller_bounds
    gate.use_bounds(found)
    if are_new:
        _note_the_bounds(gate, mode, A_LOOP_NEEDS_MORE if gate.search.needs_more else SMALLER_BOUNDS_USED)


def begin_another_text(gate: CbmcGate, mode: Mode) -> None:
    if gate.search is not None:
        gate.use_search(gate.search.for_another_text())
    use_the_found_bounds(gate, mode)


def _run_with_few_rounds(gate: CbmcGate, run_once: Callable[[], TriedRun]) -> TriedRun:
    present = gate.smaller_bounds
    gate.use_bounds(gate.search.with_few_rounds)
    tried = run_once()
    if tried[1] is not None or not _violates_a_property(tried[0]):
        gate.use_bounds(present)
    return tried


def run_at_the_needed_bounds(gate: CbmcGate, mode: Mode, run_once: Callable[[], TriedRun], loops_can_be_the_cost: Callable[[CbmcRun], bool]) -> TriedRun:
    run, problem = run_once()
    if run.smaller:
        if _shows_its_bounds(run, problem):
            return run, problem
        _back_to_the_approved_bounds(gate, mode, run, gate.search.after_a_run_at_its_bounds(run.output))
        run, problem = run_once()
    if not run.proc.stopped:
        if not stopped_by_a_limit(run) or (problem is None and _violates_a_property(run)) or not loops_can_be_the_cost(run):
            return run, problem
        _search_after_the_limit(gate, mode, run)
    if gate.search is not None and gate.search.with_few_rounds:
        few = _run_with_few_rounds(gate, run_once)
        if few[1] is None and _violates_a_property(few[0]):
            _note_the_bounds(gate, mode, AN_ERROR_WITHIN_FEW_ROUNDS)
            return few
    if gate.search is None or not gate.search.smaller:
        return run, problem
    use_the_found_bounds(gate, mode)
    run, problem = run_once()
    if _shows_its_bounds(run, problem):
        return run, problem
    _back_to_the_approved_bounds(gate, mode, run, replace(gate.search, end=SearchEnd.NOT_SHOWN, needs_more=()))
    return run_once()
