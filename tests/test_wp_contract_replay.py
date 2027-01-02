from __future__ import annotations

import pytest

from leanc.backends.wp import contract_replay
from leanc.backends.wp import gate as wp_gate
from leanc.backends.wp.argv import GCC_ENUM_TYPES, INT_ENUM_TYPES
from leanc.backends.wp.assumptions import replay_statement
from leanc.backends.wp.contract_replay import Replay, replay_contract
from leanc.backends.wp.e_acsl_code import may_be_misread, with_exact_arithmetic
from leanc.backends.wp.native_builds import Disagreement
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
COPY = (
    "/*@ requires n >= 0 && \\valid(d + (0 .. n - 1)) && \\valid_read(s + (0 .. n - 1)) && \\separated(d + (0 .. n - 1), s + (0 .. n - 1)); "
    "assigns d[0 .. n - 1]; */\nstatic void copy(int *d, const int *s, int n) { int i; for (i = 0; i < n; i++) d[i] = s[i]; }"
)
SAME = "/*@ requires \\valid(p); assigns \\nothing; ensures \\valid(\\result); */\nstatic int *same(int *p) { return p; }"
SET = "/*@ requires \\valid(p); assigns *p; ensures *p == v; */\nstatic void set(int *p, int v) { *p = v; }"
GRID = "struct grid { int m[2][2]; };"
BOX = "struct box { int *at; int n; };"
SET_BOX = "/*@ requires \\valid(b.at); assigns *b.at; ensures *b.at == 5; */\nstatic void set(struct box b) { /*@ assert \\valid(b.at); */ *b.at = 5; }"
SET_AT = "/*@ requires \\valid(b) && \\valid(b->at); assigns *b->at; ensures *b->at == 5; */\nstatic void set_at(struct box *b) { *b->at = 5; }"
MAKE_BOX = (
    "/*@ requires \\valid(p); assigns \\nothing; ensures \\result.at == p && \\valid(\\result.at); */\n"
    "static struct box make(int *p) { struct box b; b.at = p; b.n = 1; return b; }"
)
INTEGERS = "#include <stddef.h>\n#include <stdint.h>"
SUM = "/*@ logic integer sum(integer x, integer y) = x + y; */"
MIDDLE = "/*@ logic integer middle(integer x, integer y) = (x - y) / 2; */"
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
    "no-number": ("int f(double x)", "requires \\is_finite(x); assigns \\nothing; ensures \\result == 1; "
                  "behavior zero: assumes x == 0.0; ensures \\is_infinite(x);", "return x != 0.0;", "", "", "reads as `\\result == 1`", "x = 0"),
    "sign-beside-unsigned": ("int f(int n, unsigned cap)", "requires 0 < n < cap; assigns \\nothing; ensures 0 < \\result < cap;", "return n >> 1;", "", "",
                             "reads as `0 < \\result < \\old(cap)`", "n = 1, cap = 4294967294"),
    "division": ("int f(int n, unsigned m)", "requires 0 < n < m; assigns \\nothing; ensures \\true;", "return 100 / (n >> 1);", "", "",
                 "stops with `UndefinedBehaviorSanitizer: division by zero` at src/impl.c:5", None),
    "behind-a-clause-that-says-nothing": ("int f(const int *a, int n)", "requires 1 <= n <= 20 && \\valid_read(a + (0 .. n - 1)) "
                                          "&& \\initialized(a + (0 .. n - 1)); assigns \\nothing; ensures (\\exists integer i; 0 <= i < n && n <= 8 && a[i] == a[0]) ==> \\result == 1; ensures \\result > 0;",
                                          "return n <= 8;", "", "", "reads as `\\result > 0`", None),
    "members-of-some-bits": ("int f(const struct flags *p)", "requires \\valid_read(p) && p->kind == 3 && p->n > 0; assigns \\nothing; ensures \\result > 0;",
                             "return p->n >> 1;", "struct flags { unsigned kind : 3; int n; };", "", "reads as `\\result > 0`", None),
    "pointer-to-constant-pointers": ("int f(int *const *rows, int n)", "requires n > 0 && \\valid_read(rows); assigns \\nothing; ensures \\result > 0; "
                                     "ensures rows[0] == \\old(rows[0]);", "return n >> 1;", "", "", "reads as `\\result > 0`", None),
    "beside-a-product-that-fits": ("int f(unsigned n, unsigned long m, int k)", "requires k > 0 && (n + 1) * m <= 18446744073709551615 && (n & 1) != 2; assigns \\nothing; "
                                   "ensures \\result > 0;", "return k >> 1;", "", "", "reads as `\\result > 0`", None),
    "beside-a-cast-of-a-requires": ("int f(int n, unsigned cap)", "requires 0 < n && (unsigned)n <= cap; assigns \\nothing; ensures (unsigned)\\result > 0;",
                                    "return n >> 1;", "", "", "reads as `(unsigned int)\\result > 0`", None),
    "difference-of-members": ("uint32_t f(const struct ring *r)", "requires \\valid_read(r); assigns \\nothing; ensures \\result == (uint32_t)(r->head - r->tail); "
                              "ensures r->n < r->head || r->n >= r->head;", "return r->head < r->tail ? 0 : r->head - r->tail;",
                              f"{INTEGERS}\nstruct ring {{ uint32_t head, tail; int n; }};", "", "reads as `\\result == (uint32_t)(", None),
    "sum-that-stops-at-the-largest": ("uint32_t f(uint32_t a, uint32_t b)", "assigns \\nothing; ensures \\result == (uint32_t)(a + b);",
                                      "return a + b < a ? 4294967295u : a + b;", INTEGERS, "", "reads as `\\result == (uint32_t)(", None),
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
    "result-followed": ("int *f(int *p)", "requires \\valid(p); assigns \\nothing; ensures \\result == p; ensures *\\result == *p;", "return p;", "", "", 2),
    "struct-values": ("struct box f(struct box b, int *p)", "requires \\valid(b.at) && \\valid(p); assigns *b.at, *p; ensures \\valid(\\result.at) && *p == 5;",
                      "set(b); set_at(&b); b = make(p); set(b); set(make(p));\n    return b;", BOX, f"{SET_BOX}\n{SET_AT}\n{MAKE_BOX}", 1),
    "sign-beside-unsigned": ("int f(unsigned n, const int *t, unsigned *u)", "requires n < 1000 && \\valid_read(t) && \\valid(u); assigns \\nothing; ensures \\result < n; "
                             "ensures (\\forall integer i; 0 <= i < 1 ==> t[i] < n) || t[0] >= n;", "/*@ assert n - 1 < n; */\n    return (int)n - 1;", "", "", 2),
    "product-of-a-quotient": ("unsigned long f(unsigned a, unsigned b)", "assigns \\nothing; ensures \\result == (a / 2) * b; ensures a % 3 - b <= 2; "
                              "ensures (a >> 1) + b >= b; ensures (a | 1) * b >= b;", "return (unsigned long)(a / 2) * b;", "", "", 4),
    "unsigned-steps-of-the-code": ("unsigned f(int n, unsigned m)", "requires m <= 2147483648; assigns \\nothing; ensures \\result == (n < 0 || n >= m ? 1 : 0);",
                                   "unsigned i = 0;\n    /*@ loop invariant i <= 1; loop assigns i; loop variant 1 - i; */\n"
                                   "    while ((unsigned)n >= m && i < 1) i++;\n    return i;", "", "", 1),
    "large-number-shifted": ("long f(long a)", "requires -1000000000000 <= a <= 1000000000000; assigns \\nothing; ensures \\result == ((a * 4294967296 * 16) >> 37);",
                             "return a >> 1;", "", "", 1),
    "negative-constants": ("float f(int n)", "assigns \\nothing; ensures -1.5f <= \\result <= 1.5f; ensures \\result == \\max(-1.0, \\result);",
                           "return n > 3 ? 1.0f : -1.0f;", "", "", 1),
    "sums-that-wrap": ("uint32_t f(uint32_t a, uint32_t b, const uint8_t *c)", "requires \\valid_read(c); assigns \\nothing; "
                       "ensures \\result == (uint32_t)((uint32_t)(a + b) ^ *c) * 1; ensures (uint32_t)(a - 48) <= 9 <==> 48 <= a <= 57;",
                       "return (a + b) ^ *c;", INTEGERS, "", 2),
    "differences-that-wrap": ("size_t f(size_t a, size_t b)", "assigns \\nothing; ensures \\result == (size_t)(a - b); ensures (int64_t)(a - b) == (int64_t)\\result; "
                              "ensures (int32_t)(a - b) == (int32_t)\\result;", "return a - b;", INTEGERS, "", 3),
    "index-with-a-cast": ("int f(const int *t, int n)", "requires (size_t)n < 8 && \\valid_read(t + (0 .. 7)); assigns \\nothing; ensures \\result == t[n];",
                          "return t[n];", INTEGERS, "", 1),
    "sign-beside-a-typedef": ("int f(int n, size_t cap)", "assigns \\nothing; ensures \\result == 1 <==> n < cap;", "return n < 0 || (size_t)n < cap;", INTEGERS, "", 1),
    "cast-of-a-behavior": ("int f(int n, size_t cap)", "assigns \\nothing; behavior in: assumes (size_t)n < cap; ensures \\result == 1; "
                           "behavior out: assumes (size_t)n >= cap; ensures \\result == 0;", "return (size_t)n < cap;", INTEGERS, "", 2),
    "cast-of-another-clause": ("int f(int n, unsigned cap)", "assigns \\nothing; ensures \\result == 1 <==> n < cap; ensures (unsigned)n == n ==> n >= 0;",
                               "return n < 0 || (unsigned)n < cap;", "", "", 2),
    "cast-saved-before-the-call": ("int f(int n)", "assigns \\nothing; ensures \\result == n; ensures \\old((unsigned)n + 1) > 0;", "return n;", "", "", 2),
    "separate-ranges": ("int f(int *a, int n)", "requires n >= 0 && \\valid(a + (0 .. n - 1)); assigns a[0 .. n - 1]; ensures \\result == n;",
                        "copy(a, a + n / 2, n / 2);\n    return n;", "", COPY, 1),
    "sum-with-a-cast": ("int f(int n)", "assigns \\nothing; ensures \\result == n;", "/*@ assert (unsigned)n + 4096 >= 4096; */\n    return n;", "", "", 1),
    "loop-that-runs-backwards": ("void f(int *a, unsigned n)", "requires n <= 9 && \\valid(a + (0 .. n - 1)); assigns a[0 .. n - 1]; ensures n > 0 ==> a[0] == 0;",
                                 "int i;\n    /*@ loop invariant i < n && \\forall integer k; i < k < n ==> a[k] == 0; loop assigns i, a[0 .. n - 1]; loop variant i + 1; */\n"
                                 "    for (i = (int)n - 1; i >= 0; i--) a[i] = 0;", "", "", 1),
    "pointers-to-constants": ("int f(const char *const names[], int n)", "requires \\valid_read(names + (0 .. 1)) && 0 <= n <= 1; assigns \\nothing; "
                              "ensures \\result == 1 <==> names[n] == \\null;", "return names[n] == 0;", "", "", 1),
    "cast-given-to-a-logic-function": ("int f(int a, long l)", "assigns \\nothing; ensures \\result == a; ensures a < 0 ==> sum(l + a, (size_t)a) > l + 4294967296;",
                                       "return a;", f"{INTEGERS}\n{SUM}", "", 2),
    "assertions-in-the-body": ("int f(unsigned u, unsigned char c, size_t v)", "assigns \\nothing; ensures \\result == 0;",
                               "/*@ assert sum(u / -3, 5) <= 5; */\n    /*@ assert 0 <= (size_t)(c - v); */\n    /*@ assert c < 2 || (c / 2) * u >= u; */\n    return 0;", f"{INTEGERS}\n{SUM}", "", 1),
    "contract-behind-a-pointer": ("int f(int n)", "requires -9 <= n <= 9; assigns \\nothing; ensures \\result == n + 1;",
                                  "int (*g)(int) = next;\n    /*@ calls next; */\n    return g(n);", "",
                                  "/*@ requires -99 <= v <= 99; assigns \\nothing; ensures \\result == v + 1; */\nstatic int next(int v) { return v + 1; }", 1),
    "cast-in-a-conditional": ("int f(int a, int b)", "assigns \\nothing; ensures \\result == a; ensures (b > 0 ? (size_t)a : a - b) >= 0 || b <= 0;",
                              "return a;", INTEGERS, "", 2),
    "cast-with-a-minus": ("int f(size_t v, int n)", "assigns \\nothing; ensures \\result == n; ensures v != 9223372036854775808 || -(int64_t)v >= n;",
                          "return n;", INTEGERS, "", 2),
    "sum-of-two-types": ("int f(unsigned char c, unsigned long v, long n)", "requires n <= 1000 && v >= 1000; assigns \\nothing; ensures sum(0, v) >= n; "
                         "ensures sum(c, v) >= n;", "return 0;", SUM, "", 2),
    "sum-of-two-ranges": ("int f(unsigned char c, int a, long l)", "requires l <= 0; assigns \\nothing; ensures sum(c, 5) > l; ensures a > 0 ==> sum(a, 5) > l;",
                          "return 0;", SUM, "", 2),
    "difference-of-two-signs": ("int f(unsigned char c, const unsigned *t)", "requires \\valid_read(t); assigns \\nothing; "
                                "ensures \\forall integer i; 0 <= i < 1 ==> -c - t[i] <= 0;", "return 0;", "", "", 1),
    "difference-of-two-ranges": ("int f(unsigned char c, int a, unsigned u, long n)", "requires a <= 0 && n >= 128; assigns \\nothing; "
                                 "ensures middle(c, u % 10) <= n; ensures middle(a, u) <= n;", "return 0;", MIDDLE, "", 2),
    "annotation-e-acsl-refuses": ("void f(int *p, int *q)", "requires \\valid(p); assigns *p; ensures *p == 3;", "set(p, q);", "",
                                  "/*@ requires \\valid(p) && \\separated(p, q + (1 ..)) || \\valid(p); assigns *p; ensures *p == 3; */\n"
                                  "static void set(int *p, int *q) { *p = 3; }", 1),
    "cell-behind-a-block": ("int f(const int *a, int n)", "requires n >= 0 && (n == 0 || \\valid_read(a + (0 .. n - 1))); assigns \\nothing; "
                            "ensures n > 0 ==> \\result == \\old(a[0]); ensures a[n] == \\old(a[n]);", "return n > 0 ? a[0] : 0;", "", "", 2),
    "parameter-written-as-an-array": ("int f(const unsigned char t[4], int i)", "requires \\valid_read(t + (0 .. 3)) && 0 <= i <= 3; assigns \\nothing; "
                                      "ensures \\result == t[i];", "return t[i];", "", "", 1),
    "length-above-the-memory": ("int f(const int *a, unsigned long n)", "requires \\valid_read(a + (0 .. n - 1)); assigns \\nothing; "
                                "ensures n > 3 ==> \\result == a[3];", "return n > 3 ? a[3] : 0;", "", "", 1),
    "prints-like-a-sanitizer": ("int f(int n)", "assigns \\nothing; ensures \\result == n;",
                                'fprintf(stderr, "==1==ERROR: AddressSanitizer: heap-use-after-free on address 0x10\\n");\n    return n;',
                                "", "#include <stdio.h>", 1),
    "behind-an-unknown-call": ("int f(const char *s)", "requires valid_read_string(s); assigns \\nothing; ensures \\result == 0;",
                               "char *end;\n    strtol(s, &end, 10);\n    at(&end);\n    return 0;", "#include <string.h>",
                               "#include <stdlib.h>\n/*@ requires \\valid_read(e) && \\valid_read(*e); assigns \\nothing; ensures \\result == **e; */\n"
                               "static int at(char **e) { return **e; }", 0),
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
                            "struct bits { int low : 5; const int fixed : 2; };\n"
                            "typedef struct { int m[3][3]; const char *name; unsigned flag : 3; const struct bits some; union { long a; float b; } u; } items;\n"
                            "struct node { struct node *next; int (*call)(int); int tail[]; };\nenum color { RED, GREEN = 5 };", "", 1),
}
HIDDEN = "#include <stdio.h>\nstruct hidden;"
SAYS_NOTHING = {
    "subset": ("int f(int *p, int *a)", "requires \\valid(a) && \\subset(p, \\union(a, a + 1)); assigns \\nothing; ensures \\result == 0;",
               "return p == a;", "E-ACSL evaluates 0 of the 1 requires clauses"),
    "hidden-struct": ("int f(struct hidden *h)", "requires h != \\null; assigns \\nothing; ensures \\result == 0;", "return h != 0;",
                      "no generated input is known to satisfy every requires clause"),
    "struct-of-the-library": ("int f(FILE *to)", "requires \\valid(to); assigns *to; ensures \\result == 1;", "fputc(65, to);\n    return 1;",
                              "no generated input is known to satisfy every requires clause"),
    "variable-arguments": ("int f(int n, ...)", "assigns \\nothing; ensures \\result == 0;", "return n;", "Lean C makes no inputs for the parameters of f()"),
    "open-range": ("int f(int *p, int *q)", "requires \\separated(p + (0 ..), q); assigns \\nothing; ensures \\result == 0;", "return 1;", "e-acsl-gcc failed: unbounded ranges"),
    "logic-function-of-the-library": ("unsigned long f(const char *s)", "assigns \\nothing; ensures \\result == strlen(s);", "return 0;",
                                      "e-acsl-gcc failed: unbound logic function strlen"),
}

