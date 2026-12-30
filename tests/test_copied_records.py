from __future__ import annotations

import pytest
from known_object_support import WITHOUT_A_COPY_BY_BYTES, both_runs, program, read_unit

from leanc.rules.pointer_bytes import copied_pointers

DECLARATIONS = f"{WITHOUT_A_COPY_BY_BYTES}static void put(void *to, const void *from, unsigned long n) {{ memcpy(to, from, n); }}\n"
SECOND_ELEMENT = "struct ops from = {0, &first[1]};"
TABLE = f"{SECOND_ELEMENT} struct ops t[3] = {{{{0, first}}, {{0, first}}, {{0, first}}}}; int at = nondet_bool();"
COPIED_TO_ONE_OF_SEVERAL_PLACES = {
    "element of an array": f"{TABLE} memcpy(&t[at], &from, sizeof from); if (!at) return 0; int *p = t[1].cell;",
    "element that a pointer names": f"{TABLE} struct ops *to = t + at; memmove(to, &from, sizeof *to); if (!at) return 0; int *p = t[1].cell;",
    "one of two objects": f"{TABLE} struct ops a = t[0], b = t[0]; memcpy(at ? &a : &b, &from, sizeof from); if (!at) return 0; int *p = a.cell;",
    "one of two blocks": f"{TABLE} struct ops *a = malloc(sizeof *a), *b = malloc(sizeof *b); if (!a || !b) return 0; *a = *b = t[0];"
    " memcpy(at ? a : b, &from, sizeof from); if (!at) return 0; int *p = a->cell;",
    "slot of a table": "int *from = &first[1], *t[2] = {first, first}, at = nondet_bool(); memcpy(&t[at], &from, sizeof from); if (!at) return 0; int *p = t[1];",
    "slot of a table, measured by the pointer to it": "int *from = &first[1], *t[2] = {first, first}, at = nondet_bool(), **slot = &t[at];"
    " memcpy(slot, &from, sizeof slot); if (!at) return 0; int *p = t[1];",
    "row of a table": "int *from[2] = {&first[1], &first[1]}, *t[2][2] = {{first, first}, {first, first}}, at = nondet_bool();"
    " memcpy(t[at], from, sizeof from); if (!at) return 0; int *p = t[1][1];",
    "helper with void pointers": f"{TABLE} put(&t[at], &from, sizeof from); if (!at) return 0; int *p = t[1].cell;",
    "copier as a value": f"{TABLE} void *(*copy)(void *, const void *, unsigned long) = memcpy; copy(&t[at], &from, sizeof from);"
    " if (!at) return 0; int *p = t[1].cell;",
}
COPIED_INTO_A_VARIABLE = {
    "variable": f"{TABLE} struct ops to = t[0]; memcpy(&to, &from, sizeof to); int *p = to.cell;",
    "variable measured by its type": f"{TABLE} struct ops to = t[0]; memcpy((void *)&to, &from, sizeof(struct ops)); int *p = to.cell;",
    "member": f"{TABLE} struct {{ int k; struct ops o; }} to = {{1, t[0]}}; memcpy(&to.o, &from, sizeof from); int *p = to.o.cell;",
    "whole array": f"{TABLE} struct ops to[3] = {{t[0], t[0], t[0]}}; t[1] = from; memcpy(to, t, sizeof to); int *p = to[1].cell;",
}
RIGHT = '__CPROVER_assert(p == &first[1], "right"); *p = 9; __CPROVER_assert(first[1] == 9 && first[0] == 0, "right");'
WRONG = '__CPROVER_assert(first[1] == 0, "wrong");'


def _runs(tmp_path, code: str) -> tuple[tuple[str, ...], set[str], set[str], list[str]]:
    text = program(f"{code} {RIGHT} {WRONG}", DECLARATIONS)
    copied = copied_pointers([read_unit(tmp_path, text).tree])
    plain, unknown, checked, unproved = both_runs(tmp_path, text, with_own_models=True)
    assert copied.names == () and unknown == []
    return copied.somewhere, plain, checked, unproved


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", COPIED_TO_ONE_OF_SEVERAL_PLACES)
def test_a_record_copied_to_one_of_several_places_keeps_the_places_of_its_pointers(tmp_path, name):
    somewhere, plain, checked, unproved = _runs(tmp_path, COPIED_TO_ONE_OF_SEVERAL_PLACES[name])
    assert somewhere and plain != {"wrong"} and checked == {"wrong"} and unproved == []


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("name", COPIED_INTO_A_VARIABLE)
def test_a_record_copied_into_a_variable_needs_no_second_run(tmp_path, name):
    somewhere, plain, _, _ = _runs(tmp_path, COPIED_INTO_A_VARIABLE[name])
    assert somewhere == () and plain == {"wrong"}
