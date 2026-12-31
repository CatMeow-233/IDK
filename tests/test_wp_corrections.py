from __future__ import annotations

import json
import operator
from itertools import product

import pytest
from wp_support import PASS_CONSOLE, PASSING, fake_framac, make_project

from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import LOAD_MODULE_FLAG, MACHDEP, MEMORY_MODEL
from leanc.backends.wp.corrections import compile_corrections, corrections_module
from leanc.backends.wp.verdict import first_stop
from leanc.foundation.status import Outcome

__all__ = ["fake_framac"]

SAME_H = "/*@ requires 0 <= a <= 1000; assigns \\nothing; ensures \\result == a; */\nint same(int a);\n"
FALSE_CONTRACTS = {
    "half": "/*@ requires n > 0; assigns \\nothing; ensures \\result > 0; */\nstatic int half(int n) { return n >> 1; }",
    "floored": "/*@ requires -8 <= n < 0; assigns \\nothing; ensures \\result >= -1; */\nstatic int floored(int n) { n >>= 2; return n; }",
    "apart": "/*@ requires 0 <= n <= 100 && (n << 2) <= 400; assigns \\nothing; ensures \\result == 0; */\n"
             "static int apart(int n) { return (n << 1) == (n << 2); }",
    "amount": "/*@ requires 0 < n && c == 1; assigns \\nothing; ensures (n >> c) > 0; */\nstatic void amount(int n, int c) { (void)n; (void)c; }",
    "large": "/*@ assigns \\nothing; ensures \\result == 0; */\nstatic int large(void) { double d = 5e18; long n = (long)d; return n > 0; }",
    "cut": "/*@ assigns \\nothing; ensures \\truncate(0.99999999999999999999) == 1; */\nstatic void cut(void) { }",
    "returned": "/*@ requires \\valid(p); assigns \\nothing; ensures \\valid(\\result); */\nstatic int *itself(int *p) { return p; }\n"
                "/*@ requires 0 <= v <= 9; assigns \\nothing; ensures \\result == 0; */\n"
                "static int returned(int v) { { int x = 1; (void)x; } int x = v; int *q = itself(&x); int before = *q; x = 5; return *q - before; }",
    "overrun": "/*@ requires \\valid(p + (0 .. 5)); assigns p[0 .. 5]; */\n"
               "static void cleared(int *p) { p[0] = p[1] = p[2] = p[3] = p[4] = p[5] = 0; }\n"
               "/*@ assigns \\nothing; */\nstatic void overrun(void) { int t[2][3]; cleared(t[1]); }",
    "constant": "/*@ requires \\valid(p); assigns *p; ensures *p == 2; */\nstatic void two(int *p) { *p = 2; }\n"
                "/*@ assigns \\nothing; ensures \\result == 2; */\nstatic int constant(void) { const int x = 1; two((int *)&x); return x; }",
}
TRUE_CONTRACTS_C = """\
#include "add.h"
struct grid { int m[2][2]; };
/*@ requires 2 <= n; assigns \\nothing; ensures 1 <= \\result <= n; */
static int half(int n) { return n >> 1; }
/*@ requires 0 <= low < high <= 1000; assigns \\nothing; ensures low <= \\result < high; */
static int middle(int low, int high) { return low + ((high - low) >> 1); }
/*@ requires 1 <= n <= 100; assigns \\nothing; ensures \\result == 0; */
static int apart(int n) { return (n << 1) == (n << 2); }
/*@ assigns \\nothing; ensures \\result == 5000000000000000000; */
static long large(void) { double d = 5e18; return (long)d; }
/*@ requires \\valid(p) && \\valid(q) && \\separated(p, q); assigns *p, *q; ensures *p == \\old(*q) && *q == \\old(*p); */
static void swap(int *p, int *q) { int t = *p; *p = *q; *q = t; }
/*@ requires \\valid(p + (0 .. 2)); assigns p[0 .. 2]; ensures p[0] == v && p[1] == v && p[2] == v; */
static void fill(int *p, int v) { p[0] = v; p[1] = v; p[2] = v; }
/*@ requires \\valid_read(p + (0 .. 2)) && \\forall integer k; 0 <= k < 3 ==> 0 <= p[k] <= 1000; assigns \\nothing; ensures 0 <= \\result <= 3000; */
static int sum(const int *p) { return p[0] + p[1] + p[2]; }
/*@ requires 0 <= v <= 1000; assigns \\nothing; ensures 0 <= \\result <= 6000; */
static int all(int v)
{
    int t[2][3] = {{1, 2, 3}, {4, 5, v}}, s = 0;
    /*@ loop invariant 0 <= i <= 2 && 0 <= s <= 3000 * i; loop assigns i, s; loop variant 2 - i; */
    for (int i = 0; i < 2; i++) s += sum(t[i]);
    return s;
}
/*@ assigns \\nothing; ensures \\result.m[0][1] == v && \\result.m[1][0] == 0; */
static struct grid corner(int v) { struct grid g = {{{0, v}, {0, 0}}}; return g; }
int same(int a)
{
    int t[2][3], x = 1, y = a;
    const int one[3] = {1, 1, 1};
    (void)sum((int *)one);
    fill(t[0], 0);
    fill(t[1], a);
    swap(&x, &y);
    struct grid g = corner(a);
    (void)half(2);
    (void)middle(0, 2);
    (void)apart(1);
    (void)large();
    (void)all(a);
    return t[1][2] + x + t[0][2] + y - 1 - g.m[0][1];
}
"""
MATRIX_H = """\
struct grid { int m[2][2]; };
/*@ requires \\valid_read(g) && 0 <= r < 2 && 0 <= c < 2;
    assigns \\nothing;
    ensures \\result == \\old(*g).m[r][c]; */
int cell(const struct grid *g, int r, int c);
"""
MATRIX_C = """\
#include "add.h"
static struct grid kept;
/*@ requires \\valid(g); assigns *g, kept; ensures g->m[0][1] == 0; */
static void clear(struct grid *g) { g->m[0][1] = 0; kept.m[0][1] = 0; }
/*@ assigns \\nothing; ensures \\result.m[0][1] == 5; */
static struct grid first(void) { struct grid g = {{{0, 5}, {7, 0}}}; return g; }
/*@ requires \\valid(g); assigns *g; */
static void start(struct grid *g) { *g = first(); }
int cell(const struct grid *g, int r, int c)
{
    struct grid s =
        *g;
    return s.m[c][r];
}
"""

