from __future__ import annotations

import struct
import subprocess
from pathlib import Path
from typing import Any

from leanc.backends.cbmc.native_replay import (
    CHANGED_COPIES,
    FINISHED,
    HARNESS_PLAN,
    LIMITED_BY_THE_RUNTIME,
    RUNTIME_FLAGS,
    RUNTIME_SOURCE,
    WRAP_FLAGS,
    options_at_a_place,
)
from leanc.backends.cbmc.replay_inputs import HEADER, InputKind, ReplayInputs
from leanc.backends.cbmc.replay_request import ReplayLimits, ReplayOption, RunEndings, replay_request, run_endings
from leanc.backends.sanitizer.plan import SanitizerPlan, sanitizer_env
from leanc.toolchain.context import leanc_runtime_dir

COPIES = CHANGED_COPIES
PROGRAM_TIMEOUT_S = 60
DECLARATIONS = """#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
void leanc_replay_input(unsigned, void *, unsigned long);
void leanc_replay_reached(unsigned);
long long lean_c_looked_at(unsigned, long long);
double lean_c_looked_at_float(unsigned, double);
void lean_c_input(unsigned, long long);
void lean_c_float_input(unsigned, double);
void __asan_on_error(void);
void __CPROVER_assume(_Bool);
"""
START_OF_MAIN = "int main(void)\n{\n"


def record(identifier: int, content: bytes = b"", shape: bytes = b"", kind: InputKind = InputKind.BYTES) -> bytes:
    return struct.pack(HEADER, identifier, kind, len(content)) + content + shape


def compiled_runtime(tmp_path: Path, source: Path = leanc_runtime_dir() / RUNTIME_SOURCE) -> str:
    runtime = str(tmp_path / "runtime.o")
    subprocess.run(["clang", *RUNTIME_FLAGS, runtime, f"-I{leanc_runtime_dir()}", str(source)], check=True, capture_output=True)
    return runtime


def compiled_program(
    tmp_path: Path, body: str, runtime: str, plan: SanitizerPlan = HARNESS_PLAN, flags: tuple[str, ...] = (), before_main: str = ""
) -> Path:
    source, program = tmp_path / "main.c", tmp_path / "program"
    source.write_text(DECLARATIONS + before_main + START_OF_MAIN + body + "\n    return 0;\n}\n", encoding="utf-8")
    argv = ["clang", *plan.compile_flags, *flags, str(source), runtime, *WRAP_FLAGS, "-o", str(program)]
    subprocess.run(argv, check=True, capture_output=True)
    return program


def run_compiled(
    program: Path,
    body: str,
    *paths: bytes,
    run_s: float = 5.0,
    total_s: float = PROGRAM_TIMEOUT_S,
    constants: tuple[int, ...] = (),
    cut: int | None = None,
    options: ReplayOption = ReplayOption.NONE,
    place: int = 0,
) -> tuple[int, RunEndings, str]:
    request = replay_request(
        [ReplayInputs(path, exact=True) for path in paths],
        copies=COPIES,
        constants=constants,
        harness_text=body,
        limits=ReplayLimits(memory_mb=512, run_s=run_s, total_s=total_s),
        options=options,
        place=place,
    )
    env = sanitizer_env(HARNESS_PLAN, LIMITED_BY_THE_RUNTIME, None)
    if place:
        env["ASAN_OPTIONS"] = ":".join((env["ASAN_OPTIONS"], *options_at_a_place(place)))
    proc = subprocess.run([str(program)], input=request[:cut], env=env, capture_output=True, timeout=PROGRAM_TIMEOUT_S, check=False)
    return proc.returncode, run_endings(proc.stdout.decode("ascii")), proc.stderr.decode("utf-8")


def run_program(
    tmp_path: Path,
    body: str,
    *paths: bytes,
    plan: SanitizerPlan = HARNESS_PLAN,
    flags: tuple[str, ...] = (),
    before_main: str = "",
    **options: Any,
) -> tuple[int, RunEndings, str]:
    program = compiled_program(tmp_path, body, compiled_runtime(tmp_path), plan, flags, before_main)
    return run_compiled(program, body, *paths, **options)


def finished(paths: int) -> RunEndings:
    return RunEndings((FINISHED,) * (paths + COPIES))
