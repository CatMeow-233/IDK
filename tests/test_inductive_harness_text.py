from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from cprover_support import CLANG_PATH, measured_toolchain
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, TALLY_HEADER, built, tally_context
from inductive_replay_support import INCLUDE_LIST, cbmc_checked, load_recording, mutated, replay_build

from leanc.backends.cbmc.constant_agreement import CLANG_FLAGS
from leanc.backends.cbmc.text_agreement import Agreement
from leanc.backends.inductive import run_inductive
from leanc.backends.inductive.harness_text import CLANG_NOT_FOUND
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.toolchain.context import BackendContext

CLANG_VIEW = f"clang preprocess {INDUCTIVE_HARNESS}"
FAILED_IR = {"label": "clang IR", "tool": "clang", "exit_code": 1, "signal": None, "timed_out": False, "output_truncated": False,
             "stdout": "", "stderr": ""}
BOUND = "n <= 1000000"
OTHER_BOUND = "n <= 1000"
ENTERED_HEADER = TALLY_HEADER + "\n"
BOUND_BY_TOOL = "#ifdef __clang__\n#define TALLY_MOST {}\n#else\n#define TALLY_MOST {}\n#endif\n"
LIBRARY_TYPE_BY_TOOL = (
    "#ifndef __clang__\n#undef __WINT_TYPE__\n#define __WINT_TYPE__ unsigned short\n#endif\n"
    "#define __need_wint_t\n#include <stddef.h>\n#define TALLY_MOST (int)(wint_t)1000000\n"
)
SIZE_BOUND = "n <= (int)sizeof({}) - 21"
SIZE_BESIDE_A_CHECKED_CONVERSION = "(int)(n * 0.5) <= (int)sizeof({}) / 2 - 11"
SIZE_FOR_BOTH_TOOLS = f"sizeof ( va_list ) at {INDUCTIVE_HARNESS}:10 is 8 for CBMC and 24 for clang"
REGION = "#pragma region tally\n#pragma endregion\n"
FIRST_COMPILE = "verify compile trusted_0_models"


@pytest.fixture
def ctx(tmp_path: Path) -> BackendContext:
    context = tally_context(tmp_path)
    context.tools = measured_toolchain()
    return context


def _with_failed_ir(entries: list[dict[str, Any]], **changes: Any) -> list[dict[str, Any]]:
    at = [entry["label"] for entry in entries].index(CLANG_VIEW) + 1
    return [*entries[:at], {**FAILED_IR, **changes}, *entries[at:]]


def _other_bound(entry: dict[str, Any]) -> None:
    assert entry["stdout"].count(BOUND) == 1
    entry["stdout"] = entry["stdout"].replace(BOUND, OTHER_BOUND)


def test_the_recorded_harness_has_the_same_tokens(ctx):
    build, replayer = replay_build(ctx, load_recording())
    assert build.problem is None and build.details()["harness_text"] == Agreement.SAME_TOKENS.value
    calls = [call for call in replayer.calls if call[0] == CLANG_PATH and AST_DUMP_FLAGS[-1] not in call]
    view, *constants = calls
    assert view[-1] == INDUCTIVE_HARNESS and "-D__CPROVER__" in view
    assert len(constants) == 2 and all("-D__CPROVER__" in call and CLANG_FLAGS[0] in call for call in constants)


def test_a_bound_that_only_cbmc_reads_is_an_error_before_any_compile(ctx):
    build, _ = replay_build(ctx, _with_failed_ir(mutated(load_recording(), CLANG_VIEW, _other_bound)))
    problem = build.problem
    assert problem.outcome is Outcome.ERROR and problem.reason is Reason.PROJECT_TEXT_DIFFERS
    assert "(clang: '1000 )" in problem.summary and "CBMC: '1000000 )" in problem.summary
    assert (problem.location.file, problem.location.line) == (INDUCTIVE_HARNESS, 10)
    assert FIRST_COMPILE not in build.argv


@pytest.mark.parametrize(
    "change, outcome, shown",
    [
        ({"exit_code": 1, "stderr": "boom"}, Outcome.ERROR, "failed with exit code 1: boom"),
        ({"timed_out": True, "exit_code": None}, Outcome.TIMEOUT, "timed out"),
        ({"output_truncated": True}, Outcome.ERROR, "was truncated"),
        ({INCLUDE_LIST: ENTERED_HEADER}, Outcome.ERROR, "include trace"),
    ],
)
def test_a_clang_view_that_cannot_be_read_never_passes(ctx, change, outcome, shown):
    build, _ = replay_build(ctx, mutated(load_recording(), CLANG_VIEW, lambda entry: entry.update(change)))
    assert build.problem.outcome is outcome and shown in build.problem.describe()
    assert FIRST_COMPILE not in build.argv


def test_a_comparison_of_the_code_that_times_out_is_a_timeout(ctx):
    entries = _with_failed_ir(mutated(load_recording(), CLANG_VIEW, _other_bound), timed_out=True, exit_code=None)
    problem = replay_build(ctx, entries)[0].problem
    assert problem.outcome is Outcome.TIMEOUT and f"clang code of {INDUCTIVE_HARNESS} timed out" in problem.summary


def test_without_clang_there_is_no_verdict(ctx):
    ctx.tools = replace(ctx.tools, clang=None)
    build, _ = replay_build(ctx, load_recording())
    assert build.problem.outcome is Outcome.ERROR and build.problem.summary == CLANG_NOT_FOUND


def _with_header(tmp_path: Path, branch: str, bound: str = BOUND) -> BackendContext:
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8")
    harness = (TALLY / "harness" / "branches.c").read_text(encoding="utf-8").replace(BOUND, bound)
    return tally_context(tmp_path, extra={TALLY_HEADER: branch + header, INDUCTIVE_HARNESS: harness})


@pytest.mark.parametrize(
    "branch",
    [BOUND_BY_TOOL.format("1000000", "1000"), BOUND_BY_TOOL.format("((-1 << 1) + 1000002)", "(-2 + 1000002)"), LIBRARY_TYPE_BY_TOOL],
    ids=["value", "undefined behaviour", "library type"],
)
@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_header_bound_under_a_clang_test_gives_no_inductive_verdict(tmp_path, branch):
    result = run_inductive(cbmc_checked(_with_header(tmp_path, branch, "n <= TALLY_MOST")))
    assert result.outcome is Outcome.ERROR, result.summary
    assert Reason.PROJECT_TEXT_DIFFERS in {code.code for code in stage_reason_codes(result)}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_pragma_gcc_prints_and_clang_drops_is_accepted(tmp_path):
    build = built(_with_header(tmp_path, REGION))
    assert build.built, build.problem
    assert build.harness_text == Agreement.SAME_IR.value


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("bound", [SIZE_BOUND, SIZE_BESIDE_A_CHECKED_CONVERSION])
def test_a_size_in_the_harness_that_only_the_build_has_gives_no_inductive_verdict(tmp_path, bound):
    result = run_inductive(cbmc_checked(_with_header(tmp_path, "#include <stdarg.h>\n", bound.format("va_list"))))
    assert result.outcome is Outcome.ERROR and SIZE_FOR_BOTH_TOOLS in result.summary, result.summary
    build = built(_with_header(tmp_path / "same", "", bound.format("long[3]")))
    assert build.built, build.problem
