from __future__ import annotations

import signal
import time
from pathlib import Path

import pytest

from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.runner import Limits, RunningCommand, start_command
from leanc.foundation.stream_pump import PumpEnd

LIMIT_S = 1.8
PAUSE_S = 2.0
ENDS_BEFORE_THE_LIMIT = "sleep 1; echo done"


def started(folder: Path, text: str) -> RunningCommand:
    running = start_command(["/bin/sh", "-c", text], cwd=folder, limits=Limits(timeout_s=LIMIT_S))
    assert isinstance(running, RunningCommand)
    return running


def at_once(_: bytearray, __: CpuMeter) -> bool:
    return True


def at_once_but_slowly(_: bytearray, __: CpuMeter) -> bool:
    time.sleep(PAUSE_S)
    return True


def pause(running: RunningCommand) -> None:
    assert running.go_on(at_once) is PumpEnd.STOPPED
    with running.standing_still():
        time.sleep(PAUSE_S)


def test_a_pause_moves_the_wall_clock_limit(tmp_path):
    with started(tmp_path, ENDS_BEFORE_THE_LIMIT) as running:
        pause(running)
        result = running.finish(running.go_on())
    assert (result.stdout, result.timed_out) == ("done\n", False)


def test_the_limit_holds_after_a_pause(tmp_path):
    with started(tmp_path, "sleep 60") as running:
        pause(running)
        result = running.finish(running.go_on())
    assert result.timed_out and PAUSE_S + LIMIT_S <= result.duration_s < 2 * PAUSE_S + LIMIT_S


def test_the_time_of_a_rule_moves_the_limit_of_every_later_part(tmp_path):
    with started(tmp_path, ENDS_BEFORE_THE_LIMIT) as running:
        assert running.go_on(at_once_but_slowly) is PumpEnd.STOPPED
        result = running.finish(running.go_on())
    assert (result.stdout, result.timed_out) == ("done\n", False)


def test_a_pause_is_no_cpu_time(tmp_path):
    with started(tmp_path, "sleep 60") as running:
        pause(running)
        assert running.cpu.at_most_s() < PAUSE_S / 2
        result = running.finish(PumpEnd.STOPPED)
    assert result.stopped and result.cpu_s < PAUSE_S / 2


def test_an_exception_ends_the_run(tmp_path):
    with pytest.raises(KeyboardInterrupt), started(tmp_path, "sleep 60") as running:
        raise KeyboardInterrupt
    assert running.proc.returncode == -signal.SIGKILL
