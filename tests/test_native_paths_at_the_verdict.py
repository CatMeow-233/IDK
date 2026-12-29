from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace

import pytest
from loop_bounds_support import search_at_once, used_bounds
from native_replay_support import HEADER, SIMPLE, SOURCE, replay_project
from verdict_runs_support import ALREADY_OVER, OBJECT_BITS, bounds_of, every_part, marks_missing_in, recorded_steps

from leanc.backends.cbmc import block_size_search, native_paths, run_cbmc
from leanc.backends.cbmc.assumptions import NATIVE_PATHS_LABEL
from leanc.backends.cbmc.native_paths import COMPARED, DETAIL_KEY, MISSING, MOST_RUNS, NOT_COMPARED, OVER_A_LIMIT
from leanc.backends.cbmc.program_inputs import LIBRARY_UNIT
from leanc.foundation.models import StageResult
from leanc.foundation.run_ahead import Command, RunAhead
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import RefusedCode
from leanc.toolchain.context import BackendContext

pytestmark = pytest.mark.usefixtures("needs_toolchain", "needs_layout_tools")

FIRST_TRY_IS_ENOUGH_S = 60.0


def every_part_replayed(tmp_path) -> BackendContext:
    ctx = every_part(tmp_path)
    ctx.spec.gates = ["compile", "sanitizer", "cbmc"]
    return ctx


def compared(result: StageResult) -> dict:
    assert result.outcome is Outcome.PASS, result.summary
    return result.details[DETAIL_KEY]


def of_native_paths(command: Command) -> bool:
    return native_paths.RUNS_THE_HARNESS in command.argv


@pytest.mark.parametrize("first_try_s", [ALREADY_OVER, FIRST_TRY_IS_ENOUGH_S], ids=["listed sizes", "any size"])
def test_the_runs_are_looked_for_in_the_text_and_at_the_bounds_of_the_verdict(first_try_s, tmp_path, monkeypatch):
    search_at_once(monkeypatch)
    monkeypatch.setattr(block_size_search, "FIRST_TRY_S", first_try_s)
    ran = recorded_steps(monkeypatch)
    result = run_cbmc(every_part_replayed(tmp_path))
    assert compared(result) == {COMPARED: MOST_RUNS, MISSING: 0}
    (looked_for,) = [command for *_, command in ran if of_native_paths(command)]
    (probes,) = [command for step, _, command in ran if step == "vacuity"]
    verdict = [command for step, _, command in ran if step == "pointers"][-1]
    assert used_bounds(result)["pointers"] and bounds_of(looked_for.argv) == bounds_of(probes.argv) == bounds_of(verdict.argv)
    assert looked_for.argv[looked_for.argv.index("--object-bits") + 1] == str(OBJECT_BITS) and marks_missing_in(looked_for.argv) == set()
    of_the_probes, of_the_runs = ([unit for unit in command.argv if unit.endswith(".i")] for command in (probes, looked_for))
    harness = next(at for at, (one, other) in enumerate(zip(of_the_probes, of_the_runs)) if one != other)
    assert of_the_probes[harness + 1 :] == of_the_runs[harness + 1 : -1] and any(LIBRARY_UNIT.removesuffix(".i") in unit for unit in of_the_runs)
    assert len(of_the_runs) == len(of_the_probes) + 1 and looked_for.second_try is None


def test_one_job_and_four_look_for_the_same_runs(tmp_path, monkeypatch):
    search_at_once(monkeypatch)
    records = []
    for jobs in (1, 4):
        ctx = every_part_replayed(tmp_path)
        ctx.pool = RunAhead(jobs, 1 << 20)
        ran = recorded_steps(monkeypatch)
        result = run_cbmc(ctx)
        ctx.pool.close()
        (looked_for,) = [command for *_, command in ran if of_native_paths(command)]
        records.append(json.dumps([compared(result), [argument for argument in looked_for.argv if not argument.endswith(".i")]]))
    assert records[0] == records[1]


