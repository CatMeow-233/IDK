from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from inductive_build_support import tally_context, tally_spec_data
from inductive_replay_support import cbmc_checked
from loop_bounds_support import (
    LIMITS,
    never_search_beside_a_run,
    rounds_of_the_search,
    search_at_once,
    search_of,
    search_once_every_loop_is_unrolled,
    stop_at,
    used_bounds,
)
from native_replay_support import HEADER, replay_project, replayed
from verdict_runs_support import bounds_of

from leanc.backends.cbmc import bounded_runs, run_cbmc
from leanc.backends.cbmc.argv import ONLY_UNWINDING_ASSERTIONS, SHOW_POINTS_TO_SETS, SLICE_FORMULA
from leanc.backends.cbmc.bounded_runs import LOOP_BOUNDS_RULE, shown_bounds
from leanc.backends.cbmc.execution import CbmcRun
from leanc.backends.cbmc.gate_state import LOOP_BOUNDS_DETAIL, CbmcGate
from leanc.backends.cbmc.loop_bounds import BoundsSearch, MetLoop, MetLoops, SearchBeside, SearchEnd
from leanc.backends.cbmc.loop_remedies import NO_ENTRY
from leanc.backends.cbmc.output import CbmcOutput
from leanc.backends.inductive import run_inductive
from leanc.backends.inductive.bounded_look import LOOK_LABEL
from leanc.foundation.models import StageResult, ToolInvocation
from leanc.foundation.run_ahead import RunAhead
from leanc.foundation.runner import Limits, ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")

WIDE = 40
INCLUDES = '#include "p.h"\n#include <string.h>\n'
HARNESS = """int main(void)
{
    int value = nondet_int();
    LEANC_ASSUME(value >= 0 && value < 4);
    int doubled = twice(value);
    LEANC_REACH("called");
    assert(doubled == value + value);
    return 0;
}
"""
LOOP = "int twice(int value)\n{\n    int sum = 0;\n    for (int i = 0; i < value; i++)\n        sum += 2;\n    return sum;\n}\n"
WRONG_AT_THREE = LOOP.replace("sum += 2;", "sum += i == 2 ? 3 : 2;")
WITH_A_TEXT = (
    "int twice(int value)\n{\n    char text[20];\n    for (int i = 0; i < value; i++)\n        text[i] = 'a';\n    text[value] = 0;\n"
)
NEVER_ENDS = LOOP.replace("i < value", "i != value + 60 * (value == 3)")
BELOW_LOOP = {
    "file": "src/tally.c",
    "line": 6,
    "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"],
    "assigns": ["i", "c"],
    "decreases": "n - i",
}


@dataclass(frozen=True)
class Shape:
    source: str
    found: dict[str, int]
    header: str = HEADER
    verification: dict = field(default_factory=dict)


SHAPES = {
    "a loop": Shape(LOOP, {"twice.0": 4}),
    "a recursion": Shape("int twice(int value)\n{\n    return value <= 0 ? 0 : 2 + twice(value - 1);\n}\n", {"twice": 3}),
    "a mutual recursion": Shape(
        "static int odd(int n);\nstatic int even(int n) { return n == 0 ? 0 : 2 + odd(n - 1); }\n"
        "static int odd(int n) { return n == 0 ? 0 : 2 + even(n - 1); }\nint twice(int value) { return even(value); }\n",
        {"even": 2},
    ),
    "a loop of a library model": Shape(
        f"{INCLUDES}{WITH_A_TEXT}    return 2 * (int)strlen(text);\n}}\n",
        {"strlen.0": 4, "twice.0": 4},
    ),
    "a loop of an inserted check": Shape(
        f"{INCLUDES}struct name {{ char full[400]; int id; }};\n{WITH_A_TEXT}    struct name name;\n    name.id = 0;\n"
        "    strcpy(name.full, text);\n    return 2 * (int)strlen(name.full) + name.id;\n}\n",
        {"__VERIFIER_text_fits.0": 2, "strcpy.0": 4, "strlen.0": 4, "twice.0": 4},
    ),
    "a loop behind another": Shape(LOOP.replace("sum += 2;", "for (int j = i; j < value; j++)\n            sum += j == i ? 2 : 0;"), {"twice.0": 4, "twice.1": 4}),
    "a bound of the user that is larger": Shape(LOOP, {"twice.0": 4}, verification={"unwind": 2, "unwindset": {"twice.0": WIDE}}),
    "a bound of the user that is smaller": Shape(LOOP, {"twice.0": 4}, verification={"unwindset": {"twice.0": 6}}),
}