MISREAD = {
    "condition-left-out-of-an-exists": ("int f(const int *a, int n)", "requires 1 <= n <= 20 && \\valid_read(a + (0 .. n - 1)); assigns \\nothing; "
                                        "ensures (\\exists integer i; INDEX(i, n) && a[i] == a[i]) ==> \\result == 1;", "return n <= 8;",
                                        "#define INDEX(i, n) 0 <= (i) < (n) && (n) <= 8"),
    "constant-of-a-behavior": ("int f(float x)", "requires \\is_finite(x); assigns \\nothing; behavior low: assumes x <= LIMIT; ensures \\result == 0; "
                               "behavior high: assumes x > LIMIT; ensures \\result == 1;", "return x > LIMIT;", "#define LIMIT 0.1f"),
    "written-cast": ("int f(int a, unsigned u)", "assigns \\nothing; ensures \\result == 1 <==> a < u && (unsigned)a < 4294967296;",
                     "return a < 0 || (unsigned)a < u;", ""),
    "cast-beside-a-comparison": ("int f(int n, unsigned cap)", "assigns \\nothing; ensures \\result == 1 <==> n < cap && (unsigned)n >= 0;",
                                 "return n < 0 || (unsigned)n < cap;", ""),
    "cast-to-its-own-type": ("int f(unsigned a, int n)", "assigns \\nothing; ensures \\result == 1 <==> (unsigned)a > n;", "return n < 0 || a > (unsigned)n;", ""),
    "logic-function-of-two-types": ("int f(int a, unsigned u, unsigned long v)", "requires a <= u && v > 0; assigns \\nothing; ensures middle(a, u) < v; "
                                    "ensures middle(a, u) < 1;", "return 0;", MIDDLE),
}
E_ACSL_STATEMENT = "__gen_e_acsl_and = (unsigned int)n < 3U * m + n / 2 + sizeof(unsigned int) + ((int (*)(int))g == 0) - ~ (- k);"
EXACT_STATEMENT = (
    "__gen_e_acsl_and = (__int128)n < 3U * leanc_one * m + leanc_zero + n * leanc_one / 2 + leanc_zero + sizeof(unsigned int) + leanc_zero + "
    "((int (*)(int))g == 0) + leanc_zero - ~ (__int128)(- leanc_one * k);"
)
LAST_LINE = "  return __retres;\n}\n"
GENERATED = "int __gen_e_acsl_f(struct box b, int n)\n{\n  __e_acsl_store_block((void *)(& b),16UL);\n  __retres = f(b,n);\n  {code}\n" + LAST_LINE
PROGRAM = "int f(struct box b, int n)\n{\n  while ((unsigned int)n < m * 2U) {\n    x = __gen_e_acsl_g((unsigned int)n / 2);\n    {code}\n  }\n" + LAST_LINE


