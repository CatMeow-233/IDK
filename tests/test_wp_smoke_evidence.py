from __future__ import annotations

import os
import resource
import subprocess
from pathlib import Path

import pytest
from wp_support import (
    ADD_C,
    ADD_H,
    DEAD_CODE_GOAL,
    GOOD_CONTRACT,
    PASS_CONSOLE,
    PASSING,
    PROOF_GOALS,
    SMOKE_GOAL,
    fake_framac,
    fake_goal,
    fake_run,
    make_project,
)

from leanc.backends.wp import argv as wp_argv
from leanc.backends.wp import build_wp_argv, run_wp
from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp.argv import (
    ELEVEN_DAYS_S,
    MAX_PROVER_PROCESSES,
    SMOKE_TEST_TIMEOUT_FLAG,
    SMOKE_TEST_TIMEOUT_S,
    prover_parallelism,
)
from leanc.backends.wp.cpu_limited_provers import SMOKE_TEST_CPU_LIMIT_S, cpu_limited_why3_config
from leanc.backends.wp.installation import why3_config_provers
from leanc.foundation.status import Outcome
from leanc.specs.model import WPConfig
from leanc.toolchain.context import BackendContext
from leanc.toolchain.framac import FramaC

VERDICTS_WITHOUT_A_CONTRADICTION = ("timeout", "unknown", "stepout", "invalid")
VERDICTS_OF_A_PROVER_THAT_DID_NOT_RUN = ("failed", "none", "computing", "a verdict of a later Frama-C")
REMEDY_FOR_A_FAILED_PROVER = "simplify the contract or drop the prover from wp.provers"
TWO_PROVERS = ("alt-ergo", "z3")
FAKE_FRAMA_C = FramaC(frama_c="frama-c", real="frama-c", bin_dir="/x/bin", prefix="/x", why3=None)
OTHER_TEXT = '# 0 "{unit}"\nint other;\n'

STEP_LIMIT_FLAG = "-wp-steps"
STARVED_PROOF_RUNS = {"alt-ergo": (6, 1_000), "cvc5": (6, 20_000), "z3": (7, 200_000)}
LOOP_STEPS_BEYOND_THE_CPU_LIMIT = 30_000_000
Z3_NEEDS_44_MILLION_STEPS = {"values": 9, "holes": 8, "ordered": 3}


def _verify(fake_framac, *cpu_limited_runs, smoke=("timeout",), provers=("alt-ergo",)):
    proof = fake_run(dict(zip((SMOKE_GOAL, DEAD_CODE_GOAL), smoke)))
    return run_wp(fake_framac(proof.goals, proof.console, cpu_limited_runs=list(cpu_limited_runs), provers=provers))


@pytest.mark.parametrize("verdict", VERDICTS_WITHOUT_A_CONTRADICTION)
def test_a_pass_needs_every_prover_to_repeat_the_smoke_tests(fake_framac, verdict):
    repeated = [fake_run({SMOKE_GOAL: verdict}), fake_run({SMOKE_GOAL: "unknown"})]
    res = _verify(fake_framac, *repeated, smoke=(verdict,), provers=TWO_PROVERS)
    assert res.outcome is Outcome.PASS, res.summary
    smoke = res.details["smoke_tests"]
    assert (smoke["passed"], smoke["total"]) == (1, 1)
    assert [(run["prover"], run["cpu_limit_s"]) for run in smoke["cpu_limited_runs"]] == [
        (prover, SMOKE_TEST_CPU_LIMIT_S) for prover in TWO_PROVERS
    ]
    assert [[goal["verdict"] for goal in run["goals"]] for run in smoke["cpu_limited_runs"]] == [[verdict], ["unknown"]]
    assert f"repeated every smoke test with {SMOKE_TEST_CPU_LIMIT_S} s of CPU time" in " ".join(res.details["assumptions"])


