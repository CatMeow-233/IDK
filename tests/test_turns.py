from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import groupby
from pathlib import Path
from typing import Any

import pytest
from cbmc_support import wall_clock_out_of_reach
from second_try_support import PLENTY_MB, SECOND, command, wait_until

from leanc.foundation import run_ahead
from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import Command, RunAhead, RunBeside
from leanc.foundation.runner import Limits, ProcResult, RunningCommand, start_command
from leanc.foundation.sandbox import detect_sandbox
from leanc.foundation.turns import ROOM_PER_MEMORY_OF_THE_FIRST, limits_beside

REPO_ROOT = Path(__file__).resolve().parent.parent
PAUSED = "T"
SLOW_S = 0.4
STUCK_S = 1.5
FOR_EVER = 600
MEMORY_MB = 2000
NOTHING = "exit 3"
WORKS = """
import sys, time
mark, seconds, held_mb = sys.argv[1], float(sys.argv[2]), int(sys.argv[3])
written, held, log = 0, b"", open("log", "ab", buffering=0)
while time.process_time() < seconds:
    if time.process_time() >= 0.05 * written:
        written += 1
        log.write(mark.encode())
    if held_mb and written == 20:
        held = bytearray(held_mb << 20)
"""
TAKES_TURNS = """
import signal, sys, time
from pathlib import Path
from leanc.foundation.run_ahead import RunAhead
from second_try_support import PLENTY_MB
from test_turns import FOR_EVER, turns, works

signal.signal(signal.SIGINT, signal.default_int_handler)
folder, jobs = Path(sys.argv[1]), int(sys.argv[2])
asked = turns(folder, works("1", FOR_EVER), works("2", FOR_EVER))
pool = RunAhead(jobs=jobs, memory_mb=PLENTY_MB)
pool.start(asked)
pool.run(asked)
"""


def works(mark: str, seconds: float, held_mb: int = 0) -> str:
    return f"/usr/bin/python3 -c '{WORKS}' {mark} {seconds} {held_mb}"


def slow_then_stuck(_: float, waits: bool) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda _, cpu: cpu.sampled_s >= (SLOW_S if waits else STUCK_S)


def slow_only_at_first(_: float, waits: bool) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda _, cpu: waits and SLOW_S <= cpu.sampled_s < STUCK_S


def turns(folder: Path, first: str, second: str, *, timeout_s: float = 60.0, memory_mb: int | None = None, stuck=slow_then_stuck) -> Command:
    asked = command(folder, first, second, stuck=stuck, timeout_s=timeout_s, sandbox="auto")
    return replace(asked, limits=replace(asked.limits, memory_mb=memory_mb))


def turns_taken(folder: Path) -> list[tuple[str, int]]:
    blocks = [(mark, len(list(marks))) for mark, marks in groupby((folder / "log").read_text())]
    long = [(mark, length) for mark, length in blocks if length > 2]
    return [(mark, sum(length for _, length in same)) for mark, same in groupby(long, key=lambda block: block[0])]


def at_work(folder: Path) -> dict[str, tuple[int, str]]:
    found = {}
    for process in Path("/proc").iterdir():
        try:
            argv = (process / "cmdline").read_bytes().split(b"\0") if process.name.isdigit() else []
            if argv[:1] == [b"/usr/bin/python3"] and argv[2:3] == [WORKS.encode()] and os.readlink(process / "cwd") == str(folder):
                found[argv[3].decode()] = (int(process.name), (process / "stat").read_text().rpartition(")")[2].split()[0])
        except OSError:
            continue
    return found


def wait_until_paused(folder: Path, mark: str) -> int:
    def is_paused() -> bool:
        found = at_work(folder)
        return len(found) == 2 and found[mark][1] == PAUSED

    wait_until(is_paused)
    return at_work(folder)[mark][0]


def wait_until_both_are_gone(folder: Path) -> None:
    wait_until(lambda: at_work(folder) == {})


@pytest.fixture(autouse=True)
def sandboxed(needs_bwrap, monkeypatch):
    wall_clock_out_of_reach(monkeypatch)


def test_the_two_runs_take_longer_and_longer_turns_and_the_first_one_loses_nothing(tmp_path):
    began = time.monotonic()
    result = turns(tmp_path, f"{works('1', 3)}; echo own", works("2", FOR_EVER)).result()
    assert result.duration_s <= time.monotonic() - began
    assert (result.stdout, result.exit_code, result.stopped) == ("own\n", 0, False)
    (second,) = result.earlier
    assert second.display_argv[-1] == SECOND and second.stopped and result.display_argv[-1] != SECOND
    assert (tmp_path / "runs").read_text() == "x\n"
    taken = turns_taken(tmp_path)
    assert [mark for mark, _ in taken][:4] == ["1", "2", "1", "2"]
    assert taken[0][1] < taken[1][1] < taken[2][1]
    wait_until_both_are_gone(tmp_path)
    assert result.cpu_s > 2.5 + second.cpu_s


