from __future__ import annotations

import pytest
from contracted_loops_support import HARNESS, Loop, checked, function
from inductive_gate_support import codes
from inductive_soundness_support import only_codes

from leanc.backends.inductive.program import BIT_FIELD_ENTRY
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome

NOT_LISTED = "and the assigns clause of the loop around it, or of a loop that calls {}(), does not"
HELPER = """static int step(const int *a, int *at, char *mark, int turns)
{
    int sum = 0;
    while (turns > 0) {
        *at = *at + (*at < 9);
        mark[1] = 1;
        sum = a[turns & 3] & 1;
        if (turns == 1) break;
        turns--;
    }
    return sum;
}
"""
CALLS = function("""int at = 0, sum = 0;
char mark[4] = {0};
sum = step(a, &at, mark, 3);
at = 0; mark[1] = 0;
for (int i = 0; i < n; i++) {
    sum = step(a, &at, mark, 1);
}
return x > 0 ? at : mark[1] + (sum - sum);""")
HELPER_LOOP = "while (turns > 0)", ["0 <= *at", "*at <= 9", "0 <= turns", "turns <= 3", "0 <= sum", "sum <= 1"]
OUTER_LOOP = "for (int i = 0; i < n; i++)", ["0 <= i", "i <= n", "0 <= at", "at <= 9", "0 <= sum", "sum <= 1"]
WAYS = {
    "an element": ("mark[1]", "mark[1]"),
    "a range": ("__CPROVER_object_upto(mark, 4)", "mark"),
    "a whole object": ("__CPROVER_object_whole(mark)", "__CPROVER_object_whole(mark)"),
}


def _loops(inner: list[str], outer: list[str]) -> list[Loop]:
    return [(*HELPER_LOOP, ["*at", "turns", "sum", *inner], "turns"), (*OUTER_LOOP, ["i", "sum", *outer], "n - i")]


@pytest.mark.parametrize("name", WAYS)
def test_a_loop_that_ends_in_its_first_turn_is_compared_with_the_clause_around_it(tmp_path, needs_cbmc, name):
    inner, outer = WAYS[name]
    complete, no_place, no_mark = (
        checked(tmp_path / str(at), HELPER + CALLS, _loops([inner], listed), "x <= 0 || (0 <= c && c <= 9)") for at, listed in enumerate([["at", outer], [outer], ["at"]])
    )
    assert complete.outcome is Outcome.PASS, complete.summary
    for result, entry in ((no_place, "*at"), (no_mark, inner)):
        assert result.outcome is Outcome.INCONCLUSIVE and Reason.INDUCTIVE_STEP_FAILED in codes(result)
        assert NOT_LISTED.format("step") in result.summary and f"this loop lists {entry.removeprefix('__CPROVER_object_upto(').removeprefix('__CPROVER_object_whole(').split(',')[0].rstrip(')')}" in result.summary


BEHIND_THE_HARNESS = "int step(const int *a, int *at, char *mark, int turns);\nextern int (*handler)(const int *, int *, char *, int);\n"
CALLED_BACK = HARNESS.replace("int main(void)", "static int call_back(const int *a, int *at, char *mark, int turns) { return step(a, at, mark, turns); }\nint main(void)")


def test_a_loop_that_the_harness_calls_from_a_loop_is_compared(tmp_path, needs_cbmc):
    source = HELPER.replace("static ", "") + "int (*handler)(const int *, int *, char *, int);\n" + CALLS.replace("    sum = step(", "    sum = handler(")
    harness = CALLED_BACK.replace("    LEANC_ASSUME", "    handler = call_back;\n    LEANC_ASSUME")
    complete, missing = (
        checked(tmp_path / str(at), source, _loops(["mark[1]"], listed), "x <= 0 || (0 <= c && c <= 9)", header=BEHIND_THE_HARNESS, harness=harness)
        for at, listed in enumerate([["at", "mark[1]"], ["mark[1]"]])
    )
    assert complete.outcome is Outcome.PASS, complete.summary
    assert missing.outcome is Outcome.INCONCLUSIVE and NOT_LISTED.format("step") in missing.summary


CHOSEN = function("""int marks = 0, others = 0;
for (int i = 0; i < n; i++) {
    int *counter = a[i] == x ? &marks : &others;
    int left = a[i] == x ? 1 : 3;
    for (int j = 0; j < 5; j++) {
        if (*counter < 50) *counter = *counter + 1;
        left--;
        if (left == 0) break;
    }
}
return marks;""")
OF_THE_COUNTER = ("for (int j = 0", ["0 <= j", "j <= 5", "0 <= *counter", "*counter <= 50", "1 <= left", "left <= 3", "0 <= others", "others <= 50"], ["j", "left", "*counter"], "5 - j")


def test_an_entry_through_a_pointer_that_differs_from_path_to_path_is_compared(tmp_path, needs_cbmc):
    limits = ["0 <= i", "i <= n", "0 <= others", "others <= 50"]
    around = [("for (int i = 0", [*limits, *more], ["i", "others", *listed], "n - i") for more, listed in (([], []), (["0 <= marks", "marks <= 50"], ["marks"]))]
    missing, complete = (checked(tmp_path / str(at), CHOSEN, [loop, OF_THE_COUNTER], "0 <= c && c <= 50") for at, loop in enumerate(around))
    assert complete.outcome is Outcome.PASS, complete.summary
    assert missing.outcome is Outcome.INCONCLUSIVE and "this loop lists *counter" in missing.summary


