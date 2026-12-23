from __future__ import annotations

import math
import os
import re
from pathlib import Path

from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext
from leanc.toolchain.framac import FramaC

MACHDEP = "x86_64"
ENUM_TYPES_FLAG = "-enums"
INT_ENUM_TYPES = "int"
GCC_ENUM_TYPES = "gcc-enums"
MEMORY_MODEL = "Typed+nocast"
VARIABLES_IN_MEMORY_FLAG = "-wp-alias-vars"
FRAMA_C_LIBC_VARIABLES = ("__fc_errno", "__fc_heap_status", "__fc_stderr", "__fc_stdin", "__fc_stdout")
FRAMA_C_UNDEFINED_MACROS: tuple[str, ...] = (
    "-U__STDC_IEC_559_COMPLEX__",
    "-U__STDC_IEC_60559_COMPLEX__",
    "-U__STDC_ISO_10646__",
    "-U__STDC_UTF16__",
    "-U__STDC_UTF32__",
)
FRAMA_C_PREPROCESSOR_MODE_ARGS: tuple[str, ...] = ("-D__FRAMAC__", "-nostdinc", "-undef")
FRAMA_C_IMACROS_FLAG = "-imacros"
CPP_COMMAND_FLAG = "-cpp-command"
CPP_COMPLIANT_FLAG = "-cpp-frama-c-compliant"
KEEP_TEMP_FILES_FLAG = "-keep-temp-files"
CPP_COMMAND_HEAD = "gcc -E -C"
CPP_COMMAND_TAIL = "%args %1 -o %2"
FRAMA_C_STANDARD_ARG = "-std=c11"
ALWAYS_ON_RTE_FLAG = "-warn-invalid-pointer"
FATAL_KERNEL_WARNINGS = ("annot-error=abort", "typing:implicit-function-declaration=abort")
DESELECT_TERMINATION_GOALS = "-wp-prop=-@terminates,-@decreases"
SMOKE_TEST_TIMEOUT_FLAG = "-wp-smoke-timeout"
SMOKE_TEST_TIMEOUT_S = 2
PROPERTY_REPORT_FLAG = "-report"
ELEVEN_DAYS_S = 1_000_000
UNJUDGED_GOAL_TIMEOUT_S = 1
MIN_PROVER_MEMORY_MB = 128
MAX_PROVER_MEMORY_MB = 1000
MAX_PROVER_PROCESSES = 8

RTE_EXTRA_FLAGS: dict[str, list[str]] = {
    "unsigned-overflow": ["-warn-unsigned-overflow"],
    "conversion": ["-warn-signed-downcast", "-warn-unsigned-downcast"],
}
RTE_EXTRA_CHECK_DESCRIPTIONS: dict[str, str] = {
    "unsigned-overflow": "unsigned integer wrap-around (spec check unsigned-overflow)",
    "conversion": "out-of-range integer conversions (spec check conversion)",
}
RTE_CLASSES = (
    "invalid memory accesses (\\valid / \\valid_read)",
    "division / modulo by zero",
    "signed integer overflow",
    "invalid shift amounts and left shifts of negative values",
    "pointer arithmetic leaving its object (-warn-invalid-pointer)",
    "pointer downcasts",
    "float-to-int overflow and non-finite floating-point values",
    "trap representations of _Bool",
)

_SHELL_SAFE_INCLUDE_DIR_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./+@,-]*$")
_SHELL_SAFE_DEFINE_RE = re.compile(r"^(?:-D)?[A-Za-z_]\w*(?:=[A-Za-z0-9_.+-]*)?$")
_SHELL_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9_./+@,-]+$")


def shell_unsafe_preprocessor_argument(ctx: BackendContext) -> str | None:
    spec = ctx.spec
    for directory in spec.sources.include_dirs:
        if not _SHELL_SAFE_INCLUDE_DIR_RE.fullmatch(directory):
            return f"include directory {directory!r} cannot be passed safely to Frama-C's preprocessor"
    for define in spec.compile.defines:
        if not _SHELL_SAFE_DEFINE_RE.fullmatch(define):
            return f"define {define!r} cannot be passed safely to Frama-C's preprocessor"
    return None


def shell_unsafe_temp_dir(path: Path) -> str | None:
    if _SHELL_SAFE_PATH_RE.fullmatch(str(path)):
        return None
    return (f"Frama-C's temporary directory {str(path)!r} has a character that Frama-C passes unquoted to its "
            "preprocessor command (a space, a quote or another shell character); move the project to a path without them")


def _checked_preprocessor_arguments(ctx: BackendContext) -> None:
    problem = shell_unsafe_preprocessor_argument(ctx)
    if problem is not None:
        raise ValueError(problem)


def cpp_command(ctx: BackendContext) -> str:
    _checked_preprocessor_arguments(ctx)
    includes = [f"-I{directory}" for directory in ctx.spec.sources.include_dirs]
    return " ".join([CPP_COMMAND_HEAD, *includes, CPP_COMMAND_TAIL])


def code_preprocessor_args(ctx: BackendContext) -> list[str]:
    _checked_preprocessor_arguments(ctx)
    return preprocessor_define_args(ctx.spec.compile.defines)