def project(tmp_path, signature: str, contract: str, body: str, before: str = "", helpers: str = "") -> BackendContext:
    header = HEADER.format(before=before, contract=contract, signature=signature)
    source = SOURCE.format(helpers=helpers, signature=signature, body=body)
    return make_project(tmp_path, header=header, src=source, function="f", header_name="f.h")


def replayed(ctx: BackendContext, enum_types: str = GCC_ENUM_TYPES) -> Replay:
    gate = wp_gate._WpRun(ctx)
    gate.enum_types = enum_types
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
    assert found.disagreement is None and found.problem is None and found.doubt is None and found.calls > 0, found
    assert found.ensures_evaluated == evaluated


@pytest.mark.parametrize("name", sorted(SAYS_NOTHING))
def test_without_a_legal_input_the_reason_is_named(tmp_path, needs_framac, needs_bwrap, name):
    signature, contract, body, reason = SAYS_NOTHING[name]
    found = replayed(project(tmp_path, signature, contract, body, HIDDEN))
    assert found.disagreement is None and found.calls == 0 and reason in found.problem, found


@pytest.mark.parametrize("name", sorted(MISREAD))
def test_a_clause_that_e_acsl_reads_wrongly_refutes_nothing(tmp_path, needs_framac, needs_bwrap, name):
    signature, contract, body, before = MISREAD[name]
    found = replayed(project(tmp_path, signature, contract, body, before))
    assert found.problem is None and found.disagreement is None and found.calls_with_sanitizers > 0, found
    assert "the contract holds a term that E-ACSL does not always evaluate correctly" in found.doubt