def test_the_second_run_answers_in_its_turn_and_the_first_one_is_killed(tmp_path):
    result = turns(tmp_path, works("1", FOR_EVER), f"{works('2', 1.5)}; echo answer").result()
    assert (result.stdout, result.display_argv[-1]) == ("answer\n", SECOND)
    (first,) = result.earlier
    assert first.stopped and first.signal == signal.SIGKILL and first.cpu_s >= SLOW_S
    assert (tmp_path / "runs").read_text() == "x\n"
    wait_until_both_are_gone(tmp_path)


@pytest.mark.parametrize("second", [NOTHING, f"echo answer; {NOTHING}", "kill -9 $$"])
def test_a_second_run_without_an_answer_lets_the_first_one_go_on(tmp_path, second):
    result = turns(tmp_path, f"{works('1', 2)}; echo own", second).result()
    assert (result.stdout, len(result.earlier)) == ("own\n", 1)
    assert (tmp_path / "runs").read_text() == "x\n"


def test_a_second_run_that_cannot_start_leaves_the_first_one_alone(tmp_path, monkeypatch):
    def start(argv: tuple[str, ...], **options: Any) -> RunningCommand | ProcResult:
        return start_command(["/no/such/program"], cwd=tmp_path) if argv[-1] == SECOND else start_command(argv, **options)

    monkeypatch.setattr(run_ahead, "start_command", start)
    result = turns(tmp_path, f"{works('1', 1)}; echo own", "echo answer").result()
    assert (result.stdout, result.earlier) == ("own\n", ())
    assert (tmp_path / "runs").read_text() == "x\n"


def test_each_run_has_the_whole_time_limit(tmp_path):
    result = turns(tmp_path, works("1", FOR_EVER), f"{works('2', 2)}; echo answer", timeout_s=3).result()
    assert result.stdout == "answer\n"
    (tmp_path / "log").unlink()
    result = turns(tmp_path, f"{works('1', 2)}; echo own", works("2", FOR_EVER), timeout_s=3).result()
    assert result.stdout == "own\n" and not result.timed_out


def test_after_the_time_limit_of_the_first_run_the_second_one_goes_on_alone(tmp_path):
    late = f"{works('2', 3.4)}; echo answer"
    result = turns(tmp_path, works("1", FOR_EVER), late, timeout_s=4, stuck=slow_only_at_first).result()
    assert result.stdout == "answer\n" and not result.timed_out
    assert turns_taken(tmp_path)[-1][0] == "2"


def test_without_a_sandbox_the_first_run_is_stopped_only_when_it_is_stuck(tmp_path):
    asked = replace(turns(tmp_path, works("1", FOR_EVER), "echo answer"), sandbox=detect_sandbox("none"))
    result = asked.result()
    assert result.stdout == "answer\n" and result.earlier[0].cpu_s >= STUCK_S


def test_two_runs_without_an_answer_are_a_time_limit_of_the_first(tmp_path):
    result = turns(tmp_path, works("1", FOR_EVER), works("2", FOR_EVER), timeout_s=2).result()
    assert result.timed_out and result.time_limit == "2 s of CPU time"
    assert result.display_argv[-1] != SECOND and [run.display_argv[-1] for run in result.earlier] == [SECOND]
    assert (tmp_path / "runs").read_text() == "x\n" and result.cpu_s < 6
    wait_until_both_are_gone(tmp_path)


@pytest.mark.parametrize("second", ["echo answer", NOTHING])
@pytest.mark.parametrize("killed", ["1", "2"])
def test_a_run_that_dies_while_it_is_paused_leaves_the_other_one(tmp_path, killed, second):
    first, second = f"{works('1', 3)} && echo own", f"{works('2', 3)} && {second}"
    pool = RunAhead(jobs=4, memory_mb=PLENTY_MB)
    asked = turns(tmp_path, first, second)
    pool.start(asked)
    os.kill(wait_until_paused(tmp_path, killed), signal.SIGKILL)
    result = pool.run(asked)
    pool.close()
    if killed == "2":
        assert result.stdout == "own\n"
    elif second.endswith("answer"):
        assert result.stdout == "answer\n"
    else:
        assert (result.stdout, result.exit_code) == ("", 137)
    wait_until_both_are_gone(tmp_path)


