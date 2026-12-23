from __future__ import annotations

import dataclasses
import re

import pytest
from wp_support import (
    ADD_C,
    ADD_H,
    GOOD_CONTRACT,
    PROOF_GOALS,
    SMOKE_GOAL,
    fake_framac_installer,
    fake_goal,
    fake_run,
    make_project,
)

from leanc.backends.wp import run_wp
from leanc.foundation.status import Outcome, Status

THREE_PROVERS = ("alt-ergo", "z3", "cvc5")
DEAD_CODE_GOAL = "wp_smoke_dead_code_s3"
ONE_REFUTED_OF_TWO = {SMOKE_GOAL: "timeout", DEAD_CODE_GOAL: "valid"}
UNREFUTED = fake_run({SMOKE_GOAL: "timeout"})
UNREACHABLE_PLACE = "[wp] src/impl.c:6: Warning: Failed smoke-test\n"
RETURN_AFTER_EXHAUSTIVE_SWITCH = """\
    switch (a) {
    case 0:
        return b;
    default:
        return a + b;
    }
    return 0;"""


@pytest.fixture
def fake_framac(tmp_path, monkeypatch):
    return fake_framac_installer(tmp_path, monkeypatch)


def _with_smoke_line(run, passed: int, total: int):
    head, _ = run.console.split("  Smoke Tests:")
    return dataclasses.replace(run, console=f"{head}  Smoke Tests:     {passed} / {total}\n")


def _with_unreachable_code(run, *, proved: int = 0):
    counts = re.compile(r"(\d+) / (\d+)$", re.MULTILINE)
    console = counts.sub(lambda m: f"{int(m[1]) + proved} / {int(m[2]) + 1}", run.console, count=1)
    return dataclasses.replace(run, console=UNREACHABLE_PLACE + console)


def _without_goal(run, name: str):
    return dataclasses.replace(run, goals=[goal for goal in run.goals if not goal["goal"].endswith(name)])


def _verdict_of(fake_framac, run, *, provers=THREE_PROVERS, **kwargs):
    return run_wp(fake_framac(run.goals, run.console, provers=provers, **kwargs))


@pytest.mark.parametrize("refuting_provers", [1, 2, 3])
def test_the_console_counts_a_refuted_smoke_test_once_per_prover_that_refuted_it(fake_framac, refuting_provers):
    run = _with_smoke_line(fake_run(ONE_REFUTED_OF_TWO), 1, 1 + refuting_provers)
    res = _verdict_of(fake_framac, run)
    assert res.outcome is Outcome.INCONCLUSIVE and res.status is Status.UNKNOWN, res.summary
    assert "1 smoke test(s) failed" in res.summary and [f.kind for f in res.failures] == ["vacuity"]


@pytest.mark.parametrize("console", [(1, 1), (1, 5), (0, 2), (2, 3)])
def test_a_count_that_no_set_of_refuting_provers_explains_is_error(fake_framac, console):
    res = _verdict_of(fake_framac, _with_smoke_line(fake_run(ONE_REFUTED_OF_TWO), *console))
    assert res.outcome is Outcome.ERROR and "inconsistent WP output: smoke tests" in res.summary


@pytest.mark.parametrize("console", [(2, 3), (1, 2), (1, 1)])
def test_without_a_refuted_smoke_test_the_counts_are_equal_or_the_gate_is_error(fake_framac, console):
    unrefuted = fake_run({SMOKE_GOAL: "timeout", DEAD_CODE_GOAL: "timeout"})
    res = _verdict_of(fake_framac, _with_smoke_line(unrefuted, *console))
    assert res.outcome is Outcome.ERROR and "inconsistent WP output: smoke tests" in res.summary


@pytest.mark.parametrize("smoke_line", ["", "  Smoke Tests:     1 passed of 1\n"])
def test_a_console_without_a_readable_count_of_the_smoke_tests_is_error(fake_framac, smoke_line):
    head, _ = UNREFUTED.console.split("  Smoke Tests:")
    unreadable = dataclasses.replace(UNREFUTED, console=head + smoke_line)
    for proof, repeated in ((unreadable, UNREFUTED), (UNREFUTED, unreadable)):
        res = _verdict_of(fake_framac, proof, cpu_limited_runs=[repeated])
        assert res.outcome is Outcome.ERROR and "inconsistent WP output: smoke tests" in res.summary, res.summary


