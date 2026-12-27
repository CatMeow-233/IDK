from __future__ import annotations

import os
import shutil
import signal
import tempfile
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from functools import partial
from multiprocessing.connection import Connection, Pipe, wait
from pathlib import Path
from typing import NoReturn, Protocol

from leanc.foundation.cpu_meter import CpuMeter, paused
from leanc.foundation.runner import MIB, Limits, ProcResult, RunningCommand, start_command
from leanc.foundation.sandbox import Sandbox, SandboxMounts
from leanc.foundation.stream_pump import PumpEnd, StopRule
from leanc.foundation.turns import BesideRule, Turns, any_of, ends_the_same_alone, limits_beside, until

__all__ = ["Beside", "BesideRule", "Command", "Follow", "RunAhead", "RunBeside", "SecondTry", "default_jobs", "memory_budget_mb", "nothing_follows"]

MAX_DEFAULT_JOBS = 4
MEMORY_OF_AN_UNLIMITED_RUN_MB = 1024
MAX_UNREAD_CHARACTERS = 128 * MIB
MEMINFO = Path("/proc/meminfo")
AVAILABLE_MEMORY = "MemAvailable:"
CGROUP = Path("/sys/fs/cgroup")
KIB_PER_MIB = 1024
SIGNALS_FOR_LEANC = (signal.SIGINT, signal.SIGTERM)
TEMPORARY_FILES_VARIABLE = "TMPDIR"
TEMPORARY_FOLDER_PREFIX = "leanc-second-run-"


RunBeside = Callable[["Command", CpuMeter], ProcResult]


class Beside(Protocol):
    def begin(self, run: RunBeside) -> BesideRule: ...


@dataclass(frozen=True)
class SecondTry:
    args: tuple[str, ...]
    env: Mapping[str, str]
    directories: tuple[str, ...]
    stuck: Callable[[float, bool], StopRule]
    answered: Callable[[str, ProcResult], bool]


@dataclass(frozen=True)
class Command:
    argv: tuple[str, ...]
    cwd: str
    limits: Limits
    env: Mapping[str, str]
    stdin_data: bytes | None = None
    sandbox: Sandbox | None = None
    mounts: SandboxMounts | None = None
    outputs: tuple[str, ...] = ()
    second_try: SecondTry | None = None
    beside: Beside | None = None
    leftovers: tuple[str, ...] = field(default=(), compare=False)

    @property
    def memory_mb(self) -> int:
        return self.limits.memory_mb or MEMORY_OF_AN_UNLIMITED_RUN_MB

    def without_time_limit(self) -> Command:
        return replace(self, limits=replace(self.limits, timeout_s=0, busy_until=None))

    def result(self, abandoned: int | None = None) -> ProcResult:
        _remove(self.outputs)
        if self.beside is None:
            return self._result(abandoned)
        rule = self.beside.begin(partial(self._run_beside, abandoned))
        return replace(self._result(abandoned, rule), beside=rule.told)

    @property
    def _is_sandboxed(self) -> bool:
        return self.sandbox is not None and self.sandbox.active

    def _run_beside(self, abandoned: int | None, command: Command, cpu: CpuMeter) -> ProcResult:
        if not self._is_sandboxed:
            return command.result(abandoned)
        paused_at = time.monotonic()
        with paused(cpu.pid):
            result = command.result(abandoned)
        cpu.sampled_at += time.monotonic() - paused_at
        return result

    def _result(self, abandoned: int | None, beside: BesideRule | None = None) -> ProcResult:
        started = self._start(abandoned)
        if isinstance(started, ProcResult):
            return started
        with started as first:
            if self.second_try is None:
                return first.finish(first.go_on(beside))
            return self._with_a_second_try(self.second_try, first, abandoned, beside)

    def _with_a_second_try(
        self, second_try: SecondTry, first: RunningCommand, abandoned: int | None, beside: BesideRule | None
    ) -> ProcResult:
        slow, stuck = (second_try.stuck(self.limits.timeout_s, waits) for waits in (True, False))
        end = first.go_on(any_of(beside, slow if self._is_sandboxed else None, stuck))
        if self._is_sandboxed and not _is_over(end, beside):
            second = self._start_beside(second_try, first, abandoned)
            if second is not None:
                with second:
                    return self._in_turns(second_try, Turns(first, second, self.limits, slow, beside))
            end = first.go_on(any_of(beside, stuck))
        stopped = first.finish(end)
        return stopped if _is_over(end, beside) else self._one_after_the_other(second_try, stopped, abandoned)

    def _start_beside(self, second_try: SecondTry, first: RunningCommand, abandoned: int | None) -> RunningCommand | None:
        with first.standing_still():
            limits = limits_beside(first.cpu, self.limits)
            if limits is None:
                return None
            second = self._second(second_try, limits, self.env[TEMPORARY_FILES_VARIABLE])._start(abandoned)
        return None if isinstance(second, ProcResult) else second

    @staticmethod
    def _in_turns(second_try: SecondTry, turns: Turns) -> ProcResult:
        own, other = turns.results(second_try.answered)
        result = _after([own], other) if second_try.answered(own.stdout, other) else _after([other], own)
        earlier = () if result.stopped else result.earlier
        return replace(result, earlier=earlier, duration_s=time.monotonic() - turns.first.started)

    def _one_after_the_other(self, second_try: SecondTry, stopped: ProcResult, abandoned: int | None) -> ProcResult:
        left_s = self.limits.timeout_s - stopped.cpu_s
        with self._folder_for_temporary_files() as folder:
            second = self._second(second_try, self.limits, folder)._run(abandoned, until(left_s))
        if second_try.answered(stopped.stdout, second):
            return _after([stopped], second)
        return _after([stopped, second], self._run(abandoned))

    def _second(self, second_try: SecondTry, limits: Limits, folder: str) -> Command:
        mounts = self.mounts or SandboxMounts()
        return replace(
            self,
            argv=(*self.argv, *second_try.args),
            limits=limits,
            env={**self.env, **second_try.env, TEMPORARY_FILES_VARIABLE: folder},
            mounts=replace(mounts, ro=[*mounts.ro, *second_try.directories]),
        )

    def _folder_for_temporary_files(self) -> AbstractContextManager[str]:
        folder = self.env[TEMPORARY_FILES_VARIABLE]
        if self._is_sandboxed:
            return nullcontext(folder)
        return tempfile.TemporaryDirectory(prefix=TEMPORARY_FOLDER_PREFIX, dir=folder, ignore_cleanup_errors=True)

    def _run(self, abandoned: int | None, stop: StopRule | None = None) -> ProcResult:
        started = self._start(abandoned)
        return started if isinstance(started, ProcResult) else started.finish(started.go_on(stop))

    def _start(self, abandoned: int | None) -> RunningCommand | ProcResult:
        return start_command(
            self.argv,
            cwd=self.cwd,
            limits=self.limits,
            env=self.env,
            stdin_data=self.stdin_data,
            sandbox=self.sandbox,
            mounts=self.mounts,
            abandoned=abandoned,
        )


