from __future__ import annotations

import json
import re

import pytest
from check_agreement_support import checked_text
from enum_operand_support import is_refused_at
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data
from inductive_gate_support import codes
from record_layout_support import HARNESS, HARNESS_FILE, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.inductive import run_inductive
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome, Status
from leanc.rules.array_indexes import OUTSIDE, UNKNOWN
from leanc.rules.inserted_checks import CHECKED_VALUE, OUTSIDE_THE_ARRAY

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """enum { FEW = 4 }; typedef int row[3]; struct tail { int used; int entry[]; }; struct end { int used; int last[2]; };
struct pair { struct end first, ends[2]; };
struct box { int head; int cell[FEW]; struct end in; }; struct more { struct box boxes[2], rows[2][3]; int last; }; union both { unsigned word[2]; unsigned char byte[8]; };
static struct box shelf; static row grid[2]; static int plain[4]; static struct box shelves[3]; static union both both;
"""
INSIDE_FOUR, UP_TO_FOUR = ">= 0 && {v} < 4", ">= 0 && {v} <= 4"
CHECKED = {
    "shelf.cell[a]": INSIDE_FOUR, "p->cell[a]": INSIDE_FOUR, "a[p->cell]": INSIDE_FOUR, "(*p).cell[a]": INSIDE_FOUR, "(p->cell)[a]": INSIDE_FOUR,
    "&p->cell[a]": UP_TO_FOUR, "&(p->cell[a])": UP_TO_FOUR, "&plain[a]": UP_TO_FOUR, "grid[1][a]": ">= 0 && {v} < 3", "*grid[a]": None,
    "&grid[a][1]": ">= 0 && {v} < 2", "grid[a]": ">= 0 && {v} <= 2", "&shelves[a].head": ">= 0 && {v} < 3", "shelf.in.last[a]": ">= 0 && {v} < 2",
    "p->in.last[a]": ">= 0", "t->entry[a]": ">= 0", "q->first.last[a]": ">= 0 && {v} < 2",
    "q->ends[1].last[a]": ">= 0 && {v} < 2", "q[1].ends->last[a]": ">= 0", "p[1].in.last[a]": ">= 0", "(*p).in.last[a]": ">= 0", "((union both *)p)->byte[a]": ">= 0", "both.word[a]": ">= 0 && {v} < 2",
    "t->entry[(unsigned long)a]": None, "p->in.last[(unsigned char)a]": None, "t->entry[(char)a]": ">= 0", "&t->entry[a + 1u]": None,
    "p->cell[(unsigned char)a]": INSIDE_FOUR, "plain[a]": None, "grid[a][1]": None, "shelves[a].head": None, "p[a].head": None, "\"text\"[a]": None,
    "((int[]){1, 2})[a]": None, "p->cell[3]": None, "&p->cell[4]": None, "p->cell[FEW - 1]": None, "sizeof(p->cell[a])": None, "&p->cell[1 + 2]": None,
    "p->cell['b' - 'a']": None, "p->cell[((void)0, a)]": INSIDE_FOUR, "p->cell[({ (void)0; a; })]": INSIDE_FOUR, "(__extension__ p->cell)[a]": INSIDE_FOUR,
    "*&p->cell[a]": INSIDE_FOUR, "*&*&p->cell[a]": INSIDE_FOUR, "&*&p->cell[a]": UP_TO_FOUR, "(&p->cell[a])[0]": UP_TO_FOUR, "(&p->cell[4])[-1]": None,
    "(&m->boxes[a])->head": ">= 0 && {v} < 2", "&(&m->boxes[a])->head": ">= 0 && {v} < 2", "m->rows[a]->head": ">= 0 && {v} < 2", "(&shelves[a])->head": None,
    "&__extension__ p->cell[a]": UP_TO_FOUR, "&__builtin_choose_expr(1, plain[a], 0)": UP_TO_FOUR,
}
CONSTANT_ADDRESSES = [
    "static int *p = &shelf.cell[3];", "static int *p = &shelf.cell[4];", "static int *p = &shelf.cell[FEW - 1];", "static int *p = &plain[sizeof plain / sizeof *plain];",
    "static int *p[2] = {shelf.cell, grid[1]};", "int f(void) { static int *p = &shelf.in.last[1]; return *p; }",
]
REFUSED = {
    "static int *p = &shelf.cell[-1];": OUTSIDE.format(code="shelf.cell[-1]"),
    "static int *p = &shelf.cell[5];": OUTSIDE.format(code="shelf.cell[5]"),
    "static int *p = &plain[7];": OUTSIDE.format(code="plain[7]"),
    "static int *p = &shelf.cell[sizeof(char)];": UNKNOWN.format(code="shelf.cell[sizeof(char)]"),
}
CONTRACT = {
    "file": "src/tally.c", "line": 8, "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"], "assigns": ["i", "c"], "decreases": "n - i",
}
LOOP = """#include "tally.h"
struct marks { int used; int mark[4]; int last; };
int tally_below(const int *a, int n, int x)
{
    int c = 0;
    struct marks marks = {0, {1, 2, 3, 4}, 5};
    const struct marks *seen = &marks;
    for (int i = 0; i < n && seen->mark[i & 3]; i++) {
        if (a[i] < x + seen->mark[i & @MASK@] * 0) {
            c++;
        }
    }
    return c;
}
"""


