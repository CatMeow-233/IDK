from __future__ import annotations

import json
import re
import shutil
from dataclasses import replace

import pytest
from loop_bounds_support import search_at_once, search_of, used_bounds
from record_layout_support import layout_project, tally_source
from verdict_runs_support import ALREADY_OVER, OBJECT_BITS, RIGHT, WRONG, bounds_of, every_part, marks_missing_in, recorded_steps

from leanc.backends.cbmc import block_size_search, bounded_runs, known_zeros, run_cbmc
from leanc.backends.cbmc.argv import JSON_OUTPUT, NO_SELF_LOOPS_TO_ASSUMPTIONS, RETAIN_TRIVIAL_CHECKS, UNWINDING_ASSERTIONS, VERIFY_MODES
from leanc.backends.cbmc.gate_state import LOOP_BOUNDS_DETAIL, SEARCH_NOTE
from leanc.backends.cbmc.loop_bounds import SearchEnd
from leanc.backends.cbmc.lost_stores import names_a_byte_twice
from leanc.backends.cbmc.program_inputs import KNOWN_ZEROS_DIR
from leanc.foundation.run_ahead import RunAhead
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")

BY_SIZE = "heap blocks whose size"
CHANGES_WITH_EVERY_RUN = re.compile(r"0x[0-9a-f]{6,}|SOURCE_DATE_EPOCH=[0-9]+|(?<=-)[0-9a-f]{6}(?=\.o\b)")
STEPS_OF_THE_VERDICT = {*VERIFY_MODES, "sets"}
STEPS = {"verify", "stores", "pointers", "sets", "bounds", "bytes", "sizes", "properties", "vacuity", "sliced", "coverage"}
WITHOUT_UNWINDING_ASSERTIONS = {"sizes", "coverage"}
LIMITS = {
    "the time": {"timed_out": True, "time_limit": "1 s of CPU time", "exit_code": None, "signal": 9},
    "the memory": {"stderr": "terminate called after throwing an instance of 'std::bad_alloc'", "exit_code": 134},
    "the output": {"output_truncated": True, "exit_code": None, "signal": 9},
    "a killed process": {"exit_code": None, "signal": 9},
}


