from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest
from cbmc_replay_support import FRONTEND_PASSTHROUGH, VACUITY_RUN_TEST, fixture_messages, write_executable
from cbmc_support import _fake_tools, make_cbmc_project, rewrite_protected

from leanc.backends.approved_view import APPROVED_FILE_PROBLEMS
from leanc.backends.cbmc import gate as cbmc_gate
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import COVER_MODES, PATH_MODES
from leanc.backends.cbmc.assumptions import MAX_LISTED_PLACES, UNREACHED_CODE_LABEL, UNREACHED_HARNESS_CODE, scope_assumptions
from leanc.backends.cbmc.coverage import SATISFIED_GOAL, unreached_code
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.target_entry import TARGET_NEVER_ENTERED_RULE_ID
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome

SOURCE = "src/impl.c"
SOURCE_WITH_DEAD_CODE = """#include "cbmc_fx.h"

static int only_from_dead_code(int x) { return x + 1; }
int never_called(int x)
{
    if (x > 3)
        return 2;
    return only_from_dead_code(x);
}
int arr_get(const int *arr, size_t len, size_t idx, int *out)
{
    if (arr == NULL || out == NULL)
        return ARR_ERR_NULL;
    if (idx >= len)
        return ARR_ERR_RANGE;
    if (len > 1000) {
        out = NULL;
        return only_from_dead_code(3);
    }
    *out = arr[idx];
    return ARR_OK;
}
"""
UNREACHED = {SOURCE: {"functions": ["never_called", "only_from_dead_code"], "lines": [13, 17, 18]}}
HARNESS = "harness/h.c"
UNSATISFIED_GOAL = "failed"
HARNESS_WITH_DEAD_CHECKS = """#include <assert.h>
#include "cbmc_fx.h"
#include "leanc.h"
int main(void)
{
    int arr[2] = {1, 2};
    size_t idx = nondet_size_t();
    LEANC_ASSUME(idx < 2);
    int out = 0;
    int rc = arr_get(arr, 2, idx, &out);
    LEANC_REACH("called");
    assert(rc == ARR_OK &&
           out > 0 &&
           out < 3);
    if (rc != ARR_OK)
        assert(out == 0);
    if (rc == ARR_ERR_RANGE) {
        out = 5;
        assert(
            out == 6);
    }
    for (size_t i = 0; arr[i] == 0; i++)
        assert(out == 7);
    if (rc != ARR_OK) assert(out == 8);
    return 0;
}
"""
HARNESS_WITH_LIVE_CHECKS = """#include <assert.h>
#include "cbmc_fx.h"
#include "leanc.h"
static int is_status(int rc)
{
    if (rc == ARR_OK)
        return 1;
    else if (rc == ARR_ERR_RANGE)
        return 1;
    else
        return 0;
}
static int is_element(int x) { return x == 1 || x == 2; }
int main(void)
{
    int arr[2] = {1, 2};
    size_t idx = nondet_size_t();
    int out = 1;
    int rc = arr_get(arr, 2, idx, &out);
    LEANC_REACH("called");
    assert(is_status(rc) && is_element(out));
    assert(is_element(out) ||
           is_status(rc));
    return is_status(1000);
}
"""
SLOW_RUN = "exec sleep 30"
CRASHING_RUN = "kill -SEGV $$"
SOLVER_ERROR = {"messageText": "SAT checker ran out of memory", "messageType": "ERROR"}


def _statement(result: StageResult) -> str:
    (statement,) = [text for text in result.details["assumptions"] if text.startswith(UNREACHED_CODE_LABEL)]
    return statement


def _scope(result: StageResult) -> str:
    return next(text for text in result.details["assumptions"] if text.startswith("inputs as constrained by the approved harness"))


def _context(tmp_path: Path, **verification):
    return make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get", **verification)


@pytest.mark.parametrize("coverage", [False, True])
def test_a_pass_names_the_editable_code_the_harness_never_reaches(tmp_path, needs_cbmc, coverage):
    ctx = _context(tmp_path, coverage=coverage)
    (ctx.snapshot_dir / SOURCE).write_text(SOURCE_WITH_DEAD_CODE)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["unreached_code"] == {"files": UNREACHED}
    assert (
        f"{UNREACHED_CODE_LABEL} harness/h.c: at least {SOURCE} function(s) never entered: never_called, only_from_dead_code; line(s) 13, 17-18 ("
        in _statement(result)
    )
    assert (result.details["coverage"] is not None) == coverage
    assert result.details["target_entered"] is True and " calling arr_get(); " in _scope(result)


