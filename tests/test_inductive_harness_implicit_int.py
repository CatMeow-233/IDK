from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from cprover_support import measured_toolchain
from inductive_build_support import TALLY, built, tally_context, tally_spec_data
from inductive_replay_support import START_ERROR, load_recording, mutated, replay_build

from leanc.backends.cbmc import implicit_int
from leanc.backends.cbmc.implicit_int import CHECK_OPTIONS, GCC_NOT_FOUND, IMPLICIT_INT_CONSEQUENCE, implicit_int_argv
from leanc.backends.inductive import BuildMode
from leanc.backends.inductive import build as inductive_build
from leanc.backends.inductive.harness_implicit_int import CHECK_SUBDIR, UNCHECKED_HARNESS, implicit_int_label
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

BELOW = ("tally_below",)
IMPLICIT_HEADER = "include/implicit_inputs.h"
COMPILE_STEP_PREFIX = "verify compile"
TAGGED_LINE = "harness/inductive.c:9:8: warning: type defaults to 'int' in declaration of 'forged' [-Wimplicit-int]\n"
LOCATED_ERROR = "harness/inductive.c:9:5: error: unknown type name 'forged_t'\n"
UNSIGNED_CHAR_HARNESS = "char_sign_static.c"
UNSIGNED_CHAR = "-funsigned-char"
GCC = "gcc"
CHECKED_UNIT = "harness.i"
CHAR_FLAG_CASES = [
    ([], []),
    ([UNSIGNED_CHAR], [UNSIGNED_CHAR]),
    (["-fno-signed-char"], [UNSIGNED_CHAR]),
    ([UNSIGNED_CHAR, "-fsigned-char"], []),
    (["-fsigned-char", UNSIGNED_CHAR], [UNSIGNED_CHAR]),
]


def implicit_build(tmp_path, harness: str):
    data = tally_spec_data(BELOW)
    data["sources"]["headers"].append(IMPLICIT_HEADER)
    extra = {IMPLICIT_HEADER: (TALLY / IMPLICIT_HEADER).read_text(encoding="utf-8")}
    return built(tally_context(tmp_path, harness=harness, data=data, extra=extra))


