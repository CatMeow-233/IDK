from __future__ import annotations

import json

import pytest
from goto_pipeline_support import INDUCTIVE_MODELS, PROPERTY_HOLDS, cbmc_results, described, instrumented, linked, run_tool, tool

from leanc.backends.inductive.lost_accesses import ACCESSES_FLAGS, PROGRAM_FLAG, numbers_without_a_pointer_write
from leanc.backends.inductive.stand_ins import SymexListing, read_listing

PROGRAM = "program.c"
UNWIND = 6
WRONG = "wrong"
PLACE = "// 7 file src/a.c line 5 function f"
VARIABLE = {"id": "symbol"}
THROUGH_POINTER = {"id": "member", "sub": [{"id": "dereference", "sub": [VARIABLE]}]}


def _program(kind: str, target: dict) -> str:
    text = f"        {PLACE}\n        // Labels: again\n     5: {kind} s := \"\n        // 9 no location\n        END_FUNCTION\"\n"
    return json.dumps([{"functions": [{"name": "f", "instructions": [{"instructionId": kind, "instruction": text, "operands": [target]}]}]}])


@pytest.mark.parametrize(
    ("kind", "target", "changes_nothing"),
    [
        ("GOTO", THROUGH_POINTER, True),
        ("ASSUME", THROUGH_POINTER, True),
        ("SET_RETURN_VALUE", THROUGH_POINTER, True),
        ("ASSIGN", VARIABLE, True),
        ("FUNCTION_CALL", {"id": "nil"}, True),
        ("ASSIGN", THROUGH_POINTER, False),
        ("FUNCTION_CALL", THROUGH_POINTER, False),
        ("OTHER", VARIABLE, False),
        ("NEW_KIND", VARIABLE, False),
    ],
)
def test_only_instructions_that_can_write_through_a_pointer_can_lose_a_write(kind, target, changes_nothing):
    assert numbers_without_a_pointer_write(_program(kind, target)) == ({"7"} if changes_nothing else set())


@pytest.mark.parametrize("program", ["", "[]", '[{"functions": [3]}]', '[{"functions": [{"instructions": [{"instructionId": "GOTO"}]}]}]'])
def test_an_unreadable_program_is_an_error(program):
    assert isinstance(numbers_without_a_pointer_write(program), str)