@pytest.mark.parametrize("jobs", [1, 4])
@pytest.mark.parametrize("whole_group", [False, True])
@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGKILL, signal.SIGINT])
@pytest.mark.parametrize("paused", ["1", "2"])
def test_no_run_stays_when_leanc_is_killed_while_one_is_paused(tmp_path, paused, number, whole_group, jobs):
    parent = subprocess.Popen(
        [sys.executable, "-c", TAKES_TURNS, str(tmp_path), str(jobs)],
        env={**os.environ, "PYTHONPATH": f"{REPO_ROOT}:{REPO_ROOT / 'tests'}"},
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        wait_until_paused(tmp_path, paused)
        (os.killpg if whole_group else os.kill)(parent.pid, number)
        parent.wait(timeout=20)
        wait_until_both_are_gone(tmp_path)
    finally:
        parent.kill()
        parent.wait()


@dataclass
class EndsTheRunLater:
    after_s: float = STUCK_S
    ends_the_run: bool = False
    told: str = "smaller bounds"

    def begin(self, _: RunBeside) -> EndsTheRunLater:
        return self

    def __call__(self, _: bytearray, cpu: CpuMeter) -> bool:
        self.ends_the_run = cpu.sampled_s >= self.after_s
        return self.ends_the_run


def test_the_work_beside_the_first_run_ends_both(tmp_path):
    asked = replace(turns(tmp_path, works("1", FOR_EVER), works("2", FOR_EVER)), beside=EndsTheRunLater())
    result = asked.result()
    assert (result.stopped, result.earlier, result.beside) == (True, (), "smaller bounds")
    assert result.display_argv[-1] != SECOND and STUCK_S + SLOW_S < result.cpu_s < 4 * STUCK_S
    wait_until_both_are_gone(tmp_path)


def test_runs_that_are_not_needed_any_more_end_with_the_paused_one(tmp_path):
    pool = RunAhead(jobs=4, memory_mb=PLENTY_MB)
    pool.start(turns(tmp_path, works("1", FOR_EVER), works("2", FOR_EVER)))
    wait_until_paused(tmp_path, "1")
    pool.discard()
    wait_until_both_are_gone(tmp_path)
    pool.close()


SAYS_ITS_LIMIT = "ulimit -v; echo answer"


def allowed_mb(stdout: str) -> int:
    return int(stdout.split()[0]) // 1024


def test_the_second_run_may_hold_half_of_what_the_first_one_leaves(tmp_path):
    result = turns(tmp_path, works("1", FOR_EVER), SAYS_ITS_LIMIT, memory_mb=MEMORY_MB).result()
    assert MEMORY_MB / 2 - 100 < allowed_mb(result.stdout) < MEMORY_MB / 2


def with_a_large_first_run(folder: Path) -> Command:
    large = works("1", FOR_EVER, MEMORY_MB // ROOM_PER_MEMORY_OF_THE_FIRST)
    return turns(folder, large, SAYS_ITS_LIMIT, memory_mb=MEMORY_MB, stuck=lambda _, waits: lambda _, cpu: cpu.sampled_s >= (1.3 if waits else 2))


def test_a_large_first_run_is_not_paused_but_stopped_later(tmp_path):
    result = with_a_large_first_run(tmp_path).result()
    assert allowed_mb(result.stdout) == MEMORY_MB
    assert result.earlier[0].cpu_s >= 2 and [mark for mark, _ in turns_taken(tmp_path)] == ["1"]


def test_the_work_beside_a_large_first_run_is_still_asked(tmp_path):
    result = replace(with_a_large_first_run(tmp_path), beside=EndsTheRunLater(2)).result()
    assert (result.stopped, result.earlier, result.beside) == (True, (), "smaller bounds")


def test_a_first_run_that_grows_ends_the_second_one(tmp_path):
    growing = f"{works('1', 4, MEMORY_MB // 2)}; echo own"
    result = turns(tmp_path, growing, works("2", FOR_EVER), memory_mb=MEMORY_MB).result()
    assert result.stdout == "own\n"
    assert [mark for mark, _ in turns_taken(tmp_path)] == ["1", "2", "1"]


def test_the_memory_of_both_runs_stays_below_the_limit():
    class Holds(CpuMeter):
        def address_space_mb(self) -> float:
            return self.sampled_s

    limits = Limits(memory_mb=1000)
    assert limits_beside(Holds(0, 0.0, 200.0), limits).memory_mb == 400
    assert limits_beside(Holds(0, 0.0, 200.1), limits) is None
    assert limits_beside(Holds(0, 0.0, float("inf")), limits) is None
    assert limits_beside(Holds(0, 0.0, 1e9), Limits()) == Limits()


def test_the_address_space_of_a_whole_tree_counts(tmp_path):
    text = f"{works('1', 2, 200)} & {works('2', 2, 300)} & wait"
    pid = os.spawnv(os.P_NOWAIT, "/bin/sh", ["/bin/sh", "-c", f"cd {tmp_path}; {text}"])
    meter = CpuMeter(pid, time.monotonic())
    wait_until(lambda: meter.address_space_mb() > 500)
    os.waitpid(pid, 0)
    assert meter.address_space_mb() == float("inf")
