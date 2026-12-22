from __future__ import annotations

from pathlib import Path

import pytest
from wp_support import (
    ADD_C,
    ADD_H,
    GOOD_CONTRACT,
    PASS_CONSOLE,
    PASSING,
    SMOKE_GOAL,
    fake_framac_installer,
    fake_goal,
    fake_run,
    make_project,
)

from leanc.backends.cbmc.text_agreement import PROJECT_TEXT_RULE_ID
from leanc.backends.wp import clang_agreement, run_wp
from leanc.backends.wp.clang_agreement import FRAMA_C_HEADERS_FLAGS, TEXT_CONSEQUENCE
from leanc.foundation.reasons import Reason
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.pipeline.reason_codes import stage_reason_codes
from leanc.toolchain.context import BackendContext

NO_SYSTEM_HEADERS = FRAMA_C_HEADERS_FLAGS[0]
FIRST_PROOF_LOG = "wp_log"
STEP_RUN_LOG = "wp-smoke-0_log"
CLANG_TEXT = '# 1 "src/impl.c"\nint limit = 1;\n'
PROVED_TEXT = '# 0 "{unit}"\n#define LIMIT 1\n/* kept */ int limit = 1;\n'
OTHER_TEXT = PROVED_TEXT.replace("= 1", "= 2")
LATIN_1_TEXT = PROVED_TEXT.replace("1;", '"\ufffd";')
SKEWED_C = '#include "add.h"\n\nint add(int a, int b)\n{\n    return a + b + SKEW;\n}\n'
SECOND_SOURCE = "src/second.c"
SKEWED_SECOND_C = '#include "add.h"\n\nint second(void)\n{\n    return SKEW;\n}\n'
SKEW_TESTS = ("defined(__clang__)", "defined(__GNUC__)", "__STDC_VERSION__ > 201112L", "!defined(__FRAMAC__)")
LIBRARY_MACROS_C = """\
#include "add.h"
#include <assert.h>
#include <limits.h>
#include <stdint.h>

int add(int a, int b)
{
    const uint64_t limit = SIZE_MAX - UINT64_C(5);
    assert(limit > UCHAR_MAX);
    return a + b;
}
"""


@pytest.fixture
def fake_framac(tmp_path, monkeypatch):
    return fake_framac_installer(tmp_path, monkeypatch)


def _project_with_kept_text(install, proved: str, goals: list[dict] = PASSING) -> BackendContext:
    step_run = fake_run({SMOKE_GOAL: "stepout"}, unit_text=proved)
    return install(goals, PASS_CONSOLE, step_runs=[step_run], clang_text=CLANG_TEXT, unit_text=proved)


def _with_a_second_source(ctx: BackendContext, text: str) -> BackendContext:
    Path(ctx.snapshot_dir, SECOND_SOURCE).write_text(text)
    ctx.spec.sources.editable.append(SECOND_SOURCE)
    return ctx


def _header_with_a_branch(test: str) -> str:
    branch = f"#if {test}\n#define SKEW 1\n#else\n#define SKEW 0\n#endif\n"
    return ADD_H.format(contract=GOOD_CONTRACT).replace("/*@", branch + "/*@")


def test_the_same_code_apart_from_comments_and_dumped_macros_passes(fake_framac):
    result = run_wp(_project_with_kept_text(fake_framac, PROVED_TEXT))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["project_text"] == {"problems": []}


@pytest.mark.parametrize(("proved", "finding"), [(OTHER_TEXT, "Frama-C: '2 ;'"), (LATIN_1_TEXT, "not valid UTF-8")])
def test_other_project_text_is_an_error_before_the_smoke_tests_are_repeated(fake_framac, proved, finding):
    result = run_wp(_project_with_kept_text(fake_framac, proved))
    assert result.outcome is Outcome.ERROR
    assert finding in result.summary and TEXT_CONSEQUENCE in result.summary
    (diagnostic,) = result.diagnostics
    assert (diagnostic.rule_id, diagnostic.location.file, diagnostic.location.line) == (PROJECT_TEXT_RULE_ID, "src/impl.c", 1)
    assert Reason.PROJECT_TEXT_DIFFERS in [code.code for code in stage_reason_codes(result)]
    assert FIRST_PROOF_LOG in result.details["raw"] and STEP_RUN_LOG not in result.details["raw"]


def test_other_project_text_does_not_hide_a_refuted_goal(fake_framac):
    refuted = [*PASSING[1:], fake_goal("ensures", passed=False, verdict="invalid")]
    result = run_wp(_project_with_kept_text(fake_framac, OTHER_TEXT, refuted))
    assert result.outcome is Outcome.FAIL, result.summary


def test_flags_frama_c_does_not_apply_are_reported_before_the_text_they_change(fake_framac):
    ctx = _project_with_kept_text(fake_framac, OTHER_TEXT)
    ctx.spec.compile.flags = ["-DLIMIT=1"]
    result = run_wp(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE and "-DLIMIT=1" in result.summary


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [({"exit_code": 1}, Outcome.ERROR), ({"timed_out": True}, Outcome.TIMEOUT), ({"output_truncated": True}, Outcome.ERROR)],
)
def test_a_clang_run_that_fails_is_no_agreement(fake_framac, monkeypatch, outcome, expected):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    fake = BackendContext.run

    def run(self, argv, **kwargs):
        if NO_SYSTEM_HEADERS not in argv:
            return fake(self, argv, **kwargs)
        finished = {"exit_code": 0, "timed_out": False, "output_truncated": False, **outcome}
        return ProcResult(argv=argv, cwd="", signal=None, duration_s=0.1, stdout="", stderr="", **finished)

    monkeypatch.setattr(BackendContext, "run", run)
    result = run_wp(ctx)
    assert result.outcome is expected, result.summary
    assert "with Frama-C's headers" in result.summary


def test_a_run_without_a_kept_machine_model_is_an_error(fake_framac, monkeypatch):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    monkeypatch.setattr(clang_agreement, "kept_machdep_directory", lambda directory: None)
    result = run_wp(ctx)
    assert result.outcome is Outcome.ERROR and "kept no machine model" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
@pytest.mark.parametrize("test", SKEW_TESTS)
def test_a_header_branch_only_one_tool_takes_is_an_error(tmp_path, test):
    result = run_wp(make_project(tmp_path, header=_header_with_a_branch(test), src=SKEWED_C))
    assert result.outcome is Outcome.ERROR, result.summary
    assert "at src/impl.c:5" in result.summary and "(clang: '1 ; }'; Frama-C: '0 ; }')" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_every_editable_source_is_compared(tmp_path):
    ctx = make_project(tmp_path, header=_header_with_a_branch(SKEW_TESTS[0]), src=ADD_C)
    result = run_wp(_with_a_second_source(ctx, SKEWED_SECOND_C))
    assert result.outcome is Outcome.ERROR and "for src/second.c at src/second.c:5" in result.summary


@pytest.mark.usefixtures("needs_framac", "needs_clang")
def test_library_macros_the_two_c_libraries_spell_differently_are_proved(tmp_path):
    ctx = make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=LIBRARY_MACROS_C)
    result = run_wp(_with_a_second_source(ctx, LIBRARY_MACROS_C.replace("int add(", "static int unused(")))
    assert result.outcome is Outcome.PASS, result.summary
