from __future__ import annotations

import os
import time
from collections.abc import Callable
from pathlib import Path

from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import Command, SecondTry
from leanc.foundation.runner import Limits, ProcResult, minimal_env
from leanc.foundation.sandbox import SandboxMounts, detect_sandbox

SHELL = "/bin/sh"
WAITS = "echo waits; exec sleep 60"
SPINS = "while :; do :; done"
WAIT_S = 20.0
PLENTY_MB = 1 << 20
SECOND = "second"
NO_ANSWER = 6
ONE_CPU_SECOND = "1 s of CPU time"
STUCK_ONCE = "if [ -e began ]; then echo own; else touch began; echo waits; exec sleep 60; fi"


def uses_cpu(seconds: float) -> str:
    return f"/usr/bin/python3 -c 'import time\nwhile time.process_time() < {seconds}: pass'"


PIECES_BELOW_THE_LIMIT = f"for i in 1 2 3 4 5 6 7 8 9; do {uses_cpu(0.4)}; done; echo answer"


def says_waits(*_: float) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda output, _: b"waits" in output


def never(*_: float) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda *_: False


def one_cpu_second_used(*_: float) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda _, cpu: cpu.sampled_s >= 1


def says_answer(_: str, proc: ProcResult) -> bool:
    return proc.exit_code == 0 and proc.stdout.endswith("answer\n")


def command(folder: Path, first: str, second: str, *, stuck=says_waits, timeout_s: float = 60.0, sandbox: str = "none") -> Command:
    text = f'if [ "$1" = {SECOND} ]; then {second}; else echo x >> runs; {first}; fi'
    limits = Limits(timeout_s=timeout_s, busy_until=time.monotonic() + 600)
    mounts = SandboxMounts(rw=[str(folder)])
    second_try = SecondTry((SECOND,), {"OF_THE_SECOND": "x"}, (), stuck, says_answer)
    argv = (SHELL, "-c", text, SHELL)
    return Command(argv, str(folder), limits, minimal_env(), sandbox=detect_sandbox(sandbox), mounts=mounts, second_try=second_try)


def gone(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def wait_until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + WAIT_S
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.02)
