from __future__ import annotations

import os
import signal
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
from cbmc_support import wall_clock_out_of_reach

from leanc.foundation.cpu_meter import CpuMeter
from leanc.foundation.run_ahead import Command, RunAhead, SecondTry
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


def says_waits(_: float) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda output, _: b"waits" in output


def never(_: float) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda *_: False


def one_cpu_second_used(_: float) -> Callable[[bytearray, CpuMeter], bool]:
    return lambda _, cpu: cpu.sampled_s >= 1


def says_answer(_: ProcResult, proc: ProcResult) -> bool:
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


def test_only_the_second_run_gets_the_environment_of_the_second_try(tmp_path):
    asked = command(tmp_path, f'echo "one$OF_THE_SECOND" >> seen; {STUCK_ONCE}', 'echo "two$OF_THE_SECOND" >> seen')
    assert asked.result().stdout == "own\n"
    assert (tmp_path / "seen").read_text() == "one\ntwox\none\n"


def test_a_run_that_is_not_stuck_is_the_only_one(tmp_path):
    result = command(tmp_path, "echo waits; exit 3", "echo answer", stuck=never).result()
    assert (result.stdout, result.exit_code, result.stopped, result.earlier) == ("waits\n", 3, False, ())


@pytest.mark.parametrize("sandbox", ["none", "auto"])
def test_a_stuck_run_is_stopped_and_the_second_one_answers(tmp_path, needs_bwrap, sandbox):
    result = command(tmp_path, WAITS, "echo answer", sandbox=sandbox).result()
    assert (result.stdout, result.exit_code, result.timed_out) == ("answer\n", 0, False)
    assert result.display_argv[-1] == SECOND
    (first,) = result.earlier
    assert first.stopped and first.signal == signal.SIGKILL and first.stdout == "" and first.display_argv[-1] != SECOND
    assert result.duration_s > first.duration_s and result.cpu_s >= first.cpu_s


@pytest.mark.parametrize("second", [f"echo answer; exit {NO_ANSWER}", "echo answer; kill -9 $$", "echo answer; kill -XCPU $$", "echo half", "exit 0", "exec /no/such/program"])
def test_without_an_answer_the_first_command_runs_again_to_its_end(tmp_path, second):
    result = command(tmp_path, STUCK_ONCE, second).result()
    assert (result.stdout, result.exit_code) == ("own\n", 0)
    assert result.display_argv[-1] != SECOND
    assert [run.display_argv[-1] == SECOND for run in result.earlier] == [False, True]


def test_the_last_run_has_no_patience_but_the_full_time_limit(tmp_path):
    result = command(tmp_path, "if [ -e began ]; then echo waits; sleep 1; echo own; else touch began; echo waits; exec sleep 60; fi", "exit 1").result()
    assert result.stdout == "waits\nown\n" and not result.stopped and len(result.earlier) == 2


@pytest.mark.parametrize("second", [PIECES_BELOW_THE_LIMIT, SPINS])
def test_the_second_run_has_one_time_limit_for_all_its_processes(tmp_path, monkeypatch, second):
    wall_clock_out_of_reach(monkeypatch)
    result = command(tmp_path, STUCK_ONCE, second, timeout_s=1).result()
    assert (result.stdout, result.timed_out, len(result.earlier)) == ("own\n", False, 2)


def test_both_solvers_share_one_time_limit(tmp_path, monkeypatch):
    wall_clock_out_of_reach(monkeypatch)
    first = f"if [ -e began ]; then echo own; else touch began; {SPINS}; fi"
    result = command(tmp_path, first, f"{uses_cpu(1.5)}; echo answer", stuck=one_cpu_second_used, timeout_s=2).result()
    assert (result.stdout, [run.stopped for run in result.earlier]) == ("own\n", [True, True])


def test_only_the_first_command_can_end_at_the_time_limit(tmp_path, monkeypatch):
    wall_clock_out_of_reach(monkeypatch)
    result = command(tmp_path, f"echo waits; {SPINS}", SPINS, timeout_s=1).result()
    assert result.timed_out and result.time_limit == ONE_CPU_SECOND
    assert result.display_argv[-1] != SECOND and len(result.earlier) == 2
    assert (tmp_path / "runs").read_text() == "x\nx\n"


def test_the_answer_is_judged_beside_the_output_of_the_stopped_run(tmp_path):
    seen = []
    asked = command(tmp_path, WAITS, "echo answer")
    second_try = replace(asked.second_try, answered=lambda stopped, proc: seen.append((stopped.stdout, proc.stdout)) is None)
    assert replace(asked, second_try=second_try).result().stdout == "answer\n"
    assert seen == [("waits\n", "answer\n")]


def test_the_second_run_leaves_no_file_and_no_process(tmp_path, monkeypatch):
    of_the_user = tmp_path / "a;b"
    of_the_user.mkdir()
    monkeypatch.setenv("TMPDIR", str(of_the_user))
    second = f'echo "$TMPDIR" > folder; echo cnf > "$TMPDIR/left.cnf"; sleep 60 & echo $! > child; {SPINS}'
    result = command(tmp_path, STUCK_ONCE, second, timeout_s=1).result()
    assert result.stdout == "own\n"
    folder = Path((tmp_path / "folder").read_text().strip())
    assert folder.parent == Path("/tmp") and folder.name.startswith("leanc-second-run-") and not folder.exists()
    wait_until(lambda: gone(int((tmp_path / "child").read_text())))


def test_in_a_sandbox_the_second_run_keeps_its_private_temporary_folder(tmp_path, needs_bwrap):
    result = command(tmp_path, WAITS, "echo $TMPDIR; echo answer", sandbox="auto").result()
    assert result.stdout == "/tmp\nanswer\n"


@pytest.mark.parametrize("second", ["echo answer", "exit 1"])
def test_a_run_started_ahead_gives_the_same_result(tmp_path, second):
    folders = [tmp_path / "ahead", tmp_path / "direct"]
    for folder in folders:
        folder.mkdir()
    ahead, direct = (command(folder, STUCK_ONCE, second) for folder in folders)
    pool = RunAhead(jobs=4, memory_mb=PLENTY_MB)
    pool.start(ahead)
    taken = pool.run(ahead)
    pool.close()
    alone = direct.result()
    assert (taken.stdout, taken.exit_code, len(taken.earlier)) == (alone.stdout, alone.exit_code, len(alone.earlier))
    assert (folders[0] / "runs").read_text() == (folders[1] / "runs").read_text()


def test_a_second_run_that_is_not_needed_any_more_is_stopped_and_cleaned_up(tmp_path):
    second = f'echo "$TMPDIR" > folder; echo $$ > process; {SPINS}'
    pool = RunAhead(jobs=4, memory_mb=PLENTY_MB)
    pool.start(command(tmp_path, WAITS, second))
    process = tmp_path / "process"
    wait_until(lambda: process.is_file() and process.read_text().endswith("\n"))
    pool.close()
    wait_until(lambda: gone(int(process.read_text())))
    assert not Path((tmp_path / "folder").read_text().strip()).exists()