@pytest.mark.parametrize("verdict", VERDICTS_OF_A_PROVER_THAT_DID_NOT_RUN)
def test_a_smoke_test_whose_prover_failed_is_no_evidence(fake_framac, verdict):
    for proof, first, second in ((verdict, "unknown", "unknown"), ("timeout", verdict, "unknown"),
                                 ("timeout", "unknown", verdict)):
        repeated = [fake_run({SMOKE_GOAL: first}), fake_run({SMOKE_GOAL: second})]
        res = _verify(fake_framac, *repeated, smoke=(proof,), provers=TWO_PROVERS)
        assert res.outcome is Outcome.ERROR
        assert "prover failure on 1 goal(s)" in res.summary and REMEDY_FOR_A_FAILED_PROVER in res.summary
        assert "(1000 MB per prover: half of wp.memory_mb=4096, at most 1000)" in res.summary
        assert ("repeated each smoke test" in res.summary) is (proof == "timeout")
        assert ("take z3 out of wp.provers" in res.summary) is ((proof, first) != ("timeout", verdict))


@pytest.mark.parametrize(("verdict", "passed", "same_counts_as"), [("timeout", False, "valid"), ("valid", True, "timeout")])
def test_a_smoke_test_whose_verdict_and_result_disagree_is_error(fake_framac, verdict, passed, same_counts_as):
    goals = [*PROOF_GOALS, fake_goal(SMOKE_GOAL, smoke=True, verdict=verdict, passed=passed)]
    res = run_wp(fake_framac(goals, fake_run({SMOKE_GOAL: same_counts_as}).console))
    assert res.outcome is Outcome.ERROR and "prover failure" in res.summary
    assert res.details["smoke_tests"] == {"passed": 0, "total": 1}


@pytest.mark.parametrize("refuting_run", [0, 1])
def test_a_contradiction_that_only_a_repeated_smoke_test_finds_is_the_vacuity_result(fake_framac, refuting_run):
    runs = [fake_run({SMOKE_GOAL: "unknown", DEAD_CODE_GOAL: "unknown"}) for _ in TWO_PROVERS]
    runs[refuting_run] = fake_run({SMOKE_GOAL: "valid", DEAD_CODE_GOAL: "unknown"})
    res = _verify(fake_framac, *runs, smoke=("timeout", "timeout"), provers=TWO_PROVERS)
    assert res.outcome is Outcome.INCONCLUSIVE and "1 smoke test(s) failed" in res.summary
    assert ([f.kind for f in res.failures], [d.rule_id for d in res.diagnostics]) == (["vacuity"], ["smoke-test"])
    assert "inconsistent precondition" in res.failures[0].description
    assert res.failures[0].raw_ref.endswith(f"wp-smoke-{refuting_run}-report.json")
    smoke = res.details["smoke_tests"]
    assert (smoke["passed"], smoke["total"], len(smoke["cpu_limited_runs"])) == (1, 2, refuting_run + 1)


def test_a_failure_of_a_goal_the_repeated_run_does_not_judge_changes_nothing(fake_framac):
    goals = [*PROOF_GOALS[:-1], fake_goal("assert_rte_signed_overflow", passed=False, verdict="failed")]
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "unknown"}, proof_goals=goals))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize(
    "repeated",
    [
        fake_run({SMOKE_GOAL: "unknown"}, proof_goals=PROOF_GOALS[:-1]),
        fake_run({SMOKE_GOAL: "unknown"}, proof_goals=[*PROOF_GOALS, fake_goal("ensures_2")]),
        fake_run({}),
        fake_run({DEAD_CODE_GOAL: "unknown"}),
        fake_run({SMOKE_GOAL: "unknown", DEAD_CODE_GOAL: "unknown"}),
        fake_run({}, proof_goals=[*PROOF_GOALS, fake_goal(SMOKE_GOAL)]),
        fake_run({SMOKE_GOAL: "unknown"}, proof_goals=[*PROOF_GOALS, PROOF_GOALS[0]]),
    ],
    ids=["goal missing", "goal added", "smoke test missing", "smoke test replaced", "smoke test added",
         "smoke test reported as a proof goal", "goal reported twice"],
)
def test_a_repeated_run_that_covers_other_goals_is_error(fake_framac, repeated):
    res = _verify(fake_framac, repeated)
    assert res.outcome is Outcome.ERROR and "covers other goals" in res.summary


