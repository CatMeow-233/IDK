from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field, replace

from leanc.backends.cbmc.arbitrary_values import arbitrary_values
from leanc.backends.cbmc.argv import Mode
from leanc.backends.cbmc.block_size_search import (
    FIRST_TRY_S,
    LISTED_SIZES,
    LISTED_TRY_S,
    RECORDS_OF_A_BYTE,
    SEARCH_S,
    are_few,
    arrays_are_the_cost,
    found_sizes,
    limits_of_the_first_try,
    may_list_sizes,
    ran_out,
    seconds_of_a_listed_try,
    use_blocks_by_size,
)
from leanc.backends.cbmc.bounded_runs import (
    SHARE_OF_THE_TIME_LIMIT,
    TriedRun,
    begin_another_text,
    run_at_the_needed_bounds,
    told_about_the_loops,
    use_the_found_bounds,
)
from leanc.backends.cbmc.cost import unwound_every_loop
from leanc.backends.cbmc.execution import CbmcRun, refusal
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.harness_definitions import linked_program_problem
from leanc.backends.cbmc.known_zeros import keep_the_zeros
from leanc.backends.cbmc.library_models import BLOCK_SIZE_RULE_ID, WRONG_BLOCK_SIZE, LibraryModels
from leanc.backends.cbmc.listed_blocks import FoundSizes
from leanc.backends.cbmc.loop_bounds import FREE_SEARCH_S, SHARE_OF_THE_RUN
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome

__all__ = ["run_for_the_verdict", "time_of_a_step_s"]

LATER_TEXT = "text of the {mode} run"
TIME_LIMITS_OF_A_STEP, SHORT_TRIES_S = 4, FIRST_TRY_S + SEARCH_S + LISTED_TRY_S
LEAST_RUN_S = 1.0

Bounds = tuple[tuple[str, int], ...]
StartBeside = Callable[[Limits], None]


def time_of_a_step_s(timeout_s: float) -> float:
    return TIME_LIMITS_OF_A_STEP * timeout_s + SHORT_TRIES_S


