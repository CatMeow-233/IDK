from __future__ import annotations

from wp_support import make_project, variables_in_memory

from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import FRAMA_C_LIBC_VARIABLES
from leanc.foundation.status import Outcome

ALIASED_H = "extern int total;\n/*@ requires 0 <= a <= 10; assigns total; ensures \\result == a; */\nint same(int a);\n"
ALIASED_C = """\
#include "add.h"
struct record { char tag; short value; int rest; };
int total;
/*@ requires \\valid(p); assigns *p; ensures \\result == \\old(total); */
static int bump(int *p) { *p = 77; return total; }
/*@ requires 0 <= a <= 10; assigns \\nothing; ensures \\result == a; */
static int overwritten(int a) { struct record r = {0, 0, 0}; r.value = (short)a; ((char *)&r)[2] = 77; return r.value; }
int same(int a) { total = a; int r = bump(&total); return r + overwritten(a) - a; }
"""
KEPT_H = """\
static const int days[2] = {31, 28};
/*@ requires 0 <= month < 2; assigns \\nothing; ensures \\result >= 28; */
int length(int month);
/*@ requires \\valid(out); ensures \\result == 0 || *out >= 28; */
int next(int *out);
"""
FIRST_C = '#include "add.h"\nint length(int month) { return days[month]; }\n'
SECOND_C = """\
#include "add.h"
static int turn;
int next(int *out)
{
    if (turn < 0 || turn > 1)
        return 0;
    *out = days[turn];
    turn = turn + 1;
    return 1;
}
"""


def test_a_pointer_to_a_global_and_a_converted_pointer_are_not_assumed_apart(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=ALIASED_H, src=ALIASED_C, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert variables_in_memory(res) == [*FRAMA_C_LIBC_VARIABLES, "total"]
    unproved = {goal["function"] for goal in res.details["goals"] if not goal["passed"]}
    assert {"bump", "overwritten"} <= unproved


def test_a_static_variable_that_nothing_points_to_needs_no_separation(tmp_path, needs_framac):
    ctx = make_project(tmp_path, header=KEPT_H, src=FIRST_C, function="next")
    ctx.spec.sources.editable.append("src/second.c")
    (ctx.snapshot_dir / "src" / "second.c").write_text(SECOND_C)
    res = run_wp(ctx)
    assert res.outcome is Outcome.PASS, res.summary
    assert variables_in_memory(res) == [*FRAMA_C_LIBC_VARIABLES, "days", "days_0"]
