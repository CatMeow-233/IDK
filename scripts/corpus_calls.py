from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from leanc.foundation.status import EXIT_CODES

REPO = Path(__file__).resolve().parent.parent
LEANC_TIMEOUT_S = 900
CAPTURED_OUTPUT_CHARS = 2000
STDERR_TAIL_LINES = 8
STDERR_TAIL_CHARS = 800
STATUS_EXIT_CODES = frozenset(EXIT_CODES.values())
SECRET_ENV_VARS = ("LEANC_API_KEY", "OPENAI_API_KEY")
CORPUS_REVIEWER = "experiment-reviewer"
CHILD_INTERPRETER_FLAGS = ("-P", "-s")
UNPARSABLE_KEY = "_unparsable_stdout"
PYTHON_ENV_PREFIX = "PYTHON"


STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM)
SIGNAL_EXIT_BASE = 128

_CHILDREN_LOCK = threading.RLock()
_LIVE_CHILDREN: set[subprocess.Popen] = set()
_STOPPING = threading.Event()


class ApproveFailed(RuntimeError):
    pass


class ChildrenStopped(RuntimeError):
    pass


class CorpusInterrupted(RuntimeError):
    def __init__(self, signum: int):
        super().__init__(f"interrupted by {signal.Signals(signum).name}")
        self.exit_code = SIGNAL_EXIT_BASE + signum


@dataclass(frozen=True)
class LeancRun:
    returncode: int
    payload: dict
    stderr: str
    seconds: float


def child_argv(args: list[str]) -> list[str]:
    return [sys.executable, *CHILD_INTERPRETER_FLAGS, "-m", "leanc", *args]


def _signal_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def _kill_group(proc: subprocess.Popen) -> None:
    _signal_group(proc)
    proc.wait()


def stop_children() -> bool:
    with _CHILDREN_LOCK:
        first = not _STOPPING.is_set()
        _STOPPING.set()
        live = list(_LIVE_CHILDREN)
    for proc in live:
        _signal_group(proc)
    return first


def _on_stop_signal(signum: int, frame: object) -> None:
    if stop_children():
        raise CorpusInterrupted(signum)


@contextmanager
def children_stopped_on_signals() -> Iterator[None]:
    _STOPPING.clear()
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = {signum: signal.signal(signum, _on_stop_signal) for signum in STOP_SIGNALS}
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def _start_child(argv: list[str], env: dict[str, str], cwd: Path) -> subprocess.Popen:
    with _CHILDREN_LOCK:
        if _STOPPING.is_set():
            raise ChildrenStopped("corpus run is stopping")
        proc = subprocess.Popen(
            argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True
        )
        _LIVE_CHILDREN.add(proc)
    return proc


def communicate(argv: list[str], env: dict[str, str], cwd: Path, timeout: float) -> tuple[int, str, str]:
    proc = _start_child(argv, env, cwd)
    try:
        out, err = proc.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, CorpusInterrupted):
        _kill_group(proc)
        raise
    finally:
        with _CHILDREN_LOCK:
            _LIVE_CHILDREN.discard(proc)
    return proc.returncode, out, err


def parsed_payload(stdout: str) -> dict:
    if not stdout.strip():
        return {}
    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        return {UNPARSABLE_KEY: stdout[-CAPTURED_OUTPUT_CHARS:]}
    return data if isinstance(data, dict) else {UNPARSABLE_KEY: stdout[-CAPTURED_OUTPUT_CHARS:]}


def leanc(args: list[str], env: dict[str, str], cwd: Path, timeout: float = LEANC_TIMEOUT_S) -> LeancRun:
    t0 = time.monotonic()
    returncode, stdout, stderr = communicate(child_argv([*args, "--json"]), env, cwd, timeout)
    return LeancRun(returncode, parsed_payload(stdout), stderr[-CAPTURED_OUTPUT_CHARS:], time.monotonic() - t0)


def stderr_tail(stderr: str) -> str:
    lines = [line.strip() for line in stderr.strip().splitlines() if line.strip()]
    return " | ".join(lines[-STDERR_TAIL_LINES:])[-STDERR_TAIL_CHARS:]


def approve(spec: Path, env: dict[str, str], cwd: Path) -> None:
    run = leanc(["spec", "approve", str(spec), "--by", CORPUS_REVIEWER, "--yes"], env, cwd)
    if run.returncode != 0:
        raise ApproveFailed(f"exit_code={run.returncode} {stderr_tail(run.stderr)}".rstrip())


def _is_dropped(name: str) -> bool:
    return name in SECRET_ENV_VARS or name.startswith(PYTHON_ENV_PREFIX)


def leanc_env(leanc_home: Path, repo: Path = REPO) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not _is_dropped(k)}
    env["LEANC_HOME"] = str(leanc_home)
    env["PYTHONPATH"] = str(repo)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env