@pytest.mark.parametrize("outcome", [{"unit_text": OTHER_TEXT}, {"pass_text": OTHER_TEXT}, {"kept": False}])
def test_a_repeated_run_over_another_text_is_error(fake_framac, outcome):
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "unknown"}, **outcome))
    assert res.outcome is Outcome.ERROR and "read another text" in res.summary
    assert [found.rule_id for found in res.diagnostics] == ["smoke-run-of-another-text"]


@pytest.mark.parametrize(
    ("outcome", "expected", "named"),
    [
        ({"timed_out": True}, Outcome.TIMEOUT, "run again or raise wp.timeout_s"),
        ({"exit_code": 1}, Outcome.ERROR, "exit code 1"),
        ({"truncated": True}, Outcome.ERROR, "truncated"),
    ],
)
def test_a_repeated_run_that_did_not_complete_is_no_pass(fake_framac, outcome, expected, named):
    res = _verify(fake_framac, fake_run({SMOKE_GOAL: "unknown"}, **outcome))
    assert res.outcome is expected and named in res.summary


def test_the_smoke_tests_are_repeated_only_after_a_proof_that_would_pass(fake_framac):
    goals = [fake_goal("ensures", passed=False, verdict="timeout"), *PROOF_GOALS[1:]]
    proof = fake_run({SMOKE_GOAL: "timeout"}, proof_goals=goals)
    res = run_wp(fake_framac(proof.goals, proof.console))
    assert res.outcome is Outcome.INCONCLUSIVE and "not proved" in res.summary
    assert [i.tool for i in res.invocations].count("frama-c") == 1


def _recorded_frama_c_calls(monkeypatch) -> list[dict]:
    calls: list[dict] = []
    answer = BackendContext.run

    def run(self, argv, **kwargs):
        if "-wp" in argv:
            calls.append({"argv": argv, **kwargs})
        return answer(self, argv, **kwargs)

    monkeypatch.setattr(BackendContext, "run", run)
    return calls


def test_every_run_reads_the_same_clock_and_has_the_whole_time_allowance(fake_framac, monkeypatch):
    ctx = fake_framac(PASSING, PASS_CONSOLE, provers=TWO_PROVERS)
    calls = _recorded_frama_c_calls(monkeypatch)
    assert run_wp(ctx).outcome is Outcome.PASS
    assert [call["limits"].timeout_s for call in calls] == [ctx.spec.wp.timeout_s] * (1 + len(TWO_PROVERS))
    assert {call["env_extra"]["SOURCE_DATE_EPOCH"] for call in calls} == {str(ctx.build_epoch_s)}


def test_only_the_repeated_smoke_tests_run_cpu_limited_provers(fake_framac, monkeypatch):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    calls = _recorded_frama_c_calls(monkeypatch)
    assert run_wp(ctx).outcome is Outcome.PASS
    proof, repeated = (Path(_value(call["argv"], "-wp-why3-config")) for call in calls)
    assert [entry["path"] for entry in why3_config_provers(proof.read_text())] == ["/fake/bin/alt-ergo"]
    [prover] = why3_config_provers(repeated.read_text())
    assert f'ulimit -S -t {SMOKE_TEST_CPU_LIMIT_S} || exit 1\n/fake/bin/alt-ergo "$@"\n' in Path(prover["path"]).read_text()


def test_provers_whose_cpu_time_cannot_be_limited_are_no_evidence(fake_framac, monkeypatch):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    monkeypatch.setattr(wp_gate, "find_framac", lambda: FAKE_FRAMA_C)
    res = run_wp(ctx)
    assert res.outcome is Outcome.ERROR and "CPU time cannot be limited" in res.summary
    assert not any(i.tool == "frama-c" for i in res.invocations)


def test_a_directory_that_runs_no_program_is_named_instead_of_the_prover(fake_framac, monkeypatch):
    ctx = fake_framac(PASSING, PASS_CONSOLE)
    monkeypatch.setattr(os, "access", lambda path, mode: False)
    res = run_wp(ctx)
    assert res.outcome is Outcome.ERROR and "0-alt-ergo cannot be executed (is the project on a noexec mount?)" in res.summary


def test_the_cpu_time_of_a_smoke_test_is_at_least_twice_its_wall_clock_limit():
    assert SMOKE_TEST_CPU_LIMIT_S >= 2 * SMOKE_TEST_TIMEOUT_S


