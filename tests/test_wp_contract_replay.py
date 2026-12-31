from __future__ import annotations

import pytest

from leanc.backends.wp import contract_replay
from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp.assumptions import replay_statement
from leanc.backends.wp.contract_replay import Replay, replay_contract
from leanc.backends.wp.native_builds import Disagreement, doubtful_arithmetic
from leanc.backends.wp.verdict import first_stop
from leanc.foundation.status import Outcome
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

from wp_support import PASS_CONSOLE, PASSING, fake_framac, make_project

HEADER = "#ifndef F_H\n#define F_H\n{before}\n/*@ {contract} */\n{signature};\n#endif\n"
SOURCE = '#include "f.h"\n{helpers}\n{signature}\n{{\n    {body}\n}}\n'
CLEAR = (
    "/*@ requires n >= 0 && \\valid(p + (0 .. n - 1)); assigns p[0 .. n - 1]; */\n"
    "static void clear(int *p, int n) { int i; for (i = 0; i < n; i++) p[i] = 7; }"
)
SAME = "/*@ requires \\valid(p); assigns \\nothing; ensures \\valid(\\result); */\nstatic int *same(int *p) { return p; }"
SET = "/*@ requires \\valid(p); assigns *p; ensures *p == v; */\nstatic void set(int *p, int v) { *p = v; }"
GRID = "struct grid { int m[2][2]; };"
WRONG = {
    "postcondition": ("int f(int n)", "requires n > 0; assigns \\nothing; ensures \\result > 0;", "return n >> 1;", "", "",
                      "makes the proved clause at include/f.h:4 false, which E-ACSL reads as `\\result > 0`", "n = 1"),
    "largest-unsigned": ("unsigned f(unsigned n)", "requires n > 4294967294; assigns \\nothing; ensures \\result == 0;", "return n;", "", "",
                         "makes the proved clause", "n = 4294967295"),
    "variant": ("int f(int n)", "requires 0 <= n <= 9; assigns \\nothing; ensures \\result >= 0;",
                "/*@ loop invariant 0 <= n <= 9; loop assigns n; loop variant n; */\n    while (n >> 1 > 0) n -= n >> 2;\n    return n;",
                "", "", "makes the proved clause at src/impl.c:6 false, which E-ACSL reads as `(old n) > n`", None),
    "precondition-of-a-helper": ("int f(int v)", "assigns \\nothing; ensures \\result == v;",
                                 "int t[4][8];\n    clear(t[2], 4 * 8);\n    return v;", "", CLEAR, "`n >= 0 && \\valid(p + (0 .. n - 1))`", None),
    "index": ("int f(int n)", "requires -3 <= n <= 4; assigns \\nothing; ensures \\true;",
              "static const int t[4] = {1, 2, 3, 4};\n    return t[(n >> 1) + 1];", "", "",
              "stops with `UndefinedBehaviorSanitizer: index -1 out of bounds for type 'const int[4]'` at src/impl.c:6", "n = -3"),
    "ended-variable": ("int f(int v)", "assigns \\nothing; ensures \\true;",
                       "int *q;\n    { int x = v; q = same(&x); }\n    return *q;", "", SAME, "stops with `AddressSanitizer: stack-use-after-scope", None),
    "only-with-these-floats": ("int f(double x)", "requires \\is_finite(x) && -9.5 <= x <= 7e3; assigns \\nothing; ensures \\result == 0;",
                               "return x == 7e3;", "", "", "include/f.h:4 false, which E-ACSL reads as `\\result == 0`", "x = 7000"),
    "no-number": ("double f(double x)", "requires \\is_finite(x); assigns \\nothing; behavior low: assumes x < 0.0; ensures \\is_NaN(\\result);",
                  "return x;", "", "", "makes the proved clause", None),
    "smaller-one": ("int f(int a, int b)", "assigns \\nothing; ensures \\result == \\min(a, b);", "return a;", "", "", "makes the proved clause", None),
    "cells-of-a-struct": ("int f(const struct grid *g)", "requires \\valid_read(g); assigns \\nothing; ensures \\result == g->m[1][0];",
                          "return g->m[0][1];", GRID, "", "makes the proved clause", None),
    "same-memory": ("int f(int *p, const int *q)", "requires \\valid(p) && \\valid_read(q); assigns *p; ensures *q == \\old(*q);",
                    "*p = 9;\n    return 0;", "", "", "makes the proved clause", None),
}
RIGHT = {
    "old-with-two-variables": ("void f(struct grid *g)", "requires \\valid(g); assigns g->m[0 .. 1][0 .. 1]; ensures \\forall integer i, j; "
                               "0 <= i < 2 && 0 <= j < 2 ==> g->m[i][j] == \\old(g->m[j][i]);",
                               "int t = g->m[0][1];\n    g->m[0][1] = g->m[1][0];\n    g->m[1][0] = t;", GRID, "", 0),
    "rounded-quotient": ("double f(int n)", "requires 0 <= n <= 1000; assigns \\nothing; ensures \\result == (double)((double)n / 3.0);",
                         "return n / 3.0;", "", "", 0),
    "float-constant": ("float f(float x)", "requires \\is_finite(x) && -8.0 <= x <= 2.0f; assigns \\nothing; ensures x > 0.1f ==> \\result == 0.1f; "
                       "ensures x <= 0.0f ==> \\result == x;", "return x > 0.1f ? 0.1f : x;", "", "", 1),
    "mathematics": ("double f(double x)", "requires \\is_finite(x); assigns \\nothing; ensures \\result >= 0.0;", "return fabs(x);", "#include <math.h>", "", 1),
    "boolean-members": ("_Bool f(struct state *s)", "requires \\valid(s); assigns s->on; ensures \\result == \\old(s->on) && s->on == 1;",
                        "_Bool before = s->on;\n    s->on = 1;\n    return before;", "struct state { short count; _Bool on; };", "", 1),
    "text": ("int f(const char *s)", "requires valid_read_string(s); assigns \\nothing; ensures \\result == 1 <==> s[0] == 0;", "return !s[0];",
             "#include <string.h>", "", 1),
    "large-product-of-a-quotient": ("long f(int a, int b)", "assigns \\nothing; ensures \\result == (a / 2) * b;", "return (long)(a / 2) * b;", "", "", 1),
    "postcondition-of-a-statement": ("int f(int n)", "requires 0 <= n <= 5; assigns \\nothing; ensures \\result == 0; ensures \\result <= n;",
                                     "/*@ ensures n == 0; assigns n; */\n    n = 0;\n    return n > 0 ? f(n - 1) : n;", "", "", 2),
    "shifted-negative": ("int f(int x)", "assigns \\nothing; ensures \\result == (x >> 2); ensures 4 * \\result <= x;", "return x >> 2;", "", "", 2),
    "cast": ("unsigned char f(int x)", "assigns \\nothing; ensures \\result == (unsigned char)x; ensures \\result == (x & 255);",
             "return (unsigned char)x;", "", "", 2),
    "cell-of-a-constant-array": ("int f(int i)", "requires 0 <= i < 4; assigns \\nothing; ensures \\result == i * i;",
                                 "static const int t[4] = {0, 1, 4, 9};\n    return t[i];", "", "", 1),
    "result-followed": ("int *f(int *p)", "requires \\valid(p); assigns \\nothing; ensures \\result == p; ensures *\\result == *p;", "return p;", "", "", 1),
    "no-bytes-from-null": ("int f(char *d, const char *s, unsigned n)", "requires \\valid(d + (0 .. n - 1)) && \\valid_read(s + (0 .. n - 1)) && n <= 3;"
                           " assigns d[0 .. n - 1]; ensures \\result == n;", "memmove(d, s, n);\n    return (int)n;", "", "#include <string.h>", 1),
    "deeper-than-the-stack": ("unsigned f(unsigned n)", "decreases n; assigns \\nothing; ensures \\result == n;",
                              "volatile char pad[4000];\n    pad[0] = 1;\n    return n == 0 ? 0 : 1 + f(n - 1);", "", "", 1),
    "slow": ("unsigned f(unsigned n)", "assigns \\nothing; ensures \\result == 0;",
             "unsigned i, j, r = 0;\n    for (i = 0; i < n; i++) for (j = 0; j < n; j++) r ^= i ^ j;\n    return r & 0;", "", "", 1),
    "kinds-of-memory": ("int f(int v)", "assigns \\nothing; ensures \\result == 2 * v || \\result == 0;",
                        "static int kept;\n    struct { int a, b; } s = {0, 0};\n    int *p = malloc(2 * sizeof *p), r = 0;\n    if (p == NULL) return 0;\n"
                        "    set(&kept, v / 2); set(&s.b, v / 2); set(p + 1, v / 2); set(&(int){0}, v); set(&v, v);\n"
                        "    if (kept == p[1] && v % 2 == 0 && v < 1000 && v > -1000) r = kept + s.b + p[1] + kept;\n    free(p);\n    return r;",
                        "", f"#include <stdlib.h>\n{SET}", 1),
    "types-of-parameters": ("int f(const items *restrict v, struct node *const n, enum color c, char *const *names, void *p, const int (*rows)[3], _Bool b)",
                            "requires b == 0 || b == 1; assigns \\nothing; ensures \\result == b;", "return b;",
                            "typedef struct { int m[3][3]; const char *name; unsigned flag : 3; union { long a; float b; } u; } items;\n"
                            "struct node { struct node *next; int (*call)(int); int tail[]; };\nenum color { RED, GREEN = 5 };", "", 1),
}
HIDDEN = "struct hidden;"
SAYS_NOTHING = {
    "subset": ("int f(int *p, int *a)", "requires \\valid(a) && \\subset(p, \\union(a, a + 1)); assigns \\nothing; ensures \\result == 0;",
               "return p == a;", "E-ACSL evaluates 0 of the 1 requires clauses"),
    "hidden-struct": ("int f(struct hidden *h)", "requires h != \\null; assigns \\nothing; ensures \\result == 0;", "return h != 0;",
                      "no generated input is known to satisfy every requires clause"),
    "negative-beside-unsigned": ("int f(unsigned n)", "requires n < 1000; assigns \\nothing; ensures \\result < n;", "return (int)n - 1;",
                                 "the contract holds a term that E-ACSL is known to evaluate wrongly"),
    "product-of-a-quotient": ("unsigned long f(unsigned a, unsigned b)", "assigns \\nothing; ensures \\result == (a / 2) * b;",
                              "return (unsigned long)(a / 2) * b;", "the contract holds a term that E-ACSL is known to evaluate wrongly"),
    "condition-left-out-of-an-exists": ("int f(const int *a, int n)", "requires 1 <= n <= 4 && \\valid_read(a + (0 .. n - 1)); assigns \\nothing; "
                                        "ensures (\\exists integer i; 0 <= i < n && n > 9 && a[i] == a[i]) ==> \\result == 1;", "return 0;",
                                        "the contract holds a term that E-ACSL is known to evaluate wrongly"),
    "variable-arguments": ("int f(int n, ...)", "assigns \\nothing; ensures \\result == 0;", "return n;", "Lean C makes no inputs for the parameters of f()"),
    "open-range": ("int f(int *p, int *q)", "requires \\separated(p + (0 ..), q); assigns \\nothing; ensures \\result == 0;", "return 1;", "e-acsl-gcc failed: unbounded ranges"),
    "logic-function-of-the-library": ("unsigned long f(const char *s)", "assigns \\nothing; ensures \\result == strlen(s);", "return 0;",
                                      "e-acsl-gcc failed: unbound logic function strlen"),
}

