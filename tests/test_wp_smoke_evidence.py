from __future__ import annotations

import os
from pathlib import Path

import pytest
from wp_support import (
    ADD_C,
    ADD_H,
    GOOD_CONTRACT,
    PASS_CONSOLE,
    PASSING,
    PROOF_GOALS,
    SMOKE_GOAL,
    fake_framac_installer,
    fake_goal,
    fake_run,
    make_project,
)

from leanc.backends.wp import argv as wp_argv
from leanc.backends.wp import build_wp_argv, run_wp
from leanc.backends.wp.argv import (
    MAX_PROVER_PROCESSES,
    SMOKE_TEST_TIMEOUT_FLAG,
    SMOKE_TEST_TIMEOUT_S,
    STEP_LIMIT_FLAG,
    STEP_RUN_WALL_LIMIT_S,
    StepLimitedSmokeTests,
    prover_parallelism,
)
from leanc.backends.wp.smoke_budgets import STEP_BUDGETS, step_budget, step_run_provers, uncalibrated_problem
from leanc.foundation.status import Outcome
from leanc.toolchain.framac import FramaC

VERDICTS_OF_A_PROVER_THAT_DECIDED_OR_USED_ITS_STEPS = ("stepout", "unknown", "invalid")
VERDICTS_OF_A_PROVER_THAT_DID_NOT_RUN = ("failed", "none", "computing", "a verdict of a later Frama-C")
DEAD_CODE_GOAL = "wp_smoke_dead_code_s3"
TWO_PROVERS = ("alt-ergo", "z3")
SLOW_MACHINE_TIMEOUT_SCALE = 4.0
FAKE_FRAMA_C = FramaC(frama_c="frama-c", real="frama-c", bin_dir="/x/bin", prefix="/x", why3=None)

HOLES = 7
HOLES_LEFT_FOR_THE_LAST_VALUE = 4
STARVED_PROOF_RUNS = {"alt-ergo": (6, 1_000), "cvc5": (6, 20_000), "z3": (HOLES, 200_000)}


@pytest.fixture
def fake_framac(tmp_path, monkeypatch):
    return fake_framac_installer(tmp_path, monkeypatch)


def _verify(fake_framac, *step_runs, smoke=("timeout",), provers=("alt-ergo",)):
    proof = fake_run(dict(zip((SMOKE_GOAL, DEAD_CODE_GOAL), smoke)))
    return run_wp(fake_framac(proof.goals, proof.console, step_runs=list(step_runs), provers=provers))


@pytest.mark.parametrize("verdict", ["timeout", *VERDICTS_OF_A_PROVER_THAT_DECIDED_OR_USED_ITS_STEPS])
def test_the_smoke_tests_of_the_proof_run_keep_their_meaning(fake_framac, verdict):
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "stepout"}), smoke=(verdict,))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("verdict", VERDICTS_OF_A_PROVER_THAT_DID_NOT_RUN)
def test_a_smoke_test_whose_prover_failed_is_no_evidence(fake_framac, verdict):
    for proof, step_run in ((verdict, "stepout"), ("timeout", verdict)):
        res = _verify(fake_framac, fake_run({SMOKE_GOAL: step_run}), smoke=(proof,))
        assert res.outcome is Outcome.ERROR
        assert "prover failure on 1 goal(s)" in res.summary and "wp.memory_mb" in res.summary


def test_a_proved_contradiction_stays_a_vacuity_result(fake_framac):
    res = _verify(fake_framac, smoke=("valid",))
    assert res.outcome is Outcome.INCONCLUSIVE and [f.kind for f in res.failures] == ["vacuity"]


def test_a_smoke_test_reported_as_not_passed_without_a_contradiction_is_error(fake_framac):
    goals = [*PROOF_GOALS, fake_goal(SMOKE_GOAL, smoke=True, verdict="timeout", passed=False)]
    res = run_wp(fake_framac(goals, fake_run({SMOKE_GOAL: "valid"}).console))
    assert res.outcome is Outcome.ERROR and "prover failure" in res.summary


