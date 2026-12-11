from __future__ import annotations

import os
import resource
from pathlib import Path
from types import SimpleNamespace

import pytest
from ownership_support import LOG_NAME, build_process_binary, run_traced, trace_env

from leanc.backends.sanitizer import ownership_replay
from leanc.backends.sanitizer.ownership_analysis import (
    REENTERED_RUNTIME,
    SEVERAL_PROCESSES,
    SEVERAL_THREADS,
    build_trace,
)
from leanc.backends.sanitizer.ownership_log import (
    LOG_OPEN_FAILED,
    LOG_OPEN_FAILED_MARKER,
    log_open_problem,
    log_write_problem,
    parse_events,
)

pytestmark = pytest.mark.usefixtures("needs_clang")

ERRNO_PROBES = list(range(1, 7))
ERRNO_SITES = ("exit_hook", "malloc", "free", "malloc_enomem", "calloc_enomem", "realloc_enomem")
THREAD_REPEATS = 5
LOW_FILE_LIMIT = 256
PRECIOUS = "precious contents\n"
PLANTED_LOG = "E 0x1 0x2\nX 1 0x1 0x2\n"


@pytest.fixture(scope="module")
def process_binary(tmp_path_factory) -> Path:
    return build_process_binary(tmp_path_factory.mktemp("ownership_process") / "proj")


def _case_log(tmp_path: Path, name: str) -> Path:
    case_dir = tmp_path / name
    case_dir.mkdir()
    return case_dir / LOG_NAME


def _trace_problem(log: str) -> str | None:
    events = parse_events(log)
    if isinstance(events, str):
        return events
    run = build_trace(events)
    return run if isinstance(run, str) else None


def _low_file_limit() -> None:
    resource.setrlimit(resource.RLIMIT_NOFILE, (LOW_FILE_LIMIT, LOW_FILE_LIMIT))


@pytest.mark.parametrize("marker, problem", [("P", SEVERAL_PROCESSES), ("S", REENTERED_RUNTIME)])
def test_process_and_reentry_markers_reject_the_trace_with_their_own_message(marker, problem):
    assert _trace_problem(f"E 0x10 0x20\n{marker}\nX 1 0x10 0x20\n") == problem


def test_replay_reports_a_log_open_failure_before_reading_the_log(tmp_path, monkeypatch):
    proc = SimpleNamespace(error=None, timed_out=False, output_truncated=False, stderr=f"partial \n{LOG_OPEN_FAILED_MARKER}\n")
    monkeypatch.setattr(ownership_replay, "_run_program", lambda *args: (proc, tmp_path / LOG_NAME, "stem"))
    session = SimpleNamespace(raw_root=tmp_path)
    assert ownership_replay.replay(session, 0, SimpleNamespace(), None).problem == LOG_OPEN_FAILED
    assert log_open_problem(f"partial {LOG_OPEN_FAILED_MARKER}\n") is None


def test_replay_environment_turns_off_colored_reports(tmp_path):
    env = trace_env(tmp_path / LOG_NAME)
    assert "color=never" in env["ASAN_OPTIONS"].split(":") and "color=never" in env["LSAN_OPTIONS"].split(":")


@pytest.mark.parametrize("plain_reports", [True, False])
def test_errno_survives_hooks_while_probes_print_leak_reports(process_binary, tmp_path, plain_reports):
    result = run_traced(process_binary, "errno", _case_log(tmp_path, "errno"), ERRNO_PROBES, plain_reports)
    assert "Direct leak of 24 byte(s)" in result.stderr, result.stderr
    assert result.stdout.splitlines() == [f"{site} kept" for site in ERRNO_SITES], result.stdout


def test_probe_replays_clear_runtime_stack_residue_before_the_next_probe(process_binary, tmp_path):
    result = run_traced(process_binary, "errno", _case_log(tmp_path, "residue"), ERRNO_PROBES)
    assert "C 1 in 1" in result.log.splitlines(), result.log


