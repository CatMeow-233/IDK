from __future__ import annotations

import struct
import subprocess
from pathlib import Path

from leanc.backends.cbmc.native_replay import (
    CHANGED_COPIES,
    FINISHED,
    HARNESS_PLAN,
    LIMITED_BY_THE_RUNTIME,
    RUNTIME_FLAGS,
    RUNTIME_SOURCE,
    WRAP_FLAGS,
)
from leanc.backends.cbmc.replay_inputs import HEADER, InputKind, ReplayInputs
from leanc.backends.cbmc.replay_request import ReplayLimits, RunEndings, replay_request, run_endings
from leanc.backends.sanitizer.plan import SanitizerPlan, sanitizer_env
from leanc.toolchain.context import leanc_runtime_dir

COPIES = CHANGED_COPIES
PROGRAM_TIMEOUT_S = 60
DECLARATIONS = """#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
void leanc_replay_input(unsigned, void *, unsigned long);
void __asan_on_error(void);
void __CPROVER_assume(_Bool);
"""
START_OF_MAIN = "int main(void)\n{\n"


def record(identifier: int, content: bytes = b"", shape: bytes = b"", kind: InputKind = InputKind.BYTES) -> bytes:
    return struct.pack(HEADER, identifier, kind, len(content)) + content + shape


def compiled_runtime(tmp_path: Path) -> str:
    runtime = str(tmp_path / "runtime.o")
    subprocess.run(["clang", *RUNTIME_FLAGS, runtime, str(leanc_runtime_dir() / RUNTIME_SOURCE)], check=True, capture_output=True)
    return runtime


def run_program(
    tmp_path: Path,
    body: str,
    *paths: bytes,
    run_s: float = 5.0,
    total_s: float = PROGRAM_TIMEOUT_S,
    constants: tuple[int, ...] = (),
    cut: int | None = None,
    plan: SanitizerPlan = HARNESS_PLAN,
    flags: tuple[str, ...] = (),
    before_main: str = "",
) -> tuple[int, RunEndings, str]:
    source, program = tmp_path / "main.c", tmp_path / "program"
    source.write_text(DECLARATIONS + before_main + START_OF_MAIN + body + "\n    return 0;\n}\n", encoding="utf-8")
    argv = ["clang", *plan.compile_flags, *flags, str(source), compiled_runtime(tmp_path), *WRAP_FLAGS, "-o", str(program)]
    subprocess.run(argv, check=True, capture_output=True)
    request = replay_request(
        [ReplayInputs(path, exact=True) for path in paths],
        copies=COPIES,
        constants=constants,
        harness_text=body,
        limits=ReplayLimits(memory_mb=512, run_s=run_s, total_s=total_s),
    )
    env = sanitizer_env(HARNESS_PLAN, LIMITED_BY_THE_RUNTIME, None)
    proc = subprocess.run([str(program)], input=request[:cut], env=env, capture_output=True, timeout=PROGRAM_TIMEOUT_S, check=False)
    return proc.returncode, run_endings(proc.stdout.decode("ascii")), proc.stderr.decode("utf-8")


def finished(paths: int) -> RunEndings:
    return RunEndings((FINISHED,) * (paths + COPIES))
