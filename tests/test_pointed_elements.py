from __future__ import annotations

import pytest
from check_agreement_support import checked_text
from handed_arrays_support import ANY_POINTED_ARRAY, DECLARATIONS, wrongly_judged
from record_layout_support import SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.array_indexes import TWO_TYPES_OF_ONE_NAME
from leanc.rules.inserted_checks import OUTSIDE_THE_POINTED_ARRAY

pytestmark = pytest.mark.usefixtures("needs_clang")

SHAPE, ALL, NONE = "struct shape s = {0}; ", (lambda b: True), (lambda b: False)
ELEMENTS = {
    "store@(p->name, text, b);": lambda b: b > 4, "step@(p->name, text);": lambda b: b > 3, "step@(place@(p, 1), text);": lambda b: b > 7, "(void)count@(p->name);": NONE,
    "memset(p->name, 1, 4); p->full[b - 1] = 0; (void)count@(p->name);": ALL, "(void)sum@(p->name, b);": lambda b: b > 4, "(void)sum@(p, 12); (void)sum@(&p->id, 4);": NONE,
    f"{SHAPE}(void)total@(s.at, b);": lambda b: b > 3, f"{SHAPE}(void)total@(s.at + 1, b & 3);": lambda b: b & 3 == 3,
    f"{SHAPE}zero@(s.cells[0], b);": lambda b: b > 6, f"{SHAPE}zero@(&s.cells[1][0], b);": lambda b: b > 3, "mark@(p->rows, b % 5);": lambda b: b == 4, "mark@(p->rows + 1, b % 4);": lambda b: b % 4 == 3,
    "cell@(p->rows, b + 6);": lambda b: b > 5, "char *one = p->name, *two = one, *at = two; at[b - 1] = 0;": lambda b: b > 4,
    "char *at, *two, *one = p->name; two = one; at = two; at[b - 1] = 0;": lambda b: b > 4,
    "swap@(p->name + b, p->full);": lambda b: b > 3, "swap@(&p->name[3], &p->full[b - 1]);": NONE,
    "char *at = p->name; at[b - 1] = 0;": lambda b: b > 4, "char *at = p->name + b; at[-1] = 0;": lambda b: b > 4, "char *at = p->full + b; *--at = 0; at[-1] = 0;": lambda b: b < 2,
    "struct { unsigned n : 3; } k = {b & 7}; char *at = p->name; at[k.n] = 0; (b & 3)[at] = 0;": lambda b: 3 < b < 8, "char *at = p->name; (b - 1)[at] = 0;": lambda b: b > 4,
    "*(p->name + b) = 0;": lambda b: b > 3, "*(b & 1 ? p->name + b : p->full) = 0;": lambda b: b in (5, 7), "*place@(p, 0) = 0; *(place@(p, 0) + b) = 0;": lambda b: b > 3,
    "char *one = p->name, *two = p->full; *(b & 1 ? one + b : two + b) = 0;": lambda b: b in (5, 7, 8), "char *one = p->name, *two = p->full; (b & 1 ? one : two)[b] = 0;": lambda b: b in (5, 7, 8),
    "char *at = p->name; int i = b - 1; at[i++] = 0;": lambda b: b > 4, "char *at = p->name; unsigned long n = b; at[n - 2] = 0;": lambda b: b in (1, 6, 7, 8), "char *at; *(at = p->name + b) = 0;": lambda b: b > 3,
    f"{SHAPE}struct point *at = s.at; (at + b)->x = 1;": lambda b: b > 2, f"{SHAPE}struct point *at = s.at; at[b].y = 1;": lambda b: b > 2, f"{SHAPE}struct point *at = &s.at[1]; at += b - 1; at->x = 0;": lambda b: b > 2,
    "char (*rows)[4] = p->rows; rows[b - 1][0] = 1;": lambda b: b > 3, "char (*rows)[4] = p->rows; rows += b - 1; (*rows)[2] = 1;": lambda b: b > 3, "char *at = p->name; at[b] += 1; at[0]++;": lambda b: b > 3,
    "char *at = p->name; char *end = &at[b]; unsigned long n = sizeof(at[b]); (void)end; (void)n;": NONE, f"{SHAPE}struct point *at = s.at; int *y = &at[b].y; (void)y;": lambda b: b > 2, f"{SHAPE}struct point *at = s.at; int *x = &(at + b)->x; (void)x;": lambda b: b > 2,
    "struct node n = {\"ab\", 5}; node@(n.key)->value = b; struct node *m = (struct node *)n.key; m->value = b;": NONE, "of@(p->full)->last = b;": NONE, "struct node n = {\"ab\", 5}; struct { struct node list[2]; int end; } two = {0}; touch@(two.list); touch@((struct node *)n.key); either@(two.list, 0)->value = either@(0, n.key)->value;": NONE,
    "char *key = p->full; ((struct item *)(key - __builtin_offsetof(struct item, full)))->last = b;": NONE, "struct node n = {\"ab\", 5}; char *at = (char *)(struct node *)n.key; at[b - 1] = 0;": NONE,
    "struct pool q = {0}; struct point *at = take@(&q, sizeof *at), *next = take@(&q, sizeof *at); at->x = next->y = b;": NONE, "struct pool q = {0}; char *at = take@(&q, 16); at[15 + b] = 0;": ALL,
    "struct flexible *f = (struct flexible *)big; char *at = f->data; at[b] = 0;": NONE, f"{SHAPE}char *at = s.mark.bytes; at[b - 1] = 1;": lambda b: b > 4,
    "char (*rows)[4] = (char (*)[4])big; char *at = rows[0]; at[b + 8] = 1;": NONE, "char *at = p->name; at = big; at[b + 8] = 0;": NONE, "char *at = big; if (b > 4) at = p->name; at[b] = 0;": lambda b: b > 4,
    "char *at = p->name; if (b < 4 && at[b]) big[0] = 1;": NONE, "const char *at = p->name; __CPROVER_assume(at[b] != 1);": NONE, "char *at = p->name; big[0] = b < 4 ? at[b] : 0;": NONE,
    "(&p->name[0])[b - 1] = 0;": lambda b: b > 4, "((unsigned char *)p->name)[b - 1] = 0;": lambda b: b > 4, "(p->name + 1)[b - 1] = 0;": lambda b: b > 3, "place@(p, b & 1)[b - 1] = 0;": lambda b: b in (6, 8),
    f"{SHAPE}(s.at + 1)[b - 1].y = 0;": lambda b: b > 2, "(b & 1 ? p->name : big)[b] = 0;": lambda b: b in (5, 7), "char *at = p->name; int i = 0; (at + i++)[b - 1] = 0; at[i + 2] = 0;": lambda b: b > 4,
    f"{SHAPE}struct point *made = 0, *at = b & 1 ? s.at : (made = malloc(9 * sizeof *made)); at[b].x = 0;": lambda b: b in (3, 5, 7), "char (*rows)[4] = p->rows; (rows + 1)[b - 1][0] = 1;": lambda b: b > 2,
    "({ char *own = p->name; own; })[b - 1] = 0;": lambda b: b > 4, "*({ char *own = p->name; own + b; }) = 0;": lambda b: b > 3, "same@(same@(p->name))[b - 1] = 0;": lambda b: b > 4, "(p->name + 2)[((int[]){0, 1, 2})[b % 3]] = 0;": lambda b: b % 3 == 2,
    "struct { enum color { RED, BLUE } c[2]; int z; } f = {{RED}, 1}; f.z = (&f.c[0])[b & 1] == BLUE;": NONE, "struct { _Bool on[2]; int z; } f = {{0}, 1}; if ((&f.on[0])[b & 1]) f.z = 2;": NONE,
    "struct node n = {\"ab\", 5}, *all[2] = {&n, &n}; struct { struct node *list[2]; int end; } two = {{&n, &n}}; (void)&all[b & 1]->value; (void)&(&two.list[0])[b & 1]->key;": NONE,
    "typedef enum { OFF, ON } state; struct { state on[4]; int end; } f = {{OFF}, 1}; void *raw = f.on; state *at = raw; at[b - 1] = ON;": lambda b: b > 4,
    "*&*(struct inner){\"in\"}.code = 1;": NONE, "((struct inner){\"in\"}.code + 1)[b & 1] = 1;": NONE, "char *at = (struct inner){\"in\"}.code; at[b - 1] = 0;": lambda b: b > 4, "char *at = p->name, **to = &at; *to = big; at[b + 8] = 0;": NONE,
}
UNCHANGED = (
    "d[k] = 0;", "*d = 0;", "p->name[k] = 0;", "p->last = k;", "char *at = p->name; d = at;", "char *at = &p->name[k]; d = &at[1];", "char *at = p->name; k = sizeof(at[k]) + sizeof *at;", "struct item *q = p; q->last = k;",
    "int *at = &p->last; *at = k;", "k = *((struct inner){\"in\"}.code + k);", "*p->name = 0; p->rows[k][1] = (*p->rows)[2];", "__CPROVER_assume(*(p->name + k) == 0);",
)
SOURCE = """#include <string.h>
struct w_line {{ char mark[2]; char name[4]; char full[12]; }};
static void w_copy(char *to, const char *from)
{{
    while ((*to++ = *from++) != 0) {{
    }}
}}
static unsigned w_named(size_t count)
{{
    struct w_line line = {{"", "", "Ada"}};
    char text[6] = {{0}};
    for (size_t i = 0; i < count && i < {length}; i++) {{
        text[i] = 'a';
    }}
    w_copy(line.name, text);
    char *at = line.name;
    at[sizeof line.name - 1] = *(at + sizeof(char));
    return line.mark[0];
}}
"""