def test_earlier_tries_and_the_search_for_loop_bounds_count_for_the_share(monkeypatch):
    monkeypatch.setattr(native_paths, "LEAST_SHARE_S", 0.5)
    assert native_paths._share_s(SimpleNamespace(used_s=400.0, runs={})) == native_paths.SHARE * (native_paths.OTHER_TOOLS_S + 400.0)
    assert native_paths._share_s(SimpleNamespace(used_s=-3.5, runs={})) == 0.5


@pytest.mark.parametrize(("share_s", "timeout_s"), [(500.0, 40.0), (7.0, 7.0), (0.5, 3.0)])
def test_the_comparison_gets_its_share_and_never_more_than_the_approved_time(share_s, timeout_s, tmp_path, monkeypatch):
    monkeypatch.setattr(native_paths, "_share_s", lambda gate: share_s)
    monkeypatch.setattr(native_paths, "LEAST_TIMEOUT_S", 3.0)
    monkeypatch.setattr(native_paths, "COST_BESIDE_THE_VACUITY_RUN", 0.0)
    ran = recorded_steps(monkeypatch)
    assert compared(run_cbmc(replay_project(tmp_path, SIMPLE, timeout_s=40)))[MISSING] == 0
    (looked_for,) = [command for *_, command in ran if of_native_paths(command)]
    assert looked_for.limits.timeout_s == timeout_s


def test_no_run_is_looked_for_where_the_probes_reached_a_limit(tmp_path, monkeypatch):
    recorded_steps(monkeypatch, lambda step, result: replace(result, timed_out=True, exit_code=None) if step == "vacuity" else result)
    result = run_cbmc(replay_project(tmp_path, SIMPLE))
    assert compared(result) == {NOT_COMPARED: OVER_A_LIMIT}
    assert any(text.startswith(NATIVE_PATHS_LABEL) and OVER_A_LIMIT in text for text in result.details["assumptions"])


def test_a_look_that_cannot_be_written_beside_the_other_insertions_changes_no_verdict(tmp_path, monkeypatch):
    def refused(*_: object) -> tuple[str, ...]:
        raise RefusedCode("each would end inside the other")

    monkeypatch.setattr(native_paths, "with_looks_in_the_harness", refused)
    assert compared(run_cbmc(replay_project(tmp_path, SIMPLE))) == {NOT_COMPARED: "each would end inside the other"}


HELPERS_OF_THE_HARNESS = """#include <string.h>
struct pair { int first; short second; float share; };
typedef int (*step)(int);
static const step steps[] = { twice, twice };
static int seen(struct pair pair, int depth)
{
    int *place = &pair.first;
    *place += 2;
    pair.second++;
    if (depth > 0) goto deeper;
    LEANC_REACH("at the end of the calls");
    return pair.first;
deeper:;
    int kept = depth * 10;
    int below = seen(pair, depth - 1);
    LEANC_REACH("behind a call of itself");
    assert(kept == depth * 10);
    return below + kept;
}
int main(void)
{
    int value = nondet_int();
    LEANC_ASSUME(value >= 0 && value < 90);
    struct pair pair = { value, 1, 0.0f };
    pair.share = value / 3.0f;
    pair.share += 0.5f;
    union { unsigned char bytes[4]; unsigned word; } letters = { { 1, 2 } };
    char text[8] = "ab";
    strcat(text, value > 40 ? "cd" : "");
    __typeof__(pair) other = pair;
    unsigned char small = 250;
    small += value;
    LEANC_REACH("before the calls");
    assert(steps[value % 2](value) == value + value);
    assert(seen(pair, 2) == value + 36 && letters.word == 513);
    assert(other.first == value && strlen(text) == (value > 40 ? 4 : 2));
    assert(pair.share - other.share == 0.0f && small == (unsigned char)(250 + value));
    return 0;
}
"""


def test_the_numbers_of_a_harness_whose_text_the_other_insertions_change(tmp_path):
    result = run_cbmc(replay_project(tmp_path, HELPERS_OF_THE_HARNESS, SOURCE, HEADER, unwind=9))
    assert compared(result) == {COMPARED: MOST_RUNS, MISSING: 0}