CONTRACT = "/*@ ensures \\result < n; */\nint __gen_e_acsl_f(unsigned int n)\n{\n  int __retres;\n  __retres = f(n);\n  {code}\n  return __retres;\n}\n"
BODY = "int g(int n)\n{\n  n = n / 2 * 3;\n  {code}\n  return (int)((unsigned int)n);\n}\n"
CLEAR_CODE = '__e_acsl_assert_register_int(& d,"n",0,(int)((unsigned int)n)); d.pred_txt = "n / 2 * 3; m"; __e_acsl_assert(n < 3,& d);'
DOUBTFUL_CODE = {
    "cast": "__e_acsl_assert((unsigned int)__retres < n,& d);",
    "quotient": "__gen_e_acsl_and = n / 2 * m < 3;",
    "remainder": "__gen_e_acsl_and = 4L - n % 2 < 3;",
    "bits": "__gen_e_acsl_and = (4 & n) * n < 3;",
}


def project(tmp_path, signature: str, contract: str, body: str, before: str = "", helpers: str = "") -> BackendContext:
    header = HEADER.format(before=before, contract=contract, signature=signature)
    source = SOURCE.format(helpers=helpers, signature=signature, body=body)
    return make_project(tmp_path, header=header, src=source, function="f", header_name="f.h")