@pytest.mark.usefixtures("needs_cbmc")
def test_an_element_behind_a_pointer_lies_inside_the_array_that_the_pointer_was_made_from(tmp_path):
    assert wrongly_judged(tmp_path, ELEMENTS, ANY_POINTED_ARRAY) == []


@pytest.mark.parametrize("code", UNCHANGED)
def test_an_access_that_is_checked_otherwise_or_reaches_nothing_keeps_its_text(tmp_path, code):
    text = f"{DECLARATIONS}void f(struct item *p, char *d, int k) {{ {code} }}\n"
    assert OUTSIDE_THE_POINTED_ARRAY not in checked_text(tmp_path, text, ()).text


@pytest.mark.parametrize("other", ["struct { int a; }", "long", "enum { NO }"])
def test_an_element_of_one_of_two_types_is_refused(tmp_path, other):
    first = "typedef enum { OFF, ON } state; struct lamp { state on[4]; int end; }; static void clear(void *raw, int n) { state *at = raw; while (n-- > 0) at[n] = OFF; }"
    problem = checked_text(tmp_path, f"{first} int f(struct lamp *p) {{ typedef {other} state; clear(p->on, 4); return (int)sizeof(state); }}\n", ()).text
    assert isinstance(problem, str) == ("enum" in other) and (isinstance(problem, str) or TWO_TYPES_OF_ONE_NAME.format(code="raw") in problem.summary)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("length, outcome", [("3", Outcome.PASS), ("4", Outcome.FAIL)])
def test_the_bounded_gate_finds_a_copy_loop_of_a_helper_that_leaves_a_member(tmp_path, length, outcome):
    result = run_cbmc(layout_project(tmp_path, source=tally_source(SOURCE.format(length=length), "w_named(count) * 0")))
    assert result.outcome is outcome, result.summary
    if outcome is Outcome.FAIL:
        assert {failure.description for failure in result.failures} == {OUTSIDE_THE_POINTED_ARRAY}
        assert result.failures[0].location.short().startswith(SOURCE_FILE)
