from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field

import pytest

from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.runner import SIGNAL_EXIT_STATUS_BASE, Limits, ProcResult
from leanc.foundation.stream_pump import PumpEnd, StopRule
from leanc.foundation.turns import Turns

LOOK_S = 0.25
FOR_EVER = math.inf
LIMIT_S = 300.0
FIRST, SECOND = "first", "second"
KILLED = SIGNAL_EXIT_STATUS_BASE + 9
MEMORY_MB = 1000
MOST_TURNS = 50
MOST_S = 1e5


@dataclass
class SimulatedMeter(CpuMeter):
    held_mb: Callable[[float], float] = lambda _: 0.0

    def at_most_s(self) -> float:
        return self.sampled_s

    def address_space_mb(self) -> float:
        return self.held_mb(self.sampled_s)


@dataclass
class SimulatedRun:
    name: str
    needs_s: float
    held_mb: Callable[[float], float] = lambda _: 0.0
    used_s: float = 0.0
    own_limit_s: float = FOR_EVER
    is_answer: bool = True
    beside: SimulatedRun | None = None
    turns: list[tuple[str, float]] = field(default_factory=list)
    stands_still: bool = False
    ended: PumpEnd | None = None
    most_held_mb: float = 0.0
    printed: str = ""

    def __post_init__(self) -> None:
        self.cpu = SimulatedMeter(0, 0.0, self.used_s, self.held_mb)

    def go_on(self, stop: StopRule | None = None) -> PumpEnd:
        assert not self.stands_still and self.ended is None
        assert len(self.turns) < MOST_TURNS
        assert self.beside is None or self.beside.stands_still or self.beside.ended is not None
        end = PumpEnd.OUTPUTS_CLOSED
        while self.cpu.sampled_s < min(self.needs_s, self.own_limit_s):
            if self.beside is not None and self.beside.ended is None:
                self.most_held_mb = max(self.most_held_mb, self.cpu.address_space_mb() + self.beside.cpu.address_space_mb())
            if stop is not None and stop(bytearray(), self.cpu):
                end = PumpEnd.STOPPED
                break
            self.cpu.sampled_s += LOOK_S
            assert self.cpu.sampled_s < MOST_S
        self.turns.append((self.name, self.cpu.sampled_s))
        return end

    @contextmanager
    def standing_still(self) -> Iterator[None]:
        self.stands_still = True
        yield
        self.stands_still = False

    def finish(self, end: PumpEnd) -> ProcResult:
        self.ended = end
        ends_itself = end is PumpEnd.OUTPUTS_CLOSED and self.cpu.sampled_s >= self.needs_s and self.is_answer
        return ProcResult([self.name], "/", 0 if ends_itself else KILLED, None, False, False, 0.0, "", "", cpu_s=self.cpu.sampled_s)


@dataclass
class EndsTheRun:
    after_s: float
    ends_the_run: bool = False
    told: str = ""

    def __call__(self, _: bytearray, cpu: CpuMeter) -> bool:
        self.ends_the_run = cpu.sampled_s >= self.after_s
        return self.ends_the_run


def always_stuck(_: bytearray, __: CpuMeter) -> bool:
    return True


def is_answered(_: str, proc: ProcResult) -> bool:
    return proc.exit_code == 0


def taken(
    first: SimulatedRun,
    second: SimulatedRun,
    *,
    limits: Limits = Limits(timeout_s=LIMIT_S),
    is_stuck: StopRule = always_stuck,
    beside: EndsTheRun | None = None,
) -> tuple[list[tuple[str, float]], bool, bool]:
    first.beside, second.beside, second.turns = second, first, first.turns
    own, other = Turns(first, second, limits, is_stuck, beside).results(is_answered)
    assert first.ended is not None and second.ended is not None
    return first.turns, own.exit_code == 0, other.exit_code == 0


def paused_first(needs_s: float = FOR_EVER, *, used_s: float = 10.0, **options) -> SimulatedRun:
    return SimulatedRun(FIRST, needs_s, used_s=used_s, own_limit_s=LIMIT_S, **options)


def test_each_turn_goes_on_until_twice_what_the_other_run_has_used_and_the_time_limit():
    turns, *answered = taken(paused_first(), SimulatedRun(SECOND, FOR_EVER))
    assert turns == [(SECOND, 20), (FIRST, 40), (SECOND, 80), (FIRST, 160), (SECOND, LIMIT_S), (FIRST, LIMIT_S)]
    assert answered == [False, False]