def test_a_run_that_reaches_no_traced_code_leaves_an_empty_log(process_binary, tmp_path):
    result = run_traced(process_binary, "quiet", _case_log(tmp_path, "quiet"))
    assert result.log == "" and _trace_problem(result.log) is None
    assert log_open_problem(result.stderr) is None


@pytest.mark.parametrize("plant", ["fifo", "symlink", "regular_file"])
def test_a_planted_log_path_is_refused_without_a_hang_or_a_write(process_binary, tmp_path, plant):
    log = _case_log(tmp_path, plant)
    target = log.parent / "target.txt"
    target.write_text(PRECIOUS)
    if plant == "fifo":
        os.mkfifo(log)
    elif plant == "symlink":
        log.symlink_to(target.name)
    else:
        log.write_text(PLANTED_LOG)
    result = run_traced(process_binary, "fd_reuse", log)
    assert result.stderr.splitlines().count(LOG_OPEN_FAILED_MARKER) == 1, result.stderr
    assert log_open_problem(result.stderr) == LOG_OPEN_FAILED
    assert target.read_text() == PRECIOUS
    assert plant != "regular_file" or log.read_text() == PLANTED_LOG


def test_a_forked_child_marks_the_log_and_the_reader_names_it(process_binary, tmp_path):
    result = run_traced(process_binary, "fork", _case_log(tmp_path, "fork"))
    assert result.log is not None and "P" in result.log.splitlines(), result.log
    assert _trace_problem(result.log) == SEVERAL_PROCESSES


def test_a_child_forked_before_any_traced_event_keeps_its_evidence(process_binary, tmp_path):
    result = run_traced(process_binary, "fork_child_only", _case_log(tmp_path, "fork_child_only"))
    assert result.log is not None and "P" not in result.log.splitlines(), result.log
    assert _trace_problem(result.log) is None
    assert any(line.startswith("A ") and " 24 " in line for line in result.log.splitlines())
    assert "Direct leak of 24 byte(s)" in result.stderr, result.stderr


def test_two_processes_that_both_trace_after_an_early_fork_mark_the_log(process_binary, tmp_path):
    result = run_traced(process_binary, "fork_first_both", _case_log(tmp_path, "fork_first_both"))
    assert result.log is not None and result.log.splitlines().count("P") == 1, result.log
    assert _trace_problem(result.log) == SEVERAL_PROCESSES


def test_an_exec_of_the_traced_image_cannot_append_to_the_log(process_binary, tmp_path):
    result = run_traced(process_binary, "exec", _case_log(tmp_path, "exec"))
    assert log_open_problem(result.stderr) == LOG_OPEN_FAILED, result.stderr
    assert result.log is not None and _trace_problem(result.log) is None


def test_a_second_thread_is_reported_even_while_the_runtime_is_busy(process_binary, tmp_path):
    for attempt in range(THREAD_REPEATS):
        result = run_traced(process_binary, "thread", _case_log(tmp_path, f"thread{attempt}"))
        assert result.log is not None and "T" in result.log.splitlines(), attempt
        assert _trace_problem(result.log) == SEVERAL_THREADS


def test_a_signal_handler_that_reenters_the_runtime_leaves_one_marker(process_binary, tmp_path):
    result = run_traced(process_binary, "signal", _case_log(tmp_path, "signal"))
    assert result.log is not None and result.log.splitlines().count("S") == 1, result.stdout
    assert _trace_problem(result.log) == REENTERED_RUNTIME


@pytest.mark.parametrize("low_limit", [False, True])
def test_the_log_descriptor_survives_a_driver_that_closes_and_reuses_low_descriptors(process_binary, tmp_path, low_limit):
    log = _case_log(tmp_path, "fd_reuse")
    result = run_traced(process_binary, "fd_reuse", log, preexec=_low_file_limit if low_limit else None)
    assert result.stdout.splitlines() == ["output fd=3 readback ok"], result.stdout
    assert log_write_problem(result.stderr) is None and _trace_problem(result.log or "") is None
    assert (log.parent / "program_output.txt").read_text() == "payload\n"
    assert any(line.startswith("A ") and " 24 " in line for line in result.log.splitlines())