WITH_A_SECOND_FUNCTION = HARNESS_WITH_LIVE_CHECKS.replace("static int is_status", "int never_called(int x);\nstatic int is_status", 1)
NEVER_CALLED = WITH_A_SECOND_FUNCTION.replace("arr_get(arr, 2, idx, &out)", "ARR_OK")
CALLED_FOR_NO_INPUT = WITH_A_SECOND_FUNCTION.replace("arr_get(arr, 2, idx, &out)", "arr[0] == 5 ? arr_get(arr, 2, idx, &out) : ARR_OK")
ONLY_ITS_ADDRESS = NEVER_CALLED.replace("ARR_OK;", "ARR_OK, (*use)(const int *, size_t, size_t, int *) = arr_get;\n    (void)use;", 1)


@pytest.mark.parametrize(
    "harness, runs_the_replay", [(NEVER_CALLED, False), (CALLED_FOR_NO_INPUT, True), (ONLY_ITS_ADDRESS, True)], ids=["not called", "for no input", "its address"]
)
def test_a_harness_that_never_enters_the_target_verifies_nothing(tmp_path, needs_cbmc, harness, runs_the_replay):
    ctx = _context(tmp_path)
    (ctx.snapshot_dir / SOURCE).write_text(SOURCE_WITH_DEAD_CODE)
    rewrite_protected(ctx, HARNESS, harness.replace("return is_status(1000)", "return never_called(5) != 2"))
    result = run_cbmc(ctx)
    [found] = [item for item in result.diagnostics if item.rule_id == TARGET_NEVER_ENTERED_RULE_ID]
    assert result.outcome is Outcome.INCONCLUSIVE and found.message in result.summary, result.summary
    assert "enters arr_get()" in found.message and "the harness reaches never_called()" in found.message and "); correct never_called()" in found.message
    assert "; no execution enters arr_get(); " in _scope(result) and result.details[APPROVED_FILE_PROBLEMS] == []
    assert ("coverage" in result.details["argv"]) == runs_the_replay


@pytest.mark.parametrize("harness", [NEVER_CALLED, CALLED_FOR_NO_INPUT], ids=["not called", "for no input"])
def test_a_harness_that_enters_no_editable_code_is_a_problem_of_the_harness(tmp_path, needs_cbmc, harness):
    ctx = _context(tmp_path)
    (ctx.snapshot_dir / SOURCE).write_text(SOURCE_WITH_DEAD_CODE)
    rewrite_protected(ctx, HARNESS, harness)
    result = run_cbmc(ctx)
    [found] = [item for item in result.diagnostics if item.rule_id == TARGET_NEVER_ENTERED_RULE_ID]
    assert "the harness reaches none); call arr_get() in the harness" in found.message
    assert result.outcome is Outcome.INCONCLUSIVE and result.details[APPROVED_FILE_PROBLEMS] == [found.message]


def test_a_target_that_another_editable_function_calls_is_entered(tmp_path, needs_cbmc):
    ctx = _context(tmp_path)
    source = (ctx.snapshot_dir / SOURCE).read_text() + "int never_called(int x)\n{\n    int out = 0;\n    int rc = arr_get(&x, 1, 0, &out);\n    return rc + (out != x);\n}\n"
    (ctx.snapshot_dir / SOURCE).write_text(source)
    rewrite_protected(ctx, HARNESS, NEVER_CALLED.replace("return is_status(1000)", "return never_called(5) != 0"))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS and result.details["target_entered"] is True, result.summary


def test_a_pass_names_the_harness_lines_whose_assertions_nothing_evaluates(tmp_path, needs_cbmc):
    ctx = _context(tmp_path)
    rewrite_protected(ctx, HARNESS, HARNESS_WITH_DEAD_CHECKS)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["unreached_code"]["files"][HARNESS] == {"functions": [], "lines": [16, 18, 19, 23]}
    statement = _statement(result)
    assert f"{HARNESS} line(s) 16, 18-19, 23;" in statement and UNREACHED_HARNESS_CODE in statement


def test_no_harness_line_is_listed_when_only_code_that_cbmc_adds_is_never_reached(tmp_path, needs_cbmc):
    ctx = _context(tmp_path)
    rewrite_protected(ctx, HARNESS, HARNESS_WITH_LIVE_CHECKS)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["unreached_code"] == {"files": {SOURCE: {"functions": [], "lines": [6]}}}
    assert UNREACHED_HARNESS_CODE not in _statement(result)


def test_a_pass_that_reaches_every_line_says_none_found(tmp_path, needs_cbmc):
    ctx = _context(tmp_path)
    source = ctx.snapshot_dir / SOURCE
    source.write_text(source.read_text().replace("    if (arr == NULL || out == NULL) {\n        return ARR_ERR_NULL;\n    }\n", ""))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["unreached_code"] == {"files": {}}
    assert f"{UNREACHED_CODE_LABEL} harness/h.c: none found (" in _statement(result)


