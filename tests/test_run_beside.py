from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

import pytest

from leanc.foundation.cpu_meter import CpuMeter, paused
from leanc.foundation.run_ahead import Command, RunAhead, RunBeside, SecondTry
from leanc.foundation.runner import Limits, ProcResult, minimal_env
from leanc.foundation.sandbox import SandboxMounts, detect_sandbox

SHELL = "/bin/sh"
PLENTY_MB = 1 << 20
BUSY = "while :; do :; done"
STOPPED = "T"
WAIT_S = 20.0


def shell(text: str, folder: Path, **options) -> Command:
    limits = options.pop("limits", Limits(timeout_s=60))
    return Command((SHELL, "-c", text), str(folder), limits, minimal_env(), mounts=SandboxMounts(rw=[str(folder)]), **options)


@dataclass
class Rule:
    beside: Beside
    run: RunBeside
    told: list[str] = field(default_factory=list)
    ends_the_run: bool = False

    def __call__(self, output: bytearray, cpu: CpuMeter) -> bool:
        if self.beside.waits_for.encode() not in output or self.told:
            return False
        self.told.append(self.run(self.beside.command, cpu).stdout)
        self.ends_the_run = self.beside.ends
        return self.ends_the_run


@dataclass(frozen=True)
class Beside:
    command: Command
    waits_for: str
    ends: bool

    def begin(self, run: RunBeside) -> Rule:
        return Rule(self, run)


@pytest.fixture(params=[1, 4])
def pool(request):
    pool = RunAhead(jobs=request.param, memory_mb=PLENTY_MB)
    yield pool
    pool.close()


def started(pool: RunAhead, command: Command) -> ProcResult:
    pool.start(command)
    return pool.run(command)


def test_the_work_beside_a_run_tells_its_result_and_can_end_the_run(tmp_path, pool):
    beside = Beside(shell("echo found", tmp_path), "ready", ends=True)
    result = started(pool, shell(f"echo ready; {BUSY}", tmp_path, beside=beside))
    assert result.stopped and not result.timed_out and result.stdout == "ready\n" and result.beside == ["found\n"]


def test_a_run_goes_on_when_the_work_beside_it_finds_nothing(tmp_path, pool):
    beside = Beside(shell("sleep 1; echo nothing", tmp_path), "ready", ends=False)
    result = started(pool, shell("echo ready; sleep 0.2; echo done; exit 3", tmp_path, beside=beside, limits=Limits(timeout_s=1.5)))
    assert (result.stopped, result.exit_code, result.stdout, result.beside) == (False, 3, "ready\ndone\n", ["nothing\n"])


def test_the_time_beside_a_run_is_not_counted_for_its_wall_clock_limit(tmp_path):
    beside = Beside(shell("sleep 2", tmp_path), "ready", ends=False)
    text = "echo ready; sleep 30"
    result = shell(text, tmp_path, beside=beside, limits=Limits(timeout_s=1)).result()
    assert result.timed_out and result.duration_s > 2.5


def test_a_run_beside_work_that_never_starts_is_the_run_alone(tmp_path):
    command = shell("echo out; exit 4", tmp_path)
    alone, together = command.result(), replace(command, beside=Beside(command, "never", ends=True)).result()
    assert (together.stdout, together.exit_code, together.stopped, together.beside) == (alone.stdout, alone.exit_code, False, [])


def state_of(pid: str) -> str:
    return Path(f"/proc/{pid}/stat").read_text().rpartition(")")[2].split()[0]


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + WAIT_S
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.02)


def test_the_run_stands_still_while_the_work_beside_it_runs_in_a_sandbox(tmp_path):
    sandbox = detect_sandbox("auto")
    if not sandbox.active:
        pytest.skip("bwrap not available")
    counted = tmp_path / "counted"
    text = f'echo ready; i=0; while [ $i -lt 40 ]; do i=$((i+1)); echo $i > {counted}; sleep 0.05; done; echo done'
    twice = f"sleep 0.3; a=$(cat {counted}); sleep 0.6; [ $a = $(cat {counted}) ] && echo still"
    for active, told in ((sandbox, "still\n"), (None, "")):
        beside = Beside(shell(twice, tmp_path, sandbox=active), "ready", ends=False)
        result = shell(text, tmp_path, sandbox=active, beside=beside).result()
        assert result.stdout == "ready\ndone\n" and result.beside == [told]