def test_no_wall_clock_limit_ends_a_repeated_smoke_test_before_the_longest_run_allowed():
    [longest_run_s] = [bound.le for bound in WPConfig.model_fields["timeout_s"].metadata if hasattr(bound, "le")]
    assert ELEVEN_DAYS_S > 10 * longest_run_s


def _run_limited(tmp_path: Path, body: str) -> subprocess.CompletedProcess[str]:
    prover = tmp_path / "the prover's directory" / "prover"
    prover.parent.mkdir()
    prover.write_text(f"#!/bin/sh\n{body}\n")
    prover.chmod(0o755)
    conf = tmp_path / "why3.conf"
    conf.write_text(f'[main]\nmagic = 14\n\n[partial_prover]\nname = "P"\npath = "{prover}"\nversion = "1"\n')
    limited = cpu_limited_why3_config(conf, tmp_path / "provers").read_text()
    [entry] = why3_config_provers(limited)
    assert limited == conf.read_text().replace(str(prover), entry["path"])
    return subprocess.run([entry["path"], "a b", "c"], capture_output=True, text=True, check=False)


def _cpu_seconds_of_children() -> float:
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return usage.ru_utime + usage.ru_stime


def test_a_prover_that_used_its_cpu_time_gives_no_answer(tmp_path):
    before = _cpu_seconds_of_children()
    ran = _run_limited(tmp_path, f"i=0; while [ $i -lt {LOOP_STEPS_BEYOND_THE_CPU_LIMIT} ]; do i=$((i+1)); done")
    assert (ran.returncode, ran.stdout) == (0, "Timeout\nunknown\n")
    assert _cpu_seconds_of_children() - before > SMOKE_TEST_CPU_LIMIT_S - 1


def test_waiting_does_not_use_up_the_cpu_time_of_a_prover(tmp_path):
    ran = _run_limited(tmp_path, f'sleep {SMOKE_TEST_CPU_LIMIT_S + 1}; echo "unsat $# $1"')
    assert (ran.returncode, ran.stdout) == (0, "unsat 2 a b\n")


@pytest.mark.parametrize("crash", ["kill -SEGV $$", "kill -KILL $$", "kill -ABRT $$", "exit 3"])
def test_a_prover_that_crashed_is_not_taken_for_one_that_used_its_cpu_time(tmp_path, crash):
    ran = _run_limited(tmp_path, crash)
    assert ran.returncode != 0 and "unknown" not in ran.stdout and "Timeout" not in ran.stdout


def _argv(ctx, tmp_path: Path, smoke_test_prover: str | None) -> list[str]:
    return build_wp_argv(ctx, FAKE_FRAMA_C, report_json=tmp_path / "r.json", work_dir=tmp_path / "w", why3_conf=tmp_path / "why3.conf", corrections=tmp_path / "c.cmxs",
                         smoke_test_prover=smoke_test_prover)


def _value(argv: list[str], flag: str) -> str:
    assert argv.count(flag) == 1
    return argv[argv.index(flag) + 1]


@pytest.mark.parametrize(("prover_timeout_s", "scale"), [(1, 1.0), (10, 1.0), (600, 1.0), (2, 4.0)])
def test_the_smoke_test_limits_do_not_depend_on_any_time_setting(tmp_path, prover_timeout_s, scale):
    ctx = make_project(tmp_path, header=ADD_H.format(contract=GOOD_CONTRACT), src=ADD_C,
                       wp={"prover_timeout_s": prover_timeout_s, "provers": list(TWO_PROVERS)})
    ctx.options.timeout_scale = scale
    proof, repeated = _argv(ctx, tmp_path, None), _argv(ctx, tmp_path, "z3")
    assert _value(proof, "-wp-prover") == "alt-ergo,z3" and _value(repeated, "-wp-prover") == "z3"
    assert _value(proof, SMOKE_TEST_TIMEOUT_FLAG) == str(SMOKE_TEST_TIMEOUT_S) == "2"
    assert _value(repeated, SMOKE_TEST_TIMEOUT_FLAG) == str(ELEVEN_DAYS_S)
    assert _value(proof, "-wp-timeout") == str(int(prover_timeout_s * scale)) and _value(repeated, "-wp-timeout") == "1"
    assert [a for a in repeated if a.startswith("-")] == [a for a in proof if a.startswith("-")]