@pytest.mark.parametrize("verdict", VERDICTS_OF_A_PROVER_THAT_DECIDED_OR_USED_ITS_STEPS)
def test_a_pass_needs_every_prover_to_decide_or_to_use_its_step_budget(fake_framac, verdict):
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: verdict}), fake_run({SMOKE_GOAL: "stepout"}), provers=TWO_PROVERS)
    assert res.outcome is Outcome.PASS, res.summary
    smoke = res.details["smoke_tests"]
    assert (smoke["passed"], smoke["total"]) == (1, 1)
    assert [(run["prover"], run["steps"]) for run in smoke["step_runs"]] == [(p, step_budget(p).steps) for p in TWO_PROVERS]
    assert all(f"{prover} {step_budget(prover).steps} steps" in " ".join(res.details["assumptions"]) for prover in TWO_PROVERS)


@pytest.mark.parametrize("starved_run", [0, 1])
def test_a_step_run_that_reached_its_wall_limit_is_a_timeout_and_never_a_pass(fake_framac, starved_run):
    runs = [fake_run({SMOKE_GOAL: "stepout", DEAD_CODE_GOAL: "unknown"}) for _ in TWO_PROVERS]
    runs[starved_run] = fake_run({SMOKE_GOAL: "timeout", DEAD_CODE_GOAL: "unknown"})
    res = _verify(fake_framac, *runs, smoke=("timeout", "timeout"), provers=TWO_PROVERS)
    assert res.outcome is Outcome.TIMEOUT
    assert f"{TWO_PROVERS[starved_run]} did not use its step budget" in res.summary
    assert "on 1 smoke test(s)" in res.summary and "--timeout-scale" in res.summary


@pytest.mark.parametrize("refuting_run", [0, 1])
def test_a_contradiction_that_only_a_step_run_finds_is_the_vacuity_result(fake_framac, refuting_run):
    runs = [fake_run({SMOKE_GOAL: "stepout", DEAD_CODE_GOAL: "unknown"}) for _ in TWO_PROVERS]
    runs[refuting_run] = fake_run({SMOKE_GOAL: "valid", DEAD_CODE_GOAL: "unknown"})
    res = _verify(fake_framac, *runs, smoke=("timeout", "timeout"), provers=TWO_PROVERS)
    assert res.outcome is Outcome.INCONCLUSIVE and "1 smoke test(s) failed" in res.summary
    assert [f.kind for f in res.failures] == ["vacuity"] and "inconsistent precondition" in res.failures[0].description
    assert res.failures[0].raw_ref.endswith(f"wp-smoke-{refuting_run}-report.json")
    assert (res.details["smoke_tests"]["passed"], res.details["smoke_tests"]["total"]) == (1, 2)


def test_a_starved_second_prover_does_not_hide_a_contradiction(fake_framac):
    runs = [fake_run({SMOKE_GOAL: "valid"}), fake_run({SMOKE_GOAL: "timeout"})]
    res = _verify(fake_framac, *runs, provers=TWO_PROVERS)
    assert res.outcome is Outcome.INCONCLUSIVE and [f.kind for f in res.failures] == ["vacuity"]


def test_a_failure_of_a_goal_the_step_run_does_not_judge_changes_nothing(fake_framac):
    goals = [*PROOF_GOALS[:-1], fake_goal("assert_rte_signed_overflow", passed=False, verdict="failed")]
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "stepout"}, proof_goals=goals))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize(
    "step_run",
    [
        fake_run({SMOKE_GOAL: "stepout"}, proof_goals=PROOF_GOALS[:-1]),
        fake_run({SMOKE_GOAL: "stepout"}, proof_goals=[*PROOF_GOALS, fake_goal("ensures_2")]),
        fake_run({}),
        fake_run({DEAD_CODE_GOAL: "stepout"}),
        fake_run({SMOKE_GOAL: "stepout", DEAD_CODE_GOAL: "stepout"}),
    ],
    ids=["goal missing", "goal added", "smoke test missing", "smoke test replaced", "smoke test added"],
)
def test_a_step_run_that_covers_other_goals_is_error(fake_framac, step_run):
    res = _verify(fake_framac, step_run)
    assert res.outcome is Outcome.ERROR and "covers other goals" in res.summary


@pytest.mark.parametrize("outcome", [{"unit_text": '# 0 "{unit}"\nint other;\n'}, {"kept": False}])
def test_a_step_run_over_another_text_is_error(fake_framac, outcome):
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "stepout"}, **outcome))
    assert res.outcome is Outcome.ERROR and "read another text" in res.summary


