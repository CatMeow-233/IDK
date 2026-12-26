from __future__ import annotations

import pytest
from handed_arrays_support import wrongly_judged

from leanc.rules.inserted_checks import OUTSIDE_THE_ARRAY, OUTSIDE_THE_NAMED_ARRAY, OUTSIDE_THE_POINTED_ARRAY

pytestmark = pytest.mark.usefixtures("needs_clang", "needs_cbmc")

LIST, BEYOND_THREE, NONE = "struct nodes n = {{{\"ab\", 1}, {\"cd\", 2}, {\"ef\", 3}}, {4}}; ", (lambda b: b > 3), (lambda b: False)
ANY_ARRAY = f"(?:{OUTSIDE_THE_ARRAY}|{OUTSIDE_THE_NAMED_ARRAY}|{OUTSIDE_THE_POINTED_ARRAY})"
ROWS = {
    "strcpy(p->rows[b - 1], \"ab\");": BEYOND_THREE, "memset(p->rows[b - 1], 0, 4);": BEYOND_THREE, "memset(p->rows[0] + 1, 0, 4 * b);": lambda b: True, "memcpy(p->rows[b - 1], big, b & 3);": lambda b: b > 4, "strcpy(*(p->rows + b - 1), \"ab\");": BEYOND_THREE,
    "(void)strlen(p->rows[b - 1]);": BEYOND_THREE, "(void)strncmp(p->rows[b & 3], \"ab\", b >> 2);": lambda b: b == 7, "strcpy(b & 1 ? p->rows[b - 1] : big, \"ab\");": lambda b: b in (5, 7), "char *at = p->rows[b - 1]; strcpy(at, \"ab\");": BEYOND_THREE,
    "strcpy(p->rows[b - 1] - 4, \"ab\");": lambda b: b in (1, 5, 6, 7, 8), "memset(p->rows[b % 4], 0, 4 * (3 - b % 4));": NONE, "fill@(p->rows[b % 4], 4 * (3 - b % 4));": NONE,
    "puts(p->rows[b - 1]);": BEYOND_THREE, "puts((char *)(p->rows + b - 1));": BEYOND_THREE, "printf(\"%s\", p->rows[b - 1]);": BEYOND_THREE, "printf(\"%.*s\", b & 1, p->rows[b - 1]);": lambda b: b > 4,
    "snprintf(p->rows[b - 1], 4, \"%d\", b);": BEYOND_THREE, "snprintf(p->rows[b - 1], (size_t)b, \"ab\");": BEYOND_THREE, "char (*rows)[4] = p->rows; snprintf(rows[b - 1], 4, \"%d\", b);": BEYOND_THREE,
    "line@(p->rows, b - 1, \"ab\");": BEYOND_THREE, "strcpy(pick@(p->rows, b - 1), \"ab\");": BEYOND_THREE, "*pick@(p->rows, b - 1) = 0;": BEYOND_THREE, "first@(p->rows, b - 1);": BEYOND_THREE,
    "set@(p->rows[b - 1], \"ab\");": BEYOND_THREE, "fill@(p->rows[b - 1], 4);": BEYOND_THREE, "char (*rows)[4] = p->rows + 1; memset(rows[b - 1], 0, sizeof rows[0]);": lambda b: b > 2, "clear@(p->rows + b - 1, 1);": BEYOND_THREE,
    "char (*rows)[4] = p->rows; *rows[b - 1] = 0;": BEYOND_THREE, "*(p->rows + b - 1)[0] = 0;": BEYOND_THREE, "((p->rows + 1)[b - 1] + 1)[1] = 0;": lambda b: b > 2, "char (*rows)[4] = p->rows; strcpy((rows + 1)[b - 1], \"ab\");": lambda b: b > 2, "char (*rows)[4] = p->rows; *(b & 1 ? rows[b - 1] : p->name) = 0;": lambda b: b in (5, 7), "*(b & 1 ? p->rows[b % 4] : p->name) = 0;": lambda b: b in (3, 7),
    "struct { struct node at[3][2]; int end[20]; } grid = {{{{\"a\", 1}}}}; struct node (*line)[2] = grid.at; line[b % 7]->value = 1;": lambda b: b % 7 > 2,
}
FLAT = {
    "flat@(p->rows[0], b - 1, \"ab\");": BEYOND_THREE, "flat@(&p->rows[0][0], 1, text);": BEYOND_THREE, "flat@(p->rows[2], -1, text);": BEYOND_THREE, "set@(p->rows[2] - 3, text);": lambda b: b > 2, "flat@(p->rows[1], -(b & 3), \"ab\");": lambda b: b & 3 > 1,
    "char *all = &p->rows[0][0]; for (int i = 0; i < b; i++) strcpy(all + 4 * i, \"abc\");": BEYOND_THREE, "(void)size@(p->rows[0] + 4 * (b - 1));": BEYOND_THREE, "char own[3][4] = {\"a\"}; flat@(own[0], b % 3, \"ab\");": NONE,
    "char (*at)[3] = (char (*)[3])(p->word + 1), *row = at[0]; strcpy(row + 3, text);": lambda b: b > 2,
}
STRUCTS = {
    "entry@(n.list, b - 1, \"ab\");": BEYOND_THREE, "strcpy(next@(&n, b - 1)->key, \"ab\");": BEYOND_THREE, "strcpy(key@(n.list, b - 1), \"ab\");": BEYOND_THREE, "*key@(n.list, b - 1) = 0;": BEYOND_THREE,
    "struct node *at = n.list; (void)strlen(at[b - 1].key);": BEYOND_THREE, "struct node *at = n.list + b - 1; memset(at->key, 0, sizeof at->key);": BEYOND_THREE, "struct node *at = n.list; set@(at[b - 1].key, \"ab\");": BEYOND_THREE,
    "struct node *at = n.list; swap@(&at[0].key[1], &at[b - 1].key[1]);": BEYOND_THREE, "struct node *at = n.list; int *value = &at[b - 1].value; *value = 7;": BEYOND_THREE, "memset(&n.list[b - 1].key[1], 0, 1);": BEYOND_THREE,
    "(void)find@(n.list, b, \"zz\");": BEYOND_THREE, "(void)find@(n.list, b, \"cd\");": NONE, "struct node *at = n.list, *end = at + 3; while (at != end) (at++)->key[0] = 0;": NONE,
}


@pytest.mark.parametrize("cases", [ROWS, FLAT, {f"{LIST}{code}": is_wrong for code, is_wrong in STRUCTS.items()}], ids=["rows", "one pointer over all rows", "structs"])
def test_what_a_library_call_or_a_helper_uses_lies_in_a_row_or_a_struct_of_the_table(tmp_path, cases):
    assert wrongly_judged(tmp_path, cases, ANY_ARRAY) == []
