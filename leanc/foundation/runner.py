from __future__ import annotations

import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Sequence

try:
    import resource
except ImportError:
    resource = None

from leanc.foundation.cpu_meter import CpuMeter, paused
from leanc.foundation.models import ToolInvocation
from leanc.foundation.redact import Redaction, environment_redaction
from leanc.foundation.sandbox import Sandbox, SandboxKind, SandboxMounts
from leanc.foundation.stream_pump import STDERR, STDOUT, PumpEnd, StopRule, StreamPump, ThreadedStreamPump, stream_pump

POSIX_DEFAULT_PATH = "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
DARWIN_EXTRA_PATH = "/opt/homebrew/bin:/opt/homebrew/sbin"
WINDOWS_SYSTEM_SUBDIRS = ("System32", "")
WINDOWS_TOOL_DIRS = (
    r"C:\Program Files\LLVM\bin",
    r"C:\Program Files\cbmc\bin",
    r"C:\msys64\ucrt64\bin",
    r"C:\msys64\mingw64\bin",
    r"C:\mingw64\bin",
)
WINDOWS_DEFAULT_SYSTEM_ROOT = r"C:\Windows"
WINDOWS_DEFAULT_PATHEXT = ".COM;.EXE;.BAT;.CMD"
TASKKILL_TIMEOUT_S = 5
MIB = 1024 * 1024
MIN_REAP_WAIT_S = 0.1
KILLED_CHILD_REAP_TIMEOUT_S = 5
CPU_HARD_LIMIT_GRACE_S = 5
WALL_SECONDS_PER_CPU_SECOND = 4
SIGNAL_EXIT_STATUS_BASE = 128
CPU_TIME = "s of CPU time"
WALL_CLOCK_TIME = "s of wall-clock time"
CPU_LIMIT_SIGNAL = getattr(signal, "SIGXCPU", None)
GCC_CHILD_ENDED_BY_CPU_LIMIT = "CPU time limit exceeded signal terminated program"
LLVM_SIGNAL_REPORT = "\nStack dump:\n"
LLVM_EXITS_AFTER_A_REPORTED_SIGNAL = (0, 1)

PREEXEC_HOOK_FAILED = subprocess.SubprocessError
LAUNCH_FAILURES = (OSError, ValueError, PREEXEC_HOOK_FAILED)


def _default_path_for(platform_name: str = sys.platform) -> str:
    if platform_name == "win32":
        system_root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or WINDOWS_DEFAULT_SYSTEM_ROOT
        dirs = [f"{system_root}\\{sub}" if sub else system_root for sub in WINDOWS_SYSTEM_SUBDIRS]
        python_dir = os.path.dirname(sys.executable)
        if python_dir:
            dirs.append(python_dir)
        dirs.extend(d for d in WINDOWS_TOOL_DIRS if os.path.isdir(d))
        return ";".join(dict.fromkeys(dirs))
    if platform_name == "darwin":
        return f"{DARWIN_EXTRA_PATH}:{POSIX_DEFAULT_PATH}"
    return POSIX_DEFAULT_PATH


DEFAULT_PATH = _default_path_for()


@dataclass(frozen=True)
class Limits:
    timeout_s: float = 60.0
    cpu_s: int | None = None
    busy_until: float | None = None
    memory_mb: int | None = None
    max_output_bytes: int = 4 * MIB
    drops_indentation: bool = False
    max_file_mb: int | None = 512
    max_open_files: int | None = 1024