@pytest.mark.parametrize(
    ("outcome", "expected"),
    [({"timed_out": True}, Outcome.TIMEOUT), ({"exit_code": 1}, Outcome.ERROR), ({"truncated": True}, Outcome.ERROR)],
)
def test_a_step_run_that_did_not_complete_is_no_pass(fake_framac, outcome, expected):
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "stepout"}, **outcome))
    assert res.outcome is expected


def test_the_step_runs_follow_only_a_proof_that_would_pass(fake_framac):
    goals = [fake_goal("ensures", passed=False, verdict="timeout"), *PROOF_GOALS[1:]]
    proof = fake_run({SMOKE_GOAL: "timeout"}, proof_goals=goals)
    res = run_wp(fake_framac(proof.goals, proof.console, provers=("alt-ergo", "colibri2")))
    assert res.outcome is Outcome.INCONCLUSIVE and "not proved" in res.summary
    assert not any(STEP_LIMIT_FLAG in i.argv for i in res.invocations)


@pytest.mark.parametrize("prover", STEP_BUDGETS)
def test_a_prover_version_without_a_measured_budget_is_refused(prover):
    measured = STEP_BUDGETS[prover].version
    assert uncalibrated_problem(prover, [measured]) is None
    for versions in ([], [None], ["another version"], [measured, "another version"]):
        problem = uncalibrated_problem(prover, versions)
        assert problem is not None and measured in problem


@pytest.mark.parametrize(
    ("listed", "repeated"),
    [
        (["alt-ergo"], ["alt-ergo", "cvc5"]),
        (["Alt-Ergo:2.6"], ["Alt-Ergo:2.6", "cvc5"]),
        (["alt-ergo", "z3"], ["alt-ergo", "z3"]),
        (["cvc5:1.1.2", "alt-ergo"], ["cvc5:1.1.2", "alt-ergo"]),
        (["z3"], ["z3"]),
    ],
)
def test_alt_ergo_never_repeats_the_smoke_tests_alone(listed, repeated):
    assert step_run_provers(listed) == repeated


def test_a_contradiction_that_only_the_companion_of_alt_ergo_finds_is_the_vacuity_result(fake_framac):
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "stepout"}), fake_run({SMOKE_GOAL: "valid"}))
    assert res.outcome is Outcome.INCONCLUSIVE and [f.kind for f in res.failures] == ["vacuity"]


def test_a_proof_with_a_prover_that_has_no_measured_budget_is_error(fake_framac):
    res = _verify(fake_framac, provers=("alt-ergo", "colibri2"))
    assert res.outcome is Outcome.ERROR and "colibri2" in res.summary and "no measured step budget" in res.summary


def _argv(ctx, tmp_path: Path, step_run: StepLimitedSmokeTests | None) -> list[str]:
    return build_wp_argv(
        ctx, FAKE_FRAMA_C, report_json=tmp_path / "r.json", work_dir=tmp_path / "w", why3_conf=None, step_run=step_run
    )


def _value(argv: list[str], flag: str) -> str:
    assert argv.count(flag) == 1
    return argv[argv.index(flag) + 1]


@pytest.mark.parametrize(("prover_timeout_s", "scale"), [(1, 1.0), (600, 1.0), (10, SLOW_MACHINE_TIMEOUT_SCALE)])
def test_the_step_budget_does_not_depend_on_any_time_setting(tmp_path, prover_timeout_s, scale):
    ctx = make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=ADD_C,
                       wp={"prover_timeout_s": prover_timeout_s, "provers": list(TWO_PROVERS)})
    ctx.options.timeout_scale = scale
    proof = _argv(ctx, tmp_path, None)
    assert _value(proof, "-wp-prover") == "alt-ergo,z3" and STEP_LIMIT_FLAG not in proof
    assert _value(proof, SMOKE_TEST_TIMEOUT_FLAG) == str(SMOKE_TEST_TIMEOUT_S)
    step_run = _argv(ctx, tmp_path, StepLimitedSmokeTests("z3", step_budget("z3").steps))
    assert _value(step_run, STEP_LIMIT_FLAG) == str(STEP_BUDGETS["z3"].steps)
    assert _value(step_run, SMOKE_TEST_TIMEOUT_FLAG) == str(int(STEP_RUN_WALL_LIMIT_S * scale))
    judged_differently = {STEP_LIMIT_FLAG, str(STEP_BUDGETS["z3"].steps), SMOKE_TEST_TIMEOUT_FLAG, "-wp-timeout"}
    assert _value(step_run, "-wp-prover") == "z3"
    assert [a for a in step_run if a.startswith("-") and a not in judged_differently] == [
        a for a in proof if a.startswith("-") and a not in judged_differently
    ]


