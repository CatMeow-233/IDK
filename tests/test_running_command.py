from __future__ import annotations

import signal
import time
from pathlib import Path

import pytest

from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.runner import Limits, RunningCommand, start_command
from leanc.foundation.stream_pump import PumpEnd

LIMIT_S, PAUSE_S = 2.0, 1.0
NO_LIMIT_S = 600.0


def started(folder: Path, text: str = "sleep 60", timeout_s: float = NO_LIMIT_S) -> RunningCommand:
    running = start_command(["/bin/sh", "-c", text], cwd=folder, limits=Limits(timeout_s=timeout_s))
    assert isinstance(running, RunningCommand)
    return running


def at_once(_: bytearray, __: CpuMeter) -> bool:
    return True


def at_once_but_slowly(_: bytearray, __: CpuMeter) -> bool:
    time.sleep(PAUSE_S)
    return True


def pause(running: RunningCommand) -> None:
    with running.standing_still():
        time.sleep(PAUSE_S)


def ask_a_slow_rule(running: RunningCommand) -> None:
    assert running.go_on(at_once_but_slowly) is PumpEnd.STOPPED


@pytest.mark.parametrize("waits", [pause, ask_a_slow_rule])
def test_the_wall_clock_limit_moves_by_the_time_that_the_run_waits(tmp_path, waits):
    with started(tmp_path) as running:
        for _ in range(2):
            limit, began = running.deadline, time.monotonic()
            waits(running)
            assert PAUSE_S <= running.deadline - limit <= time.monotonic() - began


def test_the_limit_holds_after_a_pause(tmp_path):
    with started(tmp_path, timeout_s=LIMIT_S) as running:
        pause(running)
        limit = running.deadline
        result = running.finish(running.go_on())
        assert running.deadline == limit <= time.monotonic()
    assert result.timed_out and result.duration_s >= PAUSE_S + LIMIT_S


def test_a_run_that_ends_after_a_pause_keeps_its_output(tmp_path):
    with started(tmp_path, "sleep 0.5; echo done") as running:
        assert running.go_on(at_once) is PumpEnd.STOPPED
        pause(running)
        result = running.finish(running.go_on())
    assert (result.stdout, result.timed_out) == ("done\n", False)


def test_a_pause_is_no_cpu_time(tmp_path):
    began = time.monotonic()
    with started(tmp_path) as running:
        assert running.go_on(at_once) is PumpEnd.STOPPED
        pause(running)
        assert running.cpu.at_most_s() <= time.monotonic() - began - PAUSE_S
        result = running.finish(PumpEnd.STOPPED)
    assert result.stopped and result.cpu_s <= time.monotonic() - began - PAUSE_S


def test_an_exception_ends_the_run(tmp_path):
    with pytest.raises(KeyboardInterrupt), started(tmp_path, "sleep 60") as running:
        raise KeyboardInterrupt
    assert running.proc.returncode == -signal.SIGKILL
