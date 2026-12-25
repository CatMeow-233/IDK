from __future__ import annotations

import errno
import os
import signal
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

from leanc.foundation import run_ahead
from leanc.foundation.run_ahead import Command, RunAhead
from leanc.foundation.runner import Limits, minimal_env
from leanc.foundation.sandbox import SandboxMounts, detect_sandbox

SHELL = "/bin/sh"
PLENTY_MB = 1 << 20
REPO_ROOT = Path(__file__).resolve().parent.parent
STARTED = "started"
WAIT_S = 20.0

STARTS_THREE_AND_RUNS_ONE = """
import signal
import sys
from leanc.foundation.run_ahead import Command, RunAhead
from leanc.foundation.runner import Limits, minimal_env
from leanc.foundation.sandbox import SandboxMounts, detect_sandbox

signal.signal(signal.SIGINT, signal.default_int_handler)
kind, marker, folder = sys.argv[1:]
sandbox = detect_sandbox("auto") if kind == "bwrap" else None
mounts = SandboxMounts(rw=[folder])

def sleeper(name):
    text = f": {marker}; touch {folder}/{name}; sleep 300; :"
    return Command(("/bin/sh", "-c", text), folder, Limits(timeout_s=200), minimal_env(), sandbox=sandbox, mounts=mounts)

pool = RunAhead(jobs=4, memory_mb=1 << 20)
for name in "abc":
    pool.start(sleeper(name))
pool.run(sleeper("d"))
"""


def shell(text: str, folder: Path, **options) -> Command:
    limits = options.pop("limits", Limits(timeout_s=60))
    return Command((SHELL, "-c", text), str(folder), limits, minimal_env(), **options)


def wait_until(condition) -> None:
    deadline = time.monotonic() + WAIT_S
    while not condition():
        assert time.monotonic() < deadline
        time.sleep(0.02)


@pytest.fixture
def pool():
    pool = RunAhead(jobs=4, memory_mb=PLENTY_MB)
    yield pool
    pool.close()


def logged(folder: Path) -> list[str]:
    log = folder / "log"
    return log.read_text().split() if log.is_file() else []


def test_a_started_command_runs_once_and_gives_the_result_of_a_direct_run(tmp_path, pool):
    command = shell("echo x >> log; echo out; echo err >&2; exit 3", tmp_path)
    pool.start(command)
    taken = pool.run(command)
    assert logged(tmp_path) == ["x"]
    direct = command.result()
    assert (taken.stdout, taken.stderr, taken.exit_code) == ("out\n", "err\n", 3)
    assert replace(taken, duration_s=direct.duration_s, cpu_s=direct.cpu_s) == direct


def test_results_are_taken_in_the_order_of_the_caller_whatever_finishes_first(tmp_path, pool):
    commands = [shell(f"sleep {seconds}; echo {seconds}", tmp_path) for seconds in (0.4, 0.2, 0)]
    for command in commands:
        pool.start(command)
    assert [pool.run(command).stdout for command in commands] == ["0.4\n", "0.2\n", "0\n"]


def test_one_job_starts_nothing_ahead(tmp_path):
    pool = RunAhead(jobs=1, memory_mb=PLENTY_MB)
    command = shell("echo x >> log", tmp_path)
    pool.start(command)
    assert not pool.waiting and not pool.live
    assert pool.run(command).ok and logged(tmp_path) == ["x"]
    assert not pool.idle


def test_a_run_with_the_same_words_but_another_environment_is_another_run(tmp_path, pool):
    command = shell("echo $LEANC_WORD", tmp_path)
    other = Command(command.argv, command.cwd, command.limits, {**command.env, "LEANC_WORD": "other"})
    pool.start(command)
    assert pool.run(other).stdout == "other\n"
    assert pool.run(command).stdout == "\n"


HANGS_BESIDE_ANOTHER = "echo x >> log; if [ -e beside ]; then sleep 60; fi; echo done"
IS_BESIDE = "touch beside; trap 'rm -f beside' EXIT; sleep 1; echo beside"


