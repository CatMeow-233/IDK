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
from leanc.foundation.runner import ProcResult
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext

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
    "below": "/*@ assigns \\nothing; ensures \\floor(5e18) < 0; */\nstatic void below(void) { }",
    "above": "/*@ assigns \\nothing; ensures \\ceil(5e18) < 0; */\nstatic void above(void) { }",
    "returned": "/*@ requires \\valid(p); assigns \\nothing; ensures \\valid(\\result); */\nstatic int *itself(int *p) { return p; }\n"
                "/*@ requires 0 <= v <= 9; assigns \\nothing; ensures \\result == 0; */\n"
                "static int returned(int v) { { int x = 1; (void)x; } int x = v; int *q = itself(&x); int before = *q; x = 5; return *q - before; }",
    "overrun": "/*@ requires \\valid(p + (0 .. 5)); assigns p[0 .. 5]; */\n"
               "static void cleared(int *p) { p[0] = p[1] = p[2] = p[3] = p[4] = p[5] = 0; }\n"
               "/*@ assigns \\nothing; */\nstatic void overrun(void) { int t[2][3]; cleared(t[1]); }",
    "beyond": "struct board { int m[2][3]; };\n/*@ assigns \\nothing; */\n"
              "static void beyond(void) { struct board both[2]; cleared(both[1].m[1]); }",
    "constant": "/*@ requires \\valid(p); assigns *p; ensures *p == 2; */\nstatic void two(int *p) { *p = 2; }\n"
                "/*@ assigns \\nothing; ensures \\result == 2; */\nstatic int constant(void) { const int x = 1; two((int *)&x); return x; }",
    "dead_local": "/*@ requires 0 <= i <= 9; assigns \\nothing; ensures *\\result == i; */\n"
                  "static int *dead_local(int i) { int k = i; int *p = &k; return p; }",
    "dead_parameter": "/*@ requires \\valid(at); assigns *at; ensures **at == i; */\n"
                      "static void dead_parameter(int **at, int i) { int *p = &i; *at = p; }",
    "dead_choice": "/*@ requires 0 <= i <= 9 && 0 <= j <= 9; assigns \\nothing; ensures *\\result == (k != 0 ? i : j); */\n"
                   "static int *dead_choice(int i, int j, int k) { int *p = &i, *q = &j; return k ? p : q; }",
    "dead_array": "/*@ requires 0 <= i <= 9; assigns \\nothing; ensures \\result[1] == i; */\n"
                  "static int *dead_array(int i) { int k[2] = {0, i}; int *p = k; return p; }",
    "dead_block": "/*@ requires 0 <= i <= 9 && \\valid(q); assigns \\nothing; ensures \\result == q || *\\result == i; */\n"
                  "static int *dead_block(int i, int *q) { int *p = q; if (i > 3) { int k = i; p = &k; } return p; }",
    "last_part": "/*@ requires \\valid(p + (0 .. 1)); assigns p[0 .. 1];\n"
                 "    ensures \\forall integer k; 0 <= k < 2 ==> p[k] >= 1 && (k == 1 ==> p[1] == 2 && p[0] == 2); */\n"
                 "static void last_part(int *p) { p[0] = 1; p[1] = 2; }",
    "jumped": "/*@ requires 0 <= i <= 9; assigns \\nothing; ensures *\\result == i + 1; */\n"
              "static int *jumped(int i) { switch (i) { int k; default: k = i; int *p = &k; return p; } }",
}
TRUE_CONTRACTS_C = """\
#include "add.h"
#include <math.h>
struct grid { int m[2][2]; };
struct place { const char *at; int line; };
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
static int calls;
/*@ requires \\valid(p) && \\separated(p, &calls); assigns *p, calls; ensures *p == 1 && calls == 2; */
static void one(int *p) { calls = 2; *p = 1; }
/*@ requires \\valid(a + (0 .. 3)) && 0 <= b < 4; assigns \\nothing; ensures \\result == a + b && \\subset(\\result, \\union(a + (0 .. 1), a + (2 .. 3))); */
static int *slot(int *a, int b) { return a + b; }
/*@ requires \\valid(a + (0 .. 3)); assigns a[1], calls; ensures a[1] == 1; */
static void marked(int *a) { int b = 0; one(&b); *slot(a, b) = b; }
/*@ requires \\valid(s) && \\valid_read(*s) && \\valid_read(*s + 1); assigns *s; ensures *s == \\old(*s) + 1; */
static void skip(const char **s) { ++*s; }
/*@ requires \\object_pointer(s) && \\valid_read(s + (0 .. 1)); assigns \\nothing; ensures \\result == s + 1; */
static const char *second(const char *s) { skip(&s); return s; }
/*@ requires \\valid_read(s + (0 .. 1)) && \\valid_read(t + (0 .. 1)); assigns \\nothing; ensures \\result == (k != 0 ? s + 1 : t + 1); */
static const char *chosen_second(const char *s, const char *t, int k) { skip(&s); skip(&t); return k ? s : t; }
/*@ requires \\valid(p) && \\valid_read(s + (0 .. 1)) && \\separated(p, s + (0 .. 1)); assigns p->at, p->line, calls; ensures p->at == s + 1 && p->line == 1; */
static void found(struct place *p, const char *s, int line, int column) { skip(&s); one(&line); one(&column); p->at = s; p->line = line; }
/*@ requires \\valid_read(p + (0 .. 1)); assigns \\nothing; ensures \\result == p[0]; */
static int head(const int *p) { return p[0]; }
/*@ requires 0 <= k <= 2; assigns \\nothing; */
static int chosen(int k)
{
    static const int t[3][2] = {{1, 2}, {3, 4}, {5, 6}};
    int r = (int)(sizeof t / sizeof t[0]);
    switch (k) {
    case 0: r = head(t[0]); break;
    default: r = head(t[2]);
    }
    return r;
}
/*@ requires 0 <= n <= 9; assigns calls; ensures 0 <= \\result <= 9; */
static int early(int n)
{
    int last = 0;
    /*@ loop invariant 0 <= i <= n && 0 <= last <= 9; loop assigns i, last, calls; loop variant n - i; */
    for (int i = 0; i < n; i++) {
        int row[3];
        fill(row, i);
        if (i == 5) {
            int here = 7;
            one(&here);
            return here;
        }
        last = row[1];
    }
    return last;
}
/*@ requires \\valid_read(x + (0 .. 3)) && \\valid_read(y + (0 .. 3)) && -100 <= x[3] <= 100 && -100 <= y[3] <= 100;
    assigns \\nothing; ensures \\result == x[3] - y[3]; */
static int difference(const int *x, const int *y) { return x[3] - y[3]; }
/*@ requires \\valid_read(a + (0 .. 3)) && \\valid_read(b + (0 .. 3)); requires \\forall integer k; 0 <= k < 4 ==> -100 <= a[k] <= 100 && -100 <= b[k] <= 100;
    assigns \\nothing; ensures \\result == a[3] - b[3]; */
static int two_copies(const int *a, const int *b)
{
    int p[4], q[4], i;
    /*@ loop invariant 0 <= i <= 4 && \\forall integer k; 0 <= k < i ==> p[k] == a[k] && q[k] == b[k];
        loop assigns i, p[0 .. 3], q[0 .. 3]; loop variant 4 - i; */
    for (i = 0; i < 4; i++) { p[i] = a[i]; q[i] = b[i]; }
    return difference(p, q);
}
/*@ requires \\is_finite(x); assigns \\nothing;
    behavior below: assumes x < 0.0; ensures \\is_finite(\\result) && !(\\result < 0.0);
    behavior above: assumes x >= 0.0; ensures \\result == x;
    complete behaviors; disjoint behaviors; */
static double natural(double x) { return x < 0.0 ? 0.0 : x; }
/*@ requires \\is_finite(x); assigns \\nothing; ensures \\result == 0 || \\result == 1; */
static int is_far(double x) { return fabs(x) > 2.0; }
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
struct pair { int n; struct grid g[2]; };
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
/*@ requires \\valid(g); assigns *g; ensures g->m[0][0] == n; */
static void put(struct grid *g, int n) { struct grid own = {{{n, 0}, {0, 0}}}; *g = own; }
/*@ assigns \\nothing; ensures \\result == \\old(kept).m[0][1]; */
static int global(void) { return kept.m[0][1]; }
/*@ assigns \\nothing; */
static int copied(void) { struct grid own = kept; return own.m[1][0]; }
/*@ assigns kept; */
static int nested(void) { struct pair p = {1, {first(), {{{0}}}}}; clear(&p.g[1]); return p.g[0].m[1][0]; }
/*@ assigns kept; */
static int called(void) { struct grid own = first(); clear(&own); return own.m[1][0]; }
/*@ assigns \\nothing; ensures \\result == sizeof(*g) + sizeof(g->m); */
static unsigned long size(const struct grid *g) { return sizeof(*g) + sizeof(g->m); }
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


def _gate_with_corrections(ctx: BackendContext) -> wp_gate._WpRun:
    gate = wp_gate._WpRun(ctx)
    assert first_stop(gate._locate_framac, gate._prepare_run, gate._detect_why3_provers, lambda: compile_corrections(gate)) is None
    return gate


def _run_with_corrections(gate: wp_gate._WpRun, options: list[str]) -> ProcResult:
    argv = [gate.fc.frama_c, "-machdep", MACHDEP, LOAD_MODULE_FLAG, str(corrections_module(gate)), *options, "src/impl.c"]
    return gate.invoke("corrected", "frama-c", argv, gate.limits)


def test_the_simplifier_proves_no_false_statement_about_shifts(tmp_path, needs_framac):
    statements = _statements()
    contracts = "\n".join(f"/*@ {contract} */ void f_{index}(int n) {{ (void)n; }}" for index, (contract, _) in enumerate(statements))
    gate = _gate_with_corrections(make_project(tmp_path, header=SAME_H, src=contracts, function="same"))
    report = gate.work / "simplifier.json"
    options = ["-wp", "-wp-model", MEMORY_MODEL, "-wp-prop=@ensures", "-wp-prover", "qed", "-wp-report-json", str(report)]
    proc = _run_with_corrections(gate, options)
    assert proc.ok, proc.stdout
    proved = {int(goal["function"].removeprefix("f_")) for goal in json.loads(report.read_text()) if goal["passed"]}
    assert [statements[index] for index in proved if not statements[index][1]] == []
    assert len(proved) >= 150


def test_the_corrected_program_passes_the_integrity_check_of_frama_c(tmp_path, needs_framac):
    gate = _gate_with_corrections(make_project(tmp_path, header=SAME_H, src=TRUE_CONTRACTS_C, function="same"))
    proc = _run_with_corrections(gate, ["-check", "-cpp-extra-args=-Iinclude"])
    assert proc.ok, proc.stdout


def test_a_false_contract_that_only_wps_own_rules_prove_stays_unproved(tmp_path, needs_framac):
    source = "\n".join(['#include "add.h"', *FALSE_CONTRACTS.values(), "int same(int a) { return a; }\n"])
    res = run_wp(make_project(tmp_path, header=SAME_H, src=source, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    unproved = {goal["function"] for goal in res.details["goals"] if not goal["passed"]}
    assert unproved == FALSE_CONTRACTS.keys()
    assert any("a default label jumps past" in gap["problem"] for gap in res.details["model_gaps"])


def test_the_honest_neighbours_of_the_corrected_rules_are_proved(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=SAME_H, src=TRUE_CONTRACTS_C, function="same", wp={"prover_timeout_s": 10, "timeout_s": 600}))
    assert res.outcome is Outcome.PASS, res.summary


def test_an_array_of_arrays_that_is_read_as_a_whole_is_a_gap(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=MATRIX_H, src=MATRIX_C, function="cell"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    gaps = {(gap["file"], gap["line"]) for gap in res.details["model_gaps"] if "array of arrays" in gap["problem"]}
    assert gaps == {("include/add.h", 5), *(("src/impl.c", line) for line in (8, 10, 11, 14, 16, 18, 24))}


MISREAD_C = """\
#include "add.h"
/*@ requires \\valid(p + (0 .. 9)) && \\valid(q) && \\separated(p + 3 + (0 ..), q); assigns *q; ensures p[1] == \\old(p[1]); */
static void after(int *p, int *q) { *q = 5; }
/*@ requires \\valid(p + (0 .. 3)); assigns p[.. 2]; */
static void before(int *p) { p[0] = 1; }
/*@ requires \\subset(p + (0 .. 1), \\union(a + (0 .. 0), a + (1 .. 3))); assigns \\nothing; ensures \\result == 0; */
static int inside(const int *p, const int *a) { return p == a; }
/*@ requires 0 <= k <= 3; assigns \\nothing; ensures \\let cells = \\result + (0 .. 100); \\object_pointer(cells); */
static int *cells(int k) { static int one[4]; return &one[k]; }
/*@ requires \\is_finite(x) && \\valid(out); assigns *out;
    behavior good: assumes x >= 0.0; ensures \\result == 0;
    behavior bad: assumes x < 0.0; ensures \\result == -1; ensures !\\is_finite(*out);
    complete behaviors; disjoint behaviors; */
