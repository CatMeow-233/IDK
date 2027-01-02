from __future__ import annotations

import signal
from dataclasses import replace
from pathlib import Path

import pytest
from cbmc_support import wall_clock_out_of_reach
from second_try_support import (
    NO_ANSWER,
    ONE_CPU_SECOND,
    PIECES_BELOW_THE_LIMIT,
    PLENTY_MB,
    SECOND,
    SPINS,
    STUCK_ONCE,
    WAITS,
    command,
    gone,
    never,
    one_cpu_second_used,
    uses_cpu,
    wait_until,
)

from leanc.foundation.run_ahead import RunAhead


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
    second_try = replace(asked.second_try, answered=lambda printed, proc: seen.append((printed, proc.stdout)) is None)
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
