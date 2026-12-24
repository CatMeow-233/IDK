from __future__ import annotations

import os
import signal
import sys
import threading
import time
from pathlib import Path

import pytest

from scripts.corpus import run_all
from scripts.corpus_calls import (
    STOP_SIGNALS,
    ChildrenStopped,
    CorpusInterrupted,
    children_stopped_on_signals,
    communicate,
)
from scripts.corpus_pins import Observation

CHILD_TIMEOUT_S = 30
WORKER_WAIT_S = 10
LATE_WORK_S = 0.3
QUICK_CHILD = [sys.executable, "-c", "pass"]
OVERLAP_S = 0.2
WP_SPEC = Path(__file__).resolve().parent.parent / "examples" / "wp_safe_array_get" / "spec.yaml"
DEFAULT_HANDLERS = (signal.SIG_DFL, signal.default_int_handler)


class RunnerFailed(RuntimeError):
    pass


def _raise_handled(signum: int) -> None:
    assert signal.getsignal(signum) not in DEFAULT_HANDLERS
    signal.raise_signal(signum)


def _quick_child(tmp_path) -> int:
    return communicate(QUICK_CHILD, dict(os.environ), tmp_path, CHILD_TIMEOUT_S)[0]


def test_second_stop_signal_does_not_raise_again():
    with children_stopped_on_signals():
        with pytest.raises(CorpusInterrupted) as first:
            _raise_handled(signal.SIGINT)
        _raise_handled(signal.SIGTERM)
    assert first.value.exit_code == 128 + signal.SIGINT


def _caller_handler(signum: int, frame: object) -> None:
    return None


@pytest.fixture
def caller_handlers():
    originals = {signum: signal.signal(signum, _caller_handler) for signum in STOP_SIGNALS}
    yield
    for signum, handler in originals.items():
        signal.signal(signum, handler)


def _installed_handlers() -> list[object]:
    return [signal.getsignal(signum) for signum in STOP_SIGNALS]


def test_handlers_are_restored_and_a_later_run_starts_children(tmp_path, caller_handlers):
    with children_stopped_on_signals():
        assert _caller_handler not in _installed_handlers()
        with pytest.raises(CorpusInterrupted):
            _raise_handled(signal.SIGTERM)
        with pytest.raises(ChildrenStopped):
            _quick_child(tmp_path)
    assert _installed_handlers() == [_caller_handler] * len(STOP_SIGNALS)
    with children_stopped_on_signals():
        assert _quick_child(tmp_path) == 0
    assert _installed_handlers() == [_caller_handler] * len(STOP_SIGNALS)


def test_run_all_joins_running_workers_before_it_raises(tmp_path):
    late_started, late_finished = threading.Event(), threading.Event()

    def runner(key, project, work):
        if key == "a/one":
            assert late_started.wait(WORKER_WAIT_S)
            raise RunnerFailed(key)
        late_started.set()
        time.sleep(LATE_WORK_S)
        late_finished.set()
        return Observation(key, error="late")

    with pytest.raises(RunnerFailed):
        run_all({"a/one": tmp_path, "b/two": tmp_path}, runner, tmp_path, jobs=2)
    assert late_finished.is_set()


def test_projects_with_the_wp_gate_run_after_the_others_and_never_beside_another_run(tmp_path):
    projects = {key: tmp_path / key.replace("/", "-") for key in ("a/wp", "b/one", "c/two", "d/wp")}
    for key, project in projects.items():
        project.mkdir()
        (project / "spec.yaml").write_text(WP_SPEC.read_text() if key.endswith("wp") else "not a spec")
    running: list[str] = []
    beside: list[tuple[str, int]] = []

    def runner(key, project, work):
        running.append(key)
        time.sleep(OVERLAP_S)
        beside.append((key, len(running)))
        running.remove(key)
        return Observation(key, error="done")

    assert [observation.key for observation in run_all(projects, runner, tmp_path, jobs=2)] == sorted(projects)
    assert {key for key, _ in beside[:2]} == {"b/one", "c/two"} and beside[2:] == [("a/wp", 1), ("d/wp", 1)]