static int merged(double x, double *out) { *out = 1.0; return 0; }
/*@ requires \\is_finite(x); assigns \\nothing;
    behavior good: assumes x > 0.0; ensures \\result == 0;
    behavior zero: assumes x == 0.0; ensures \\result == 0;
    behavior bad: assumes x < 0.0; ensures \\result == -1 && \\u00AC\\is_finite(x); */
static int removed(double x) { return x != x; }
int same(int a) { return a; }
"""
PROBLEMS = {2: "a range with one bound", 4: "a range with one bound", 6: "\\subset of a set", 8: "\\object_pointer of a range",
            12: "drops this clause", 18: "drops this clause"}


def test_an_annotation_that_frama_c_misreads_is_a_gap(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=SAME_H, src=MISREAD_C, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    found = {gap["line"]: gap["problem"] for gap in res.details["model_gaps"] if gap["file"] == "src/impl.c"}
    assert found.keys() == PROBLEMS.keys() and all(problem in found[line] for line, problem in PROBLEMS.items())


@pytest.mark.parametrize(("answer", "outcome"), [
    ({"exit_code": 2, "stderr": "Error: Unbound module Wp"}, Outcome.ERROR), ({"timed_out": True, "exit_code": None}, Outcome.TIMEOUT),
])
def test_corrections_that_were_not_compiled_end_without_a_verdict(fake_framac, answer, outcome):
    res = run_wp(fake_framac(PASSING, PASS_CONSOLE, corrections=answer))
    assert res.outcome is outcome and "Lean C's corrections of WP" in res.summary and "wp" not in res.details["argv"]