def _checks_in(text: str) -> list[str]:
    return re.findall(rf"__CPROVER_assert\({CHECKED_VALUE} (.*?), \"{re.escape(OUTSIDE_THE_ARRAY)}\"\)", text)


@pytest.mark.parametrize("code", CHECKED)
def test_an_index_is_checked_where_cbmc_looks_only_at_the_whole_object(tmp_path, code):
    text = f"{DECLARATIONS}int f(int a, struct box *p, struct tail *t, struct pair *q, struct more *m) {{ return ({code}) != 0; }}\n"
    read = checked_text(tmp_path, text, ())
    expected = CHECKED[code]
    assert isinstance(read.text, str), read.text
    assert _checks_in(read.text) == ([] if expected is None else [expected.format(v=CHECKED_VALUE)])
    assert read.mandatory_checks_beside(read.member_arrays) == read.text


@pytest.mark.parametrize("text", CONSTANT_ADDRESSES)
def test_a_constant_address_inside_the_array_stays(tmp_path, text):
    assert checked_text(tmp_path, DECLARATIONS + text, ()).text == DECLARATIONS + text


@pytest.mark.parametrize("text", REFUSED)
def test_a_constant_address_outside_the_array_is_refused(tmp_path, text):
    problem = checked_text(tmp_path, f'# 1 "src/impl.c"\n{DECLARATIONS}{text}', ()).text
    assert isinstance(problem, ToolProblem) and is_refused_at(problem, DECLARATIONS.count("\n") + 1, REFUSED[text]), problem


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_finds_an_index_that_stays_in_the_object(tmp_path):
    helper = "struct marks { int used; int mark[4]; int last; };\nstatic int w_mark(int slot)\n{\n    static const struct marks marks = {0, {1, 2, 3, 4}, 5};\n"
    helper += "    return @ ? marks.mark[slot] : 0;\n}\n"
    honest = helper.replace("@", "slot >= 0 && slot < 4")
    assert run_cbmc(layout_project(tmp_path / "honest", source=tally_source(honest, "w_mark((int)count) * 0"))).outcome is Outcome.PASS
    wrong = run_cbmc(layout_project(tmp_path / "wrong", source=tally_source(helper.replace("@", "slot < 4"), "w_mark((int)count - 5) * 0")))
    assert wrong.outcome is Outcome.FAIL and wrong.status is Status.COUNTEREXAMPLE_FOUND, wrong.summary
    [failure] = wrong.failures
    assert failure.description == OUTSIDE_THE_ARRAY and failure.location.file == SOURCE_FILE
    assert "An array is indexed outside its declared bounds." in failure.explanation


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_check_in_the_harness_is_no_assertion_of_the_harness(tmp_path):
    harness = HARNESS.replace("int main(void)\n{", "struct pair { int a[2]; int b; };\nint main(void)\n{\n    struct pair pair = {{1, 2}, 3};\n")
    harness = harness.replace("    LEANC_REACH(", "    int seen = pair.a[(int)count - @];\n    (void)seen;\n    LEANC_REACH(")
    kept = run_cbmc(layout_project(tmp_path / "kept", source=tally_source(""), harness=harness.replace("(int)count - @", "count & 1")))
    assert kept.outcome is Outcome.PASS and kept.details["harness_assertions"] == {"in_source": 1, "cbmc_properties": 1}, kept.summary
    lost = run_cbmc(layout_project(tmp_path / "lost", source=tally_source(""), harness=harness.replace("@", "2")))
    assert {(failure.description, failure.location.file) for failure in lost.failures} >= {(OUTSIDE_THE_ARRAY, HARNESS_FILE)}, lost.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("mask, outcome", [("3", Outcome.PASS), ("7", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_checks_the_index_in_a_loop_and_its_condition(tmp_path, mask, outcome):
    source = tmp_path / "tally.c"
    source.write_text(LOOP.replace("@MASK@", mask), encoding="utf-8")
    harness = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
    ctx = tally_context(
        tmp_path, data=tally_spec_data(("tally_below",)), source=source, contracts=json.dumps({"loops": [CONTRACT]}), extra={INDUCTIVE_HARNESS: harness}
    )
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    result = run_inductive(ctx)
    assert result.outcome is outcome, result.summary
    if outcome is not Outcome.PASS:
        assert set(codes(result)) == {Reason.PROPERTY_UNPROVED} and OUTSIDE_THE_ARRAY in result.summary