def checked(tmp_path: Path, source: str, **options) -> StageResult:
    text = source if source.startswith("#include") else f'#include "p.h"\n{source}'
    return run_cbmc(project(tmp_path, text, **options))


def project(tmp_path: Path, source: str, harness: str = HARNESS, **options) -> BackendContext:
    return replay_project(tmp_path, harness, source, **{"unwind": WIDE, **options})


def failures(result: StageResult) -> set[tuple[str | None, str]]:
    return {(failure.property_id, failure.kind) for failure in result.failures}


@pytest.mark.parametrize("name", SHAPES)
def test_every_run_uses_the_smaller_bounds_and_the_verdict_stays(tmp_path, monkeypatch, name):
    shape = SHAPES[name]
    options = {"header": shape.header, **shape.verification}
    search_at_once(monkeypatch)
    result = checked(tmp_path / "searched", shape.source, **options)
    assert result.outcome is Outcome.PASS, result.summary
    assert search_of(result)["end"] == SearchEnd.FOUND.value
    assert used_bounds(result) == {mode: used_bounds(result)["verify"] for mode in ("verify", "vacuity", "paths", "conditions")}
    bounds = used_bounds(result)["verify"]
    assert bounds == shape.found == search_of(result)["tried"]
    assert "at smaller bounds that CBMC checked" in result.summary
    told = next(line for line in result.details["assumptions"] if line.startswith("bounded model checking"))
    assert "Lean C chose smaller bounds for some of them" in told and all(f"{loop}: {bound}" in told for loop, bound in bounds.items())
    assert any("Lean C looked for smaller loop bounds and found" in note for note in result.details["notes"])
    assert replayed(result)["inputs"] > 0 and result.details["unreached_code"]["files"] is not None
    never_search_beside_a_run(monkeypatch)
    approved = checked(tmp_path / "approved", shape.source, **options)
    assert approved.outcome is Outcome.PASS and search_of(approved)["tried"] == {} and not any(used_bounds(approved).values())
    assert approved.details["unreached_code"] == result.details["unreached_code"]
    assert approved.details["properties_total"] == result.details["properties_total"]


def test_a_violation_at_smaller_bounds_is_the_counterexample_of_the_approved_bounds(tmp_path, monkeypatch):
    never_search_beside_a_run(monkeypatch)
    approved = checked(tmp_path / "approved", WRONG_AT_THREE)
    search_at_once(monkeypatch)
    ctx = project(tmp_path / "searched", f'#include "p.h"\n{WRONG_AT_THREE}')
    result = run_cbmc(ctx)
    assert (result.outcome, approved.outcome) == (Outcome.FAIL, Outcome.FAIL), result.summary
    assert used_bounds(result) == {"verify": {"twice.0": 4}} and failures(result) == failures(approved) == {("main.assertion.1", "counterexample")}
    [found], [known] = result.failures, approved.failures
    assert [item.value for item in found.inputs if item.name == "param value"] == ["3"] and found.trace[-1].kind == "failure"
    assert (found.id, found.location, found.inputs, len(found.trace)) == (known.id, known.location, known.inputs, len(known.trace))
    assert "trace" in (ctx.run_dir / found.raw_ref).read_text(encoding="utf-8") and "unwinding" not in result.summary


def claims_too_soon(monkeypatch: pytest.MonkeyPatch, bounds: dict[str, int]) -> None:
    def claimed(search: BoundsSearch, _: object) -> None:
        search.tried, search.end = dict(bounds), SearchEnd.FOUND

    search_at_once(monkeypatch)
    monkeypatch.setattr(BoundsSearch, "_read", claimed)