LOOP = """
__CPROVER_size_t nondet_size_t(void);
void *memcpy(void *dst, const void *src, __CPROVER_size_t n);
struct cursor {{ int *at; int moved; }};
const int table[4] = {{1, 2, 3, 4}};
static int get(const int *q) {{ return *q; }}
static int get_behind(const int **q) {{ return **q; }}
static int sign(const int *p) {{ int c; if (*p < 0) c = -1; else c = 1; return c; }}
int main(void)
{{
    int a[2] = {{1, 1}}, b[2] = {{3, 4}}, chosen;
    struct cursor c = {{a, 0}}, d;
    int *p = a, *none = chosen ? a : (int *)0, sum = 0;
    const int *r = a;
    int n;
    __CPROVER_assume(n >= 0 && n <= {most});
    int i = 0;
    {before}
    while (i < n)
    __CPROVER_assigns({assigns})
    __CPROVER_loop_invariant(0 <= i && i <= n{invariant})
    __CPROVER_decreases(n - i)
    {{
        {body}
        i++;
    }}
    {after}
    __CPROVER_assert(a[0] + b[0] + sum != 5, "used");
    return 0;
}}
"""
WITH_AN_ADDRESS = frozenset({"a", "b", "c", "d", "table"})
LOST = {
    "pointer_in_a_forgotten_object": {"assigns": "i, __CPROVER_object_whole(&c)", "invariant": " && (c.at == a || c.at == b)", "after": "*c.at = 0;"},
    "pointer_forgotten_by_itself": {"assigns": "i, p", "invariant": " && p == a + i", "body": "p++;", "after": "if (i < 2) *p = 0;"},
    "write_in_the_loop": {"assigns": "i, c, a[0], b[0]", "invariant": " && (c.at == a || c.at == b)", "body": "c.at = b; *c.at = 0;", "before": "*c.at = 0;", "after": "*c.at = 1;"},
    "copied_pointer": {"assigns": "i", "body": ";", "after": "memcpy(&d, &c, sizeof d); if (d.at == a + (n > 0)) *d.at = 0;"},
    "assumed_pointer": {"assigns": "i", "body": ";", "after": "int *q; __CPROVER_assume(q == a + (n > 0)); *q = 0;"},
}
SAME = {
    "two_values_of_a_moved_pointer": {
        "most": "3", "assigns": "i, r", "invariant": " && r == (i <= 1 ? a + i : table + i - 2)",
        "body": 'int x = *r; r++; if (i == 2) __CPROVER_assert(x == *r, "wrong"); if (i == 1) r = table;',
    },
    "invariant_about_the_object": {
        "assigns": "i, r", "invariant": " && r == (i == 0 ? a : table + i - 1) && *r == 1", "body": "r = i == 0 ? table : r + 1;",
        "after": 'if (i == 2) __CPROVER_assert(table[1] == 1, "wrong");',
    },
    "two_calls_of_one_function": {
        "assigns": "i", "after": 'const int *u; __CPROVER_assume(u == table + n); __CPROVER_assert(get(u) == get(u + 1), "wrong");',
    },
    "pointer_declared_twice": {
        "assigns": "i",
        "after": "for (int k = 0; k < 2; k++) { const int *u; __CPROVER_assume(u == table + n + k); "
        'if (k == 0) sum = *u; else __CPROVER_assert(sum == *u, "wrong"); }',
    },
    "two_values_of_a_copied_pointer": {
        "assigns": "i",
        "after": 'const int *u; __CPROVER_assume(u == table + n); const int *w = u; sum = *w; w = u + 1; __CPROVER_assert(sum == *w, "wrong");',
    },
    "neighbours_of_a_pointer_without_a_value": {
        "assigns": "i", "after": 'const int *u; __CPROVER_assume(u == table + n); __CPROVER_assert(u[0] == u[1], "wrong");',
    },
    "copied_pointer_in_a_record": {
        "assigns": "i",
        "after": "struct { const int *at; } w; const int *u; __CPROVER_assume(u == table + n); w.at = u; sum = *w.at; w.at = u + 1; "
        '__CPROVER_assert(sum == *w.at, "wrong");',
    },
    "pointer_to_a_moved_pointer": {
        "assigns": "i",
        "after": "const int *rows[4] = {table, table + 1, table + 2, table + 3}; const int **u; __CPROVER_assume(u == rows + n); "
        'sum = **u; u++; __CPROVER_assert(sum == **u, "wrong");',
    },
    "pointer_to_a_pointer_in_two_calls": {
        "assigns": "i",
        "after": "const int *rows[4] = {table, table + 1, table + 2, table + 3}; const int **u; __CPROVER_assume(u == rows + n); "
        '__CPROVER_assert(get_behind(u) == get_behind(u + 1), "wrong");',
    },
    "object_changed_under_the_pointer": {
        "assigns": "i", "after": 'const int *u; __CPROVER_assume(u == b + (n > 0)); sum = *u; b[n > 0] = 9; __CPROVER_assert(sum == *u, "wrong");',
    },
}
KNOWN_AFTER_A_TEST = {
    "in_one_branch": 'if (*u == 3) sum = 0; __CPROVER_assert(*u == 3, "wrong");',
    "changed_in_the_branch": 'if (*u == 3) { b[n > 0] = 9; __CPROVER_assert(*u == 3, "wrong"); }',
    "changed_after_an_assumption": '__CPROVER_assume(*u == 3); b[n > 0] = 9; __CPROVER_assert(*u == 3, "wrong");',
}
SAME |= {
    f"tested_object_{name}": {"assigns": "i", "after": f"const int *u; __CPROVER_assume(u == b + (n > 0)); {text}"}
    for name, text in KNOWN_AFTER_A_TEST.items()
}
FOUND = {
    "index_instead_of_a_pointer": {"assigns": "i, a[0], a[1]", "body": "p[i] = 0;", "after": "*c.at = 1;"},
    "moved_pointer_that_only_reads": {"assigns": "i, p, sum", "invariant": " && p == a + i && sum == 0", "body": "sum = *p == 9 ? 0 : 0; p++;", "after": "a[0] = 1;"},
    "pointer_with_one_value": {"assigns": "i, __CPROVER_object_whole(&c)", "invariant": " && c.at == a", "after": "*c.at = 0;"},
    "null_or_known": {"assigns": "i", "body": ";", "after": "if (none != (int *)0 || i > 5) *none = 0;"},
    "two_reads_of_one_value": {"assigns": "i, p, sum", "invariant": " && p == a + i", "body": "sum = *p == 1; if (*p > 3) sum = *p > 4; p++;", "after": "sum = sum == 1;"},
    "neighbours_of_one_value": {"assigns": "i, r, sum", "invariant": " && r == table + 2 * i && sum == 0", "before": "r = table;", "body": "sum = r[0] == r[1]; r += 2;"},
    "field_instead_of_the_object": {"assigns": "i, c.moved", "body": "c.moved = i;", "after": "*c.at = 0;"},
}