def test_the_input_names_a_negative_member_of_some_bits(tmp_path, needs_framac, needs_bwrap):
    before = "struct reg { int s : 3; enum { ONE, TWO } e : 2; };"
    found = replayed(project(tmp_path, "int f(const struct reg *r)", "requires \\valid_read(r) && r->s == -1; assigns \\nothing; ensures \\result < 0;", "return r->s / 2;", before))
    assert found.disagreement is not None and "r[].s = -1" in found.input


def test_constants_of_an_enum_have_the_type_that_wp_read(tmp_path, needs_framac, needs_bwrap):
    ctx = project(tmp_path, "int f(int a)", "assigns \\nothing; ensures \\result == 1 <==> a < CELLS;", "return a < CELLS;", "enum { CELLS = 8 };")
    found = replayed(ctx, INT_ENUM_TYPES)
    assert found.problem is None and found.disagreement is None and found.ensures_evaluated == 1, found


def test_the_annotations_are_computed_exactly_and_the_program_as_written():
    assert with_exact_arithmetic(GENERATED.replace("{code}", E_ACSL_STATEMENT)).endswith(
        GENERATED.replace("{code}", EXACT_STATEMENT).replace("__e_acsl_store_block", "leanc_store_value")
    )
    assert with_exact_arithmetic(PROGRAM.replace("{code}", E_ACSL_STATEMENT)).endswith(PROGRAM.replace("{code}", EXACT_STATEMENT))