@pytest.mark.parametrize(("usable", "processes"), [(1, 1), (3, 3), (64, MAX_PROVER_PROCESSES)])
def test_wp_starts_no_more_provers_than_the_cpus_it_may_use(monkeypatch, usable, processes):
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: set(range(usable)))
    monkeypatch.setattr(os, "cpu_count", lambda: 128)
    assert prover_parallelism() == processes


def test_the_number_of_prover_processes_is_recorded(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE))
    argv = res.details["argv"]["wp"]
    assert argv[argv.index("-wp-par") + 1] == str(res.details["prover_processes"]) == str(prover_parallelism())


def _distinct_values_project(tmp_path: Path, prover: str, *, values: int, holes: int, last_below: int | None = None):
    names = [f"g{i}" for i in range(values)]
    ends = [*[holes] * (values - 1), last_below or holes]
    ranges = "\n".join(f"    requires 0 <= {name} < {end};" for name, end in zip(names, ends))
    distinct = "\n".join(f"    requires {a} != {b};" for i, a in enumerate(names) for b in names[:i])
    parameters = ", ".join(f"int {name}" for name in names)
    contract = f"/*@\n{ranges}\n{distinct}\n    assigns \\nothing;\n    ensures \\result == (g0 < g1 ? 1 : 0); */"
    return make_project(
        tmp_path,
        header=f"#ifndef SEATS_H\n#define SEATS_H\n{contract}\nint sits_left({parameters});\n#endif\n",
        src=f'#include "seats.h"\n\nint sits_left({parameters})\n{{\n    return g0 < g1;\n}}\n',
        function="sits_left",
        header_name="seats.h",
        wp={"provers": [prover]},
        name=f"seats-{values}-{holes}",
    )


@pytest.fixture
def starved_proof_run(monkeypatch):
    ordinary = wp_argv._prover_args

    def starve(steps: int) -> None:
        monkeypatch.setattr(wp_argv, "_prover_args", lambda ctx, step_run: [
            *ordinary(ctx, step_run), *([] if step_run else [STEP_LIMIT_FLAG, str(steps)]),
        ])

    return starve


@pytest.mark.parametrize("prover", STARVED_PROOF_RUNS)
def test_a_contradiction_that_a_starved_proof_run_misses_ends_without_a_pass(
    tmp_path, needs_framac, starved_proof_run, prover
):
    holes, steps = STARVED_PROOF_RUNS[prover]
    starved_proof_run(steps)
    res = run_wp(_distinct_values_project(tmp_path, prover, values=holes + 1, holes=holes))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert [f.kind for f in res.failures] == ["vacuity"] and "wp-smoke-0-report" in res.failures[0].raw_ref
    satisfiable = run_wp(_distinct_values_project(tmp_path, prover, values=holes, holes=holes))
    assert satisfiable.outcome is Outcome.PASS, satisfiable.summary


def test_a_contradiction_beyond_the_budget_of_alt_ergo_alone_is_found_by_cvc5(tmp_path, needs_framac, starved_proof_run):
    starved_proof_run(STARVED_PROOF_RUNS["alt-ergo"][1])
    ctx = _distinct_values_project(
        tmp_path, "alt-ergo", values=HOLES + 1, holes=HOLES, last_below=HOLES_LEFT_FOR_THE_LAST_VALUE
    )
    res = run_wp(ctx)
    assert res.outcome is Outcome.INCONCLUSIVE and [f.kind for f in res.failures] == ["vacuity"], res.summary
    alt_ergo, cvc5 = res.details["smoke_tests"]["step_runs"]
    assert [goal["verdict"] for run in (alt_ergo, cvc5) for goal in run["goals"]] == ["stepout", "valid"]