def test_bounds_that_do_not_hold_lead_back_to_the_approved_bounds(tmp_path, monkeypatch):
    claims_too_soon(monkeypatch, {"twice.0": 2})
    result = checked(tmp_path, LOOP)
    assert result.outcome is Outcome.PASS and set(used_bounds(result)) == {"verify", "vacuity", "paths", "conditions"} and not any(used_bounds(result).values())
    assert any("did not show in the verify run that twice.0 ends" in note for note in result.details["notes"])
    assert "smaller bounds" not in result.summary + " ".join(result.details["assumptions"])


def test_bounds_that_do_not_hold_never_hide_a_loop_that_needs_more_than_the_approved_bound(tmp_path, monkeypatch):
    claims_too_soon(monkeypatch, {"twice.0": 2})
    result = checked(tmp_path, LOOP, unwind=3)
    assert result.outcome is Outcome.INCONCLUSIVE and "twice.unwind.0" in result.summary and "the unwind bound 3 is insufficient" in result.summary


def test_a_violation_beside_a_loop_that_is_not_shown_to_end_stays_a_counterexample(tmp_path, monkeypatch):
    claims_too_soon(monkeypatch, {"twice.0": 2})
    result = checked(tmp_path, LOOP.replace("sum += 2", "sum += 3"))
    assert result.outcome is Outcome.FAIL and used_bounds(result) == {"verify": {"twice.0": 2}}
    assert failures(result) == {("main.assertion.1", "counterexample")}
    assert "smaller loop bounds than the approved ones (twice.0: 2)" in result.summary and "requires a re-approved spec" not in result.summary
    assert "smaller-unwind-bound" in {found.rule_id for found in result.diagnostics}


@pytest.mark.parametrize("status", ["UNKNOWN", "ERROR"])
def test_an_undecided_unwinding_assertion_at_smaller_bounds_does_not_count(tmp_path, monkeypatch, status):
    finished = CbmcGate.execute

    def undecided(gate: CbmcGate, mode, *given):
        run = finished(gate, mode, *given)
        for item in (run.output.results or []) if run.smaller and mode == "verify" else []:
            item["status"] = status if ".unwind." in item["property"] else item["status"]
        return run

    search_at_once(monkeypatch)
    monkeypatch.setattr(CbmcGate, "execute", undecided)
    result = checked(tmp_path, LOOP)
    assert result.outcome is Outcome.PASS and not any(used_bounds(result).values())
    assert any("the approved bounds are used again" in note for note in result.details["notes"])


def test_a_loop_that_needs_more_than_the_approved_bound_is_reported_as_without_a_search(tmp_path, monkeypatch):
    search_at_once(monkeypatch)
    result = checked(tmp_path / "searched", NEVER_ENDS)
    assert search_of(result)["end"] == SearchEnd.NOT_ENOUGH.value and result.outcome is Outcome.INCONCLUSIVE
    never_search_beside_a_run(monkeypatch)
    approved = checked(tmp_path / "approved", NEVER_ENDS)
    assert (result.summary, failures(result)) == (approved.summary, failures(approved)) and not any(used_bounds(result).values())


RUNS_AWAY = LOOP.replace("    return sum;", "    for (int i = 0; i != value + 60 * (value == 3); i++)\n        sum += i & 0;\n    return sum;")


WRONG_AT_TWO = RUNS_AWAY.replace("sum += 2;", "sum += i == 1 ? 3 : 2;")
WRONG_AFTER_TWELVE_ROUNDS = RUNS_AWAY.replace("sum += i & 0;", "sum += value == 3 && i == 12 ? 1 / (i - 12) : 0;")
WITH_ENOUGH_FOR_THE_OTHER = {"twice.0": 4}


