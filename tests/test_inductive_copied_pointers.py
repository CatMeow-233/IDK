from __future__ import annotations

import pytest
from inductive_outcome_support import inductive_outcome

from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import KNOWN_OBJECT

HEAD = """#include "tally.h"
static int marks[4];
struct cursor { int *at; int used; };
"""
IN_A_UNION = "union word { int *p; double d; };\nstatic int *copied(int *from, int *other) { union word a, b; a.p = from; b.p = other; b.d = a.d; return b.p; }\n"
IN_BYTES = """static struct cursor *moved(struct cursor *from, struct cursor *other)
{
    unsigned char *in = (unsigned char *)&other; const unsigned char *out = (const unsigned char *)&from; unsigned b;
    b = out[0]; in[0] = (unsigned char)b; b = out[1]; in[1] = (unsigned char)b; b = out[2]; in[2] = (unsigned char)b; b = out[3]; in[3] = (unsigned char)b;
    b = out[4]; in[4] = (unsigned char)b; b = out[5]; in[5] = (unsigned char)b; b = out[6]; in[6] = (unsigned char)b; b = out[7]; in[7] = (unsigned char)b;
    return other;
}
"""
MARKED = """int tally_below(const int *a, int n, int x)
{
    int left = n, is_second = a && x == 7, *at = is_second ? copied(&marks[2], &marks[1]) : &marks[1];
    marks[1] = marks[2] = 0;
    while (left > 0) { left--; }
    *at = 1;
    return CLAIM ? 0 : -1;
}
"""
COUNTDOWN = {"file": "src/tally.c", "line": 10, "invariant": ["left <= n", "0 <= left || left == n"], "assigns": ["left"], "decreases": "left"}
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
COUNTED = HEAD + IN_BYTES + """int tally_below(const int *a, int n, int x)
{
    struct cursor both[2] = {{marks, 0}, {marks, 0}}, *to = a && x == 7 ? moved(&both[1], &both[0]) : &both[0];
    for (int i = 0; i < n; i++) { to->used = (to->used + 1) & 3; }
    return both[1].used == 0 ? 0 : -1;
}
"""
USED = {
    "file": "src/tally.c", "line": 14, "invariant": ["0 <= i", "i <= n", "0 <= to->used", "to->used < 4"],
    "assigns": ["i", "to->used"], "decreases": "n - i",
}
AS_A_ROW = HEAD + """struct entry { int *first; long step; };
static int *next(int *at) { int *rows[2] = {at, at}; ((struct entry *)rows)->step += (long)sizeof *at; return rows[1]; }
"""
RANGE = AS_A_ROW + """int tally_below(const int *a, int n, int x)
{
    int is_second = a && x == 7, *at = is_second ? &marks[1] : marks, *pair[2] = {marks, next(marks)}, *range = pair[is_second];
    marks[1] = 0;
    for (int i = 0; i < n; i++) { at[0] = 1; }
    return CLAIM ? 0 : -1;
}
"""
IN_A_RANGE = {
    "file": "src/tally.c", "line": 10, "invariant": ["0 <= i", "i <= n || i == 0"], "assigns": ["i", "__CPROVER_object_upto(range, 4)"],
    "decreases": "n - i",
}
MOVING = AS_A_ROW + """int tally_below(const int *a, int n, int x)
{
    int *at = next(marks), left = n;
    marks[0] = marks[1] = 0;
    while (left > 0) { left--; at = &marks[left & 1]; }
    return 0;
}
"""
MOVED_BY_THE_LOOP = {"file": "src/tally.c", "line": 10, "invariant": ["*at == 0"], "assigns": ["left", "at"], "decreases": "left"}
VIEWS = {
    "row of a table": "int *rows[2] = {at, at}; ((struct entry *)rows)->step += 4; return rows[1];",
    "row copied with memcpy": "int *rows[2] = {at, at}; struct entry e = *(struct entry *)rows; e.step += 4; *(struct entry *)rows = e; return rows[1];",
    "slots as numbers": "struct slots { int *at[2]; long n; } s = {{at, at}, 0}; struct numbers { int *at; long n, m; }; ((struct numbers *)&s)->n += 4; return s.at[1];",
    "item of another function": "struct item { int *at; } item = {at}; step(&item); return item.at;",
}
STEP = "static void step(void *place) { struct item { long at; } item = *(struct item *)place; item.at += 4; *(struct item *)place = item; }\n"
ONE_OF_TWO = """int tally_below(const int *a, int n, int x)
{
    int left = n, is_second = a && x == 7, *pair[2] = {&marks[1], next(&marks[1])}, *at = pair[is_second];
    marks[1] = marks[2] = 0;
    while (left > 0) { left--; }
    *at = 1;
    return CLAIM ? 0 : -1;
}
"""
ACROSS_MEMBERS = """struct wide { unsigned long id; unsigned low, rest; } w = {1, 2, 3}; struct pair { unsigned first, second; } p = {(unsigned)x, 5};
    *(struct pair *)((char *)&w + 4) = p;
"""
STORED = "w.id >> 32 == (unsigned)x && w.low == 5 && w.rest == 3"
OF_A_TEXT = """#include "tally.h"
static const char *copied(const char *from, const char *to)
{
    unsigned char *in = (unsigned char *)&to; const unsigned char *out = (const unsigned char *)&from;
    in[0] = out[0]; in[1] = out[1]; in[2] = out[2]; in[3] = out[3]; in[4] = out[4]; in[5] = out[5]; in[6] = out[6]; in[7] = out[7];
    return to;
}
int tally_below(const int *a, int n, int x)
{
    int left = n;
    while (left > 0) { left--; }
    const char *text = "aab", *to = copied(text, text + 1);
    return to[1] == 'CLAIM' || (a && x < 0) ? 0 : -1;
}
"""
NAMES = """#include <stdlib.h>
#include "tally.h"
struct mark { char name[4]; char *end; };
static struct mark marks[2];
union word { struct mark *p; double d; };
static struct mark *copied(struct mark *from, struct mark *other) { union word a, b; a.p = from; b.p = other; b.d = a.d; return b.p; }
int tally_below(const int *a, int n, int x)
{
    int left = n, is_second = a && x == 7;
    struct mark *at = is_second ? copied(&marks[1], &marks[0]) : &marks[0];
    marks[0].name[0] = '4'; marks[1].name[0] = '7'; marks[0].name[1] = marks[1].name[1] = 0; marks[0].end = marks[1].end = 0;
    while (left > 0) { left--; }
    long number = strtol(at->name, &at->end, 10);
    return CLAIM ? 0 : -1;
}
"""
READ_AND_KEPT = "number == (is_second ? 7 : 4) && marks[is_second].end == marks[is_second].name + 1 && !marks[!is_second].end"


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [(READ_AND_KEPT, Outcome.PASS), ("number == 4", Outcome.INCONCLUSIVE), ("!marks[1].end", Outcome.INCONCLUSIVE)])
def test_a_library_function_reads_a_text_and_stores_behind_a_copied_pointer(tmp_path, claim, outcome):
    result = inductive_outcome(tmp_path, NAMES.replace("CLAIM", claim), {**COUNTDOWN, "line": 12})
    assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [(RIGHT, Outcome.PASS), (WRONG, Outcome.INCONCLUSIVE)])