def preprocessor_define_args(defines: list[str]) -> list[str]:
    return [define if define.startswith("-D") else f"-D{define}" for define in defines]


def frama_c_preprocessor_macro_args(spec: Spec, builtin_macros: str) -> list[str]:
    return [
        *FRAMA_C_UNDEFINED_MACROS,
        *FRAMA_C_PREPROCESSOR_MODE_ARGS,
        FRAMA_C_IMACROS_FLAG,
        builtin_macros,
        FRAMA_C_STANDARD_ARG,
        *preprocessor_define_args(spec.compile.defines),
    ]


def rte_flags(ctx: BackendContext) -> tuple[list[str], list[str]]:
    flags = [ALWAYS_ON_RTE_FLAG]
    honoured: list[str] = []
    verification = ctx.spec.verification
    for check in verification.checks if verification is not None else []:
        for flag in RTE_EXTRA_FLAGS.get(check, []):
            if flag not in flags:
                flags.append(flag)
                if check not in honoured:
                    honoured.append(check)
    return flags, honoured


def prover_timeout(ctx: BackendContext) -> int:
    return max(1, int(math.ceil(ctx.timeout(ctx.spec.wp.prover_timeout_s))))


def usable_cpus() -> int:
    if hasattr(os, "sched_getaffinity"):
        return len(os.sched_getaffinity(0))
    return os.cpu_count() or 1


def prover_parallelism() -> int:
    return min(MAX_PROVER_PROCESSES, usable_cpus())


def prover_memory_limit_mb(gate_memory_mb: int) -> int:
    return max(MIN_PROVER_MEMORY_MB, min(MAX_PROVER_MEMORY_MB, gate_memory_mb // 2))


def _prover_args(ctx: BackendContext, smoke_test_prover: str | None) -> list[str]:
    if smoke_test_prover is None:
        return [
            SMOKE_TEST_TIMEOUT_FLAG, str(SMOKE_TEST_TIMEOUT_S),
            "-wp-prover", ",".join(ctx.spec.wp.provers),
            "-wp-timeout", str(prover_timeout(ctx)),
        ]
    return [
        SMOKE_TEST_TIMEOUT_FLAG, str(ELEVEN_DAYS_S),
        "-wp-prover", smoke_test_prover,
        "-wp-timeout", str(UNJUDGED_GOAL_TIMEOUT_S),
    ]


def _typing_args(fc: FramaC, enum_types: str) -> list[str]:
    return [fc.frama_c, "-machdep", MACHDEP, ENUM_TYPES_FLAG, enum_types]


def _program_args(ctx: BackendContext, fc: FramaC, enum_types: str) -> list[str]:
    defines = code_preprocessor_args(ctx)
    argv = _typing_args(fc, enum_types)
    for warning in FATAL_KERNEL_WARNINGS:
        argv += ["-kernel-warn-key", warning]
    argv += [CPP_COMPLIANT_FLAG, CPP_COMMAND_FLAG, cpp_command(ctx)]
    return [*argv, "-cpp-extra-args=" + " ".join(defines)] if defines else argv


def build_property_report_argv(ctx: BackendContext, fc: FramaC, enum_types: str = GCC_ENUM_TYPES) -> list[str]:
    return [*_program_args(ctx, fc, enum_types), "-no-unicode", PROPERTY_REPORT_FLAG, "-report-print-properties", *ctx.spec.sources.editable]


def build_typing_argv(fc: FramaC, preprocessed: Path, enum_types: str = GCC_ENUM_TYPES) -> list[str]:
    return [*_typing_args(fc, enum_types), str(preprocessed)]


def build_wp_argv(
    ctx: BackendContext,
    fc: FramaC,
    *,
    report_json: Path,
    work_dir: Path,
    why3_conf: Path,
    enum_types: str = GCC_ENUM_TYPES,
    global_variables: tuple[str, ...] = (),
    smoke_test_prover: str | None = None,
) -> list[str]:
    spec = ctx.spec
    wp = spec.wp
    flags, _ = rte_flags(ctx)
    argv = [
        *_program_args(ctx, fc, enum_types),
        KEEP_TEMP_FILES_FLAG,
        *flags,
        "-wp",
        "-wp-model", MEMORY_MODEL,
        VARIABLES_IN_MEMORY_FLAG, ",".join((*FRAMA_C_LIBC_VARIABLES, *global_variables)),
        "-wp-rte",
        "-wp-smoke-tests",
        *_prover_args(ctx, smoke_test_prover),
        "-wp-memlimit", str(prover_memory_limit_mb(wp.memory_mb)),
        "-wp-par", str(prover_parallelism()),
        "-wp-cache", "none",
        "-wp-session", str(work_dir / "session"),
        "-wp-out", str(work_dir / "out"),
        "-wp-report-json", str(report_json),
        "-wp-why3-config", str(why3_conf),
    ]
    if not wp.require_termination:
        argv.append(DESELECT_TERMINATION_GOALS)
    argv += list(spec.sources.editable)
    return argv