def replayed(ctx: BackendContext) -> Replay:
    gate = wp_gate._WpRun(ctx)
    prepared = (gate._locate_framac, gate._read_inputs, gate._find_approved_contract, gate._prepare_run, gate._read_syntax_trees)
    assert first_stop(*prepared) is None
    return replay_contract(gate, {})


@pytest.mark.parametrize("name", sorted(WRONG))
def test_a_run_that_disagrees_with_the_contract_is_found(tmp_path, needs_framac, needs_bwrap, name):
    signature, contract, body, before, helpers, what, example = WRONG[name]
    found = replayed(project(tmp_path, signature, contract, body, before, helpers))
    assert found.disagreement is not None and what in found.disagreement.what, found
    assert example is None or found.input == example


@pytest.mark.parametrize("name", sorted(RIGHT))
def test_a_right_program_agrees_whatever_e_acsl_or_the_machine_cannot_do(tmp_path, needs_framac, needs_bwrap, name):
    signature, contract, body, before, helpers, evaluated = RIGHT[name]
    found = replayed(project(tmp_path, signature, contract, body, before, helpers))
    assert found.disagreement is None and found.problem is None and found.calls > 0, found
    assert found.ensures_evaluated == evaluated


@pytest.mark.parametrize("name", sorted(SAYS_NOTHING))
def test_without_a_legal_input_the_reason_is_named(tmp_path, needs_framac, needs_bwrap, name):
    signature, contract, body, reason = SAYS_NOTHING[name]
    found = replayed(project(tmp_path, signature, contract, body, HIDDEN))
    assert found.disagreement is None and found.calls == 0 and reason in found.problem, found