def compiled_anything(build) -> bool:
    return any(label.startswith(COMPILE_STEP_PREFIX) for label in build.argv)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize(
    "harness, needle",
    [
        ("implicit_extern_nondet.c", "harness/inductive.c:7:8: type defaults to 'int' in declaration of 'nondet_len'"),
        ("implicit_auto_local.c", "type defaults to 'int' in declaration of 'k'"),
        ("implicit_static_filescope.c", "type defaults to 'int' in declaration of 'limit'"),
        ("implicit_knr_param.c", "type of 'v' defaults to 'int'"),
        ("implicit_in_header.c", "include/implicit_inputs.h:4:8: type defaults to 'int' in declaration of 'nondet_len'"),
    ],
)
def test_implicit_int_declaration_of_the_inductive_harness_is_an_error_before_compiling(tmp_path, harness, needle):
    build = implicit_build(tmp_path, harness)
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert UNCHECKED_HARNESS in build.problem.summary
    assert needle in build.problem.describe() and IMPLICIT_INT_CONSEQUENCE in build.problem.describe()
    assert not compiled_anything(build)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize(
    "harness",
    ["implicit_extern_nondet.c", "implicit_auto_local.c", "implicit_static_filescope.c", "implicit_knr_param.c"],
)
def test_goto_cc_builds_the_implicit_int_harness_when_the_gcc_check_is_skipped(tmp_path, monkeypatch, harness):
    monkeypatch.setattr(inductive_build, "harness_implicit_int_problem", lambda *args: None)
    build = implicit_build(tmp_path, harness)
    assert build.built, build.problem


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_only_syntax_gcc_rejects_is_an_error_of_the_gcc_check_when_the_word_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "cbmc_only_word_problems", lambda *args: [])
    build = implicit_build(tmp_path, "cprover_bool.c")
    assert build.problem.outcome is Outcome.ERROR and UNCHECKED_HARNESS in build.problem.summary
    assert "gcc reported 1 error(s)" in build.problem.describe() and "__CPROVER_bool" in build.problem.describe()
    assert not compiled_anything(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_gcc_check_reads_a_copy_of_each_harness_build(tmp_path):
    build = implicit_build(tmp_path, "branches.c")
    assert build.built, build.problem
    for mode in BuildMode:
        argv = build.argv[implicit_int_label(mode)]
        assert Path(argv[-1]).parts[-3:] == (CHECK_SUBDIR, mode.value, "harness.i")
        assert Path(argv[-1]).is_file()
    assert list(build.argv).index(implicit_int_label(BuildMode.VACUITY)) < list(build.argv).index(
        "verify compile trusted_0_models"
    )


@pytest.mark.usefixtures("needs_cbmc")
def test_missing_gcc_is_a_tool_error(tmp_path, monkeypatch):
    monkeypatch.setattr(implicit_int, "find_tool", lambda name: None)
    build = implicit_build(tmp_path, "branches.c")
    assert build.problem.outcome is Outcome.ERROR and build.problem.summary == GCC_NOT_FOUND
    assert not compiled_anything(build)


@pytest.fixture
def recording() -> list[dict[str, Any]]:
    return load_recording()


@pytest.fixture
def ctx(tmp_path: Path) -> BackendContext:
    context = tally_context(tmp_path)
    context.tools = measured_toolchain()
    return context


def replayed_with(ctx, recording, mode: BuildMode, **fields: Any):
    def change(entry: dict[str, Any]) -> None:
        entry.update(fields)

    build, _ = replay_build(ctx, mutated(recording, implicit_int_label(mode), change))
    return build


@pytest.mark.parametrize("mode", list(BuildMode))
def test_a_tagged_gcc_line_for_either_build_stops_the_build(ctx, recording, mode):
    build = replayed_with(ctx, recording, mode, stderr=TAGGED_LINE)
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert "declaration of 'forged'" in build.problem.describe()
    assert build.problem.location.file == "harness/inductive.c" and build.problem.location.line == 9
    assert not compiled_anything(build)


@pytest.mark.parametrize("mode", list(BuildMode))
def test_a_located_gcc_error_for_either_build_stops_the_build(ctx, recording, mode):
    build = replayed_with(ctx, recording, mode, exit_code=1, stderr=LOCATED_ERROR)
    assert build.problem.outcome is Outcome.ERROR and "gcc reported 1 error(s)" in build.problem.describe()
    assert not compiled_anything(build)


@pytest.mark.parametrize(
    "fields, outcome, reason, needle",
    [
        ({"timed_out": True}, Outcome.TIMEOUT, Reason.GATE_TIMEOUT, "timed out"),
        ({"exit_code": 4}, Outcome.ERROR, Reason.TOOL_ERROR, "without a complete parse"),
        ({"exit_code": 4, "stderr": LOCATED_ERROR}, Outcome.ERROR, Reason.TOOL_ERROR, "without a complete parse"),
        ({"exit_code": 1}, Outcome.ERROR, Reason.TOOL_ERROR, "without a complete parse"),
        ({"output_truncated": True}, Outcome.ERROR, Reason.TOOL_ERROR, "output exceeded"),
        ({START_ERROR: "No such file"}, Outcome.ERROR, Reason.TOOL_ERROR, "could not be started"),
        ({"stderr": "cc1: fatal error: out of memory\n"}, Outcome.ERROR, Reason.TOOL_ERROR, "without a complete parse"),
        ({"exit_code": 1, "stderr": LOCATED_ERROR + "cc1: fatal error: out of memory\n"}, Outcome.ERROR, Reason.TOOL_ERROR, "without a complete parse"),
    ],
)
def test_a_gcc_run_without_a_complete_parse_gives_no_verdict(ctx, recording, fields, outcome, reason, needle):
    build = replayed_with(ctx, recording, BuildMode.VACUITY, **fields)
    assert build.problem.outcome is outcome and build.problem.reason is reason
    assert needle in build.problem.describe() and "vacuity build" in build.problem.describe()
    assert not compiled_anything(build)


def char_flag_data(flags: list[str]) -> dict[str, Any]:
    data = tally_spec_data(BELOW)
    data["compile"] = {"flags": flags}
    return data


@pytest.mark.parametrize("flags, char_options", CHAR_FLAG_CASES)
def test_the_gcc_check_types_char_as_the_cbmc_build_does(tmp_path, flags, char_options):
    context = tally_context(tmp_path, data=char_flag_data(flags))
    assert implicit_int_argv(GCC, context, CHECKED_UNIT) == [GCC, "-std=gnu11", *char_options, *CHECK_OPTIONS, CHECKED_UNIT]


@pytest.mark.usefixtures("needs_cbmc")
def test_a_harness_that_asserts_unsigned_char_builds_under_the_flag_that_makes_it_true(tmp_path):
    build = built(tally_context(tmp_path, harness=UNSIGNED_CHAR_HARNESS, data=char_flag_data([UNSIGNED_CHAR])))
    assert build.built, build.problem
    assert all(UNSIGNED_CHAR in build.argv[implicit_int_label(mode)] for mode in BuildMode)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_same_harness_is_an_error_when_char_is_signed(tmp_path):
    build = built(tally_context(tmp_path, harness=UNSIGNED_CHAR_HARNESS, data=char_flag_data([])))
    assert build.problem.outcome is Outcome.ERROR and UNCHECKED_HARNESS in build.problem.summary
    assert "static assertion failed" in build.problem.describe()
    assert not compiled_anything(build)
