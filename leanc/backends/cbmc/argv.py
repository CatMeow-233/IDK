from __future__ import annotations

import os
import re
from collections.abc import Mapping, Sequence
from typing import Literal

from leanc.backends.cbmc.compile_flags import (
    CompileFlagTranslation,
    translate_compile_options,
)
from leanc.backends.cbmc.property_selection import selection_args
from leanc.rules.library_models import (
    LOOPS_OVER_A_TEXT, LOOP_OF_THE_ARRAY_CHECK, LOOP_OF_THE_STORED_CHECK, LOOP_OF_THE_TEXT_CHECK, READERS_OF_THEIR_ARGUMENTS,
)
from leanc.specs.model import Spec, VerificationConfig
from leanc.toolchain.context import BackendContext

CHECK_FLAGS: dict[str, str] = {
    "bounds": "--bounds-check",
    "pointer": "--pointer-check",
    "div-by-zero": "--div-by-zero-check",
    "signed-overflow": "--signed-overflow-check",
    "unsigned-overflow": "--unsigned-overflow-check",
    "pointer-overflow": "--pointer-overflow-check",
    "conversion": "--conversion-check",
    "undefined-shift": "--undefined-shift-check",
    "float-overflow": "--float-overflow-check",
    "nan": "--nan-check",
    "memory-leak": "--memory-leak-check",
    "pointer-primitive": "--pointer-primitive-check",
    "enum-range": "--enum-range-check",
}

VACUITY_DEFINE = "-DLEANC_VACUITY_CHECK"
UNWINDING_ASSERTIONS = "--unwinding-assertions"
NO_SELF_LOOPS_TO_ASSUMPTIONS = "--no-self-loops-to-assumptions"
SHOW_POINTS_TO_SETS = "--show-points-to-sets"
RETAIN_TRIVIAL_CHECKS = "--retain-trivial-checks"
SHOW_BYTE_OPERATIONS = "--show-byte-ops"
JSON_OUTPUT = "--json-ui"
CHARACTERS_OF_A_TURN = 8
COVERAGE_CRITERION = ("--cover", "location")
WITHOUT_THOSE_OF_ASSERTIONS = "--cover-failed-assertions"
EVERY_CONDITION = ("--cover", "condition", WITHOUT_THOSE_OF_ASSERTIONS)
PRINT_COVERING_PATHS = ("--show-test-suite", "--trace")
MALLOC_MAY_FAIL_FLAGS = ("--malloc-may-fail", "--malloc-fail-null")
NO_MALLOC_MAY_FAIL_FLAG = "--no-malloc-may-fail"
CBMC_DEFAULT_MALLOC_MAY_FAIL_MAJOR = 6
_CBMC_MAJOR_RE = re.compile(r"^\s*(\d+)\.")

SLICE_FORMULA = "--slice-formula"
ONLY_UNWINDING_ASSERTIONS = ("--no-assertions", SLICE_FORMULA)

Mode = Literal["verify", "stores", "pointers", "bounds", "vacuity", "sliced", "parts", "coverage", "paths", "conditions"]
MODES: tuple[str, ...] = ("verify", "stores", "pointers", "bounds", "vacuity", "sliced", "parts", "coverage", "paths", "conditions")
VERIFY_MODES = ("verify", "stores", "pointers")
MODES_WITH_THE_TEXT_SCANS = (*VERIFY_MODES, "bounds")
VACUITY_MODES = ("vacuity", "sliced")
APPROVED_BOUNDS: Mapping[str, int] = {}
PATH_MODES = ("paths", "conditions")
COVER_MODES = ("coverage", *PATH_MODES)


def cbmc_major(version: str | None) -> int | None:
    match = _CBMC_MAJOR_RE.match(version or "")
    return int(match.group(1)) if match else None


def compile_translation(spec: Spec) -> CompileFlagTranslation:
    return translate_compile_options(spec.compile, spec.language.standard)


def _property_check_flags(spec: Spec) -> list[str]:
    flags = []
    for check in spec.effective_cbmc_checks():
        flag = CHECK_FLAGS.get(check)
        if flag is None:
            raise ValueError(f"no CBMC flag known for check {check!r}")
        flags.append(flag)
    return flags


def _mode_args(spec: Spec, mode: Mode, *, needs_every_check: bool) -> list[str]:
    if mode in VACUITY_MODES:
        return [SLICE_FORMULA] if mode == "sliced" else []
    if mode == "bounds":
        return [*ONLY_UNWINDING_ASSERTIONS]
    if mode == "parts":
        return []
    if mode in VERIFY_MODES:
        return [*_property_check_flags(spec), *([RETAIN_TRIVIAL_CHECKS] if needs_every_check else []), SHOW_POINTS_TO_SETS]
    criterion = EVERY_CONDITION if mode == "conditions" else COVERAGE_CRITERION
    return [*criterion, *(PRINT_COVERING_PATHS if mode in PATH_MODES else ())]


