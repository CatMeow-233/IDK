from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

__all__ = ["CpuMeter"]

PROCESSES = Path("/proc")
SAMPLE_INTERVAL_S = 0.25
CPU_TICKS_OF_THE_PROCESS_AND_ITS_REAPED_CHILDREN = slice(11, 15)
UNREADABLE = -1.0


def _cpu_ticks(pid: str) -> int:
    process = PROCESSES / pid
    after_the_name = (process / "stat").read_bytes().rpartition(b")")[2].split()
    children = (process / "task" / pid / "children").read_text(encoding="ascii").split()
    return sum(map(int, after_the_name[CPU_TICKS_OF_THE_PROCESS_AND_ITS_REAPED_CHILDREN])) + sum(map(_cpu_ticks, children))


@dataclass
class CpuMeter:
    pid: int
    sampled_at: float
    sampled_s: float = 0.0

    def sample(self, at_once: bool = False) -> None:
        now = time.monotonic()
        if now - self.sampled_at < SAMPLE_INTERVAL_S and not at_once:
            return
        try:
            used_s = _cpu_ticks(str(self.pid)) / os.sysconf("SC_CLK_TCK")
        except OSError:
            used_s = UNREADABLE
        if used_s >= self.sampled_s:
            self.sampled_at, self.sampled_s = now, used_s

    def at_most_s(self) -> float:
        return self.sampled_s + time.monotonic() - self.sampled_at