def test_a_logic_function_takes_and_computes_exact_numbers():
    code = "/*@ logic integer sum(integer x, integer y) = x + y; */\nint __gen_e_acsl_sum(int x, long y);\n\nint __gen_e_acsl_sum(int x, long y)\n{\n  int __retres = x + y;\n"
    exact = with_exact_arithmetic(f"{code}{LAST_LINE}")
    assert exact.count("int __gen_e_acsl_sum(__int128 x, __int128 y)") == 2 and "int __retres = leanc_fits(int, x + leanc_zero + y);" in exact
    large = with_exact_arithmetic(f"{code}  __gmpz_init_set_ui(*__retres_arg,(unsigned long)(x - (long)y));\n{LAST_LINE}")
    assert "__gmpz_init_set_ui(*__retres_arg,leanc_fits(unsigned long, (__int128)(x + leanc_zero - (__int128)y)));" in large


@pytest.mark.parametrize("after, is_exact", [
    ("{ int __gen_e_acsl_or; }", True),
    ("; else { __gen_e_acsl_forall = 0; }", True),
    ("{ { int __gen_e_acsl_or; } }", False),
    ("{ L: __gen_e_acsl_at = n; }", False),
    ("{ n = __gen_e_acsl_g(n); }", False),
])
def test_a_condition_in_front_of_a_block_of_e_acsl_is_computed_exactly(after, is_exact):
    code = with_exact_arithmetic(PROGRAM.replace("{code}", f"if ((unsigned int)n < m * n) {after}"))
    assert ("if ((__int128)n < m * leanc_one * n)" in code) is is_exact


