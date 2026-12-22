from __future__ import annotations

import dataclasses

import pytest
from wp_support import (
    ADD_C,
    ADD_H,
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


@pytest.fixture
def fake_framac(tmp_path, monkeypatch):
    return fake_framac_installer(tmp_path, monkeypatch)


def _with_smoke_line(run, passed: int, total: int):
    head, _ = run.console.split("  Smoke Tests:")
    return dataclasses.replace(run, console=f"{head}  Smoke Tests:     {passed} / {total}\n")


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


def test_a_step_run_lists_one_prover_so_it_counts_a_refuted_smoke_test_once(fake_framac):
    proof = fake_run({SMOKE_GOAL: "timeout"})
    step_run = fake_run({SMOKE_GOAL: "valid"})
    once = _verdict_of(fake_framac, proof, step_runs=[step_run])
    assert once.outcome is Outcome.INCONCLUSIVE and [f.kind for f in once.failures] == ["vacuity"]
    twice = _verdict_of(fake_framac, proof, step_runs=[_with_smoke_line(step_run, 0, 2)])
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