def _listed(tmp_path, parts: dict[str, str]) -> tuple[SymexListing, frozenset[str]]:
    (tmp_path / PROGRAM).write_text(LOOP.format(**{"most": "2", "before": "", "invariant": "", "body": ";", "after": "", **parts}))
    instrumented(tmp_path, linked(tmp_path, [PROGRAM, str(INDUCTIVE_MODELS)]))
    argv = [tool("cbmc"), "dfcc.goto", "--no-library", "--unwind", str(UNWIND), "--unwinding-assertions", "--json-ui"]
    text, program = (run_tool([*argv, *flags], tmp_path).stdout for flags in (ACCESSES_FLAGS, (PROGRAM_FLAG,)))
    listing, quiet = read_listing(text), numbers_without_a_pointer_write(program)
    assert isinstance(listing, SymexListing) and isinstance(quiet, frozenset), (listing, quiet)
    return listing, quiet


def _lost_writes(tmp_path, parts: dict[str, str]) -> list[str]:
    listing, quiet = _listed(tmp_path, parts)
    return [write.describe() for write in listing.writes() if write.step.place.number not in quiet]


@pytest.mark.parametrize("name", LOST)
def test_cbmc_loses_a_write_through_a_pointer_that_may_hold_any_address(needs_cbmc, tmp_path, name):
    found = _lost_writes(tmp_path, LOST[name])
    assert found and all(PROGRAM in write for write in found)


@pytest.mark.parametrize("name", SAME)
def test_cbmc_gives_two_reads_of_different_objects_one_value(needs_cbmc, tmp_path, name):
    listing, _ = _listed(tmp_path, SAME[name])
    results = cbmc_results(tmp_path, "dfcc.goto", unwind=UNWIND)
    assert {result["status"] for result in described(results, WRONG)} == {PROPERTY_HOLDS}
    assert list(listing.repeated_reads(WITH_AN_ADDRESS))


@pytest.mark.parametrize("name", FOUND)
def test_ordinary_accesses_reach_a_known_object_or_one_value(needs_cbmc, tmp_path, name):
    assert _lost_writes(tmp_path, FOUND[name]) == []
    assert list(_listed(tmp_path, FOUND[name])[0].repeated_reads(WITH_AN_ADDRESS)) == []


def test_a_branch_on_the_value_of_a_stand_in_is_no_write(needs_cbmc, tmp_path):
    after = "const int *u; __CPROVER_assume(u == table + n); sum = sign(u);"
    listing, quiet = _listed(tmp_path, {"assigns": "i", "after": after})
    assert {write.step.place.number for write in listing.writes()} <= quiet
