from __future__ import annotations

import subprocess
from collections import Counter

import pytest
from cbmc_replay_support import fixture_messages, replaying_cbmc
from cbmc_support import FIX, _fake_tools, make_cbmc_project

from leanc.backends.cbmc import interpret_output, run_cbmc
from leanc.backends.cbmc.argv import NO_SELF_LOOPS_TO_ASSUMPTIONS, REACHED_ASSERTIONS_CRITERION, UNWINDING_ASSERTIONS
from leanc.backends.cbmc.coverage import SATISFIED_GOAL, UNDECIDED_GOAL, UNSATISFIED_GOAL, assertion_goals_as_results
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED, CbmcOutput
from leanc.backends.counterexample.properties import REACH_PREFIX, is_reach_probe
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome, Status

REACH_SHAPES = FIX / "probes" / "reach_shapes.c"
REACHED_LABEL_PREFIX = "reached: "
TWICE_LABEL = "twice on one line"
SHAPE_COUNT = 27
UNWIND = 4
SOLVER_ERROR = {"messageText": "SAT checker ran out of memory", "messageType": "ERROR"}
UNREACHED_LABEL = "in_range"
VERIFY_PAYLOAD = "arr_get_ok.verify.json"
VACUITY_PAYLOAD = "arr_get_ok.vacuity.json"


def _shape_verdicts(cbmc: str, *mode_args: str) -> Counter:
    argv = [cbmc, str(REACH_SHAPES), "--unwind", str(UNWIND), NO_SELF_LOOPS_TO_ASSUMPTIONS, *mode_args, "--json-ui"]
    output = interpret_output(subprocess.run(argv, capture_output=True, text=True, check=False).stdout)
    results = output.results if output.goals is None else assertion_goals_as_results(output)
    return Counter(
        (result["description"].removeprefix(REACH_PREFIX), result["status"]) for result in results or [] if is_reach_probe(result)
    )


def test_the_cover_run_and_an_assertion_run_judge_every_probe_shape_alike(tmp_path, needs_cbmc):
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    covered = _shape_verdicts(ctx.tools.cbmc, *REACHED_ASSERTIONS_CRITERION)
    assert covered == _shape_verdicts(ctx.tools.cbmc, UNWINDING_ASSERTIONS)
    assert covered.total() == SHAPE_COUNT
    assert covered[(TWICE_LABEL, PROPERTY_VIOLATED)] == covered[(TWICE_LABEL, PROPERTY_HOLDS)] == 1
    for label, status in covered:
        if label != TWICE_LABEL:
            assert (status == PROPERTY_VIOLATED) == label.startswith(REACHED_LABEL_PREFIX), (label, status)


@pytest.mark.parametrize(
    "goal_status,errors,expected",
    [
        (SATISFIED_GOAL, [], PROPERTY_VIOLATED),
        (SATISFIED_GOAL, [SOLVER_ERROR], PROPERTY_VIOLATED),
        (UNSATISFIED_GOAL, [], PROPERTY_HOLDS),
        (UNSATISFIED_GOAL, [SOLVER_ERROR], UNDECIDED_GOAL),
        ("unknown", [], UNDECIDED_GOAL),
        (None, [], UNDECIDED_GOAL),
    ],
)
def test_a_goal_is_unreachable_only_when_the_solver_finished(goal_status, errors, expected):
    output = CbmcOutput(goals=[{"goal": "main.coverage.1", "status": goal_status}], errors=errors)
    assert assertion_goals_as_results(output) == [{"goal": "main.coverage.1", "property": "main.coverage.1", "status": expected}]


def _gate(tmp_path, vacuity: list[dict]) -> StageResult:
    ctx = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    _fake_tools(ctx, cbmc=replaying_cbmc(tmp_path / "fake", fixture_messages(VERIFY_PAYLOAD), vacuity))
    return run_cbmc(ctx)


def _with_unsatisfied_probe(messages: list[dict]) -> list[dict]:
    (goals,) = [message["goals"] for message in messages if "goals" in message]
    (probe,) = [goal for goal in goals if goal["description"] == REACH_PREFIX + UNREACHED_LABEL]
    probe["status"] = UNSATISFIED_GOAL
    return messages


def test_an_unsatisfied_probe_goal_is_a_vacuous_harness(tmp_path, silent_gcc):
    result = _gate(tmp_path, _with_unsatisfied_probe(fixture_messages(VACUITY_PAYLOAD)))
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    assert f"probe(s) {UNREACHED_LABEL} unreachable" in result.summary


def test_an_unsatisfied_probe_goal_of_a_solver_that_gave_up_is_an_error(tmp_path, silent_gcc):
    result = _gate(tmp_path, [*_with_unsatisfied_probe(fixture_messages(VACUITY_PAYLOAD)), SOLVER_ERROR])
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"could not decide the reachability of probe(s) {UNREACHED_LABEL}: SAT checker ran out of memory" in result.summary
    assert result.details["vacuity"]["note"] == "undecided probes"


def test_a_vacuity_run_that_prints_properties_instead_of_goals_is_an_error(tmp_path, silent_gcc):
    result = _gate(tmp_path, fixture_messages(VERIFY_PAYLOAD))
    assert result.outcome is Outcome.ERROR, result.summary
    assert "CBMC (vacuity run) produced no goals" in result.summary
