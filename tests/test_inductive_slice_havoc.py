from __future__ import annotations

import pytest
from goto_pipeline_support import INDUCTIVE_MODELS, PROPERTY_FAILED, PROPERTY_HOLDS, described, dfcc_results

from leanc.backends.inductive.slice_havoc import slice_havoc
from leanc.lang.c_expr import ClauseKind, IntConstant, parse_clause
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.loop_sites import MatchedLoop

pytestmark = pytest.mark.usefixtures("needs_cbmc")

PROGRAM = "program.c"
HAVOC_UNIT = "havoc.i"
UNWIND = 6
CHANGED = "the last element is unchanged"
KEPT = "the bytes behind the range are unchanged"
COMPLETE = "leanc_model: every byte of an __CPROVER_object_upto range is arbitrary (if not, use __CPROVER_object_whole)"
LOOP = """{element};
int main(void)
{{
    int n;
    __CPROVER_assume(n >= 2 && n <= 5);
    {object}
    int last = n - 1;
    {target}[last]{field} = 1;
    int behind = {behind};
    int i = 0;
    while (i < n)
    __CPROVER_assigns(i, __CPROVER_object_upto({target}, n * sizeof({target}[0])))
    __CPROVER_loop_invariant(0 <= i && i <= n)
    __CPROVER_decreases(n - i)
    {{
        {target}[i]{field} = 2;
        i++;
    }}
    __CPROVER_assert({target}[last]{field} == 1, "{changed}");
    __CPROVER_assert(behind == {behind}, "{kept}");
    return 0;
}}
"""
INT, STRUCT = "typedef int element", "typedef struct { char tag; int value; char end; } element"
ARRAY, HEAP = "element a[6];", "element *a = __CPROVER_allocate((n + 1) * sizeof(element), 0);"
CASES = {
    "char_array": ("typedef char element", ARRAY, "a", "", "a[n]"),
    "int_array": (INT, ARRAY, "a", "", "a[n]"),
    "long_array": ("typedef long element", ARRAY, "a", "", "(int)a[n]"),
    "struct_array": (STRUCT, ARRAY, "a", ".value", "a[n].value"),
    "int_heap": (INT, HEAP, "a", "", "a[n]"),
    "struct_heap": (STRUCT, HEAP, "a", ".value", "a[n].value"),
    "whole_heap": (INT, HEAP.replace("(n + 1)", "n"), "a", "", "n"),
    "member": (INT, "struct { int size; int a[5]; int next; } s;", "s.a", "", "s.next"),
    "middle_of_an_array": (INT, "element row[9]; element *a = row + 2;", "a", "", "a[n]"),
}
BYTES_OF_WORDS = """
void clear(char *bytes, int n)
{
    int i = 0;
    while (i < n)
    __CPROVER_assigns(i, __CPROVER_object_upto(bytes, n))
    __CPROVER_loop_invariant(0 <= i && i <= n)
    __CPROVER_decreases(n - i)
    {
        bytes[i] = 0;
        i++;
    }
}
int main(void)
{
    int words[2];
    int n;
    __CPROVER_assume(n >= 1 && n <= 8 && (n % 4 == 0 || ANY_LENGTH));
    clear((char *)words, n);
    return 0;
}
"""


def _statuses(tmp_path, text: str, *, own: bool = True) -> dict[str, set[str]]:
    (tmp_path / PROGRAM).write_text(text)
    (tmp_path / HAVOC_UNIT).write_text(slice_havoc([_contract("__CPROVER_object_upto(a, n)")]))
    results = dfcc_results(tmp_path, [PROGRAM, str(INDUCTIVE_MODELS), *([HAVOC_UNIT] if own else [])], unwind=UNWIND)
    return {text: {result["status"] for result in described(results, text)} for text in (CHANGED, KEPT, COMPLETE)}


def _loop(name: str) -> str:
    element, declared, target, field, behind = CASES[name]
    return LOOP.format(element=element, object=declared, target=target, field=field, behind=behind, changed=CHANGED, kept=KEPT)


def _contract(*assigns: str) -> MatchedLoop:
    one = IntConstant("1")
    return MatchedLoop(LoopContract("src/a.c", 1, (one,), tuple(parse_clause(text, ClauseKind.ASSIGNS) for text in assigns), one), None)


@pytest.mark.parametrize("name", CASES)
def test_a_loop_forgets_every_element_of_a_range_and_nothing_else(tmp_path, name):
    assert _statuses(tmp_path, _loop(name)) == {CHANGED: {PROPERTY_FAILED}, KEPT: {PROPERTY_HOLDS}, COMPLETE: {PROPERTY_HOLDS}}


@pytest.mark.parametrize("name", ["int_array", "struct_array", "int_heap"])
def test_the_havoc_of_cbmc_itself_misses_the_last_element(tmp_path, name):
    assert _statuses(tmp_path, _loop(name), own=False)[CHANGED] == {PROPERTY_HOLDS}


@pytest.mark.parametrize(("any_length", "status"), [("0", PROPERTY_HOLDS), ("1", PROPERTY_FAILED)])
def test_a_range_that_ends_inside_an_element_fails_the_check_of_the_havoc(tmp_path, any_length, status):
    assert _statuses(tmp_path, BYTES_OF_WORDS.replace("ANY_LENGTH", any_length))[COMPLETE] == {status}


def test_contracts_without_a_range_need_no_havoc():
    assert slice_havoc([_contract("i", "*p", "__CPROVER_object_whole(a)")]) == ""