@pytest.mark.parametrize("source, outcome, bounds", [
    (RUNS_AWAY, Outcome.INCONCLUSIVE, WITH_ENOUGH_FOR_THE_OTHER), (WRONG_AFTER_TWELVE_ROUNDS, Outcome.FAIL, WITH_ENOUGH_FOR_THE_OTHER),
    (WRONG_AT_TWO, Outcome.FAIL, WITH_ENOUGH_FOR_THE_OTHER | {"twice.1": 8}),
], ids=["right", "wrong after many rounds", "wrong"])
@pytest.mark.parametrize("limit", [None, "the time", "the memory"])
def test_the_other_loops_stay_small_beside_one_that_needs_more_than_its_approved_bound(tmp_path, monkeypatch, source, outcome, bounds, limit):
    never_search_beside_a_run(monkeypatch)
    approved = checked(tmp_path / "approved", source)
    if limit is None:
        search_at_once(monkeypatch)
    else:
        stop_at(monkeypatch, limit, lambda run: run.mode == "verify" and not run.smaller)
    result = checked(tmp_path / "searched", source)
    assert search_of(result)["end"] == SearchEnd.NOT_ENOUGH.value and used_bounds(result)["verify"] == bounds, result.summary
    assert (result.outcome, approved.outcome) == (outcome, outcome) and failures(result) <= failures(approved), result.summary
    assert "twice.1" in bounds or (result.summary, failures(result)) == (approved.summary, failures(approved)), approved.summary
    assert outcome is Outcome.FAIL or used_bounds(result)["vacuity"] == bounds
    assert any("twice.1 needs more than the approved bound" in note for note in result.details["notes"])


def test_the_entries_of_the_user_are_never_exceeded_and_each_has_its_own_bound_in_the_summary(tmp_path, monkeypatch):
    search_at_once(monkeypatch)
    result = checked(tmp_path, LOOP, unwindset={"twice.0": 3})
    assert result.outcome is Outcome.INCONCLUSIVE and "the unwind bound 3 is insufficient" in result.summary
    asked = [argv[argv.index("--unwindset") + 1] for argv in rounds_of_the_search(result)]
    assert asked == ["twice.0:2", "twice.0:3"]


def test_a_loop_unknown_at_the_start_joins_the_search_of_the_real_tool(tmp_path):
    ctx = project(tmp_path, f'#include "p.h"\n{SHAPES["a loop behind another"].source}')
    [verify] = [item.argv for item in run_cbmc(ctx).invocations if SHOW_POINTS_TO_SETS in item.argv]
    argv = [argument for argument in verify if not argument.endswith("-check") and argument != SHOW_POINTS_TO_SETS]
    argv[argv.index("--unwind") : argv.index("--unwind")] = ONLY_UNWINDING_ASSERTIONS
    search = SearchBeside(ctx.command(argv, limits=Limits(timeout_s=60)), ctx.spec.verification).search()
    assert search.start(MetLoops({"twice.1": MetLoop()}))
    while search.end is None:
        search.one_round(ctx.pool.run, 60)
    assert search.end is SearchEnd.FOUND and search.tried == {"twice.0": 4, "twice.1": 4}


@pytest.mark.parametrize(("bound", "outcome"), [(3, Outcome.PASS), (2, Outcome.INCONCLUSIVE)])
def test_an_entry_with_the_name_of_a_function_bounds_its_recursion(tmp_path, monkeypatch, bound, outcome):
    never_search_beside_a_run(monkeypatch)
    result = checked(tmp_path, SHAPES["a recursion"].source, unwindset={"twice": bound})
    assert result.outcome is outcome, result.summary
    assert outcome is Outcome.PASS or "twice.recursion" in result.summary and "the unwind bound 2 is insufficient" in result.summary
    assert result.details["argv"]["verify"][result.details["argv"]["verify"].index("--unwindset") + 1] == f"twice:{bound}"
    assert not result.details["cbmc_warnings"]


