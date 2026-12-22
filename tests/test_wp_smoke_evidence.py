from __future__ import annotations

import os

import pytest
from wp_support import PASS_CONSOLE, PASSING, fake_framac_installer, fake_goal

from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import MAX_PROVER_PROCESSES, prover_parallelism
from leanc.foundation.status import Outcome

SMOKE_GOAL = "wp_smoke_default_requires"
VERDICTS_WITHOUT_CONTRADICTION = ("timeout", "unknown", "stepout", "invalid")
VERDICTS_OF_A_PROVER_THAT_DID_NOT_RUN = ("failed", "none", "computing", "a verdict of a later Frama-C")
ONE_SMOKE_TEST_REFUTED = PASS_CONSOLE.replace("6 / 6", "5 / 6").replace("1 / 1", "0 / 1")


@pytest.fixture
def fake_framac(tmp_path, monkeypatch):
    return fake_framac_installer(tmp_path, monkeypatch)


def _with_smoke_verdict(verdict: str, *, passed: bool = True) -> list[dict]:
    return [*PASSING[:-1], fake_goal(SMOKE_GOAL, smoke=True, verdict=verdict, passed=passed)]


@pytest.mark.parametrize("verdict", VERDICTS_WITHOUT_CONTRADICTION)
def test_a_smoke_test_passes_when_a_prover_ran_and_found_no_contradiction(fake_framac, verdict):
    res = run_wp(fake_framac(_with_smoke_verdict(verdict), PASS_CONSOLE))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["smoke_tests"]["passed"] == 1


@pytest.mark.parametrize("verdict", VERDICTS_OF_A_PROVER_THAT_DID_NOT_RUN)
def test_a_smoke_test_whose_prover_failed_is_no_evidence(fake_framac, verdict):
    res = run_wp(fake_framac(_with_smoke_verdict(verdict), PASS_CONSOLE))
    assert res.outcome is Outcome.ERROR
    assert "prover failure on 1 goal(s)" in res.summary and "wp.memory_mb" in res.summary
    assert res.details["smoke_tests"]["passed"] == 0


def test_a_proved_contradiction_stays_a_vacuity_result(fake_framac):
    res = run_wp(fake_framac(_with_smoke_verdict("valid", passed=False), ONE_SMOKE_TEST_REFUTED))
    assert res.outcome is Outcome.INCONCLUSIVE
    assert [f.kind for f in res.failures] == ["vacuity"]


def test_a_smoke_test_reported_as_not_passed_without_a_contradiction_is_error(fake_framac):
    res = run_wp(fake_framac(_with_smoke_verdict("timeout", passed=False), ONE_SMOKE_TEST_REFUTED))
    assert res.outcome is Outcome.ERROR and "prover failure" in res.summary


@pytest.mark.parametrize(("usable", "processes"), [(1, 1), (3, 3), (64, MAX_PROVER_PROCESSES)])
def test_wp_starts_no_more_provers_than_the_cpus_it_may_use(monkeypatch, usable, processes):
    monkeypatch.setattr(os, "sched_getaffinity", lambda pid: set(range(usable)))
    monkeypatch.setattr(os, "cpu_count", lambda: 128)
    assert prover_parallelism() == processes


def test_the_number_of_prover_processes_is_recorded(fake_framac):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE))
    argv = res.details["argv"]["wp"]
    assert argv[argv.index("-wp-par") + 1] == str(res.details["prover_processes"]) == str(prover_parallelism())