@dataclass
class ProcResult:
    argv: list[str]
    cwd: str
    exit_code: int | None
    signal: int | None
    timed_out: bool
    output_truncated: bool
    duration_s: float
    stdout: str
    stderr: str
    sandbox: SandboxKind = "none"
    error: str | None = None
    display_argv: list[str] = field(default_factory=list)
    time_limit: str = ""
    cpu_s: float = 0.0
    stopped: bool = False
    earlier: tuple[ProcResult, ...] = ()
    beside: Any = None

    @property
    def ok(self) -> bool:
        return self.error is None and not self.timed_out and self.exit_code == 0

    def to_invocation(
        self,
        tool: str,
        run_dir: Path | None = None,
        log_name: str | None = None,
        note: str | None = None,
        stdout_path: str | None = None,
    ) -> ToolInvocation:
        redact = environment_redaction()
        err_rel = None
        if run_dir is not None and log_name:
            stdout_path = stdout_path or _redacted_log(run_dir, f"{log_name}.stdout.txt", self.stdout, redact)
            err_rel = _redacted_log(run_dir, f"{log_name}.stderr.txt", self.stderr, redact)
        notes = [n for n in (note, self.error) if n]
        return ToolInvocation(
            tool=tool,
            argv=[redact(a) for a in (self.display_argv or self.argv)],
            cwd=self.cwd,
            exit_code=self.exit_code,
            signal=self.signal,
            timed_out=self.timed_out,
            output_truncated=self.output_truncated,
            duration_s=round(self.duration_s, 3),
            sandbox=self.sandbox,
            stdout_path=stdout_path,
            stderr_path=err_rel,
            note="; ".join(notes) if notes else None,
        )


def _redacted_log(run_dir: Path, name: str, text: str, redact: Redaction) -> str:
    path = Path(run_dir) / "logs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(redact(text), encoding="utf-8")
    return str(path.relative_to(run_dir))


def minimal_env(extra: Mapping[str, str] | None = None, home: str | None = None) -> dict[str, str]:
    if sys.platform == "win32":
        system_root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or WINDOWS_DEFAULT_SYSTEM_ROOT
        temp_dir = home or tempfile.gettempdir()
        env = {
            "PATH": _default_path_for("win32"),
            "SYSTEMROOT": system_root,
            "WINDIR": os.environ.get("WINDIR") or system_root,
            "COMSPEC": os.environ.get("COMSPEC") or os.path.join(system_root, "System32", "cmd.exe"),
            "PATHEXT": os.environ.get("PATHEXT") or WINDOWS_DEFAULT_PATHEXT,
            "HOME": temp_dir,
            "USERPROFILE": temp_dir,
            "TEMP": temp_dir,
            "TMP": temp_dir,
            "TMPDIR": temp_dir,
        }
    else:
        env = {
            "PATH": _default_path_for(sys.platform),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "HOME": home or "/tmp",
            "TMPDIR": "/tmp",
        }
    if extra:
        env.update(extra)
    return env


def _within_inherited_hard_limit(limit: int, wanted: int) -> bool:
    assert resource is not None
    _, hard = resource.getrlimit(limit)
    return hard == resource.RLIM_INFINITY or wanted <= hard


def _enforced_limits(limits: Limits, now: float) -> Limits:
    cpu_s = math.ceil(limits.timeout_s)
    if limits.busy_until is None or resource is None:
        return limits
    if not _within_inherited_hard_limit(resource.RLIMIT_CPU, cpu_s + CPU_HARD_LIMIT_GRACE_S):
        return limits
    wall_s = max(limits.timeout_s, min(WALL_SECONDS_PER_CPU_SECOND * limits.timeout_s, limits.busy_until - now))
    return replace(limits, timeout_s=wall_s, cpu_s=cpu_s)


def _reached_cpu_limit(returncode: int | None, stderr: str, cpu_s: int, duration_s: float) -> bool:
    if CPU_LIMIT_SIGNAL is None:
        return False
    if returncode in (-CPU_LIMIT_SIGNAL, SIGNAL_EXIT_STATUS_BASE + CPU_LIMIT_SIGNAL):
        return True
    llvm_tool_went_on = returncode in LLVM_EXITS_AFTER_A_REPORTED_SIGNAL and LLVM_SIGNAL_REPORT in stderr
    return round(duration_s) >= cpu_s and (llvm_tool_went_on or GCC_CHILD_ENDED_BY_CPU_LIMIT in stderr)


def _can_apply_address_space_limit() -> bool:
    return sys.platform != "darwin"


def _make_preexec(limits: Limits):
    if resource is None or os.name == "nt":
        return None

    def _apply_limits_in_child_before_exec() -> None:
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if limits.cpu_s is not None:
            cpu = int(limits.cpu_s)
            resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + CPU_HARD_LIMIT_GRACE_S))
        if limits.memory_mb is not None and _can_apply_address_space_limit():
            address_space = int(limits.memory_mb) * MIB
            resource.setrlimit(resource.RLIMIT_AS, (address_space, address_space))
        if limits.max_file_mb is not None:
            file_size = int(limits.max_file_mb) * MIB
            resource.setrlimit(resource.RLIMIT_FSIZE, (file_size, file_size))
        if limits.max_open_files is not None:
            open_files = int(limits.max_open_files)
            if _within_inherited_hard_limit(resource.RLIMIT_NOFILE, open_files):
                resource.setrlimit(resource.RLIMIT_NOFILE, (open_files, open_files))

    return _apply_limits_in_child_before_exec