def test_code_that_e_acsl_computes_exactly_is_not_doubtful():
    text = CONTRACT.replace("{code}", CLEAR_CODE) + BODY.replace("{code}", f'd.file = "src/f.c"; d.line = 7; {CLEAR_CODE}')
    assert not doubtful_arithmetic(text, "", "") and not doubtful_arithmetic(text, "", "src/f.c:7")
    assert doubtful_arithmetic(text, "/w/checked.c:6:3: warning: conversion may change the sign of the result", "")
    assert not doubtful_arithmetic(text, "/w/checked.c:12:3: warning: conversion may change the sign of the result", "")


@pytest.mark.parametrize("name", sorted(DOUBTFUL_CODE))
def test_code_that_e_acsl_may_compute_wrongly_is_doubtful(name):
    code = DOUBTFUL_CODE[name]
    assert doubtful_arithmetic(CONTRACT.replace("{code}", code), "", "")
    inside = BODY.replace("{code}", f'd.file = "src/f.c"; d.line = 7; {code}')
    assert doubtful_arithmetic(inside, "", "src/f.c:7") and not doubtful_arithmetic(inside, "", "src/f.c:8")


def test_without_a_sandbox_no_call_is_generated(tmp_path, needs_framac):
    ctx = project(tmp_path, "int f(int n)", "assigns \\nothing; ensures \\result == n;", "return n;")
    unsandboxed = make_context(ctx.spec, ctx.project_root, tmp_path / "unsandboxed", VerifyOptions(sandbox_preference="none"))
    assert "refusing to execute untrusted programs" in replayed(unsandboxed).problem


def test_a_disagreement_ends_the_pass_with_the_input_and_the_clause(fake_framac, monkeypatch):
    found = Replay(calls=3, input="a = 1", disagreement=Disagreement("include/add.h", "makes the proved clause at include/add.h:5 false"))
    monkeypatch.setattr(contract_replay, "replay_contract", lambda gate, texts: found)
    res = wp_gate.run_wp(fake_framac(PASSING, PASS_CONSOLE))
    assert res.outcome is Outcome.INCONCLUSIVE
    assert "the proof and the compiled program disagree: the call with a = 1" in res.summary and "include/add.h:5 false" in res.summary
    assert [failure.kind for failure in res.failures] == ["unproved"] and res.details["contract_replay"]["input"] == "a = 1"


def test_the_scope_says_what_the_runs_compared():
    full = {"problem": None, "calls": 7, "calls_with_sanitizers": 6, "ensures_evaluated": 1, "ensures": 2}
    said = replay_statement("f", full)
    assert all(part in said for part in ("7 generated calls of f()", "1 of the 2 ensures clauses", "reported nothing in 6 such calls"))
    assert "did not run with AddressSanitizer and UndefinedBehaviorSanitizer (no clang)" in replay_statement("f", {**full, "problem": "no clang"})
    none = replay_statement("f", {**full, "calls": 0, "problem": "no input"})
    assert none == "the proof NOT compared with native runs (no input); this does not block the pass"
