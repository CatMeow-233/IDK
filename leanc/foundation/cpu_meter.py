from __future__ import annotations

import os
import signal
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

__all__ = ["CpuMeter", "paused"]

PROCESSES = Path("/proc")
SAMPLE_INTERVAL_S = 0.25
CPU_TICKS_OF_THE_PROCESS_AND_ITS_REAPED_CHILDREN = slice(11, 15)
UNREADABLE = -1.0


def _children(pid: str) -> list[str]:
    return (PROCESSES / pid / "task" / pid / "children").read_text(encoding="ascii").split()


def _cpu_ticks(pid: str) -> int:
    after_the_name = (PROCESSES / pid / "stat").read_bytes().rpartition(b")")[2].split()
    children = _children(pid)
    return sum(map(int, after_the_name[CPU_TICKS_OF_THE_PROCESS_AND_ITS_REAPED_CHILDREN])) + sum(map(_cpu_ticks, children))


def _signal_tree(pid: str, number: signal.Signals) -> bool:
    try:
        os.kill(int(pid), number)
        children = _children(pid)
    except OSError:
        return False
    return all([_signal_tree(child, number) for child in children])


@contextmanager
def paused(pid: int) -> Iterator[None]:
    _signal_tree(str(pid), signal.SIGSTOP)
    try:
        yield
    finally:
        _signal_tree(str(pid), signal.SIGCONT)


@dataclass
class CpuMeter:
    pid: int
    sampled_at: float
    sampled_s: float = 0.0

    def sample(self) -> None:
        now = time.monotonic()
        if now - self.sampled_at < SAMPLE_INTERVAL_S:
            return
        try:
            used_s = _cpu_ticks(str(self.pid)) / os.sysconf("SC_CLK_TCK")
        except OSError:
            used_s = UNREADABLE
        if used_s >= self.sampled_s:
            self.sampled_at, self.sampled_s = now, used_s

    def at_most_s(self) -> float:
        return self.sampled_s + time.monotonic() - self.sampled_at