class GroupKill(Enum):
    KILLED = "killed"
    ALREADY_GONE = "already-gone"
    NOT_PERMITTED = "not-permitted"


def _kill_windows_tree(pid: int) -> GroupKill:
    taskkill = shutil.which("taskkill")
    if not taskkill:
        return GroupKill.ALREADY_GONE
    try:
        completed = subprocess.run(
            [taskkill, "/F", "/T", "/PID", str(pid)],
            capture_output=True,
            timeout=TASKKILL_TIMEOUT_S,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return GroupKill.NOT_PERMITTED
    return GroupKill.KILLED if completed.returncode == 0 else GroupKill.ALREADY_GONE


def _kill_process_group(pgid: int) -> GroupKill:
    killpg = getattr(os, "killpg", None)
    sigkill = getattr(signal, "SIGKILL", None)
    if killpg is None or sigkill is None:
        return _kill_windows_tree(pgid)
    try:
        killpg(pgid, sigkill)
    except ProcessLookupError:
        return GroupKill.ALREADY_GONE
    except PermissionError:
        return GroupKill.NOT_PERMITTED
    return GroupKill.KILLED


def _kill_group(proc: subprocess.Popen) -> GroupKill:
    group_kill = _kill_process_group(proc.pid)
    try:
        proc.kill()
    except ProcessLookupError:
        pass
    except OSError:
        return GroupKill.NOT_PERMITTED
    return group_kill


def _kill_lingering_group_members(proc: subprocess.Popen) -> GroupKill:
    return _kill_process_group(proc.pid)


def _popen_platform_kwargs(limits: Limits) -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    return {"start_new_session": True, "preexec_fn": _make_preexec(limits)}


def _validated_argv(argv: Sequence[str]) -> list[str]:
    if isinstance(argv, (str, bytes)):
        raise TypeError("argv must be a sequence of arguments, not a string (no shell execution)")
    args = [str(a) for a in argv]
    if not args:
        raise ValueError("empty argv")
    if any("\x00" in a for a in args):
        raise ValueError("NUL byte in argument")
    return args


@dataclass(frozen=True)
class _Launch:
    argv: list[str]
    env: dict[str, str]
    sandbox_kind: SandboxKind


def _plan_launch(
    argv: list[str],
    cwd: str,
    program_env: dict[str, str],
    sandbox: Sandbox | None,
    mounts: SandboxMounts | None,
) -> _Launch:
    if sandbox is None or sandbox.kind == "none":
        return _Launch(argv=list(argv), env=program_env, sandbox_kind="none")
    wrapped = sandbox.wrap(argv, cwd=cwd, env=program_env, mounts=mounts)
    return _Launch(argv=wrapped, env=minimal_env(), sandbox_kind=sandbox.kind)


def _reap_or_kill(proc: subprocess.Popen, wait_s: float) -> bool:
    try:
        proc.wait(timeout=wait_s)
    except subprocess.TimeoutExpired:
        _kill_group(proc)
        proc.wait(timeout=KILLED_CHILD_REAP_TIMEOUT_S)
        return True
    return False


@dataclass
class RunningCommand:
    display_argv: list[str]
    launch: _Launch
    cwd: str
    proc: subprocess.Popen
    pump: StreamPump | ThreadedStreamPump
    cpu: CpuMeter
    requested: Limits
    limits: Limits
    started: float
    deadline: float

    def __enter__(self) -> RunningCommand:
        return self

    def __exit__(self, *_: object) -> None:
        if self.proc.returncode is None:
            self.finish(PumpEnd.STOPPED)

    @property
    def printed(self) -> str:
        return self.pump.output[STDOUT].decode("utf-8", errors="replace")

    def go_on(self, stop: StopRule | None = None) -> PumpEnd:
        self.pump.stop = stop
        pump_end = self.pump.run_until(self.deadline)
        self.deadline = self.pump.deadline
        return pump_end

    @contextmanager
    def standing_still(self) -> Iterator[None]:
        paused_at = time.monotonic()
        with paused(self.proc.pid):
            yield
        waited_s = time.monotonic() - paused_at
        self.deadline += waited_s
        self.cpu.sampled_at += waited_s

    def finish(self, pump_end: PumpEnd) -> ProcResult:
        proc, limits = self.proc, self.limits
        if pump_end is not PumpEnd.OUTPUTS_CLOSED:
            _kill_group(proc)
        self.pump.close()
        if pump_end is PumpEnd.OUTPUTS_CLOSED:
            reap_wait_s = max(MIN_REAP_WAIT_S, self.deadline - time.monotonic())
        else:
            reap_wait_s = KILLED_CHILD_REAP_TIMEOUT_S
        reap_timed_out = _reap_or_kill(proc, reap_wait_s)
        _kill_lingering_group_members(proc)
        proc.stdout.close()
        proc.stderr.close()

        rc = proc.returncode
        duration_s = time.monotonic() - self.started
        stderr = self.pump.output[STDERR].decode("utf-8", errors="replace")
        time_limit = ""
        if pump_end is PumpEnd.DEADLINE_PASSED or reap_timed_out:
            time_limit = f"{math.ceil(limits.timeout_s)} {WALL_CLOCK_TIME}"
        elif limits is not self.requested and _reached_cpu_limit(rc, stderr, limits.cpu_s, duration_s):
            time_limit = f"{limits.cpu_s} {CPU_TIME}"
        return ProcResult(
            argv=self.launch.argv,
            cwd=self.cwd,
            exit_code=rc if rc is not None and rc >= 0 else None,
            signal=-rc if rc is not None and rc < 0 else None,
            timed_out=bool(time_limit),
            output_truncated=self.pump.truncated,
            duration_s=duration_s,
            stdout=self.printed,
            stderr=stderr,
            sandbox=self.launch.sandbox_kind,
            display_argv=self.display_argv,
            time_limit=time_limit,
            cpu_s=self.cpu.at_most_s(),
            stopped=pump_end is PumpEnd.STOPPED,
        )


def start_command(
    argv: Sequence[str],
    *,
    cwd: str | os.PathLike[str],
    limits: Limits | None = None,
    env: Mapping[str, str] | None = None,
    stdin_data: bytes | None = None,
    sandbox: "Sandbox | None" = None,
    mounts: "SandboxMounts | None" = None,
    abandoned: int | None = None,
) -> RunningCommand | ProcResult:
    display_argv = _validated_argv(argv)
    requested = limits or Limits()
    cwd = str(cwd)
    program_env = dict(env) if env is not None else minimal_env()
    launch = _plan_launch(display_argv, cwd, program_env, sandbox, mounts)

    start = time.monotonic()
    limits = _enforced_limits(requested, start)
    try:
        proc = subprocess.Popen(
            launch.argv,
            cwd=cwd,
            env=launch.env,
            stdin=subprocess.PIPE if stdin_data is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            close_fds=True,
            **_popen_platform_kwargs(limits),
        )
    except LAUNCH_FAILURES as exc:
        return ProcResult(
            argv=launch.argv,
            cwd=cwd,
            exit_code=None,
            signal=None,
            timed_out=False,
            output_truncated=False,
            duration_s=time.monotonic() - start,
            stdout="",
            stderr="",
            sandbox=launch.sandbox_kind,
            error=f"failed to launch {display_argv[0]!r}: {exc}",
            display_argv=display_argv,
        )

    cpu = CpuMeter(proc.pid, start)
    pump = stream_pump(proc, stdin_data, limits.max_output_bytes, abandoned, cpu, drops_indentation=limits.drops_indentation)
    return RunningCommand(
        display_argv=display_argv,
        launch=launch,
        cwd=cwd,
        proc=proc,
        pump=pump,
        cpu=cpu,
        requested=requested,
        limits=limits,
        started=start,
        deadline=start + float(limits.timeout_s),
    )


def run_command(argv: Sequence[str], *, stop: StopRule | None = None, **options: Any) -> ProcResult:
    running = start_command(argv, **options)
    return running if isinstance(running, ProcResult) else running.finish(running.go_on(stop))