@pytest.mark.parametrize("ahead", [True, False])
def test_a_run_that_times_out_beside_another_is_repeated_alone(tmp_path, pool, ahead):
    (tmp_path / "beside").touch()
    slow = shell("sleep 60", tmp_path)
    pool.start(slow)
    command = shell(HANGS_BESIDE_ANOTHER, tmp_path, limits=Limits(timeout_s=1))
    if ahead:
        pool.start(command)
    wait_until(lambda: len(pool.live) == 1 + ahead)
    dismiss = pool._dismiss

    def leave(worker):
        dismiss(worker)
        (tmp_path / "beside").unlink(missing_ok=True)

    pool._dismiss = leave
    result = pool.run(command)
    assert result.ok and result.stdout == "done\n"
    assert logged(tmp_path) == ["x", "x"]
    assert not pool.live and not pool.waiting


def test_a_run_that_times_out_alone_is_not_repeated(tmp_path, pool):
    command = shell("echo x >> log; sleep 60", tmp_path, limits=Limits(timeout_s=0.5))
    pool.start(command)
    result = pool.run(command)
    assert result.timed_out and result.time_limit
    assert logged(tmp_path) == ["x"]


@pytest.mark.parametrize("ending", ["kill -9 $$", "exit 137"])
def test_a_run_killed_beside_another_is_repeated_alone(tmp_path, pool, ending):
    pool.start(shell("sleep 60", tmp_path))
    command = shell(f"echo x >> log; [ $(wc -l < log) -gt 1 ] || {{ {ending}; }}; echo done", tmp_path)
    pool.start(command)
    assert pool.run(command).stdout == "done\n"
    assert logged(tmp_path) == ["x", "x"]


@pytest.mark.parametrize("asked_for_s", [60, 30])
def test_a_run_cut_at_the_output_limit_beside_another_is_not_repeated(tmp_path, pool, asked_for_s):
    text = "echo x >> log; exec yes"
    pool.start(shell("sleep 60", tmp_path))
    pool.start(shell(text, tmp_path, limits=Limits(timeout_s=60, max_output_bytes=1000)))
    result = pool.run(shell(text, tmp_path, limits=Limits(timeout_s=asked_for_s, max_output_bytes=1000)))
    assert result.output_truncated and not result.ok and len(result.stdout) == 1000
    assert logged(tmp_path) == ["x"] and len(pool.live) == 1


def test_a_lost_worker_leads_to_a_run_alone(tmp_path, pool):
    command = shell("echo x >> log; [ $(wc -l < log) -gt 1 ] || sleep 60; echo done", tmp_path)
    pool.start(command)
    wait_until(lambda: logged(tmp_path) == ["x"])
    os.kill(pool.live[0].worker.pid, signal.SIGKILL)
    assert pool.run(command).stdout == "done\n"


def finish_the_live_runs(pool: RunAhead) -> None:
    while pool.live:
        pool._collect()


@pytest.mark.parametrize(("seconds", "finished_before"), [(0, False), (0, True), (2, True), (60, False)])
def test_an_early_run_with_a_longer_limit_stands_only_within_the_limit_asked_for(tmp_path, pool, seconds, finished_before):
    text = f"echo x >> log; sleep {seconds}; echo done"
    started = time.monotonic()
    pool.start(shell(text, tmp_path, limits=Limits(timeout_s=60)))
    if finished_before:
        finish_the_live_runs(pool)
    result = pool.run(shell(text, tmp_path, limits=Limits(timeout_s=1)))
    assert result.timed_out == (seconds > 0)
    assert logged(tmp_path) == ["x"] * (1 + result.timed_out)
    assert time.monotonic() - started < WAIT_S


def test_an_early_run_that_waited_stands_where_the_limit_counts_cpu_time(tmp_path, pool):
    text, busy_until = "echo x >> log; sleep 1.5; echo done", time.monotonic() + 600
    pool.start(shell(text, tmp_path, limits=Limits(timeout_s=60, busy_until=busy_until)))
    finish_the_live_runs(pool)
    assert pool.run(shell(text, tmp_path, limits=Limits(timeout_s=1, busy_until=busy_until))).ok
    assert logged(tmp_path) == ["x"]


def test_an_early_run_that_ended_unnoticed_is_not_given_up(tmp_path, pool):
    text = "echo x >> log; echo done"
    pool.start(shell(text, tmp_path, limits=Limits(timeout_s=60)))
    time.sleep(1.5)
    assert pool.run(shell(text, tmp_path, limits=Limits(timeout_s=1))).ok
    assert logged(tmp_path) == ["x"]


def test_a_repeated_run_finds_the_files_written_for_it(tmp_path, pool):
    folder = tmp_path / "build"
    folder.mkdir()
    (folder / "input").write_text("the input")
    pool.start(shell("sleep 60", tmp_path))
    text = "echo x >> log; [ $(wc -l < log) -gt 1 ] || exit 137; cat build/input"
    pool.start(shell(text, tmp_path, leftovers=(str(folder),)))
    assert pool.run(shell(text, tmp_path)).stdout == "the input"
    assert logged(tmp_path) == ["x", "x"]


