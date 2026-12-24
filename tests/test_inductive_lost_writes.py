from __future__ import annotations

import json

import pytest
from goto_pipeline_support import INDUCTIVE_MODELS, instrumented, linked, run_tool, tool

from leanc.backends.inductive.lost_writes import (
    PROGRAM_FLAG,
    STEPS_HEADING,
    WRITES_FLAGS,
    places_without_a_pointer_write,
    writes_to_stand_ins,
)

PROGRAM = "program.c"
KNOWN, NULL, NUMBER, UNKNOWN = "object_descriptor(main::1::a!0@1[0], 0)", "object_descriptor(NULL-object, 0)", "object_descriptor(integer_address, unknown)", "unknown"
WRITE = "// 7 file src/a.c line 5 function f\n(12) invalid_object!0#2 == (c ? 1 : 0)\n"
OF_A_VARIABLE = "// 7 file src/a.c line 5 function f\n(12) p$object!0@1#1 == 0\n"
SOME_LINE = "src/a.c:5 in f(): a write through"
LISTINGS = {
    "any_address": ([KNOWN, UNKNOWN], WRITE, [f"{SOME_LINE} s->p"]),
    "a_number": ([NUMBER, KNOWN], WRITE, [f"{SOME_LINE} s->p"]),
    "never_assigned": (["object_descriptor(f::1::s$object, 0)"], WRITE, [f"{SOME_LINE} s->p"]),
    "null_or_known": ([KNOWN, NULL], WRITE, []),
    "only_read": ([UNKNOWN], "// 7 file src/a.c line 5 function f\n(12) x!0@1#2 == invalid_object!0#0\n", []),
    "after_the_last_open_check": ([UNKNOWN], WRITE.replace("(12)", "(sliced)"), [f"{SOME_LINE} s->p"]),
    "not_listed": ([UNKNOWN], OF_A_VARIABLE, [f"{SOME_LINE} a pointer"]),
    "in_a_model": ([UNKNOWN], WRITE.replace("src/a.c line 5 function f", "<builtin-library-free> line 5 function free"), ["free(): a write through s->p"]),
}


def _listing(targets: list[str], steps: str) -> str:
    entry = {"Pointer": "f::1::s!0@1#2->p", "PointsToSet": targets, "Value": "(c ? main::1::a!0@1 : symex::invalid_object)"}
    return json.dumps([{"program": "CBMC"}, entry])[:-1] + STEPS_HEADING + steps


def _described(listing: str, program: str = '[{"functions": []}]') -> list[str]:
    written, unchanged = writes_to_stand_ins(listing), places_without_a_pointer_write(program)
    assert not isinstance(written, str) and not isinstance(unchanged, str), (written, unchanged)
    return list(dict.fromkeys(write.describe() for write in written if write.place not in unchanged))


@pytest.mark.parametrize("name", LISTINGS)
def test_writes_that_reach_no_known_object(name):
    targets, steps, expected = LISTINGS[name]
    assert _described(_listing(targets, steps)) == expected


@pytest.mark.parametrize(
    "listing", ["", "[]", f"[{STEPS_HEADING}{WRITE}"[1:], f'[{{"PointsToSet": 3}}{STEPS_HEADING}', f"[3{STEPS_HEADING}", f'[{{"PointsToSet": []}}{STEPS_HEADING}']
)
def test_an_unreadable_listing_is_never_read_as_no_lost_write(listing):
    assert isinstance(writes_to_stand_ins(listing), str)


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
    assert places_without_a_pointer_write(_program(kind, target)) == ({PLACE} if changes_nothing else set())


@pytest.mark.parametrize("program", ["", "[]", '[{"functions": [3]}]', '[{"functions": [{"instructions": [{"instructionId": "GOTO"}]}]}]'])
def test_an_unreadable_program_is_an_error(program):
    assert isinstance(places_without_a_pointer_write(program), str)


LOOP = """
__CPROVER_size_t nondet_size_t(void);
void *memcpy(void *dst, const void *src, __CPROVER_size_t n);
struct cursor {{ int *at; int moved; }};
int main(void)
{{
    int a[2] = {{1, 2}}, b[2] = {{3, 4}}, chosen;
    struct cursor c = {{a, 0}}, d;
    int *p = a, *none = chosen ? a : (int *)0, sum = 0;
    int n;
    __CPROVER_assume(n >= 0 && n <= 2);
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
LOST = {
    "pointer_in_a_forgotten_object": {"assigns": "i, __CPROVER_object_whole(&c)", "invariant": " && (c.at == a || c.at == b)", "after": "*c.at = 0;"},
    "pointer_forgotten_by_itself": {"assigns": "i, p", "invariant": " && p == a + i", "body": "p++;", "after": "if (i < 2) *p = 0;"},
    "write_in_the_loop": {"assigns": "i, c, a[0], b[0]", "invariant": " && (c.at == a || c.at == b)", "body": "c.at = b; *c.at = 0;", "before": "*c.at = 0;", "after": "*c.at = 1;"},
    "copied_pointer": {"assigns": "i", "body": ";", "after": "memcpy(&d, &c, sizeof d); if (d.at == a + (n > 0)) *d.at = 0;"},
    "assumed_pointer": {"assigns": "i", "body": ";", "after": "int *q; __CPROVER_assume(q == a + (n > 0)); *q = 0;"},
}
FOUND = {
    "index_instead_of_a_pointer": {"assigns": "i, a[0], a[1]", "body": "p[i] = 0;", "after": "*c.at = 1;"},
    "moved_pointer_that_only_reads": {"assigns": "i, p, sum", "invariant": " && p == a + i && sum == 0", "body": "sum = *p == 9 ? 0 : 0; p++;", "after": "a[0] = 1;"},
    "pointer_with_one_value": {"assigns": "i, __CPROVER_object_whole(&c)", "invariant": " && c.at == a", "after": "*c.at = 0;"},
    "null_or_known": {"assigns": "i", "body": ";", "after": "if (none != (int *)0 || i > 5) *none = 0;"},
    "read_of_one_value": {"assigns": "i, p, sum", "invariant": " && p == a + i", "body": "sum = *p == 1; p++;", "after": "sum = sum == 1;"},
    "field_instead_of_the_object": {"assigns": "i, c.moved", "body": "c.moved = i;", "after": "*c.at = 0;"},
}


def _writes_of(tmp_path, parts: dict[str, str]) -> list[str]:
    (tmp_path / PROGRAM).write_text(LOOP.format(**{"before": "", "invariant": "", "body": ";", "after": "", **parts}))
    instrumented(tmp_path, linked(tmp_path, [PROGRAM, str(INDUCTIVE_MODELS)]))
    argv = [tool("cbmc"), "dfcc.goto", "--no-library", "--unwind", "6", "--unwinding-assertions", "--json-ui"]
    listing, program = (run_tool([*argv, *flags], tmp_path).stdout for flags in (WRITES_FLAGS, (PROGRAM_FLAG,)))
    return _described(listing, program)


@pytest.mark.parametrize("name", LOST)
def test_cbmc_loses_a_write_through_a_pointer_that_may_hold_any_address(needs_cbmc, tmp_path, name):
    found = _writes_of(tmp_path, LOST[name])
    assert found and all(PROGRAM in write for write in found)


@pytest.mark.parametrize("name", FOUND)
def test_ordinary_writes_reach_a_known_object(needs_cbmc, tmp_path, name):
    assert _writes_of(tmp_path, FOUND[name]) == []
