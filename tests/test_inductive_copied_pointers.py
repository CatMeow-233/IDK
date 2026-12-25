from __future__ import annotations

import pytest
from inductive_outcome_support import inductive_outcome

from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import KNOWN_OBJECT

COPIED = """#include "tally.h"
static int marks[4];
struct cursor { int *at; int used; };
union word { int *p; struct cursor *to; double d; };
static int *copied(int *from, int *other) { union word a, b; a.p = from; b.p = other; b.d = a.d; return b.p; }
static struct cursor *moved(struct cursor *from, struct cursor *other)
{
    unsigned char *in = (unsigned char *)&other; const unsigned char *out = (const unsigned char *)&from; unsigned b;
    b = out[0]; in[0] = (unsigned char)b; b = out[1]; in[1] = (unsigned char)b; b = out[2]; in[2] = (unsigned char)b; b = out[3]; in[3] = (unsigned char)b;
    b = out[4]; in[4] = (unsigned char)b; b = out[5]; in[5] = (unsigned char)b; b = out[6]; in[6] = (unsigned char)b; b = out[7]; in[7] = (unsigned char)b;
    return other;
}
"""
MARKED = COPIED + """int tally_below(const int *a, int n, int x)
{
    int left = n, is_second = a && x == 7, *at = is_second ? copied(&marks[2], &marks[1]) : &marks[1];
    marks[1] = marks[2] = 0;
    while (left > 0) { left--; }
    *at = 1;
    return CLAIM ? 0 : -1;
}
"""
COUNTDOWN = {"file": "src/tally.c", "line": 17, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}
RIGHT, WRONG = "marks[is_second ? 2 : 1] == 1 && marks[is_second ? 1 : 2] == 0", "marks[2] == 0"
TOLD_APART = """#include "tally.h"
static int marks[4];
static int *rebuilt(int *from)
{
    int *to = 0; char *in = (char *)&to; const char *out = (const char *)&from;
    in[0] = out[0]; in[1] = out[1]; in[2] = out[2]; in[3] = out[3]; in[4] = out[4]; in[5] = out[5]; in[6] = out[6]; in[7] = out[7];
    return to;
}
int tally_below(const int *a, int n, int x)
{
    int left = n, *at = a && x == 7 ? rebuilt(&marks[2]) : marks, *places[2] = {marks, at};
    at = places[1];
    while (left > 0) { left--; }
    if (at > marks) { if (!at) return 0; return BEHIND; }
    return 0;
}
"""
COUNTED = COPIED + """int tally_below(const int *a, int n, int x)
{
    struct cursor both[2] = {{marks, 0}, {marks, 0}}, *to = a && x == 7 ? moved(&both[1], &both[0]) : &both[0];
    for (int i = 0; i < n; i++) { to->used = (to->used + 1) & 3; }
    return both[1].used == 0 ? 0 : -1;
}
"""
USED = {
    "file": "src/tally.c", "line": 16, "invariant": ["0 <= i", "i <= n", "0 <= to->used", "to->used < 4"],
    "assigns": ["i", "to->used"], "decreases": "n - i",
}


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [(RIGHT, Outcome.PASS), (WRONG, Outcome.INCONCLUSIVE)])
@pytest.mark.parametrize("copy", ["b.d = a.d;", "double d = a.d; b.d = d;"])
def test_a_store_behind_a_loop_reaches_the_element_that_a_copied_pointer_names(tmp_path, claim, outcome, copy):
    result = inductive_outcome(tmp_path, MARKED.replace("CLAIM", claim).replace("b.d = a.d;", copy), COUNTDOWN)
    assert result.outcome is outcome and result.details["unknown_pointers"] == [], result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_contract_that_reads_through_a_copied_pointer_is_not_proved_about_another_struct(tmp_path):
    result = inductive_outcome(tmp_path, COUNTED, USED)
    assert result.outcome is Outcome.INCONCLUSIVE and f"{KNOWN_OBJECT} at src/tally.c:16" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("behind, outcome", [("at - marks == 2 ? 0 : -1", Outcome.PASS), ("-1", Outcome.INCONCLUSIVE)])
def test_a_branch_behind_a_loop_goes_by_the_pointer_itself(tmp_path, behind, outcome):
    result = inductive_outcome(tmp_path, TOLD_APART.replace("BEHIND", behind), {**COUNTDOWN, "line": 13})
    assert result.outcome is outcome, result.summary