PAIRS = function("""int count = 0;
for (int i = 0; i < n; i++) {
    for (int j = 0; j < BOUND; j++) {
        count += a[j] > a[i];
    }
}
return count;""")
OUTER = ("for (int i = 0", ["0 <= i", "i <= n", "0 <= count", "count <= 4 * i"], ["i", "count"], "n - i")
INNER = ("for (int j = 0", ["0 <= j", "j <= BOUND", "0 <= count", "count <= 4 * i + j"], ["j", "count"], "BOUND - j")


def _pairs(tmp_path, bound: str, inner: list[str] | None = None, outer: list[str] | None = None, claim: str = "0 <= c && c <= 16", **options):
    given = [text.replace("BOUND", bound) for text in inner or INNER[1]]
    loops = [(OUTER[0], outer or OUTER[1], *OUTER[2:]), (INNER[0], given, INNER[2], f"{bound} - j")]
    return checked(tmp_path, PAIRS.replace("BOUND", bound), loops, claim, **options)


def test_a_loop_that_cannot_run_in_the_first_turn_of_the_loop_around_it_is_proved(tmp_path, needs_cbmc):
    result = _pairs(tmp_path, "i")
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["vacuity"]["inserted"]["leanc_loop:src/tally.c:6"] == {"expected": 1, "reported": 4, "reached": 2}


VACUOUS = {
    "an invariant of the inner loop that never holds": {"inner": [*INNER[1], "j > i"]},
    "an invariant of the outer loop that never holds": {"outer": [*OUTER[1], "i > n"]},
    "an invariant that keeps the inner loop from running": {"outer": [*OUTER[1], "i == 0"]},
}


@pytest.mark.parametrize("name", VACUOUS)
def test_a_contract_that_no_state_meets_is_not_accepted(tmp_path, needs_cbmc, name):
    result = _pairs(tmp_path, "i", **VACUOUS[name])
    assert result.outcome is Outcome.INCONCLUSIVE and Reason.VACUOUS_HARNESS in codes(result), result.summary


def test_an_inner_loop_that_never_runs_is_vacuous(tmp_path, needs_cbmc):
    result = _pairs(tmp_path, "(i < 0)")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.VACUOUS_HARNESS]
    assert "leanc_loop:src/tally.c:6: 4 of 4 occurrence(s) unreachable" in result.summary


HEADER = "struct state { unsigned steps : 7; unsigned seen : 1; unsigned char plain; int last; };\n"
FLAGS = function("""struct state s = {0, 0, 0, 0}, *p = &s;
for (int i = 0; i < n; i++) {
    if (a[i] == x) p->seen = 1;
    if (p->steps < 60u) p->steps = p->steps + 1u;
    p->plain = 1;
}
return p->seen && p->plain ? 1 : (int)p->steps;""")
WITH_FLAGS = "for (int i = 0", ["0 <= i", "i <= n", "s.steps <= 60"]


@pytest.mark.parametrize("listed", [["p->steps", "p->seen", "p->plain"], ["s.steps", "s.plain"], ["*p", "p->seen"]])
def test_a_bit_field_in_an_assigns_clause_is_refused(tmp_path, needs_cbmc, listed):
    result = checked(tmp_path, FLAGS, [(*WITH_FLAGS, ["i", *listed], "n - i")], "0 <= c && c <= 60", header=HEADER)
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.CONTRACT_REJECTED]
    assert BIT_FIELD_ENTRY in result.summary


def test_the_struct_around_the_bit_fields_is_accepted(tmp_path, needs_cbmc):
    result = checked(tmp_path, FLAGS, [(*WITH_FLAGS, ["i", "*p"], "n - i")], "0 <= c && c <= 60", header=HEADER)
    assert result.outcome is Outcome.PASS, result.summary
    wrong = checked(tmp_path / "wrong", FLAGS, [(*WITH_FLAGS, ["i", "*p"], "n - i")], "c != 1", header=HEADER)
    assert wrong.outcome is Outcome.INCONCLUSIVE and only_codes(wrong) == {Reason.PROPERTY_UNPROVED}


SEARCH = """static int same(int p, int q) { return p == q; }
static int near(int p, int q) { return p / 2 == q / 2; }
""" + function("""int (*equal)(int, int) = x > 3 ? same : near;
int i, j;
for (i = 0; i < n; i++) {
    for (j = 0; j < i; j++) {
        if (equal(a[i], a[j])) break;
    }
    if (j < i) LEAVE;
}
END return i;""")


@pytest.mark.parametrize("leave, end", [("break", ""), ("goto out", "out:")])
def test_a_jump_out_of_the_outer_loop_may_stand_directly_behind_the_inner_one(tmp_path, needs_cbmc, leave, end):
    text = SEARCH.replace("LEAVE", leave).replace("END", end)
    loops = [("for (i = 0;", ["0 <= i", "i <= n"], ["i", "j"], "n - i"), ("for (j = 0;", ["0 <= j", "j <= i"], ["j"], "i - j")]
    right, wrong = (checked(tmp_path / str(at), text, loops, claim) for at, claim in enumerate(["0 <= c && c <= n", "c < n"]))
    assert right.outcome is Outcome.PASS, right.summary
    assert only_codes(wrong) == {Reason.PROPERTY_UNPROVED}, wrong.summary