@pytest.mark.parametrize(
    ("entry", "outcome", "told"),
    [
        ("twice", Outcome.PASS, "CBMC met no call of twice() inside twice()"),
        ("twice.1", Outcome.PASS, "loop identifier twice.1 provided with unwindset does not match any loop"),
        ("other.0", Outcome.PASS, "loop identifier other.0 for non-existent function provided with unwindset"),
        ("other", Outcome.ERROR, "invalid loop identifier other"),
    ],
)
def test_an_entry_that_names_nothing_is_reported(tmp_path, monkeypatch, entry, outcome, told):
    never_search_beside_a_run(monkeypatch)
    result = checked(tmp_path, LOOP, unwindset={entry: 7})
    assert result.outcome is outcome and told in result.summary + " ".join(result.details["cbmc_warnings"]), result.summary
    assert told in " ".join(item.message for item in result.diagnostics)


@pytest.mark.parametrize("source", [LOOP, WRONG_AT_THREE])
def test_the_smaller_bounds_do_not_depend_on_the_number_of_jobs(tmp_path, monkeypatch, source):
    records, started, start = [], [], RunAhead.start

    def recorded_start(pool, command, *follow):
        started.append(command.argv)
        start(pool, command, *follow)

    search_at_once(monkeypatch)
    monkeypatch.setattr(RunAhead, "start", recorded_start)
    for jobs in (1, 4):
        ctx = project(tmp_path / str(jobs), f'#include "p.h"\n{source}')
        ctx.pool = RunAhead(jobs, 1 << 20)
        result = run_cbmc(ctx)
        ctx.pool.close()
        details = {key: result.details[key] for key in ("assumptions", "vacuity", "unreached_code", "notes", "properties_total", "native_replay")}
        records.append((result.outcome, result.summary, used_bounds(result), search_of(result)["tried"], details, failures(result)))
    assert records[0] == records[1] and records[0][2]["verify"] == {"twice.0": 4}
    ahead = [bounds_of(argv) for argv in started if SHOW_POINTS_TO_SETS in argv]
    assert ahead == [f"--unwind {WIDE}", f"--unwind {WIDE} --unwindset twice.0:4"] * 2


AT_ITS_BOUND = "    for (int i = 0; i < value; i++)\n        sum += i & 0;\n"
SAVES_LITTLE = LOOP.replace("    return sum;", f"{2 * AT_ITS_BOUND}{AT_ITS_BOUND.replace('i < value', 'i < value / 3')}    return sum;")


@pytest.mark.parametrize("limit", [None, "the time"])
@pytest.mark.parametrize("jobs", [1, 4])
def test_bounds_that_would_save_little_are_used_only_after_a_limit(tmp_path, monkeypatch, limit, jobs):
    search_once_every_loop_is_unrolled(monkeypatch)
    if limit is not None:
        stop_at(monkeypatch, limit, lambda run: run.mode == "verify" and not run.smaller)
    ctx = project(tmp_path, f'#include "p.h"\n{SAVES_LITTLE}', unwind=4)
    ctx.pool = RunAhead(jobs, 1 << 20)
    result = run_cbmc(ctx)
    ctx.pool.close()
    found = {"twice.3": 2}
    assert result.outcome is Outcome.PASS and (search_of(result)["end"], search_of(result)["tried"]) == (SearchEnd.FOUND.value, found), result.summary
    assert used_bounds(result) == dict.fromkeys(("verify", "vacuity", "paths", "conditions"), {} if limit is None else found)
    assert sum(SHOW_POINTS_TO_SETS in item.argv for item in result.invocations) == (1 if limit is None else 2)
    assert any("looked for smaller loop bounds and found twice.3: 2" in note for note in result.details["notes"]) == (limit is not None)


@pytest.mark.parametrize(("limit", "jobs"), [*((limit, 1) for limit in LIMITS), ("the time", 4)])
def test_the_search_goes_on_after_every_limit(tmp_path, monkeypatch, limit, jobs):
    never_search_beside_a_run(monkeypatch)
    stop_at(monkeypatch, limit, lambda run: run.mode == "verify" and not run.smaller)
    ctx = project(tmp_path, f'#include "p.h"\n{LOOP}')
    ctx.pool = RunAhead(jobs, 1 << 20)
    result = run_cbmc(ctx)
    ctx.pool.close()
    assert result.outcome is Outcome.PASS and used_bounds(result)["verify"] == {"twice.0": 4}, result.summary
    assert len(rounds_of_the_search(result)) == 3 and not [item for item in result.diagnostics if item.rule_id == LOOP_BOUNDS_RULE]