@pytest.mark.parametrize(("usable", "processes"), [(1, 1), (3, 3), (64, MAX_PROVER_PROCESSES)])
def test_wp_starts_no_more_provers_than_the_cpus_it_may_use(monkeypatch, usable, processes):
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: set(range(usable)))
    monkeypatch.setattr(os, "cpu_count", lambda: 128)
    assert prover_parallelism() == processes


def test_the_number_of_prover_processes_is_recorded(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE))
    argv = res.details["argv"]["wp"]
    assert argv[argv.index("-wp-par") + 1] == str(res.details["prover_processes"]) == str(prover_parallelism())


def _distinct_values_project(tmp_path: Path, prover: str, *, values: int, holes: int, ordered: int = 0, src_head: str = ""):
    names = [f"g{i}" for i in range(values)]
    ranges = "\n".join(f"    requires 0 <= {name} < {holes};" for name in names)
    distinct = "\n".join(f"    requires {a} != {b};" for i, a in enumerate(names) for b in names[:i])
    order = "\n".join(f"    requires {names[2 * i]} < {names[2 * i + 1]};" for i in range(ordered))
    parameters = ", ".join(f"int {name}" for name in names)
    result = f"{names[-2]} < {names[-1]}"
    contract = f"/*@\n{ranges}\n{distinct}\n{order}\n    assigns \\nothing;\n    ensures \\result == ({result} ? 1 : 0); */"
    return make_project(
        tmp_path,
        header=f"#ifndef SEATS_H\n#define SEATS_H\n{contract}\nint sits_left({parameters});\n#endif\n",
        src=f'#include "seats.h"\n{src_head}\nint sits_left({parameters})\n{{\n    return {result};\n}}\n',
        function="sits_left",
        header_name="seats.h",
        wp={"provers": [prover]},
        name=f"seats-{values}-{holes}",
    )


@pytest.fixture
def starved_proof_run(monkeypatch):
    ordinary = wp_argv._prover_args

    def starve(steps: int) -> None:
        monkeypatch.setattr(wp_argv, "_prover_args", lambda ctx, smoke_test_prover: [
            *ordinary(ctx, smoke_test_prover), *([] if smoke_test_prover else [STEP_LIMIT_FLAG, str(steps)]),
        ])

    return starve


def _assert_only_the_repeated_smoke_test_found_the_contradiction(res) -> None:
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert [f.kind for f in res.failures] == ["vacuity"] and "wp-smoke-0-report" in res.failures[0].raw_ref


@pytest.mark.parametrize("prover", STARVED_PROOF_RUNS)
def test_a_contradiction_that_a_starved_proof_run_misses_ends_without_a_pass(
    tmp_path, needs_framac, starved_proof_run, prover
):
    holes, steps = STARVED_PROOF_RUNS[prover]
    starved_proof_run(steps)
    contradictory = _distinct_values_project(tmp_path, prover, values=holes + 1, holes=holes)
    _assert_only_the_repeated_smoke_test_found_the_contradiction(run_wp(contradictory))
    satisfiable = run_wp(_distinct_values_project(tmp_path, prover, values=holes, holes=holes))
    assert satisfiable.outcome is Outcome.PASS, satisfiable.summary


def test_a_contradiction_that_takes_z3_most_of_two_free_seconds_is_found_under_load(
    tmp_path, needs_framac, starved_proof_run
):
    starved_proof_run(STARVED_PROOF_RUNS["z3"][1])
    ctx = _distinct_values_project(tmp_path, "z3", **Z3_NEEDS_44_MILLION_STEPS)
    _assert_only_the_repeated_smoke_test_found_the_contradiction(run_wp(ctx))


def test_every_frama_c_run_expands_the_time_macro_alike(tmp_path, needs_framac, monkeypatch):
    monkeypatch.setattr(wp_gate, "disagreement_with_clang", lambda *_: None)
    built_at = "static const char built_at[] = __TIME__;"
    res = run_wp(_distinct_values_project(tmp_path, "z3", values=2, holes=2, src_head=built_at))
    assert res.outcome is Outcome.PASS, res.summary