Follow = Callable[[ProcResult], None]


def nothing_follows(_: ProcResult) -> None:
    return None


def _is_over(end: PumpEnd, beside: BesideRule | None) -> bool:
    return end is not PumpEnd.STOPPED or (beside is not None and beside.ends_the_run)


def _after(earlier: Sequence[ProcResult], last: ProcResult) -> ProcResult:
    runs = (*earlier, last)
    return replace(
        last,
        earlier=tuple(replace(run, stdout="") for run in earlier),
        cpu_s=sum(run.cpu_s for run in runs),
        duration_s=sum(run.duration_s for run in runs),
    )


def _remove(outputs: Iterable[str]) -> None:
    for output in outputs:
        Path(output).unlink(missing_ok=True)


@dataclass
class _Worker:
    connection: Connection
    pid: int


@dataclass(eq=False)
class _Task:
    command: Command
    follow: Follow = nothing_follows
    worker: _Worker | None = None
    launched: float = 0.0
    shared: bool = False
    finished: bool = False
    result: ProcResult | None = None

    def waited_for_until(self, command: Command) -> float | None:
        return None if self.command == command else self.launched + command.limits.timeout_s


def _serve(connection: Connection) -> NoReturn:
    try:
        os.setsid()
        for number in SIGNALS_FOR_LEANC:
            signal.signal(number, lambda *_: None)
        while True:
            connection.send(connection.recv().result(abandoned=connection.fileno()))
    finally:
        os._exit(0)


