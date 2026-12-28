from __future__ import annotations

from pathlib import Path

import pytest
from loop_bounds_support import never_search_beside_a_run, rounds_of_the_search, search_at_once, search_of, stop_at, used_bounds
from native_replay_support import SIMPLE, replay_project

from leanc.backends.cbmc import bounded_runs, run_cbmc
from leanc.backends.cbmc.bounded_runs import LOOP_BOUNDS_RULE
from leanc.backends.cbmc.gate_state import UNWINDSET_RULE_ID
from leanc.backends.cbmc.loop_bounds import SearchEnd
from leanc.backends.cbmc.loop_remedies import LINK_NAMES
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")

TWO = "int twice(int value);\nint again(int value);\n"
FIRST = '#include "p.h"\n{steps}int twice(int value)\n{{\n    return {called}(value) + again(value);\n}}\n'
SECOND = '#include "p.h"\n\n\n{steps}int again(int value)\n{{\n    return step(value);\n}}\n'
LOOP = "static int step(int n)\n{\n    int s = 0;\n    for (int i = 0; i < n; i++)\n        s++;\n    return s;\n}\n"
AT_MOST_TWO_ROUNDS = LOOP.replace("i < n", "i < n % 3").replace("return s", "return s - s + n")
STRAIGHT = "static int step(int n) { return n; }\n"
A_VARIABLE = "static int step = 1;\nstatic int use(int n)\n{\n    step = n;\n    return step;\n}\n"
RECURSION = "static int step(int n)\n{\n    return n <= 0 ? 0 : 1 + step(n - 1);\n}\n"
SECOND_LOOP, FIRST_LOOP = "src/q.c:7 in step()", "src/p.c:5 in step()"


def checked(tmp_path: Path, first: str, second: str, header: str = TWO, unwind: int = 20, called: str = "step", **verification) -> StageResult:
    source, more = FIRST.format(steps=first, called=called), {"src/q.c": SECOND.format(steps=second)}
    ctx = replay_project(tmp_path, SIMPLE, source, header, more_sources=more, unwind=unwind, **verification)
    return run_cbmc(ctx)


def told_about_entries(result: StageResult) -> list[str]:
    return [item.message for item in result.diagnostics if item.rule_id == UNWINDSET_RULE_ID]


@pytest.mark.parametrize(
    ("first", "second", "entries", "place", "bound"),
    [
        pytest.param(AT_MOST_TWO_ROUNDS, LOOP, {"step.0": 3}, SECOND_LOOP, 5, id="an entry for the first, the second needs more"),
        pytest.param(LOOP, AT_MOST_TWO_ROUNDS, {"step$link1.0": 3}, FIRST_LOOP, 5, id="an entry for the second, the first needs more"),
        pytest.param(LOOP, AT_MOST_TWO_ROUNDS, {"step.0": 3}, FIRST_LOOP, 3, id="an entry for the first, which needs more"),
    ],
)
@pytest.mark.parametrize("is_searched", [False, True])
def test_the_loop_that_needs_more_is_named_with_its_own_place_and_bound(tmp_path, monkeypatch, first, second, entries, place, bound, is_searched):
    (search_at_once if is_searched else never_search_beside_a_run)(monkeypatch)
    result = checked(tmp_path, first, second, unwind=5, unwindset=entries)
    assert result.outcome is Outcome.INCONCLUSIVE and f"step.unwind.0 at {place}): the unwind bound {bound} is insufficient" in result.summary
    [failure] = result.failures
    assert failure.location is not None and failure.location.short() == place and f"than the unwind bound {bound} permits" in (failure.explanation or "")
    assert [item.message for item in result.diagnostics if item.rule_id == "unwind"] == [f"{failure.description} [step.unwind.0]: unwind bound {bound} is insufficient"]


