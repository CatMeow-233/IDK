from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

from leanc.foundation.status import EXIT_CODES
from leanc.specs.loader import load_spec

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
PROCESS_TABLE = Path("/proc")
WP_GATE = "wp"
ONE_JOB_PER_VERIFY = {"LEANC_JOBS": "1"}

Item = TypeVar("Item")
Result = TypeVar("Result")

STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM)
SIGNAL_EXIT_BASE = 128


@dataclass
class _Children:
    live: set[subprocess.Popen] = field(default_factory=set)
    stopping: bool = False


_CHILDREN_LOCK = threading.RLock()
_CHILDREN = _Children()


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


def job_count(text: str) -> int:
    jobs = int(text)
    if jobs < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return jobs


def parser_with_jobs(script: str, description: str, jobs: int = os.cpu_count() or 1) -> argparse.ArgumentParser:
    own = Path(script).resolve()
    parser = argparse.ArgumentParser(prog=f"python -m scripts.{own.stem}", description=description)
    if own.parent.parent != REPO:
        parser.error(f"{own} would test {REPO}, where its imports come from: use python -m in the checkout to test")
    parser.add_argument("--jobs", type=job_count, default=jobs, help="processes at the same time (default: %(default)s)")
    return parser


def child_argv(args: list[str]) -> list[str]:
    return [sys.executable, *CHILD_INTERPRETER_FLAGS, "-m", "leanc", *args]


def _signal_group(group: int, signum: int) -> None:
    try:
        os.killpg(group, signum)
    except ProcessLookupError:
        pass


def _groups_of_tree(root: int) -> set[int]:
    group_of = {root: root}
    children: dict[int, list[int]] = defaultdict(list)
    for stat in PROCESS_TABLE.glob("[0-9]*/stat"):
        try:
            text = stat.read_text(encoding="utf-8", errors="replace")
        except (FileNotFoundError, ProcessLookupError):
            continue
        _, parent, group = text.rpartition(")")[2].split()[:3]
        pid = int(stat.parent.name)
        group_of[pid] = int(group)
        children[int(parent)].append(pid)
    tree = [root]
    for member in tree:
        tree.extend(children.pop(member, ()))
    return {group_of[member] for member in tree}


def _kill_tree(proc: subprocess.Popen) -> None:
    _signal_group(proc.pid, signal.SIGSTOP)
    for group in _groups_of_tree(proc.pid):
        _signal_group(group, signal.SIGKILL)


def stop_children() -> bool:
    with _CHILDREN_LOCK:
        first = not _CHILDREN.stopping
        _CHILDREN.stopping = True
        live = list(_CHILDREN.live)
    for proc in live:
        _kill_tree(proc)
    return first


def _on_stop_signal(signum: int, frame: object) -> None:
    if stop_children():
        raise CorpusInterrupted(signum)


@contextmanager
def children_stopped_on_signals() -> Iterator[None]:
    _CHILDREN.stopping = False
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = {signum: signal.signal(signum, _on_stop_signal) for signum in STOP_SIGNALS}
    try:
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def _start_child(argv: list[str], env: dict[str, str], cwd: Path, decode_errors: str) -> subprocess.Popen:
    with _CHILDREN_LOCK:
        if _CHILDREN.stopping:
            raise ChildrenStopped("the run is stopping")
        proc = subprocess.Popen(
            argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, errors=decode_errors,
            start_new_session=True,
        )
        _CHILDREN.live.add(proc)
    return proc


def communicate(
    argv: list[str], env: dict[str, str], cwd: Path, timeout: float | None, decode_errors: str = "strict"
) -> tuple[int, str, str]:
    proc = _start_child(argv, env, cwd, decode_errors)
    try:
        out, err = proc.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, CorpusInterrupted):
        _kill_tree(proc)
        proc.wait()
        raise
    finally:
        with _CHILDREN_LOCK:
            _CHILDREN.live.discard(proc)
    return proc.returncode, out, err


def uses_wp(spec: Path) -> bool:
    return WP_GATE in load_spec(spec).gates


def run_parallel(function: Callable[[Item], Result], items: Iterable[Item], jobs: int) -> list[Result]:
    pool = ThreadPoolExecutor(max_workers=jobs)
    try:
        return list(pool.map(function, items))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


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
    env |= ONE_JOB_PER_VERIFY
    return env