def test_the_inductive_gate_keeps_its_bounds_and_its_whole_formula(tmp_path, monkeypatch):
    search_at_once(monkeypatch)
    data = tally_spec_data(("tally_below",), timeout_s=60)
    result = run_inductive(cbmc_checked(tally_context(tmp_path, data=data, harness="return_only.c", contracts=json.dumps({"loops": [BELOW_LOOP]}))))
    look = result.details["argv"][LOOK_LABEL]
    runs = [item.argv for item in result.invocations if "--unwind" in item.argv and item.argv != look]
    assert result.outcome is Outcome.PASS and len(runs) >= 2 and SLICE_FORMULA in look, result.summary
    assert not any({"--unwindset", "--no-assertions", SLICE_FORMULA} & set(argv) for argv in runs) and LOOP_BOUNDS_DETAIL not in result.details


@pytest.mark.parametrize("limit", LIMITS)
def test_a_run_that_ends_at_a_limit_names_the_loops_and_an_entry(tmp_path, monkeypatch, limit):
    never_search_beside_a_run(monkeypatch)
    stop_at(monkeypatch, limit, lambda run: run.mode == "verify")
    monkeypatch.setattr(bounded_runs, "SHARE_OF_THE_TIME_LIMIT", 0)
    result = checked(tmp_path, LOOP)
    [told] = [item.message for item in result.diagnostics if item.rule_id == LOOP_BOUNDS_RULE]
    assert result.outcome is (Outcome.TIMEOUT if limit == "the time" else Outcome.ERROR), result.summary
    assert "twice.0 at src/p.c:5, 40 times" in told and 'verification.unwindset: {"twice.0": 9}' in told


@pytest.mark.parametrize("limit", LIMITS)
def test_a_run_at_smaller_bounds_that_ends_at_a_limit_names_them(tmp_path, monkeypatch, limit):
    search_at_once(monkeypatch)
    stop_at(monkeypatch, limit, lambda run: run.mode == "verify" and bool(run.smaller))
    result = checked(tmp_path, LOOP)
    [told] = [item.message for item in result.diagnostics if item.rule_id == LOOP_BOUNDS_RULE]
    assert result.outcome is not Outcome.PASS and "already lowered the loops to twice.0: 4 (3 was too small)" in told and NO_ENTRY in told


def test_a_property_that_fails_before_the_limit_is_a_counterexample_without_advice_about_loops(tmp_path, monkeypatch):
    never_search_beside_a_run(monkeypatch)
    stop_at(monkeypatch, "the memory of the solver", lambda run: run.mode == "verify")
    result = checked(tmp_path, WRONG_AT_THREE)
    assert result.outcome is Outcome.FAIL and failures(result) == {("main.assertion.1", "counterexample")}
    assert not rounds_of_the_search(result) and not [item for item in result.diagnostics if item.rule_id == LOOP_BOUNDS_RULE]


@pytest.mark.parametrize(
    ("results", "shown"),
    [
        ([{"property": "f.unwind.0", "status": "SUCCESS"}, {"property": "main.assertion.1", "status": "FAILURE"}], {"f.0": 3}),
        *(([{"property": "f.unwind.0", "status": status}], {}) for status in ("FAILURE", "UNKNOWN", "ERROR", None)),
        ([{"property": "f.unwind.0", "status": "SUCCESS"}, {"property": "down$link1.recursion", "status": "FAILURE"}], {"f.0": 3}),
        ([], {"f.0": 3}),
        (None, {}),
    ],
)
def test_a_later_run_gets_only_bounds_whose_unwinding_assertions_the_run_itself_showed(tmp_path, results, shown):
    output = CbmcOutput(results=results)
    run = CbmcRun("verify", [], ProcResult([], "/", 0, None, False, False, 0.1, "", ""), tmp_path, "", output, ToolInvocation(tool="cbmc", argv=[], cwd=""), {"f.0": 3})
    assert shown_bounds(run) == shown