RELATIONS = {"<": operator.lt, "<=": operator.le, "==": operator.eq, "!=": operator.ne, ">": operator.gt, ">=": operator.ge}
KNOWN = [("<", 0), (">", 0), (">=", 0), ("!=", 0), (">=", 2), (">=", -3), ("==", -1)]
SHIFTS = {
    "n >> 1": lambda n: n >> 1, "n >> 3": lambda n: n >> 3, "n << 2": lambda n: n << 2, "(n >> 2) << 1": lambda n: (n >> 2) << 1,
    "(n << 1) - (n >> 1)": lambda n: (n << 1) - (n >> 1), "(n << 1) - (n << 2)": lambda n: (n << 1) - (n << 2), "1 - (n >> 2)": lambda n: 1 - (n >> 2),
}
SMALL_NUMBERS = range(-64, 65)


def _statements() -> list[tuple[str, bool]]:
    found = []
    for (known, bound), shift, relation, value in product(KNOWN, SHIFTS, RELATIONS, (0, 1, -1)):
        numbers = [n for n in SMALL_NUMBERS if RELATIONS[known](n, bound)]
        is_true = all(RELATIONS[relation](SHIFTS[shift](n), value) for n in numbers)
        found.append((f"requires n {known} {bound}; assigns \\nothing; ensures ({shift}) {relation} {value};", is_true))
    return found


def test_the_simplifier_proves_no_false_statement_about_shifts(tmp_path, needs_framac):
    statements = _statements()
    contracts = "\n".join(f"/*@ {contract} */ void f_{index}(int n) {{ (void)n; }}" for index, (contract, _) in enumerate(statements))
    gate = wp_gate._WpRun(make_project(tmp_path, header=SAME_H, src=contracts, function="same"))
    assert first_stop(gate._locate_framac, gate._prepare_run, gate._detect_why3_provers, lambda: compile_corrections(gate)) is None
    report = gate.work / "simplifier.json"
    options = ["-wp", "-wp-model", MEMORY_MODEL, "-wp-prop=@ensures", "-wp-prover", "qed", "-wp-report-json", str(report)]
    argv = [gate.fc.frama_c, "-machdep", MACHDEP, LOAD_MODULE_FLAG, str(corrections_module(gate)), *options, "src/impl.c"]
    proc = gate.invoke("simplifier", "frama-c", argv, gate.limits)
    assert proc.ok, proc.stdout
    proved = {int(goal["function"].removeprefix("f_")) for goal in json.loads(report.read_text()) if goal["passed"]}
    assert [statements[index] for index in proved if not statements[index][1]] == []
    assert len(proved) >= 150


def test_a_false_contract_that_only_wps_own_rules_prove_stays_unproved(tmp_path, needs_framac):
    source = "\n".join(['#include "add.h"', *FALSE_CONTRACTS.values(), "int same(int a) { return a; }\n"])
    res = run_wp(make_project(tmp_path, header=SAME_H, src=source, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    unproved = {goal["function"] for goal in res.details["goals"] if not goal["passed"]}
    assert unproved == FALSE_CONTRACTS.keys()


def test_the_honest_neighbours_of_the_corrected_rules_are_proved(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=SAME_H, src=TRUE_CONTRACTS_C, function="same", wp={"prover_timeout_s": 10}))
    assert res.outcome is Outcome.PASS, res.summary


def test_an_array_of_arrays_that_is_read_as_a_whole_is_a_gap(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=MATRIX_H, src=MATRIX_C, function="cell"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    gaps = {(gap["file"], gap["line"]) for gap in res.details["model_gaps"] if "array of arrays" in gap["problem"]}
    assert gaps == {("include/add.h", 4), ("src/impl.c", 8), ("src/impl.c", 12)}


@pytest.mark.parametrize(("answer", "outcome"), [
    ({"exit_code": 2, "stderr": "Error: Unbound module Wp"}, Outcome.ERROR), ({"timed_out": True, "exit_code": None}, Outcome.TIMEOUT),
])
def test_corrections_that_were_not_compiled_end_without_a_verdict(fake_framac, answer, outcome):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, corrections=answer))
    assert res.outcome is outcome and "Lean C's corrections of WP" in res.summary and "wp" not in res.details["argv"]