def _cbmc_accepts_unwinding_assertions(mode: Mode) -> bool:
    return mode not in COVER_MODES


def _bounds_of_the_checks(unwind: int, bounds: Mapping[str, int]) -> dict[str, int]:
    of_texts = [bounds[loop] for loop in LOOPS_OVER_A_TEXT if loop in bounds]
    of_strings = [*of_texts, *(bound for loop, bound in bounds.items() if loop.partition(".")[0] in READERS_OF_THEIR_ARGUMENTS)]
    found = {LOOP_OF_THE_TEXT_CHECK: max(unwind, *of_texts)} if of_texts else {}
    array_checks = (LOOP_OF_THE_ARRAY_CHECK, LOOP_OF_THE_STORED_CHECK)
    return found | (dict.fromkeys(array_checks, max(unwind, max(of_strings) // CHARACTERS_OF_A_TURN + 2)) if of_strings else {})


def approved_bounds(verification: VerificationConfig) -> dict[str, int]:
    return _bounds_of_the_checks(verification.unwind, verification.unwindset) | verification.unwindset


def unwindset_args(unwind: int, bounds: Mapping[str, int]) -> list[str]:
    listed = ",".join(f"{loop}:{bound}" for loop, bound in sorted(bounds.items()))
    return ["--unwind", str(unwind), *(["--unwindset", listed] if listed else [])]


def unwind_args(verification: VerificationConfig, smaller: Mapping[str, int] = APPROVED_BOUNDS) -> list[str]:
    return unwindset_args(verification.unwind, {**approved_bounds(verification), **smaller})


def _memory_model_args(verification: VerificationConfig, cbmc_version: str | None = None) -> list[str]:
    args: list[str] = []
    if verification.malloc_may_fail:
        args += MALLOC_MAY_FAIL_FLAGS
    elif (cbmc_major(cbmc_version) or 0) >= CBMC_DEFAULT_MALLOC_MAY_FAIL_MAJOR:
        args.append(NO_MALLOC_MAY_FAIL_FLAG)
    if verification.object_bits:
        args += ["--object-bits", str(verification.object_bits)]
    return args


def cbmc_source_args(ctx: BackendContext) -> list[str]:
    compile_options = compile_translation(ctx.spec)
    return [
        *compile_options.include_args,
        *ctx.include_args(),
        f"-I{os.path.abspath(ctx.include_dir)}",
        *compile_options.macro_args,
        *compile_options.semantic_args,
    ]


def build_cbmc_argv(
    ctx: BackendContext,
    *,
    mode: Mode = "verify",
    inputs: Sequence[str],
    selected: Sequence[str] = (),
    smaller: Mapping[str, int] = APPROVED_BOUNDS,
    needs_every_check: bool = True,
) -> list[str]:
    if mode not in MODES:
        raise ValueError(f"unknown CBMC mode {mode!r} (expected one of {', '.join(MODES)})")
    cbmc = ctx.tools.cbmc
    if not cbmc:
        raise ValueError("cbmc is not available (ctx.tools.cbmc is None)")
    if not inputs:
        raise ValueError("the CBMC run needs the preprocessed translation units")
    spec = ctx.spec
    verification = spec.verification
    argv: list[str] = [
        cbmc,
        *inputs,
        *compile_translation(spec).semantic_args,
        *_mode_args(spec, mode, needs_every_check=needs_every_check),
        *unwind_args(verification, smaller),
    ]
    if _cbmc_accepts_unwinding_assertions(mode):
        argv += [UNWINDING_ASSERTIONS, NO_SELF_LOOPS_TO_ASSUMPTIONS]
    return [*argv, *_memory_model_args(verification, ctx.tools.cbmc_version), *selection_args(selected), JSON_OUTPUT]


def byte_operations_argv(argv: Sequence[str]) -> list[str]:
    left_out = {*CHECK_FLAGS.values(), RETAIN_TRIVIAL_CHECKS, SHOW_POINTS_TO_SETS, JSON_OUTPUT}
    return [*(argument for argument in argv if argument not in left_out), SHOW_BYTE_OPERATIONS]


def block_sizes_argv(argv: Sequence[str]) -> list[str]:
    return [*(argument for argument in argv if argument not in (UNWINDING_ASSERTIONS, JSON_OUTPUT)), SLICE_FORMULA]