@pytest.mark.parametrize("number", run_ahead.SIGNALS_FOR_LEANC)
def test_a_signal_for_leanc_that_reaches_a_worker_does_not_end_its_run(tmp_path, pool, number):
    command = shell("echo x >> log; while [ ! -e signalled ]; do sleep 0.05; done; echo done", tmp_path)
    pool.start(command)
    wait_until(lambda: logged(tmp_path))
    os.kill(pool.live[0].worker.pid, number)
    (tmp_path / "signalled").touch()
    assert pool.run(command).stdout == "done\n"
    assert logged(tmp_path) == ["x"]


def test_results_that_nobody_has_taken_hold_back_the_next_runs(tmp_path, pool, monkeypatch):
    monkeypatch.setattr(run_ahead, "MAX_UNREAD_CHARACTERS", 3)
    first, second = shell("echo long", tmp_path), shell("echo x >> log", tmp_path)
    pool.start(first)
    finish_the_live_runs(pool)
    pool.start(second)
    assert not pool.live
    assert pool.run(first).ok and len(pool.live) == 1
    assert pool.run(second).ok and logged(tmp_path) == ["x"]


def most_at_once(folder: Path) -> int:
    level = most = 0
    for word in logged(folder):
        level += 1 if word == "in" else -1
        most = max(most, level)
    return most


@pytest.mark.parametrize(("jobs", "memory_mb", "most"), [(4, 3000, 3), (4, 2999, 2), (2, PLENTY_MB, 2), (4, 10, 1), (4, PLENTY_MB, 4)])
def test_jobs_and_memory_bound_the_runs_and_count_the_one_waited_for(tmp_path, jobs, memory_mb, most):
    pool = RunAhead(jobs=jobs, memory_mb=memory_mb)
    limits = Limits(timeout_s=60, memory_mb=1000)
    commands = [shell(f"echo in >> log; sleep 0.3; echo out >> log; : {number}", tmp_path, limits=limits) for number in range(6)]
    for command in commands[1:]:
        pool.start(command)
    for command in commands:
        assert pool.run(command).ok
    pool.close()
    assert most_at_once(tmp_path) == most


def test_a_large_run_waits_until_the_live_ones_leave_it_enough_memory(tmp_path):
    pool = RunAhead(jobs=4, memory_mb=2500)
    small, large = (
        shell(f"echo in >> log; sleep {seconds}; echo out >> log", tmp_path, limits=Limits(timeout_s=60, memory_mb=memory_mb))
        for seconds, memory_mb in ((0.5, 1000), (0.1, 2000))
    )
    pool.start(small)
    wait_until(lambda: logged(tmp_path))
    assert pool.run(large).ok and pool.run(small).ok
    pool.close()
    assert logged(tmp_path) == ["in", "out"] * 2


def test_a_follower_starts_when_its_leader_has_succeeded(tmp_path, pool):
    follower = shell("echo followed >> log", tmp_path)
    for leader, runs in ((shell("exit 1", tmp_path), []), (shell("exit 0", tmp_path), ["followed"])):
        pool.start(leader, lambda _: pool.start(follower))
        pool.run(leader)
        assert len(pool.live) == len(runs)
    assert pool.run(follower).ok and logged(tmp_path) == ["followed"]


def test_unused_runs_are_killed_and_their_outputs_removed(tmp_path, pool):
    finished, unfinished = str(tmp_path / "finished.o"), str(tmp_path / "unfinished.o")
    pool.start(shell("touch finished.o", tmp_path, outputs=(finished,)))
    pool.start(shell("touch unfinished.o; echo $$ > pid; sleep 60; :", tmp_path, outputs=(unfinished,)))
    wait_until(lambda: (tmp_path / "pid").is_file() and (tmp_path / "pid").read_text().strip() and Path(finished).is_file())
    pid = int((tmp_path / "pid").read_text())
    pool.discard()
    assert not Path(finished).exists() and not Path(unfinished).exists()
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_a_folder_that_a_killed_tool_still_writes_to_does_not_stop_leanc(tmp_path, pool, monkeypatch):
    folder = tmp_path / "build"
    folder.mkdir()

    def not_empty(path, **_):
        raise OSError(errno.ENOTEMPTY, os.strerror(errno.ENOTEMPTY), path)

    monkeypatch.setattr(os, "rmdir", not_empty)
    pool.start(shell("sleep 60", tmp_path, leftovers=(str(folder),)))
    pool.discard()
    assert not pool.live


