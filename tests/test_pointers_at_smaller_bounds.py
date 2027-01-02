from __future__ import annotations

import pytest
from loop_bounds_support import never_search_beside_a_run, search_at_once, used_bounds
from record_layout_support import layout_project

from leanc.backends.cbmc import known_objects, run_cbmc
from leanc.backends.cbmc.known_objects import NOT_LISTED, ONLY_SYMEX
from leanc.backends.cbmc.unknown_pointers import UNKNOWN_POINTER_RULE_ID
from leanc.foundation.models import Location, StageResult
from leanc.foundation.status import Outcome

SIGNATURE = "int w_find(struct cell *first, int level, unsigned key)"
HEADER = "struct cell { int level; union { struct cell *next; float share; }; };\n"
PLAIN_HEADER = "struct cell { int level; struct cell *next; };\n"
SOURCE = f"""#include "w.h"
{SIGNATURE}
{{
    TAG
    const struct cell *at = first;
    while (at && at->level != level)
        at = at->next;
    return at != 0;
}}
"""
HARNESS = """#include <assert.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    struct cell last = {.level = nondet_int(), .next = 0}, first = {.level = nondet_int(), .next = &last}, *start = nondet_int() ? &first : &last;
    int is_found = w_find(start, last.level, nondet_uint());
    LEANC_REACH("found");
    assert(is_found);
    return 0;
}
"""
HALF_BEHIND_THE_LEVEL = "int *levels = &first->level; if (key == 4242) levels[2] = 0;"
CHOSEN = "struct cell *chosen; __CPROVER_assume(chosen == &first || chosen == &last); chosen->level = last.level;"
SETS_WITHOUT_A_POINTER = [{"program": "CBMC"}]
HALF_OF_THE_LINK = "if (key == 4242) first->share = 0;"
LINK_TAKEN_OUT_AND_PUT_BACK = "if (key == 4242) { struct cell *next = first->next; first->next = 0; first->next = next; }"
PROGRAMS = {"right": (PLAIN_HEADER, LINK_TAKEN_OUT_AND_PUT_BACK, Outcome.PASS), "half of a link": (HEADER, HALF_OF_THE_LINK, Outcome.INCONCLUSIVE)}
SEARCHES = {"found at once": search_at_once, "not looked for": never_search_beside_a_run}

pytestmark = pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")


def _verified(tmp_path, header: str, tag: str, harness: str = HARNESS) -> StageResult:
    source = SOURCE.replace("TAG", tag)
    return run_cbmc(layout_project(tmp_path, source=source, header=f"{header}{SIGNATURE};\n", harness=harness, signature=SIGNATURE))


def _lists_of_pointers(result: StageResult) -> list[list[str]]:
    return [item.argv for item in result.invocations if ONLY_SYMEX in item.argv]


@pytest.mark.parametrize("search", SEARCHES)
@pytest.mark.parametrize("name", PROGRAMS)
def test_the_verdict_does_not_depend_on_when_smaller_bounds_are_found(tmp_path, monkeypatch, name, search):
    header, tag, outcome = PROGRAMS[name]
    SEARCHES[search](monkeypatch)
    result = _verified(tmp_path, header, tag)
    has_smaller_bounds = bool(used_bounds(result)["verify"])
    assert result.outcome is outcome and has_smaller_bounds == (search == "found at once"), result.summary
    assert bool(_lists_of_pointers(result)) == (has_smaller_bounds and name != "right")
    assert all("--unwindset" not in argv for argv in _lists_of_pointers(result))
    places = [item.location for item in result.diagnostics if item.rule_id == UNKNOWN_POINTER_RULE_ID]
    assert places == ([] if name == "right" else [Location(file="include/w.h", line=1)])


@pytest.mark.parametrize("behind_the_sets", ["a heading that CBMC never prints", '"PointsToSet"'])
def test_a_list_of_pointers_that_does_not_end_refuses_what_may_be_cut(tmp_path, monkeypatch, behind_the_sets):
    search_at_once(monkeypatch)
    monkeypatch.setattr(known_objects, "BEHIND_THE_SETS", behind_the_sets)
    result = _verified(tmp_path, HEADER, HALF_OF_THE_LINK)
    assert result.outcome is Outcome.INCONCLUSIVE and NOT_LISTED in result.summary, result.summary


def test_a_pointer_that_only_the_run_leaves_open_counts_beside_the_list(tmp_path, monkeypatch):
    search_at_once(monkeypatch)
    monkeypatch.setattr(known_objects, "_sets_at_the_approved_bounds", lambda *_: SETS_WITHOUT_A_POINTER)
    result = _verified(tmp_path, PLAIN_HEADER, HALF_BEHIND_THE_LEVEL, HARNESS.replace("int is_found", f"{CHOSEN} int is_found"))
    assert result.outcome is Outcome.INCONCLUSIVE and "chosen in main()" in result.summary, result.summary