def _with_coverage_action(tmp_path: Path, action: str, **verification) -> StageResult:
    ctx = _context(tmp_path, **verification)
    fake = tmp_path / "fake"
    fake.mkdir()
    for mode in ("verify", "vacuity"):
        (fake / f"{mode}.json").write_text(json.dumps(fixture_messages(f"arr_get_ok.{mode}.json")))
    script = (
        f'{FRONTEND_PASSTHROUGH}{VACUITY_RUN_TEST}for a in "$@"; do [ "$a" = "location" ] && {{ {action}; exit 0; }}; done\n'
        f'if [ -n "$VAC" ]; then cat {fake / "vacuity.json"}; else cat {fake / "verify.json"}; fi'
    )
    _fake_tools(ctx, cbmc=write_executable(fake / "cbmc", script))
    return run_cbmc(ctx)


def _echo(messages: list[dict]) -> str:
    return f"echo '{json.dumps(messages)}'"


def _goal(function: str, line: int, status: str, file: str = SOURCE) -> dict:
    return {"status": status, "sourceLocation": {"file": file, "function": function, "line": str(line)}}


@pytest.mark.parametrize(
    "action,reason",
    [
        (SLOW_RUN, "stopped after 4 s of wall-clock time, the limit of this extra run"),
        (CRASHING_RUN, "killed by SIGSEGV"),
        (_echo([{"goals": [_goal("arr_get", 6, UNSATISFIED_GOAL)]}, SOLVER_ERROR]), "reported errors: SAT checker ran out of memory"),
        (_echo([{"goals": []}]), "reported no location of the editable sources"),
    ],
)
def test_a_coverage_run_without_an_answer_is_not_determined_and_keeps_the_pass(tmp_path, silent_gcc, monkeypatch, action, reason):
    monkeypatch.setattr(cbmc_gate, "UNREACHED_CODE_MIN_TIMEOUT_S", 1.0)
    result = _with_coverage_action(tmp_path, action)
    assert result.outcome is Outcome.PASS, result.summary
    assert reason in result.details["unreached_code"]["not_determined"]
    assert f"{UNREACHED_CODE_LABEL} harness/h.c: not determined (" in _statement(result)
    assert result.details["target_entered"] is None and "; whether an execution enters arr_get() was not determined; " in _scope(result)


ENTERED_TARGET = [_goal("arr_get", 3, SATISFIED_GOAL), _goal("helper", 6, UNSATISFIED_GOAL)]


def test_a_run_that_stops_while_it_prints_the_paths_has_given_the_list(tmp_path, silent_gcc, monkeypatch):
    monkeypatch.setattr(cbmc_gate, "UNREACHED_CODE_MIN_TIMEOUT_S", 1.0)
    monkeypatch.setattr(cbmc_gate, "reason_not_to_replay", lambda ctx: None)
    goals_only = json.dumps([{"goals": ENTERED_TARGET}])[:-1]
    result = _with_coverage_action(tmp_path, f"echo '{goals_only}'; {SLOW_RUN}")
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["unreached_code"] == {"files": {SOURCE: {"functions": ["helper"], "lines": []}}}
    assert set(result.details["argv"]) & {*COVER_MODES} == {*PATH_MODES}


@pytest.mark.parametrize("coverage", [False, True])
def test_an_error_after_the_goals_costs_the_paths_and_not_the_list(tmp_path, silent_gcc, monkeypatch, coverage):
    monkeypatch.setattr(cbmc_gate, "reason_not_to_replay", lambda ctx: None)
    listed = {"goals": ENTERED_TARGET}
    failed = [listed, {"tests": []}, {"messageText": "vector::reserve", "messageType": "ERROR"}]
    with_paths = f'case "$*" in *--show-test-suite*) {_echo(failed)}; exit 6;; esac; {_echo([listed])}'
    result = _with_coverage_action(tmp_path, with_paths, coverage=coverage)
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["unreached_code"] == {"files": {SOURCE: {"functions": ["helper"], "lines": []}}}
    assert {*COVER_MODES} <= set(result.details["argv"]) and (result.details["coverage"] is not None) == coverage


STUCK_IN_THE_SOLVER = [{"messageText": "Solving with MiniSAT 2.2.1 with simplifier", "messageType": "STATUS-MESSAGE"}]
STUCK_ELSEWHERE = [{"messageText": "Building error trace", "messageType": "STATUS-MESSAGE"}]