@dataclass
class _Plan:
    gate: CbmcGate
    mode: Mode
    start_beside: StartBeside | None
    ends_at_s: float
    has_begun: bool = False
    not_enough_s: dict[tuple[bool, Bounds], float] = field(default_factory=dict)
    models: LibraryModels | None = None
    sizes: FoundSizes | None = None
    asked_at: set[Bounds] = field(default_factory=set)

    def result(self) -> TriedRun:
        models, limits = self.gate.models, limits_of_the_first_try(self.gate)
        self.models = models if may_list_sizes(models) and not models.sizes_are_settled else None
        tried = given = self._try(limits.timeout_s, is_short=limits != self.gate.limits)
        while self._goes_on_after(tried):
            next_try = self._next_try(arrays_are_cheap=not self._are_listed and not arrays_are_the_cost(tried[0]))
            if next_try is None:
                break
            are_listed, limit_s = next_try
            if are_listed:
                use_blocks_by_size(self.gate, self.models, self.sizes, LISTED_SIZES)
            tried = self._try(limit_s)
            given = given if are_listed and tried[1] is not None else tried
        if self._reads_a_record_from_a_byte(tried) and self._sizes_for_the_records() is not None:
            use_blocks_by_size(self.gate, self.models, self.sizes, RECORDS_OF_A_BYTE)
            tried = self._try(self.gate.limits.timeout_s)
            given = tried if tried[1] is None else given
        if given is not tried:
            self.gate.use_blocks_of_any_size()
            self.gate.record_run(given[0])
        return given

    @property
    def _are_listed(self) -> bool:
        return self.gate.models is not None and self.gate.models.sizes_are_listed

    @property
    def _bounds(self) -> Bounds:
        return tuple(sorted(self.gate.smaller_bounds.items()))

    def _longest_run_s(self) -> float:
        searches_s = FREE_SEARCH_S + SHARE_OF_THE_TIME_LIMIT * self.gate.limits.timeout_s
        return (self.ends_at_s - self.gate.used_s - searches_s) / (1 + SHARE_OF_THE_RUN)

    def _try(self, limit_s: float, *, is_short: bool = False) -> TriedRun:
        def run_once() -> TriedRun:
            limits = replace(self.gate.limits, timeout_s=min(limit_s, max(LEAST_RUN_S, self._longest_run_s())))
            if self.start_beside is not None and self.has_begun:
                self.gate.ctx.pool.discard()
                self.start_beside(limits)
            self.has_begun = True
            keep_the_zeros(self.gate)
            return self.gate.execute_checked(self.mode, limits=limits)

        def loops_can_be_the_cost(run: CbmcRun) -> bool:
            if not (is_short and run.proc.timed_out and unwound_every_loop(run.output)):
                return True
            is_answering = self.gate.search is not None and self.gate.search.is_answering
            return is_answering and (not arrays_are_the_cost(run) or self._found_sizes(quickly=True) is None)

        run, problem = run_at_the_needed_bounds(self.gate, self.mode, run_once, loops_can_be_the_cost)
        results = None if problem is not None else self.gate.results_that_count(run)
        if results is None:
            self.not_enough_s[self._are_listed, self._bounds] = limit_s if run.proc.timed_out else math.inf
            if problem is None:
                begin_another_text(self.gate, self.mode)
            return run, problem or refusal(BLOCK_SIZE_RULE_ID, WRONG_BLOCK_SIZE)
        run.output.results = results
        return run, None

    def _goes_on_after(self, tried: TriedRun) -> bool:
        list_is_incomplete = self._are_listed and tried[1] is not None and not ran_out(tried)
        self.sizes = None if list_is_incomplete else self.sizes
        return (list_is_incomplete or ran_out(tried)) and self._longest_run_s() >= LEAST_RUN_S

    def _reads_a_record_from_a_byte(self, tried: TriedRun) -> bool:
        counts = tried[1] is None and not self._are_listed and self._longest_run_s() >= LEAST_RUN_S
        return counts and any(value.is_a_record_from_a_byte for value in arbitrary_values(tried[0].output.messages))

    def _sizes_for_the_records(self) -> FoundSizes | None:
        self.models = self.models or self.gate.models
        return self._found_sizes() if may_list_sizes(self.models) else None

    def _next_try(self, *, arrays_are_cheap: bool) -> tuple[bool, float] | None:
        limit_s = self.gate.limits.timeout_s
        self.gate.ctx.pool.discard()
        self._leave_the_short_try()
        use_the_found_bounds(self.gate, self.mode)
        any_size_is_open = self._is_open(False, limit_s)
        if any_size_is_open and arrays_are_cheap:
            return False, limit_s
        found = self._found_sizes()
        if any_size_is_open:
            listed_try = (True, seconds_of_a_listed_try(self.gate))
            return listed_try if are_few(found) and self._is_open(*listed_try) else (False, limit_s)
        return (True, limit_s) if found is not None and self._is_open(True, limit_s) else None

    def _is_open(self, are_listed: bool, limit_s: float) -> bool:
        return self.not_enough_s.get((are_listed, self._bounds), 0.0) < limit_s

    def _found_sizes(self, *, quickly: bool = False) -> FoundSizes | None:
        if self.sizes is None and self.models is not None and self._bounds not in self.asked_at:
            self.sizes = found_sizes(self.gate, self.models, quickly=quickly)
            self.asked_at |= set() if quickly else {self._bounds}
        return self.sizes

    def _leave_the_short_try(self) -> None:
        if self.gate.models is not None:
            self.gate.models = replace(self.gate.models, sizes_are_settled=True)
        self.gate.use_blocks_of_any_size()


def run_for_the_verdict(gate: CbmcGate, mode: Mode, start_beside: StartBeside | None = None) -> TriedRun:
    begin_another_text(gate, mode)
    plan = _Plan(gate, mode, start_beside, ends_at_s=gate.used_s + time_of_a_step_s(gate.limits.timeout_s))
    run, problem = plan.result()
    if start_beside is not None and problem is not None and problem.outcome is not Outcome.TIMEOUT and gate.use_blocks_of_bytes():
        run, problem = replace(plan, not_enough_s={}, models=None, sizes=None, asked_at=set()).result()
    problem = told_about_the_loops(gate, run, problem)
    if problem is None and mode != "verify":
        problem = linked_program_problem(gate.ctx, gate.limits, gate.inputs.verify, LATER_TEXT.format(mode=mode), gate.invocations)
    return run, problem