def test_closing_after_a_failed_removal_does_not_fail_again(tmp_path, pool):
    (tmp_path / "a.o").touch()
    pool.start(shell("sleep 60", tmp_path, outputs=(str(tmp_path / "a.o" / "b.o"),)))
    with pytest.raises(NotADirectoryError):
        pool.discard()
    pool.close()


def test_two_commands_that_write_one_file_never_run_side_by_side(tmp_path, pool):
    output = str(tmp_path / "shared.o")
    first, second = (shell(f"echo {word} > shared.o", tmp_path, outputs=(output,)) for word in ("first", "second"))
    pool.start(first)
    pool.start(second)
    assert len(pool.live) + len(pool.waiting) + len(pool.finished) == 1
    for command, word in ((first, "first"), (second, "second")):
        assert pool.run(command).ok and Path(output).read_text().split() == [word]


def test_an_output_of_an_earlier_run_is_removed_first(tmp_path):
    output = tmp_path / "old.o"
    output.touch()
    assert RunAhead().run(shell("[ ! -e old.o ]", tmp_path, outputs=(str(output),))).ok


def running(marker: str) -> list[str]:
    listed = subprocess.run(["pgrep", "-f", f"^/bin/sh -c : {marker}"], capture_output=True, text=True, check=False)
    return listed.stdout.split()


@pytest.mark.parametrize("whole_group", [False, True])
@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGKILL, signal.SIGINT])
@pytest.mark.parametrize("kind", ["none", "bwrap"])
def test_killing_leanc_leaves_no_tool_running(tmp_path, kind, number, whole_group):
    if kind == "bwrap" and not detect_sandbox("auto").active:
        pytest.skip("functional bwrap sandbox not available")
    marker = f"leanc-{tmp_path.name}-{os.getpid()}"
    parent = subprocess.Popen(
        [sys.executable, "-c", STARTS_THREE_AND_RUNS_ONE, kind, marker, str(tmp_path)],
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        wait_until(lambda: all((tmp_path / name).is_file() for name in "abcd"))
        assert len(running(marker)) >= 4
        (os.killpg if whole_group else os.kill)(parent.pid, number)
        parent.wait(timeout=WAIT_S)
        wait_until(lambda: not running(marker))
    finally:
        parent.kill()
        parent.wait()


def test_the_default_number_of_jobs_and_the_memory_follow_the_control_group(tmp_path, monkeypatch):
    monkeypatch.setattr(run_ahead, "CGROUP", tmp_path)
    monkeypatch.setattr(os, "sched_getaffinity", lambda _: set(range(16)))
    everything = run_ahead.memory_budget_mb()
    assert run_ahead.default_jobs() == run_ahead.MAX_DEFAULT_JOBS and everything > 0
    (tmp_path / "cpu.max").write_text("200000 100000\n")
    (tmp_path / "memory.max").write_text(f"{300 * run_ahead.MIB}\n")
    (tmp_path / "memory.current").write_text(f"{100 * run_ahead.MIB}\n")
    assert run_ahead.default_jobs() == 2 and run_ahead.memory_budget_mb() == 200
    (tmp_path / "cpu.max").write_text("max 100000\n")
    (tmp_path / "memory.max").write_text("max\n")
    assert run_ahead.default_jobs() == run_ahead.MAX_DEFAULT_JOBS and run_ahead.memory_budget_mb() > 200


def test_without_proc_meminfo_every_run_is_alone(tmp_path, monkeypatch):
    monkeypatch.setattr(run_ahead, "MEMINFO", tmp_path / "missing")
    assert run_ahead.default_jobs() == 1 and run_ahead.memory_budget_mb() == 0


def test_a_sandboxed_command_started_ahead_stays_in_the_sandbox(tmp_path, pool, needs_bwrap):
    command = shell("id -u; cat /proc/net/dev | wc -l", tmp_path, sandbox=detect_sandbox("auto"), mounts=SandboxMounts(ro=[str(tmp_path)]))
    pool.start(command)
    taken = pool.run(command)
    assert taken.sandbox == "bwrap" and taken.stdout == command.result().stdout
    assert taken.stdout.split()[0] == "65534"