@pytest.mark.parametrize("patience_ends_s", [11.0, 60.0])
@pytest.mark.parametrize("first_needs", [1.05, 1.9, 4.2, 9, 40, FOR_EVER])
@pytest.mark.parametrize("second_needs", [0.1, 1, 1.9, 2.1, 7, 8.5, 30, 100])
def test_the_cost_has_a_bound_by_each_of_the_two_runs(patience_ends_s, first_needs, second_needs):
    first = SimulatedRun(FIRST, first_needs * patience_ends_s, used_s=patience_ends_s)
    second = SimulatedRun(SECOND, second_needs * patience_ends_s)
    taken(first, second, limits=Limits(timeout_s=FOR_EVER))
    cost_s = first.cpu.sampled_s + second.cpu.sampled_s
    assert cost_s <= 3 * first.needs_s + 2 * LOOK_S
    assert cost_s <= max(3 * second.needs_s, patience_ends_s + second.needs_s) + 2 * LOOK_S


def test_the_time_limit_holds_for_a_second_run_that_goes_on_alone():
    turns, *answered = taken(paused_first(used_s=80), SimulatedRun(SECOND, FOR_EVER))
    assert turns == [(SECOND, 160), (FIRST, LIMIT_S), (SECOND, LIMIT_S)] and answered == [False, False]
    turns, *answered = taken(paused_first(used_s=80), SimulatedRun(SECOND, 299))
    assert turns[-1] == (SECOND, 299) and answered == [False, True]


def test_the_first_run_that_ends_ends_the_second_one():
    turns, *answered = taken(paused_first(30), SimulatedRun(SECOND, FOR_EVER))
    assert turns == [(SECOND, 20), (FIRST, 30)] and answered == [True, False]


def test_a_first_run_that_dies_leaves_the_rest_to_the_second_one():
    turns, *answered = taken(paused_first(30, is_answer=False), SimulatedRun(SECOND, 100))
    assert turns == [(SECOND, 20), (FIRST, 30), (SECOND, 100)] and answered == [False, True]


def test_a_second_run_that_gives_up_leaves_the_rest_to_the_first_one():
    turns, *answered = taken(paused_first(200), SimulatedRun(SECOND, 5, is_answer=False))
    assert turns == [(SECOND, 5), (FIRST, 200)] and answered == [True, False]


@pytest.mark.parametrize(
    ("second_gives_up_s", "expected"),
    [(FOR_EVER, [(SECOND, 20), (FIRST, 40), (SECOND, 80), (FIRST, 60)]), (5, [(SECOND, 5), (FIRST, 60)])],
)
def test_the_work_beside_the_first_run_is_asked_whenever_that_run_goes_on(second_gives_up_s, expected):
    beside = EndsTheRun(60)
    turns, *answered = taken(paused_first(), SimulatedRun(SECOND, second_gives_up_s, is_answer=False), beside=beside)
    assert turns == expected and answered == [False, False]


def test_a_first_run_that_makes_progress_keeps_its_turn():
    turns, *_ = taken(paused_first(150), SimulatedRun(SECOND, FOR_EVER), is_stuck=lambda _, cpu: not 35 <= cpu.sampled_s < 100)
    assert turns == [(SECOND, 20), (FIRST, 100), (SECOND, 200), (FIRST, 150)]


def grows(*steps: tuple[float, float]) -> Callable[[float], float]:
    return lambda used_s: max(mb for from_s, mb in steps if from_s <= used_s)


@pytest.mark.parametrize(
    ("first_holds", "second_holds", "expected"),
    [
        (grows((0, 200), (25, 400), (30, 800)), grows((0, 300)), [(SECOND, 20), (FIRST, 25), (SECOND, 20), (FIRST, 200)]),
        (grows((0, 200)), grows((0, 500), (12, 601), (15, 900)), [(SECOND, 12), (FIRST, 200)]),
        (grows((0, 200), (25, 300)), grows((0, 300), (60, 401), (70, 900)), [(SECOND, 20), (FIRST, 40), (SECOND, 60), (FIRST, 200)]),
    ],
)
def test_the_second_run_ends_as_soon_as_both_could_hold_too_much(first_holds, second_holds, expected):
    first, second = paused_first(200, held_mb=first_holds), SimulatedRun(SECOND, FOR_EVER, held_mb=second_holds)
    turns, *answered = taken(first, second, limits=Limits(timeout_s=LIMIT_S, memory_mb=MEMORY_MB))
    assert turns == expected and answered == [True, False]
    assert max(first.most_held_mb, second.most_held_mb) <= MEMORY_MB


def test_without_a_memory_limit_both_runs_may_hold_any_amount():
    turns, *answered = taken(paused_first(30, held_mb=lambda _: 1e9), SimulatedRun(SECOND, FOR_EVER, held_mb=lambda _: 1e9))
    assert turns == [(SECOND, 20), (FIRST, 30)] and answered == [True, False]