def _cut_short(result: ProcResult, limit: str) -> ProcResult:
    return replace(result, stdout=result.stdout[: 2 * len(result.stdout) // 3], **LIMITS[limit])


def _with_every_step(monkeypatch, first_try_s: float) -> None:
    search_at_once(monkeypatch)
    monkeypatch.setattr(block_size_search, "FIRST_TRY_S", first_try_s)


def test_every_step_carries_the_options_of_every_other_one(tmp_path, monkeypatch):
    _with_every_step(monkeypatch, ALREADY_OVER)
    ran = recorded_steps(monkeypatch, lambda step, result: _cut_short(result, "the time") if step == "vacuity" else result)
    result = run_cbmc(every_part(tmp_path))
    assert result.outcome is Outcome.PASS and {step for step, *_ in ran} == STEPS, result.summary
    for step, _, command in ran:
        argv = command.argv
        assert argv[argv.index("--object-bits") + 1] == str(OBJECT_BITS), step
        assert command.limits.drops_indentation or JSON_OUTPUT not in argv or step == "properties", step
        assert (UNWINDING_ASSERTIONS in argv) == (step not in WITHOUT_UNWINDING_ASSERTIONS), step
        assert (NO_SELF_LOOPS_TO_ASSUMPTIONS in argv) == (step != "coverage"), step
        assert (RETAIN_TRIVIAL_CHECKS in argv) == (step in STEPS_OF_THE_VERDICT) and marks_missing_in(argv) == set(), step
    used = used_bounds(result)
    of_the_verdict, of_the_first = used["pointers"], used["stores"]
    assert of_the_verdict and used["vacuity"] == used["sliced"] == of_the_verdict and used["coverage"] == of_the_first
    assert {listed for step, listed, _ in ran if step in ("vacuity", "sliced", "coverage")} == {ran[-1][1]}


@pytest.mark.parametrize("added, repeats", [("0", False), ("({ unsigned char none = 0; const unsigned char *at = &none; *at; })", True)], ids=["none", "one"])
def test_a_check_is_repeated_only_where_an_object_ends_inside_a_function(tmp_path, added, repeats):
    result = run_cbmc(layout_project(tmp_path, source=tally_source("", added)))
    assert result.outcome is Outcome.PASS, result.summary
    assert {mode for mode, argv in result.details["argv"].items() if RETAIN_TRIVIAL_CHECKS in argv} == ({"verify"} if repeats else set())


@pytest.mark.parametrize("first_try_s", [ALREADY_OVER, 60.0], ids=["listed sizes", "any size"])
def test_the_zeros_are_judged_at_the_bounds_of_the_run_that_knows_them(tmp_path, monkeypatch, first_try_s):
    judged = []

    def recorded(argv, *rest):
        answer = names_a_byte_twice(argv, *rest)
        judged.append(([unit for unit in argv if unit.endswith(".i")], bounds_of(argv), answer))
        return answer

    _with_every_step(monkeypatch, first_try_s)
    monkeypatch.setattr(known_zeros, "names_a_byte_twice", recorded)
    ran = recorded_steps(monkeypatch)
    result = run_cbmc(every_part(tmp_path))
    assert result.outcome is Outcome.PASS and search_of(result)["end"] == SearchEnd.FOUND.value, result.summary
    with_known_zeros = [(step, command.argv) for step, _, command in ran if step in STEPS_OF_THE_VERDICT and any(KNOWN_ZEROS_DIR in part for part in command.argv)]
    known = [([unit for unit in argv if unit.endswith(".i")], bounds_of(argv), False) for _, argv in with_known_zeros]
    assert {step for step, _ in with_known_zeros} == STEPS_OF_THE_VERDICT and all(run in judged for run in known)
    assert len({bounds for _, bounds, _ in known}) == 2


OPEN_OUTCOMES = {Outcome.INCONCLUSIVE, Outcome.TIMEOUT, Outcome.ERROR}
CUTS = [(WRONG, step, limit) for step, limit in zip(sorted(STEPS), 3 * [*reversed(LIMITS)])]
CUTS += [(RIGHT, step, limit) for step, limit in zip(("verify", "sizes", "bytes", "vacuity"), LIMITS)]


@pytest.mark.parametrize("longest, step, limit", CUTS)
def test_a_limit_in_any_step_leaves_no_partial_result(tmp_path, monkeypatch, longest, step, limit):
    _with_every_step(monkeypatch, ALREADY_OVER)
    monkeypatch.setattr(bounded_runs, "SHARE_OF_THE_TIME_LIMIT", 0.02)
    ran = recorded_steps(monkeypatch, lambda name, result: _cut_short(result, limit) if name == step else result)
    result = run_cbmc(every_part(tmp_path, longest))
    assert result.outcome in OPEN_OUTCOMES | {Outcome.PASS if longest == RIGHT else Outcome.FAIL}, result.summary
    assert longest == WRONG or step in {name for name, *_ in ran}


def test_blocks_and_bounds_leave_the_same_record_with_one_job_and_with_four(tmp_path, monkeypatch):
    _with_every_step(monkeypatch, ALREADY_OVER)
    records = []
    for jobs in (1, 4):
        ctx = every_part(tmp_path)
        ctx.pool = RunAhead(jobs, 1 << 20)
        result = run_cbmc(ctx)
        ctx.pool.close()
        files = sorted(str(path.relative_to(ctx.run_dir)) for path in ctx.run_dir.rglob("*") if path.is_file())
        del result.details[LOOP_BOUNDS_DETAIL]["search"]["too_small"]
        invocations = [(run.tool, run.argv, run.timed_out, run.stdout_path, run.note) for run in result.invocations if run.note != SEARCH_NOTE]
        records.append(CHANGES_WITH_EVERY_RUN.sub("", json.dumps([result.outcome.value, result.summary, result.details, invocations, files])))
        assert result.outcome is Outcome.PASS and used_bounds(result)["verify"] and any(BY_SIZE in note for note in result.details["notes"]), result.summary
        shutil.rmtree(ctx.run_dir)
    assert records[0] == records[1]
