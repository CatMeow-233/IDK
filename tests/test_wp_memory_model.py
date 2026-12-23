from __future__ import annotations

from wp_support import make_project, variables_in_memory

from leanc.backends.wp import run_wp
from leanc.backends.wp.argv import FRAMA_C_LIBC_VARIABLES, MEMORY_MODEL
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
SEPARATED_H = ALIASED_H.replace("int same(int a);", "int same(int a, int *p);").replace(
    "requires 0 <= a <= 10; assigns total;", "requires 0 <= a <= 10 && \\valid(p) && \\separated(p, &total); assigns total, *p;"
)
SEPARATED_C = """\
#include "add.h"
struct pair { int first; int second; };
int total;
int same(int a, int *p)
{
    struct pair both = {a, 0};
    struct pair copy = both;
    total = copy.first;
    *p = 77;
    return total;
}
"""


def test_a_pointer_to_a_global_and_a_converted_pointer_are_not_assumed_apart(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=ALIASED_H, src=ALIASED_C, function="same"))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert variables_in_memory(res) == [*FRAMA_C_LIBC_VARIABLES, "total"]
    unproved = {goal["function"] for goal in res.details["goals"] if not goal["passed"]}
    assert {"bump", "overwritten"} <= unproved


def test_a_separation_that_the_contract_states_is_enough(tmp_path, needs_framac):
    res = run_wp(make_project(tmp_path, header=SEPARATED_H, src=SEPARATED_C, function="same"))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["memory_model"] == MEMORY_MODEL == "Typed+nocast"
