from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from native_replay_support import SIMPLE, replay_project, replayed

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.argv import SLICE_FORMULA
from leanc.backends.cbmc.execution import ToolProblem
from leanc.backends.cbmc.gate_state import CbmcGate
from leanc.backends.cbmc.output import interpret_output
from leanc.backends.counterexample.trace import steps_of
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

PROBE = "main.assertion.1"
START = """#include <stdlib.h>
#include <string.h>
int nondet_int(void); _Bool nondet_bool(void); size_t nondet_size_t(void); int *nondet_pointer(void);
int global = 2;
void set(void) { global = 6; }
int one(void) { return 1; }
int two(void) { return 2; }
int down(int n) { return n <= 0 ? 0 : 1 + down(n - 1); }
int at_most(int x, int most) { int y = x; __CPROVER_assume(y <= most); return 1; }
"""
MAIN = 'int main(void)\n{{\n    {body}\n    __CPROVER_assert(0, "leanc_reach:x");\n    return 0;\n}}\n'
PAIRS = {
    "a variable that nothing else reads": ("int v = nondet_int(); __CPROVER_assume(v > 5 && v < {});", "5", "9"),
    "a constant that nothing else reads": ("int v = 3; __CPROVER_assume(v == {});", "4", "3"),
    "a variable that is written again": ("int v = nondet_int(); v = 7; int copy = v; __CPROVER_assume(copy == {});", "8", "7"),
    "nothing but the assumption": ("__CPROVER_assume({});", "0", "1"),
    "both arms of a branch": (
        "int c = nondet_int(), d = nondet_int(); if (c) __CPROVER_assume(d == 1); else __CPROVER_assume(d == 1); __CPROVER_assume(d == {});", "2", "1",
    ),
    "a called function": ("int r = at_most(nondet_int() & 3, {});", "-1", "0"),
    "an arm without a way out": ("int c = nondet_int(); if (c) __CPROVER_assume(0); __CPROVER_assume(c == {});", "1", "0"),
    "a loop": ("int n = nondet_int(), s = 0; __CPROVER_assume(n >= 0 && n < 5); for (int i = 0; i < n; i++) s += 2; __CPROVER_assume(s == {});", "3", "4"),
    "a loop that goes on after its bound": ("int n = nondet_int(), s = 0; __CPROVER_assume(n >= {}); for (int i = 0; i < n; i++) s++;", "7", "6"),
    "a recursion": ("int n = nondet_int(); __CPROVER_assume(n >= 0 && n < 4); int d = down(n); __CPROVER_assume(d == {} && n == 3);", "2", "3"),
    "a loop that jumps to itself": ("int stop = nondet_int(); __CPROVER_assume(stop == {}); while (stop) {{ }}", "1", "0"),
    "a global that a call sets": ("set(); __CPROVER_assume(global == {});", "2", "6"),
    "a function pointer": ("int (*f)(void) = nondet_bool() ? one : two; int r = f(); __CPROVER_assume(r == {});", "3", "2"),
    "a block of the heap": ("int *p = malloc(sizeof *p); *p = 4; __CPROVER_assume(*p == {});", "5", "4"),
    "the size of an object": ("int x, *p = nondet_pointer(); __CPROVER_assume(p == &x && __CPROVER_OBJECT_SIZE(p) == {});", "5", "4"),
    "an array of unknown length": ("size_t n = nondet_size_t(); __CPROVER_assume(n > 0 && n < 5); int v[n]; v[n - 1] = 3; __CPROVER_assume(v[n - 1] == {});", "2", "3"),
    "a quantifier": ("int v[3] = {{1, 2, 3}}; __CPROVER_assume(__CPROVER_forall {{ int k; (0 <= k && k < 3) ==> v[k] > {} }});", "1", "0"),
    "a text": ('char t[6] = "abcde", u[6]; strcpy(u, t); __CPROVER_assume(strcmp(u, "abcd{}") == 0);', "f", "e"),
}


def probe(tmp_path: Path, body: str, *options: str) -> dict:
    source = tmp_path / "probe.c"
    source.write_text(START + MAIN.format(body=body), encoding="utf-8")
    argv = [find_cbmc() or "", str(source), "--unwind", "7", "--unwinding-assertions", "--no-self-loops-to-assumptions", *options]
    printed = subprocess.run([*argv, "--property", PROBE, "--json-ui"], capture_output=True, text=True, timeout=120, check=False)
    [found] = [result for result in interpret_output(printed.stdout).results or [] if result["property"] == PROBE]
    return found


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name", PAIRS)
def test_slicing_keeps_every_assumption(tmp_path, name):
    body, contradiction, possible = PAIRS[name]
    for value, status in ((contradiction, "SUCCESS"), (possible, "FAILURE")):
        assert [probe(tmp_path, body.format(value), *options)["status"] for options in ((), (SLICE_FORMULA,))] == [status, status]


@pytest.mark.usefixtures("needs_cbmc")
def test_a_sliced_trace_lacks_the_inputs_that_the_probe_does_not_need(tmp_path):
    body = "int needed = nondet_int(), other = nondet_int(); __CPROVER_assume(needed == 3);"
    assigned = [{step.get("lhs") for step in steps_of(probe(tmp_path, body, *options)["trace"])} for options in ((), (SLICE_FORMULA,))]
    assert "other" in assigned[0] and "needed" in assigned[1] and "other" not in assigned[1]


def gate_out_of_time_in_the_vacuity_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, harness: str) -> StageResult:
    finished = CbmcGate.execute_checked

    def out_of_time(gate, mode, *given, **limits):
        run, problem = finished(gate, mode, *given, **limits)
        if mode == "vacuity":
            run.proc.timed_out, run.output.results, problem = True, None, ToolProblem(Outcome.TIMEOUT, "stopped")
        return run, problem

    monkeypatch.setattr(CbmcGate, "execute_checked", out_of_time)
    return run_cbmc(replay_project(tmp_path, harness))


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("assumed, outcome", [("value > 0 && value < 9", Outcome.PASS), ("value > 9 && value < 9", Outcome.INCONCLUSIVE)])
def test_a_vacuity_run_that_reaches_a_limit_is_repeated_with_slicing(tmp_path, monkeypatch, assumed, outcome):
    result = gate_out_of_time_in_the_vacuity_run(monkeypatch, tmp_path, SIMPLE.replace("value > 0 && value < 9", assumed))
    argv = result.details["argv"]
    assert result.outcome is outcome and {mode for mode in argv if SLICE_FORMULA in argv[mode]} == {"sliced"}, result.summary
    assert [argument for argument in argv["sliced"] if argument != SLICE_FORMULA] == argv["vacuity"]
    assert result.details["vacuity"]["status"] == ("ok" if outcome is Outcome.PASS else "vacuous")
    assert any("was repeated without the assignments" in note for note in result.details["notes"])


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_native_replay_gets_the_inputs_of_a_whole_run_only(tmp_path, monkeypatch):
    whole = run_cbmc(replay_project(tmp_path / "whole", SIMPLE))
    sliced = gate_out_of_time_in_the_vacuity_run(monkeypatch, tmp_path / "sliced", SIMPLE)
    assert whole.outcome is sliced.outcome is Outcome.PASS and "sliced" not in whole.details["argv"]
    assert 0 < replayed(sliced)["inputs"] < replayed(whole)["inputs"]
