from __future__ import annotations

import pytest
from handed_arrays_support import ANY_ARRAY, wrongly_judged

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")

THE_SECOND, THE_EIGHTH = 2, 8
SPELLED = {
    "characters": (
        ("p->name", "(char *)&p->name", "&p->name[0]", "same@(p->name)", "place@(p, 0)", "(b ? p->name : p->full)", "(0, p->name)", "({ p->name; })", "(char *)(void *)p->name", "p->inner.code"),
        (
            "(X)[b - 1] = 1;", "*(X + b - 1) = 1;", "(b - 1)[X] = 1;", "(X)[b - 1]++;", "(X)[b - 1] += 2;", "b = (X)[b - 1];", "if ((X)[b - 1]) b = 0;", "*&(X)[b - 1] = 1;", "(X + 1)[b - 2] = 1;",
            "(X)[b - 1] = (X)[0];", "swap@(&(X)[b - 1], big);", "memset(&(X)[b - 1], 0, 1);",
        ),
    ),
    "rows": (
        ("p->rows", "&p->rows[0]", "rows@(p)", "(b ? p->rows : (char (*)[4])big)", "(0, p->rows)", "({ p->rows; })", "(char (*)[4])(void *)p->rows"),
        (
            "(X)[b - 1][1] = 1;", "*(X)[b - 1] = 1;", "(*(X + b - 1))[1] = 1;", "*(X + b - 1)[0] = 1;", "(X)[b - 1][1]++;", "strcpy((X)[b - 1], \"a\");", "strcpy(*(X + b - 1), \"a\");", "(void)strlen((X)[b - 1]);",
            "store@((X)[b - 1], \"a\", 2);", "(X + 1)[b - 2][1] = 1;", "memset((X)[b - 1], 0, 4);",
        ),
    ),
    "structs": (
        ("n.list", "&n.list[0]", "next@(&n, 0)", "(b ? n.list : next@(&n, 1))", "(0, n.list)", "({ n.list; })"),
        (
            "(X)[b - 1].value = 1;", "(X + b - 1)->value = 1;", "(*(X + b - 1)).value++;", "(X)[b - 1].key[1] = 1;", "strcpy((X)[b - 1].key, \"a\");", "*(X)[b - 1].key = 1;", "(X)[b - 1] = (X)[0];",
            "b = (X)[b - 1].value * 2;", "fill@(&(X)[b - 1], sizeof *(X));", "touch@(&(X)[b - 1]);",
        ),
    ),
}


@pytest.mark.parametrize("name", SPELLED)
def test_every_spelling_of_a_pointer_and_of_an_access_is_checked_against_the_array(tmp_path, name):
    pointers, accesses = SPELLED[name]
    codes = [f"struct nodes n = {{{{{{\"ab\", 1}}}}}}; {access.replace('X', pointer)}" for pointer in pointers for access in accesses]
    assert wrongly_judged(tmp_path, dict.fromkeys(codes, lambda b: b == THE_EIGHTH), ANY_ARRAY, (THE_SECOND, THE_EIGHTH)) == []