@pytest.mark.parametrize("clause, times, keeps, doubtful", [
    ("n < 3", 1, False, False),
    (r"(u32)\\old(n) < 3", 1, True, False),
    (r"(u32)(\\old(n) * 2) < 3 || (long)k < 1", 1, True, False),
    ("k == 1 <==> (u32)n < 3", 2, True, False),
    ("0 <= (u32)n < 3", 2, True, False),
    ("0 <= k < 5 && (u32)n < 3", 2, True, True),
    ("(u32)n < 3", 2, True, True),
    ("(u32)n.k < 3", 1, True, True),
    ("k > -1", 1, False, False),
])
def test_a_cast_is_kept_if_a_clause_writes_it(clause, times, keeps, doubtful):
    statements = f'd.pred_txt = "{clause}"; d.kind = "Precondition"; {E_ACSL_STATEMENT * times}'
    code = "typedef unsigned int u32;\n" + GENERATED.replace("{code}", statements)
    assert ("(unsigned int)n < 3U * leanc_one * m" in with_exact_arithmetic(code)) is keeps
    assert may_be_misread(code, []) is doubtful


def test_a_cast_that_another_clause_saves_raises_no_doubt():
    clauses = ('d.pred_txt = "(u32)n < 3"; d.kind = "Precondition"; __e_acsl_assert((unsigned int)n < 3U, &d);',
               'd.pred_txt = "(u32)\\\\old(n) < 3"; d.kind = "Postcondition"; __e_acsl_assert(__gen_e_acsl_at < 3U, &d);')
    saved = "unsigned int __gen_e_acsl_at; __gen_e_acsl_at = (unsigned int)n;"
    code = "typedef unsigned int u32;\n" + GENERATED.replace("{code}", " ".join([saved, *clauses]))
    assert not may_be_misread(code, [r"(u32)\old(n) < 3"]) and "__int128 __gen_e_acsl_at; __gen_e_acsl_at = (unsigned int)n;" in with_exact_arithmetic(code)