@dataclass
class RunAhead:
    jobs: int = 1
    memory_mb: int = 0
    idle: list[_Worker] = field(default_factory=list)
    waiting: list[_Task] = field(default_factory=list)
    live: list[_Task] = field(default_factory=list)
    finished: list[_Task] = field(default_factory=list)

    @property
    def starts_ahead(self) -> bool:
        return self.jobs > 1 and self.memory_mb > 0

    def start(self, command: Command, follow: Follow = nothing_follows) -> None:
        if not self.starts_ahead or any(set(command.outputs) & set(task.command.outputs) for task in self._tasks()):
            return
        self.waiting.append(_Task(command, follow))
        self._fill(kept_free=1)

    def run(self, command: Command) -> ProcResult:
        timeless = command.without_time_limit()
        task = next((task for task in self._tasks() if task.command.without_time_limit() == timeless), None)
        if task is None or task in self.waiting:
            if task is None:
                task = _Task(command)
            else:
                self.waiting.remove(task)
                task.command = command
            if not self.live and not self.waiting:
                return command.result()
            while self.live and not self._fits(command):
                self._collect()
            self._launch(task)
        given_up_at = task.waited_for_until(command)
        while not task.finished:
            self._fill(kept_free=0)
            if not self._collect(given_up_at):
                break
        if task.result is not None and self._stands_for(task, task.result, command):
            self.finished.remove(task)
            self._fill(kept_free=1)
            return task.result
        self.discard(kept=task.command.leftovers)
        return command.result()

    def discard(self, kept: tuple[str, ...] = ()) -> None:
        live, commands = self.live, [task.command for task in self._tasks()]
        self.waiting, self.live, self.finished = [], [], []
        for task in live:
            self._dismiss(task.worker)
        for folder in {folder for command in commands for folder in command.leftovers}.difference(kept):
            shutil.rmtree(folder, ignore_errors=True)
        _remove(output for command in commands for output in command.outputs)

    def close(self) -> None:
        self.discard()
        for worker in self.idle:
            self._dismiss(worker)
        self.idle = []

    def _tasks(self) -> list[_Task]:
        return [*self.finished, *self.live, *self.waiting]

    @staticmethod
    def _stands_for(task: _Task, result: ProcResult, command: Command) -> bool:
        if result.stopped:
            return task.command == command
        if task.shared and not ends_the_same_alone(result):
            return False
        used_s = result.duration_s if command.limits.busy_until is None else result.cpu_s
        return task.command == command or (ends_the_same_alone(result) and used_s <= command.limits.timeout_s)

    def _fits(self, command: Command, kept_free: int = 0) -> bool:
        return sum(task.command.memory_mb for task in self.live) + (1 + kept_free) * command.memory_mb <= self.memory_mb

    def _fill(self, kept_free: int) -> None:
        unread = sum(len(task.result.stdout) for task in self.finished if task.result is not None)
        while self.waiting and len(self.live) + kept_free < self.jobs and unread < MAX_UNREAD_CHARACTERS:
            if not self._fits(self.waiting[0].command, kept_free):
                return
            self._launch(self.waiting.pop(0))

    def _launch(self, task: _Task) -> None:
        task.worker = self.idle.pop() if self.idle else self._hired()
        task.launched = time.monotonic()
        self.live.append(task)
        if len(self.live) > 1:
            for shared in self.live:
                shared.shared = True
        try:
            task.worker.connection.send(task.command)
        except BrokenPipeError:
            pass

    def _hired(self) -> _Worker:
        ours, theirs = Pipe()
        pid = os.fork()
        if pid == 0:
            for held in (ours, *(worker.connection for worker in self.idle), *(task.worker.connection for task in self.live)):
                held.close()
            _serve(theirs)
        theirs.close()
        return _Worker(ours, pid)

    @staticmethod
    def _dismiss(worker: _Worker) -> None:
        worker.connection.close()
        os.waitpid(worker.pid, 0)

    def _collect(self, given_up_at: float | None = None) -> bool:
        timeout_s = None if given_up_at is None else max(0.0, given_up_at - time.monotonic())
        ready = wait([task.worker.connection for task in self.live], timeout_s)
        for task in [task for task in self.live if task.worker.connection in ready]:
            self.live.remove(task)
            self.finished.append(task)
            task.finished = True
            try:
                task.result = task.worker.connection.recv()
            except (EOFError, OSError):
                self._dismiss(task.worker)
                continue
            self.idle.append(task.worker)
            if task.result.ok:
                task.follow(task.result)
        return bool(ready)


def _cgroup_numbers(name: str) -> list[int]:
    path = CGROUP / name
    words = path.read_text(encoding="ascii").split() if path.is_file() else []
    return [int(word) for word in words if word.isdecimal()]


def default_jobs() -> int:
    if not MEMINFO.is_file():
        return 1
    quota = _cgroup_numbers("cpu.max")
    granted = max(1, quota[0] // quota[1]) if len(quota) == 2 else MAX_DEFAULT_JOBS
    return min(MAX_DEFAULT_JOBS, granted, len(os.sched_getaffinity(0)))


def memory_budget_mb() -> int:
    if not MEMINFO.is_file():
        return 0
    rows = [line.split() for line in MEMINFO.read_text(encoding="ascii").splitlines()]
    available = next((int(row[1]) // KIB_PER_MIB for row in rows if row[:1] == [AVAILABLE_MEMORY]), 0)
    limit, used = _cgroup_numbers("memory.max"), _cgroup_numbers("memory.current")
    return min(available, (limit[0] - used[0]) // MIB) if limit and used else available