def test_two_copies_of_one_loop_in_a_header_are_both_named_when_their_bounds_differ(tmp_path, monkeypatch):
    never_search_beside_a_run(monkeypatch)
    result = checked(tmp_path, "", "", TWO + LOOP, unwind=5, unwindset={"step.0": 3})
    assert result.outcome is Outcome.INCONCLUSIVE and "the unwind bounds (step$link1.0: 5, step.0: 3) are insufficient" in result.summary


@pytest.mark.parametrize(
    ("first", "second", "header", "entries", "found"),
    [
        (AT_MOST_TWO_ROUNDS, LOOP, TWO, {}, {"step.0": 3, "step$link1.0": 16}),
        (AT_MOST_TWO_ROUNDS, LOOP, TWO, {"step.0": 3, "step$link1.0": 40}, {"step$link1.0": 16}),
        (STRAIGHT, RECURSION, TWO, {}, {"step$link1": 8}),
        (RECURSION, STRAIGHT, TWO, {}, {"step": 8}),
        (RECURSION, RECURSION, TWO, {"step": 8}, {"step$link1": 8}),
        (STRAIGHT, RECURSION, TWO, {"step": 4}, {"step$link1": 8}),
        ("", "", TWO + LOOP, {}, {"step.0": 16, "step$link1.0": 16}),
    ],
    ids=["two loops", "two loops with entries", "a recursion of the second", "a recursion of the first", "two recursions", "a wrong entry", "a header"],
)
def test_each_function_of_a_shared_name_gets_its_own_bound(tmp_path, monkeypatch, first, second, header, entries, found):
    search_at_once(monkeypatch)
    result = checked(tmp_path, first, second, header, unwindset=entries)
    assert result.outcome is Outcome.PASS and search_of(result)["end"] == SearchEnd.FOUND.value, result.summary
    assert used_bounds(result)["verify"] == found == search_of(result)["tried"]
    told = next(line for line in result.details["assumptions"] if line.startswith("bounded model checking"))
    assert (LINK_NAMES in told) == any("$link" in loop for loop in found)


def test_a_recursion_that_shares_its_name_with_a_variable_is_found_too(tmp_path, monkeypatch):
    search_at_once(monkeypatch)
    result = checked(tmp_path, A_VARIABLE, RECURSION, called="use")
    assert result.outcome is Outcome.PASS and used_bounds(result)["verify"] == {"step$link1": 8}, result.summary
    refused, *answered = rounds_of_the_search(result)
    assert "step:2" in refused and all("--unwindset" not in argv or "step$link1" in argv[argv.index("--unwindset") + 1] for argv in answered)


def test_an_entry_that_limits_only_the_other_function_of_its_name_is_reported(tmp_path, monkeypatch):
    never_search_beside_a_run(monkeypatch)
    [told] = told_about_entries(checked(tmp_path / "first", STRAIGHT, RECURSION, unwindset={"step": 9}))
    assert "step provided with unwindset does not match the recursion that CBMC cut at its bound: that is step$link1" in told
    second = checked(tmp_path / "second", STRAIGHT, RECURSION, unwindset={"step$link1": 9})
    assert second.outcome is Outcome.PASS and told_about_entries(second) == [], second.summary


@pytest.mark.parametrize(("first", "is_shared"), [(STRAIGHT, True), (STRAIGHT.replace("step", "other") + "int step(int value);\n", False)])
def test_a_recursion_that_may_be_of_either_function_gets_no_entry_as_long_as_no_round_answered(tmp_path, monkeypatch, first, is_shared):
    never_search_beside_a_run(monkeypatch)
    stop_at(monkeypatch, "the memory", lambda run: run.mode == "verify")
    monkeypatch.setattr(bounded_runs, "SHARE_OF_THE_TIME_LIMIT", 0)
    result = checked(tmp_path, first, RECURSION if is_shared else RECURSION.replace("static ", ""))
    [told] = [item.message for item in result.diagnostics if item.rule_id == LOOP_BOUNDS_RULE]
    assert "step() (it calls itself), 20 times" in told and ('verification.unwindset: {"step": 3}' in told) == (not is_shared)