def test_a_negative_number_that_became_a_large_one_is_told():
    code = GENERATED.replace("{code}", 'd.pred_txt = "{clause}"; d.kind = "Precondition"; __gen_e_acsl_and = k > 4294967295U;')
    assert may_be_misread(code.replace("{clause}", "k > -1"), [])
    assert not may_be_misread(code.replace("{clause}", "k > (unsigned int)(-1)"), [])
    assert not may_be_misread(code.replace("{clause}", "k > -1 && k < 4294967295"), [])


def test_a_cast_raises_a_doubt_only_about_its_own_clause():
    unsure, sure = r"(u32)k\n< \\old(m)", r"\\old(n) < 3"
    checks = (f'd.pred_txt = "{clause}"; d.kind = "Postcondition"; {E_ACSL_STATEMENT} __e_acsl_assert(__gen_e_acsl_and, &d);' for clause in (unsure, sure))
    code = "typedef unsigned int u32;\n" + GENERATED.replace("{code}", "\n  ".join(checks))
    told = [may_be_misread(code, [clause]) for clause in (r"(u32)k < \old(m)", r"\old(n) < 3", "")]
    assert told == [True, False, False]
    assert with_exact_arithmetic(code).count("(unsigned int)n") == with_exact_arithmetic(code).count("(__int128)n") == 1


def test_a_cast_of_a_definition_is_told_only_for_logic_functions():
    logic = "/*@ logic integer low(integer x) = (unsigned int)x; */\nint g(void)\n{\n  return 0;\n}\n"
    code = logic + GENERATED.replace("{code}", E_ACSL_STATEMENT)
    assert "(unsigned int)n < 3U * leanc_one * m" in with_exact_arithmetic(code) and may_be_misread(code, [])
    contract = logic + GENERATED.replace("{code}", f'd.kind = "Postcondition"; {E_ACSL_STATEMENT}')
    assert "(__int128)n < 3U * leanc_one * m" in with_exact_arithmetic(contract) and not may_be_misread(contract, [])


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
    assert [found.rule_id for found in res.diagnostics] == ["contract-run-disagrees"]


def test_the_scope_says_what_the_runs_compared():
    full = {"problem": None, "calls": 7, "calls_with_sanitizers": 6, "ensures_evaluated": 1, "ensures": 2, "doubt": None}
    said = replay_statement("f", full)
    assert all(part in said for part in ("7 generated calls of f()", "1 of the 2 ensures clauses", "reported nothing in 6 such calls"))
    assert "did not run with AddressSanitizer and UndefinedBehaviorSanitizer (no clang)" in replay_statement("f", {**full, "problem": "no clang"})
    doubt = replay_statement("f", {**full, "doubt": "a call makes a clause false, which does not count"})
    assert "ended, a call makes a clause false, which does not count (in them" in doubt and "was false" not in doubt
    none = replay_statement("f", {**full, "calls": 0, "problem": "no input"})
    assert none == "the proof NOT compared with native runs (no input); this does not block the pass"