@pytest.mark.parametrize(
    ("messages", "coverage", "modes"),
    [
        (STUCK_IN_THE_SOLVER, False, {*PATH_MODES}), (STUCK_IN_THE_SOLVER, True, {*COVER_MODES}), (STUCK_ELSEWHERE, False, {*COVER_MODES}),
    ],
    ids=["same formula", "the full limit was asked for", "the paths took the time"],
)
def test_a_covering_run_that_the_solver_stopped_is_repeated_only_with_more_time(tmp_path, silent_gcc, monkeypatch, messages, coverage, modes):
    monkeypatch.setattr(cbmc_gate, "UNREACHED_CODE_MIN_TIMEOUT_S", 1.0)
    monkeypatch.setattr(cbmc_gate, "reason_not_to_replay", lambda ctx: None)
    result = _with_coverage_action(tmp_path, f"echo '{json.dumps(messages)[:-1]}'; {SLOW_RUN}", coverage=coverage, timeout_s=2)
    assert modes == set(result.details["argv"]) & {*COVER_MODES}
    assert " after " in result.details["unreached_code"]["not_determined"]


@pytest.mark.parametrize(
    "coverage, verify_took_s, earlier, allowed_s",
    [(True, 1.0, (), 40.0), (False, 1.0, (), 3.0), (False, 25.0, (), 25.0), (False, 60.0, (), 40.0), (False, 12.0, ("stuck",), 40.0)],
    ids=["asked-for", "short-verify-run", "long-verify-run", "at-most-the-verify-limit", "answered-by-the-second-solver"],
)
def test_the_time_limit_of_the_coverage_run(tmp_path, coverage, verify_took_s, earlier, allowed_s):
    gate = CbmcGate.start(_context(tmp_path, coverage=coverage, timeout_s=40))
    verify_run = SimpleNamespace(proc=SimpleNamespace(duration_s=100.0, cpu_s=verify_took_s, earlier=earlier))
    assert cbmc_gate._coverage_limits(gate, verify_run) == replace(gate.limits, timeout_s=allowed_s)


def test_a_coverage_run_that_was_asked_for_names_the_verify_limit_when_it_stops(tmp_path, silent_gcc):
    result = _with_coverage_action(tmp_path, SLOW_RUN, coverage=True, timeout_s=2)
    assert result.outcome is Outcome.PASS, result.summary
    assert "timed out after 8 s of wall-clock time (verification.timeout_s=2" in result.details["unreached_code"]["not_determined"]


def test_a_result_that_is_no_pass_has_no_coverage_run(tmp_path, needs_cbmc):
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_contradictory_harness", function="arr_get")
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.INCONCLUSIVE, result.summary
    assert "coverage" not in result.details["argv"] and result.details["unreached_code"] is None
    assert not any(text.startswith(UNREACHED_CODE_LABEL) for text in result.details["assumptions"])


def test_functions_renamed_by_the_linker_are_judged_per_file():
    goals = [
        _goal("step", 1, SATISFIED_GOAL, "src/a.c"),
        _goal("step$link1", 7, UNSATISFIED_GOAL, "src/b.c"),
        _goal("run$link2", 9, SATISFIED_GOAL, "src/b.c"),
        _goal("run$link2", 10, UNSATISFIED_GOAL, "src/b.c"),
        _goal("main", 3, UNSATISFIED_GOAL, "harness/h.c"),
    ]
    assert unreached_code(goals, ["src/a.c", "src/b.c"]) == {"src/b.c": {"functions": ["step"], "lines": [10]}}


def test_goals_are_read_in_the_order_of_their_numbers():
    numbered = [(12, 7, SATISFIED_GOAL), (3, 5, UNSATISFIED_GOAL), (2, 5, SATISFIED_GOAL), (10, 6, UNSATISFIED_GOAL), (11, 6, SATISFIED_GOAL)]
    goals = [_goal("main", line, status) | {"goal": f"main.coverage.{number}"} for number, line, status in numbered]
    assert unreached_code(goals, [SOURCE]) == {SOURCE: {"functions": [], "lines": [6]}}


def test_a_long_list_of_lines_is_cut(tmp_path):
    lines = list(range(1, 4 * MAX_LISTED_PLACES, 2))
    unreached = {"files": {SOURCE: {"functions": [], "lines": lines}}}
    (statement,) = [
        text
        for text in scope_assumptions(_context(tmp_path), version=None, unreached_code=unreached)
        if text.startswith(UNREACHED_CODE_LABEL)
    ]
    assert f"{SOURCE} line(s) 1, 3, 5," in statement and f"(+{MAX_LISTED_PLACES} more)" in statement
