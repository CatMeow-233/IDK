from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable

from leanc.backends.cbmc.argv import Mode
from leanc.backends.cbmc.execution import TOOL, CbmcRun, ToolProblem, stopped_by_a_limit
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.loop_bounds import SearchEnd, met_in, open_loops
from leanc.backends.cbmc.loop_remedies import listed_bounds, remedy_for_the_loops
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.backends.cbmc.symbol_table import CODE_TYPE_ID, SymbolTable
from leanc.backends.counterexample.properties import is_unwinding_property
from leanc.foundation.models import Diagnostic

__all__ = ["LOOP_BOUNDS_RULE", "run_at_the_needed_bounds", "shown_bounds"]

LOOP_BOUNDS_RULE = "loop-bounds"
SHARE_OF_THE_TIME_LIMIT = 0.1
MAX_LISTED_LOOPS = 5
SMALLER_BOUNDS_USED = (
    "CBMC ({mode} run) took long, so Lean C looked for smaller loop bounds and found {bounds}; the runs from here on use them, and CBMC checks in "
    "the runs that decide that no loop needs more"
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
    is_shown = run.output.results is not None and not open_loops(run.output)
    return dict(run.smaller) if is_shown else {}


def _functions_with_a_shared_name(tables: Iterable[SymbolTable]) -> frozenset[str]:
    defined = Counter(name for table in tables for name, symbol in table.items() if symbol.type_id == CODE_TYPE_ID and symbol.has_value)
    return frozenset(name for name, times in defined.items() if times > 1)


def _with_the_loops(gate: CbmcGate, run: CbmcRun, problem: ToolProblem | None) -> ToolProblem | None:
    if stopped_by_a_limit(run) and (problem is not None or _left_a_property_undecided(run)):
        remedy = remedy_for_the_loops(met_in(run.output), gate.search, run.smaller, _functions_with_a_shared_name(gate.tables))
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


def _settled(gate: CbmcGate, mode: Mode, run: CbmcRun, problem: ToolProblem | None) -> tuple[CbmcRun, ToolProblem | None]:
    if problem is not None:
        return run, _with_the_loops(gate, run, problem)
    not_shown = open_loops(run.output)
    if _violates_a_property(run):
        return run, None
    if not not_shown or stopped_by_a_limit(run):
        return run, _with_the_loops(gate, run, None)
    gate.note(BOUNDS_DO_NOT_HOLD.format(mode=mode, loops=", ".join(map(str, not_shown[:MAX_LISTED_LOOPS]))))
    gate.smaller_bounds = {}
    run, problem = gate.execute_checked(mode)
    return run, _with_the_loops(gate, run, problem)


def run_at_the_needed_bounds(
    gate: CbmcGate, mode: Mode, start_again: Callable[[], None] | None = None
) -> tuple[CbmcRun, ToolProblem | None]:
    run, problem = gate.execute_checked(mode)
    if run.smaller:
        return _settled(gate, mode, run, problem)
    if not run.proc.stopped:
        if not stopped_by_a_limit(run) or (problem is None and _violates_a_property(run)):
            return run, problem
        _search_after_the_limit(gate, mode, run)
    if gate.search is None or gate.search.end is not SearchEnd.FOUND:
        return run, _with_the_loops(gate, run, problem)
    gate.smaller_bounds = dict(gate.search.tried)
    gate.note(SMALLER_BOUNDS_USED.format(mode=mode, bounds=listed_bounds(gate.smaller_bounds)))
    if start_again is not None:
        start_again()
    return _settled(gate, mode, *gate.execute_checked(mode))
