from __future__ import annotations

from collections.abc import Callable

from leanc.backends.cbmc.argv import Mode
from leanc.backends.cbmc.block_size_search import TriedRun, limits_of_the_first_try, ran_out, run_by_block_sizes
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.known_zeros import keep_the_zeros
from leanc.backends.cbmc.library_models import WRONG_BLOCK_SIZE
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome

__all__ = ["run_for_the_verdict"]


def _run_that_counts(gate: CbmcGate, mode: Mode, limits: Limits) -> TriedRun:
    keep_the_zeros(gate)
    run, problem = gate.execute_checked(mode, limits=limits)
    if problem is not None:
        return run, problem
    results = gate.results_that_count(run)
    if results is None:
        return run, ToolProblem(Outcome.ERROR, WRONG_BLOCK_SIZE)
    run.output.results = results
    return run, None


def run_for_the_verdict(gate: CbmcGate, mode: Mode, start_beside: Callable[[Limits], None] | None = None) -> TriedRun:
    def run_again(limits: Limits) -> TriedRun:
        if start_beside is not None:
            start_beside(limits)
        return _run_that_counts(gate, mode, limits)

    tried = _run_that_counts(gate, mode, limits_of_the_first_try(gate))
    if ran_out(tried):
        return run_by_block_sizes(gate, tried, run_again)
    list_is_incomplete = tried[1] is not None and gate.use_blocks_of_any_size()
    return run_again(gate.limits) if list_is_incomplete else tried
