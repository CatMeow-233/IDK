from __future__ import annotations

import pytest
from goto_pipeline_support import INDUCTIVE_MODELS, PROPERTY_FAILED, PROPERTY_HOLDS, described, dfcc_results
from inductive_build_support import TALLY_SOURCE
from inductive_gate_support import codes
from inductive_soundness_support import below_contract, below_gate

from leanc.backends.inductive.slice_havoc import slice_havoc
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.lang.c_expr import ClauseKind, IntConstant, parse_clause
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.loop_sites import MatchedLoop

pytestmark = pytest.mark.usefixtures("needs_cbmc")

PROGRAM = "program.c"
HAVOC_UNIT = "havoc.i"
UNWIND = 6
CHANGED = "the last element is unchanged"
KEPT = "the bytes behind the range are unchanged"
COMPLETE = "leanc_model: every byte of an __CPROVER_object_upto range is arbitrary"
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
    "bool_array": ("typedef _Bool element", "element a[6] = {0};", "a", "", "a[n]"),
    "bool_member": ("typedef _Bool element", "struct { element seen[5]; int next; } s;", "s.seen", "", "s.next"),
    "struct_with_a_bool": ("typedef struct { _Bool used; int value; } element", ARRAY, "a", ".value", "a[n].value"),
}
INSIDE_AN_ELEMENT = {
    "row": (INT, "element m[3][6];", "m[1]", "", "m[2][0]"),
    "record": (INT, "struct { int id; element v[6]; } s[3];", "s[1].v", "", "s[2].id"),
    "bytes_of_a_union": ("typedef unsigned char element", "union { int w[2]; element b[8]; } u;", "u.b", "", "u.b[n]"),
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
    element, declared, target, field, behind = (CASES | INSIDE_AN_ELEMENT)[name]
    return LOOP.format(element=element, object=declared, target=target, field=field, behind=behind, changed=CHANGED, kept=KEPT)


def _contract(*assigns: str) -> MatchedLoop:
    one = IntConstant("1")
    return MatchedLoop(LoopContract("src/a.c", 1, (one,), tuple(parse_clause(text, ClauseKind.ASSIGNS) for text in assigns), one), None)


@pytest.mark.parametrize("name", CASES)
def test_a_loop_forgets_every_element_of_a_range_and_nothing_else(tmp_path, name):
    assert _statuses(tmp_path, _loop(name)) == {CHANGED: {PROPERTY_FAILED}, KEPT: {PROPERTY_HOLDS}, COMPLETE: {PROPERTY_HOLDS}}


@pytest.mark.parametrize("name", ["int_array", "struct_array", "int_heap", "struct_with_a_bool", *INSIDE_AN_ELEMENT])
def test_the_havoc_of_cbmc_itself_misses_the_last_element(tmp_path, name):
    assert _statuses(tmp_path, _loop(name), own=False)[CHANGED] == {PROPERTY_HOLDS}


@pytest.mark.parametrize(("any_length", "status"), [("0", PROPERTY_HOLDS), ("1", PROPERTY_FAILED)])
def test_a_range_that_ends_inside_an_element_fails_the_check_of_the_havoc(tmp_path, any_length, status):
    assert _statuses(tmp_path, BYTES_OF_WORDS.replace("ANY_LENGTH", any_length))[COMPLETE] == {status}


@pytest.mark.parametrize("name", INSIDE_AN_ELEMENT)
def test_a_range_inside_one_element_of_an_array_fails_the_check_but_the_array_itself_is_forgotten(tmp_path, name):
    assert _statuses(tmp_path, _loop(name))[COMPLETE] == {PROPERTY_FAILED}
    target = INSIDE_AN_ELEMENT[name][2]
    named = _loop(name).replace(f"__CPROVER_object_upto({target}, n * sizeof({target}[0]))", target)
    assert _statuses(tmp_path, named, own=False)[CHANGED] == {PROPERTY_FAILED}


SEVENS = """#include "tally.h"
int tally_below(const int *a, int n, int x)
{{
    int seen{size}, last = (n < 4 ? n : 4) - 1;
    {array}[last] = 7;
    for (int i = 0; i <= last; i++) {{
        {array}[i] = 7;
    }}
    return {array}[last] == 7 ? 0 : -1;
}}
"""


def _sevens(tmp_path, size: str, array: str):
    assigns = ["i", f"__CPROVER_object_upto({array}, (last + 1) * 4)"]
    contract = below_contract(6, invariant=["0 <= i", "i <= last + 1"], assigns=assigns, decreases="last + 1 - i")
    return below_gate(tmp_path, contract, extra={TALLY_SOURCE: SEVENS.format(size=size, array=array)})


def test_the_gate_forgets_the_last_element_of_a_range(tmp_path):
    result = _sevens(tmp_path, "[4]", "seen")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.PROPERTY_UNPROVED], result.summary


def test_the_gate_names_the_contract_of_a_range_that_cbmc_cannot_forget(tmp_path):
    result = _sevens(tmp_path, "[2][4]", "seen[1]")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result)[0] is Reason.CONTRACT_REJECTED, result.summary
    assert f"{TALLY_SOURCE}:6: __CPROVER_object_upto(seen[1], ((last + 1) * 4))" in result.summary


def test_contracts_without_a_range_need_no_havoc():
    assert slice_havoc([_contract("i", "*p", "__CPROVER_object_whole(a)")]) == ""
