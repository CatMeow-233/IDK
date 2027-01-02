from __future__ import annotations

import pytest
from goto_pipeline_support import PROPERTY_FAILED, PROPERTY_HOLDS, described, dfcc_results, models_for, run_tool, tool
from inductive_build_support import TALLY_SOURCE
from inductive_gate_support import codes, with_one_kind_of_block
from inductive_soundness_support import below_contract, below_gate

import leanc.backends.inductive.linking as linking
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.backends.inductive.assigned_ranges import has_assigned_ranges
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.lang.c_expr import ClauseKind, IntConstant, parse_clause
from leanc.rules.loop_contracts import LoopContract
from leanc.rules.loop_sites import MatchedLoop

pytestmark = pytest.mark.usefixtures("needs_cbmc")

PROGRAM = "program.c"
MODELS = "models.c"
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
    "row": (INT, "element m[3][6];", "m[1]", "", "m[2][0]"),
    "record": (INT, "struct { int id; element v[6]; } s[3];", "s[1].v", "", "s[2].id"),
    "bytes_of_a_union": ("typedef unsigned char element", "union { int w[2]; element b[8]; } u;", "u.b", "", "u.b[n]"),
}
ROW_OF_A_BLOCK = (INT, "element (*m)[6] = __CPROVER_allocate((n + 1) * sizeof(*m), 0);", "m[1]", "", "m[2][0]")
BLOCK_OF_WORDS = "int *words = __CPROVER_allocate(size / 4 * sizeof(int), 0)"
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
    int n, size;
    __CPROVER_assume(n >= 1 && n <= 8 && size >= n && size <= 12 && size % 4 == 0 && (n % 4 == 0 || ANY_LENGTH));
    WORDS;
    clear((char *)words, n);
    return 0;
}
"""


def _statuses(tmp_path, text: str, *, own: bool = True) -> dict[str, set[str]]:
    (tmp_path / PROGRAM).write_text(text)
    table = parse_symbol_table(run_tool([tool("cbmc"), PROGRAM, *SHOW_SYMBOL_TABLE], tmp_path).stdout)
    (tmp_path / MODELS).write_text(models_for(object_sizes([table]), assigns_ranges=own))
    results = dfcc_results(tmp_path, [PROGRAM, MODELS], unwind=UNWIND)
    return {text: {result["status"] for result in described(results, text)} for text in (CHANGED, KEPT, COMPLETE)}


def _loop(name: str) -> str:
    return _loop_over(*CASES[name])


def _loop_over(element: str, declared: str, target: str, field: str, behind: str) -> str:
    return LOOP.format(element=element, object=declared, target=target, field=field, behind=behind, changed=CHANGED, kept=KEPT)


def _contract(*assigns: str) -> MatchedLoop:
    one = IntConstant("1")
    return MatchedLoop(LoopContract("src/a.c", 1, (one,), tuple(parse_clause(text, ClauseKind.ASSIGNS) for text in assigns), one), None)


@pytest.mark.parametrize("name", CASES)
def test_a_loop_forgets_every_element_of_a_range_and_nothing_else(tmp_path, name):
    assert _statuses(tmp_path, _loop(name)) == {CHANGED: {PROPERTY_FAILED}, KEPT: {PROPERTY_HOLDS}, COMPLETE: {PROPERTY_HOLDS}}


@pytest.mark.parametrize("name", ["int_array", "int_heap"])
def test_a_range_whose_size_cbmc_simplifies_twice_is_forgotten_too(tmp_path, name):
    size = "__CPROVER_size_t size = (n < 5 ? n : 5) * sizeof(element);\n    int i = 0;"
    loop = _loop(name).replace("int i = 0;", size).replace("n * sizeof(a[0])", "size")
    assert _statuses(tmp_path, loop) == {CHANGED: {PROPERTY_FAILED}, KEPT: {PROPERTY_HOLDS}, COMPLETE: {PROPERTY_HOLDS}}


@pytest.mark.parametrize("name", ["int_array", "struct_array", "int_heap", "struct_with_a_bool", "row", "record", "bytes_of_a_union"])
def test_the_havoc_of_cbmc_itself_misses_the_last_element(tmp_path, name):
    assert _statuses(tmp_path, _loop(name), own=False)[CHANGED] == {PROPERTY_HOLDS}


@pytest.mark.parametrize(
    ("words", "any_length", "status"),
    [("int words[3]", "1", PROPERTY_HOLDS), (BLOCK_OF_WORDS, "0", PROPERTY_HOLDS), (BLOCK_OF_WORDS, "1", PROPERTY_FAILED)],
)
def test_a_range_that_ends_inside_an_element_is_complete_except_in_a_block_of_unknown_size(tmp_path, words, any_length, status):
    assert _statuses(tmp_path, BYTES_OF_WORDS.replace("ANY_LENGTH", any_length).replace("WORDS", words))[COMPLETE] == {status}


def test_a_row_of_a_block_of_unknown_size_fails_the_check_but_the_row_itself_is_forgotten(tmp_path):
    loop = _loop_over(*ROW_OF_A_BLOCK)
    assert _statuses(tmp_path, loop)[COMPLETE] == {PROPERTY_FAILED}
    named = loop.replace("__CPROVER_object_upto(m[1], n * sizeof(m[1][0]))", "m[1]")
    assert named != loop and _statuses(tmp_path, named, own=False)[CHANGED] == {PROPERTY_FAILED}


SEVENS_LINE = 8
SEVENS = """#include <stdlib.h>
#include "tally.h"
int tally_below(const int *a, int n, int x)
{{
    {declared};
    int last = (n < 4 ? n : 4) - 1;
    {array}[last] = 7;
    for (int i = 0; i <= last; i++) {{
        {array}[i] = 7;
    }}
    return {array}[last] == 7 ? 0 : -1;
}}
"""


def _sevens(tmp_path, declared: str, array: str):
    assigns = ["i", f"__CPROVER_object_upto({array}, (last + 1) * 4)"]
    contract = below_contract(SEVENS_LINE, invariant=["0 <= i", "i <= last + 1"], assigns=assigns, decreases="last + 1 - i")
    return below_gate(tmp_path, contract, extra={TALLY_SOURCE: SEVENS.format(declared=declared, array=array)})


ROWS_ON_THE_HEAP = "int (*seen)[4] = malloc((n < 2 ? 2 : 3) * sizeof *seen)"


@pytest.mark.parametrize(("declared", "array"), [("int seen[4]", "seen"), ("int seen[2][4]", "seen[1]"), (ROWS_ON_THE_HEAP, "seen[1]")])
def test_the_gate_forgets_the_last_element_of_a_range(tmp_path, declared, array):
    result = _sevens(tmp_path, declared, array)
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result) == [Reason.PROPERTY_UNPROVED], result.summary


def test_the_gate_names_the_contract_of_a_range_that_cbmc_cannot_forget(tmp_path, monkeypatch):
    monkeypatch.setattr(linking, "inductive_library", with_one_kind_of_block)
    result = _sevens(tmp_path, ROWS_ON_THE_HEAP, "seen[1]")
    assert result.outcome is Outcome.INCONCLUSIVE and codes(result)[0] is Reason.CONTRACT_REJECTED, result.summary
    assert f"{TALLY_SOURCE}:{SEVENS_LINE}: __CPROVER_object_upto(seen[1], ((last + 1) * 4))" in result.summary
    assert "assigned-range" in {found.rule_id for found in result.diagnostics}


def test_only_a_contract_with_a_range_needs_the_hook():
    assert not has_assigned_ranges([_contract("i", "*p", "__CPROVER_object_whole(a)")])
    assert has_assigned_ranges([_contract("i"), _contract("*p", "__CPROVER_object_upto(a, n)")])
