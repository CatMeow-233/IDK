from __future__ import annotations

from collections.abc import Callable

from leanc.backends.cbmc.argv import Mode
from leanc.backends.cbmc.block_size_search import limits_of_the_first_try, ran_out, run_by_block_sizes
from leanc.backends.cbmc.bounded_runs import TriedRun, run_at_the_needed_bounds, told_about_the_loops
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.harness_definitions import long_union_problem_in
from leanc.backends.cbmc.known_zeros import keep_the_zeros
from leanc.backends.cbmc.library_models import WRONG_BLOCK_SIZE
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome

__all__ = ["run_for_the_verdict"]

LATER_TEXT = "text of the {mode} run"


def _run_that_counts(gate: CbmcGate, mode: Mode, limits: Limits, start_beside: Callable[[Limits], None] | None) -> TriedRun:
    begun_with = gate.smaller_bounds

    def run_once() -> TriedRun:
        if start_beside is not None and gate.smaller_bounds != begun_with:
            gate.ctx.pool.discard()
            start_beside(limits)
        keep_the_zeros(gate)
        return gate.execute_checked(mode, limits=limits)

    run, problem = run_at_the_needed_bounds(gate, mode, run_once, is_a_short_try=limits != gate.limits)
    if problem is not None:
        return run, problem
    results = gate.results_that_count(run)
    if results is None:
        return run, ToolProblem(Outcome.ERROR, WRONG_BLOCK_SIZE)
    run.output.results = results
    return run, None


def _with_fitting_blocks(gate: CbmcGate, mode: Mode, start_beside: Callable[[Limits], None] | None) -> TriedRun:
    def run_again(limits: Limits) -> TriedRun:
        if start_beside is not None:
            start_beside(limits)
        return _run_that_counts(gate, mode, limits, start_beside)

    tried = _run_that_counts(gate, mode, limits_of_the_first_try(gate), start_beside)
    if ran_out(tried):
        return run_by_block_sizes(gate, tried, run_again)
    list_is_incomplete = tried[1] is not None and gate.use_blocks_of_any_size()
    return run_again(gate.limits) if list_is_incomplete else tried


def run_for_the_verdict(gate: CbmcGate, mode: Mode, start_beside: Callable[[Limits], None] | None = None) -> TriedRun:
    run, problem = _with_fitting_blocks(gate, mode, start_beside)
    problem = told_about_the_loops(gate, run, problem)
    if problem is None and mode != "verify":
        problem = long_union_problem_in(gate.ctx, gate.limits, gate.inputs.verify, LATER_TEXT.format(mode=mode), gate.invocations)
    return run, problem