@pytest.mark.parametrize("copy", ["b.d = a.d;", "double d = a.d; b.d = d;"])
def test_a_store_behind_a_loop_reaches_the_element_that_a_copied_pointer_names(tmp_path, claim, outcome, copy):
    result = inductive_outcome(tmp_path, HEAD + IN_A_UNION.replace("b.d = a.d;", copy) + MARKED.replace("CLAIM", claim), COUNTDOWN)
    assert result.outcome is outcome and result.details["unknown_pointers"] == [], result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_contract_that_reads_through_a_copied_pointer_is_not_proved_about_another_struct(tmp_path):
    result = inductive_outcome(tmp_path, COUNTED, USED)
    assert result.outcome is Outcome.INCONCLUSIVE and f"{KNOWN_OBJECT} at src/tally.c:14" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("behind, outcome", [("at - marks == 2 ? 0 : -1", Outcome.PASS), ("-1", Outcome.INCONCLUSIVE)])
def test_a_branch_behind_a_loop_goes_by_the_pointer_itself(tmp_path, behind, outcome):
    result = inductive_outcome(tmp_path, TOLD_APART.replace("BEHIND", behind), {**COUNTDOWN, "line": 13})
    assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [(RIGHT, Outcome.PASS), (WRONG, Outcome.INCONCLUSIVE)])
@pytest.mark.parametrize("view", VIEWS)
def test_a_view_that_moves_a_pointer_beside_another_is_seen(tmp_path, view, claim, outcome):
    source = f"{HEAD}struct entry {{ int *first; long step; }};\n{STEP}static int *next(int *at) {{ {VIEWS[view]} }}\n"
    result = inductive_outcome(tmp_path, source + ONE_OF_TWO.replace("CLAIM", claim), {**COUNTDOWN, "line": 11})
    assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_range_behind_a_copied_pointer_is_not_taken_for_another_one(tmp_path):
    result = inductive_outcome(tmp_path, RANGE.replace("CLAIM", "marks[1] == 0"), IN_A_RANGE)
    assert result.outcome is Outcome.INCONCLUSIVE and f"{KNOWN_OBJECT} at src/tally.c:10" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_contract_that_reads_through_a_moving_pointer_is_not_proved_beside_copied_ones(tmp_path):
    result = inductive_outcome(tmp_path, MOVING, MOVED_BY_THE_LOOP)
    assert result.outcome is Outcome.INCONCLUSIVE and f"{KNOWN_OBJECT} at src/tally.c:10" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_pointer_that_the_first_build_lost_is_refused_in_a_program_that_copies_bytes(tmp_path):
    result = inductive_outcome(tmp_path, HEAD + IN_A_UNION + IN_BYTES + MARKED.replace("CLAIM", RIGHT), {**COUNTDOWN, "line": 17})
    assert result.outcome is Outcome.INCONCLUSIVE and "CBMC can lose a write" in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [(f"{RIGHT} && {STORED}", Outcome.PASS), (WRONG, Outcome.INCONCLUSIVE), ("w.id == 1", Outcome.INCONCLUSIVE)])
def test_a_build_with_an_exact_store_keeps_the_pointer_checks(tmp_path, claim, outcome):
    source = (AS_A_ROW + ONE_OF_TWO).replace("CLAIM", claim).replace("    while (left > 0)", f"    {ACROSS_MEMBERS}    while (left > 0)")
    result = inductive_outcome(tmp_path, source, {**COUNTDOWN, "line": 12})
    assert result.outcome is outcome, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("a", Outcome.PASS), ("b", Outcome.INCONCLUSIVE)])
def test_a_copied_pointer_into_a_text_is_checked_against_its_characters(tmp_path, claim, outcome):
    result = inductive_outcome(tmp_path, OF_A_TEXT.replace("CLAIM", claim), {**COUNTDOWN, "line": 11})
    assert result.outcome is outcome, result.summary