def test_a_cpu_limited_run_lists_one_prover_so_it_counts_a_refuted_smoke_test_once(fake_framac):
    proof = fake_run({SMOKE_GOAL: "timeout"})
    repeated = fake_run({SMOKE_GOAL: "valid"})
    once = _verdict_of(fake_framac, proof, cpu_limited_runs=[repeated])
    assert once.outcome is Outcome.INCONCLUSIVE and [f.kind for f in once.failures] == ["vacuity"]
    twice = _verdict_of(fake_framac, proof, cpu_limited_runs=[_with_smoke_line(repeated, 0, 2)])
    assert twice.outcome is Outcome.ERROR and "inconsistent WP output: smoke tests" in twice.summary


def test_a_refuted_goal_beside_a_smoke_test_that_two_provers_refute_is_a_counterexample(fake_framac):
    goals = [fake_goal("ensures", passed=False, verdict="invalid"), *PROOF_GOALS[1:]]
    run = _with_smoke_line(fake_run(ONE_REFUTED_OF_TWO, proof_goals=goals), 1, 3)
    res = _verdict_of(fake_framac, run)
    assert res.outcome is Outcome.FAIL and res.status is Status.COUNTEREXAMPLE_FOUND, res.summary


def test_a_contradictory_contract_with_two_provers_listed_is_the_vacuity_result(tmp_path, needs_framac):
    vacuous = "/*@ requires a > 0 && a < 0;\n    assigns \\nothing;\n    ensures \\result == a + b; */"
    ctx = make_project(tmp_path, header=ADD_H.format(contract=vacuous), src=ADD_C, wp={"provers": ["alt-ergo", "z3"]})
    res = run_wp(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE and res.status is Status.UNKNOWN, res.summary
    assert [f.kind for f in res.failures] == ["vacuity"] and "inconsistent precondition" in res.failures[0].description
    assert res.details["smoke_tests"] == {"passed": 0, "total": 1} and res.details["console"]["smoke"] == [0, 2]


def test_unreachable_code_is_a_vacuity_result(fake_framac):
    res = _verdict_of(fake_framac, _with_unreachable_code(UNREFUTED))
    assert res.outcome is Outcome.INCONCLUSIVE and res.status is Status.UNKNOWN, res.summary
    assert "1 smoke test(s) failed" in res.summary and "dead code" in res.summary
    (failure,) = res.failures
    assert failure.kind == "vacuity" and (failure.location.file, failure.location.line) == ("src/impl.c", 6)
    assert failure.raw_ref == res.details["raw"]["wp_log"]
    assert res.details["smoke_tests"] == {"passed": 1, "total": 2}


def test_a_proof_without_a_smoke_test_is_no_pass(fake_framac):
    res = _verdict_of(fake_framac, fake_run({}))
    assert res.outcome is Outcome.INCONCLUSIVE and "WP ran no smoke test" in res.summary, res.summary


def test_unreachable_code_alone_is_a_failed_smoke_test(fake_framac):
    res = _verdict_of(fake_framac, _with_unreachable_code(fake_run({})))
    assert "1 smoke test(s) failed" in res.summary and "WP ran no smoke test" not in res.summary, res.summary


def test_unreachable_code_beside_refuted_smoke_tests_is_counted_exactly(fake_framac):
    run = _with_unreachable_code(_with_smoke_line(fake_run(ONE_REFUTED_OF_TWO), 1, 3))
    run = dataclasses.replace(run, console=run.console.replace(" goals scheduled\n", f" goals scheduled\n{UNREACHABLE_PLACE}"))
    res = _verdict_of(fake_framac, run)
    assert res.outcome is Outcome.INCONCLUSIVE and "2 smoke test(s) failed" in res.summary, res.summary
    assert len(res.failures) == 2


def test_two_unreachable_statements_on_one_line_are_two_failures(fake_framac):
    run = _with_unreachable_code(_with_unreachable_code(UNREFUTED))
    res = _verdict_of(fake_framac, run)
    assert res.outcome is Outcome.INCONCLUSIVE and "2 smoke test(s) failed" in res.summary, res.summary
    assert len({failure.id for failure in res.failures}) == len(res.failures) == 2


@pytest.mark.parametrize(
    "run",
    [
        _without_goal(_with_unreachable_code(UNREFUTED), "ensures"),
        _without_goal(_with_unreachable_code(fake_run(ONE_REFUTED_OF_TWO)), "ensures"),
        _without_goal(fake_run(ONE_REFUTED_OF_TWO), "ensures"),
        _with_unreachable_code(UNREFUTED, proved=1),
        dataclasses.replace(UNREFUTED, goals=[fake_goal("ensures", passed=False, verdict="timeout"), *UNREFUTED.goals[1:]]),
        dataclasses.replace(UNREFUTED, console=UNREACHABLE_PLACE + UNREFUTED.console),
        dataclasses.replace(UNREFUTED, console=_with_unreachable_code(UNREFUTED).console.replace(" scheduled", "")),
        dataclasses.replace(UNREFUTED, console=_with_unreachable_code(UNREFUTED).console.replace("Failed smoke-test", "x")),
    ],
    ids=[
        "a goal is lost beside unreachable code",
        "a goal is lost beside refuted and unreachable code",
        "a goal is lost beside a refuted smoke test",
        "the unreachable statement is counted as proved",
        "a goal the report leaves open is counted as proved",
        "the unreachable statement is not in the total",
        "nothing tells when the smoke test failed",
        "a goal nothing explains",
    ],
)
def test_a_goal_count_that_unreachable_code_does_not_explain_is_error(fake_framac, run):
    res = _verdict_of(fake_framac, run)
    assert res.outcome is Outcome.ERROR and "inconsistent WP output" in res.summary, res.summary


def test_a_smoke_test_refuted_by_a_prover_does_not_explain_a_lost_goal(fake_framac):
    run = _without_goal(fake_run(ONE_REFUTED_OF_TWO), "ensures")
    run = dataclasses.replace(run, console=run.console.replace(" goals scheduled\n", f" goals scheduled\n{UNREACHABLE_PLACE}"))
    assert _verdict_of(fake_framac, run).outcome is Outcome.ERROR


def test_unreachable_code_that_only_a_cpu_limited_run_reports_is_error(fake_framac):
    repeated = _with_unreachable_code(fake_run({SMOKE_GOAL: "unknown"}))
    res = _verdict_of(fake_framac, UNREFUTED, cpu_limited_runs=[repeated])
    assert res.outcome is Outcome.ERROR and "covers other goals" in res.summary


def test_code_after_an_exhaustive_switch_is_reported_as_dead_code(tmp_path, needs_framac):
    src = ADD_C.replace("    return a + b;", RETURN_AFTER_EXHAUSTIVE_SWITCH)
    res = run_wp(make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=src))
    assert res.outcome is Outcome.INCONCLUSIVE and res.status is Status.UNKNOWN, res.summary
    (failure,) = res.failures
    assert failure.kind == "vacuity" and "never reaches this statement: `return 0;`" in failure.description


def test_two_provers_refute_smoke_tests_on_one_line_beside_unreachable_code(tmp_path, needs_framac):
    contract = """/*@ requires a > 0 && a < 0;
    assigns \\nothing;
    behavior high: assumes a > 9; ensures \\result == a + b;
    behavior low: assumes a < 9; ensures \\result == a + b; */"""
    src = ADD_C.replace("    return a + b;", RETURN_AFTER_EXHAUSTIVE_SWITCH)
    ctx = make_project(tmp_path, header=ADD_H.format(contract=contract), src=src, wp={"provers": ["alt-ergo", "z3"]})
    res = run_wp(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE and res.status is Status.UNKNOWN, res.summary
    refuted = {goal["goal"] for goal in res.details["goals"] if goal["smoke"] and not goal["passed"]}
    assert len(refuted) >= 3 and [f.kind for f in res.failures] == ["vacuity"] * (len(refuted) + 1)
