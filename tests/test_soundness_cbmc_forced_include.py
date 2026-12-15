from __future__ import annotations

import pytest
from cbmc_replay_support import project_with_compile
from clang_driver_support import cc1_args, minimal_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.compile_flags import FORCED_INCLUDE_GAP, translate_compile_options
from leanc.foundation.status import Outcome
from leanc.specs.compile_options import is_forced_include_option
from leanc.specs.model import CompileConfig

FORCED_INCLUDE_CC1_OPTIONS = frozenset({"-include", "--include", "-imacros", "--imacros", "-include-pch"})
HEADER_VALUE = "pre.h"
INCLUDE_FAMILY_SPELLINGS = [
    "-include",
    "-include=",
    "-include-pch",
    "-include-pch=",
    "--include",
    "--include=",
    "--include-pch=",
    "-imacros",
    "--imacros",
    "--imacros=",
    "--include-directory=",
    "--include-directory",
    "--include-directory-after=",
    "--include-directory-after",
    "--include-prefix=",
    "--include-prefix",
    "--include-with-prefix=",
    "--include-with-prefix-after=",
    "--include-with-prefix-before=",
    "--include-barrier",
    "-iquote",
    "-isystem",
    "-I",
]
PROJECT_HEADER = "include/cbmc_fx.h"


@pytest.mark.parametrize("spelling", INCLUDE_FAMILY_SPELLINGS)
def test_forced_include_entries_are_the_ones_clang_forces(needs_clang, tmp_path, spelling):
    entry = spelling + HEADER_VALUE
    forced = FORCED_INCLUDE_CC1_OPTIONS & set(cc1_args(minimal_source(tmp_path, ".c"), [entry]))
    assert is_forced_include_option(entry) is bool(forced)


def test_forced_includes_are_listed_and_include_dirs_still_forwarded():
    flags = ["-Wall", "-includepre.h", "--include-directory=extra", "-imacrosm.h", "-O2"]
    translation = translate_compile_options(CompileConfig(flags=flags), "c17")
    assert translation.forced_includes == ("-includepre.h", "-imacrosm.h")
    assert translation.not_applied == ("-includepre.h", "-imacrosm.h", "-O2")
    assert translation.include_args == ("-Iextra",)
    assert translation.details()["forced_includes"] == ["-includepre.h", "-imacrosm.h"]


@pytest.mark.parametrize("entry", [f"-include{PROJECT_HEADER}", f"--include={PROJECT_HEADER}"])
def test_forced_include_makes_the_cbmc_gate_inconclusive(tmp_path, needs_cbmc, entry):
    ctx = project_with_compile(
        tmp_path, flags=["-Wall", entry], src="arr_get_ok", harness="arr_get_harness", function="arr_get"
    )
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert entry in res.summary and FORCED_INCLUDE_GAP in res.summary
    assert res.details["compile_flags"]["forced_includes"] == [entry]


def test_a_forced_macro_include_clang_cannot_compile_with_is_an_error(tmp_path, needs_cbmc):
    entry = f"-imacros{PROJECT_HEADER}"
    ctx = project_with_compile(
        tmp_path, flags=["-Wall", entry], src="arr_get_ok", harness="arr_get_harness", function="arr_get"
    )
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.ERROR, res.summary
    assert "the debug-info compile of src/impl.c failed" in res.summary
    assert res.details["compile_flags"]["forced_includes"] == [entry]


def test_without_forced_include_the_same_project_passes(tmp_path, needs_cbmc):
    ctx = project_with_compile(tmp_path, flags=["-Wall"], src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["compile_flags"]["forced_includes"] == []