@dataclass
class ReadsTheTime:
    timeout_s: float
    waits: bool

    def __call__(self, output: bytearray, cpu: CpuMeter) -> bool:
        return b"ready" in output and cpu.at_most_s() >= self.timeout_s


def test_the_time_of_a_pause_is_no_cpu_time_of_the_run(tmp_path):
    sandbox = detect_sandbox("auto")
    if not sandbox.active:
        pytest.skip("bwrap not available")
    second = SecondTry(("second",), {}, (), ReadsTheTime, lambda first, second: True)
    beside = Beside(shell("sleep 3", tmp_path), "ready", ends=False)
    result = shell("echo ready; sleep 1", tmp_path, sandbox=sandbox, second_try=second, beside=beside, limits=Limits(timeout_s=2.5)).result()
    assert result.beside == [""] and not result.earlier and result.duration_s > 3 and result.cpu_s < 2.5


def test_a_whole_process_tree_is_paused_and_goes_on(tmp_path):
    pid = os.spawnv(os.P_NOWAIT, SHELL, [SHELL, "-c", f"{SHELL} -c '{BUSY}' & echo $! > {tmp_path}/child; wait"])
    child = tmp_path / "child"
    try:
        wait_until(lambda: child.is_file() and child.read_text().strip() != "")
        tree = [str(pid), child.read_text().strip()]
        with paused(pid):
            wait_until(lambda: all(state_of(member) == STOPPED for member in tree))
        wait_until(lambda: all(state_of(member) != STOPPED for member in tree))
    finally:
        for member in (child.read_text().strip(), str(pid)):
            os.kill(int(member), 9)
        os.waitpid(pid, 0)
    with paused(pid):
        pass


def test_a_run_ended_from_beside_stands_although_others_ran_with_it(tmp_path):
    pool = RunAhead(jobs=4, memory_mb=PLENTY_MB)
    log = tmp_path / "log"
    beside = Beside(shell("echo found", tmp_path), "ready", ends=True)
    command = shell(f"echo x >> {log}; echo ready; {BUSY}", tmp_path, beside=beside)
    pool.start(shell("sleep 3", tmp_path))
    pool.start(command)
    assert pool.run(command).stopped and log.read_text() == "x\n"
    pool.close()


def test_an_abandoned_run_takes_the_work_beside_it_along(tmp_path):
    pool = RunAhead(jobs=4, memory_mb=PLENTY_MB)
    begun = tmp_path / "begun"
    pool.start(shell(f"echo ready; {BUSY}", tmp_path, beside=Beside(shell(f": > {begun}; sleep 50", tmp_path), "ready", ends=False)))
    wait_until(begun.is_file)
    discarded_at = time.monotonic()
    pool.discard()
    assert time.monotonic() - discarded_at < WAIT_S / 2
    pool.close()


@dataclass
class StoppedAtOnce:
    timeout_s: float
    waits: bool

    def __call__(self, output: bytearray, cpu: CpuMeter) -> bool:
        return b"ready" in output


@pytest.mark.parametrize("ends", [True, False])
def test_the_work_beside_a_run_goes_before_its_second_try(tmp_path, ends):
    second = SecondTry(("second",), {}, (), StoppedAtOnce, lambda first, second: second.stdout == "second\n")
    beside = Beside(shell("echo found", tmp_path), "ready", ends)
    text = f'[ "$0" = second ] && echo second && exit 0; echo ready; {BUSY}'
    result = shell(text, tmp_path, second_try=second, beside=beside).result()
    assert (result.stdout, result.beside, len(result.earlier)) == (("ready\n", ["found\n"], 0) if ends else ("second\n", ["found\n"], 1))
