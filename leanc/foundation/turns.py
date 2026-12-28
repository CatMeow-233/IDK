from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any, Protocol

from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.runner import SIGNAL_EXIT_STATUS_BASE, Limits, ProcResult, RunningCommand
from leanc.foundation.stream_pump import PumpEnd, StopRule

__all__ = ["BesideRule", "Turns", "any_of", "ends_the_same_alone", "limits_beside", "until"]

GROWTH_OF_A_TURN = 2
PROCESSES_WITH_THE_FORMULA = 2
ROOM_PER_MEMORY_OF_THE_FIRST = 5
GROWTH_BETWEEN_TWO_LOOKS = 2


class BesideRule(Protocol):
    ends_the_run: bool
    told: Any

    def __call__(self, output: bytearray, cpu: CpuMeter) -> bool: ...


def any_of(*rules: StopRule | None) -> StopRule:
    given = [rule for rule in rules if rule is not None]
    return lambda output, cpu: any([rule(output, cpu) for rule in given])


def until(cpu_s: float) -> StopRule:
    return lambda _, cpu: cpu.sampled_s >= cpu_s


def ends_the_same_alone(result: ProcResult) -> bool:
    if result.error is not None or result.timed_out:
        return False
    return result.output_truncated or (result.exit_code is not None and result.exit_code < SIGNAL_EXIT_STATUS_BASE)


def limits_beside(first: CpuMeter, limits: Limits) -> Limits | None:
    if not limits.memory_mb:
        return limits
    held_mb = first.address_space_mb()
    if ROOM_PER_MEMORY_OF_THE_FIRST * held_mb > limits.memory_mb:
        return None
    return replace(limits, memory_mb=math.floor((limits.memory_mb - held_mb) / PROCESSES_WITH_THE_FORMULA))


@dataclass
class Turns:
    first: RunningCommand
    second: RunningCommand
    limits: Limits
    is_stuck: StopRule
    beside: BesideRule | None

    def results(self, answered: Callable[[str, ProcResult], bool]) -> tuple[ProcResult, ProcResult]:
        first, second = self.first, self.second
        ended, end = self._until_one_ends()
        if ended is second:
            other = second.finish(end)
            return first.finish(PumpEnd.STOPPED if answered(first.printed, other) else first.go_on(self.beside)), other
        own = first.finish(end)
        has_its_end = self._is_ended_from_beside() or ends_the_same_alone(own)
        return own, second.finish(PumpEnd.STOPPED if has_its_end else second.go_on(until(self.limits.timeout_s)))

    def _until_one_ends(self) -> tuple[RunningCommand, PumpEnd]:
        first, second = self.first, self.second
        while True:
            with first.standing_still():
                turn = until(min(self.limits.timeout_s, GROWTH_OF_A_TURN * first.cpu.sampled_s))
                end = second.go_on(any_of(turn, self._could_hold_too_much))
            if end is not PumpEnd.STOPPED or second.cpu.sampled_s >= self.limits.timeout_s or self._could_hold_too_much():
                return second, end
            with second.standing_still():
                end = first.go_on(any_of(self.beside, self._turn_of_the_first(), self._could_hold_too_much))
            if end is not PumpEnd.STOPPED or self._is_ended_from_beside():
                return first, end

    def _turn_of_the_first(self) -> StopRule:
        turn = until(GROWTH_OF_A_TURN * self.second.cpu.sampled_s)
        return lambda output, cpu: all([self.is_stuck(output, cpu), turn(output, cpu)])

    def _is_ended_from_beside(self) -> bool:
        return self.beside is not None and self.beside.ends_the_run

    def _could_hold_too_much(self, *_: object) -> bool:
        if not self.limits.memory_mb:
            return False
        held_mb = GROWTH_BETWEEN_TWO_LOOKS * self.first.cpu.address_space_mb() + self.second.cpu.address_space_mb()
        return held_mb > self.limits.memory_mb
