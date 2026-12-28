from __future__ import annotations

import subprocess

from leanc.backends.syntax_trees import AST_DUMP_FLAGS, project_unit
from leanc.rules.clang_tree import parsed_tree, wrapped
from leanc.rules.harness_looks import looks_in_the_harness

UNIT = "unit.c"
PROGRAM = """#include <assert.h>
void __CPROVER_assert(_Bool, const char *);
enum colour { RED, BLUE };
struct pair { int left; unsigned flag : 1; const char *name; };
typedef struct { struct pair pair; unsigned char grid[2][2]; union { int a; float b; } either; } table;
int sum(int, int);
long counted(void);
static int helper(int depth)
{
    for (int i = 0; i < depth; i++) { long inside = i; __CPROVER_assert(0, "leanc_reach:" "loop"); }
    return depth;
}
int main(void)
{
    static double kept[20];
    register int fast = 1;
    table whole = { { 1, 1, 0 }, { { 1, 2 }, { 3, 4 } }, { 1 } };
    struct pair p = { 1, 1, 0 };
    float level = 2;
    enum colour seen = BLUE;
    __CPROVER_assert(seen, "an enum by itself");
    int values[3] = { 1, 2, 3 }, *first = values;
    if (sum(1, 2) == 3) values[0] = 4;
    assert(sum(p.left, 2) == 3 && (values[1] < counted() || !p.flag));
    assert(p.name == 0 && level > 0.5f);
    __CPROVER_assert(seen == BLUE, "blue");
    assert(counted());
    assert(first && (_Bool)(p.left != 4));
    struct both { int first; } twofold = { 1 };
    { struct both { int second; } other = { 2 }; other.second = twofold.first; }
    { int deep = helper(2); __CPROVER_assert(0, "leanc_reach:" "end"); }
    int behind = fast;
    return 0;
}
"""


def test_every_number_that_an_assertion_compares_and_every_number_that_a_probe_sees_is_looked_at(tmp_path, needs_clang):
    def clang(*flags: str, text: str) -> str:
        (tmp_path / UNIT).write_text(text)
        return subprocess.run(["clang", "-std=gnu17", *flags, UNIT], cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    program = clang("-E", text=PROGRAM)
    unit = project_unit(UNIT, parsed_tree(clang(*AST_DUMP_FLAGS, text=program)), program, tmp_path)
    looks = looks_in_the_harness(unit.declarations, program)
    beside = [look for look in looks if look.is_beside]
    looks = [look for look in looks if not look.is_beside]
    assert [(look.code, look.type) for look in beside[:3]] == [("inside", "long"), ("i", "int"), ("depth", "int")]
    behind_a_block = ["deep", *(f"values[{at}]" for at in range(3)), "level", "p.left"]
    parts_of_the_table = ["whole.pair.left", *(f"whole.grid[{row}][{column}]" for row in range(2) for column in range(2))]
    assert [look.code for look in beside[3:]] == [*behind_a_block, *parts_of_the_table, *(f"kept[{at}]" for at in range(8))]
    assert [(look.code, look.type, look.line) for look in looks] == [
        ("seen", "_Bool", 21),
        ("sum(p.left, 2)", "int", 24),
        ("values[1]", "long", 24),
        ("counted()", "long", 24),
        ("p.flag", "unsigned int", 24),
        ("level", "float", 25),
        ("seen", "unsigned int", 26),
        ("counted()", "long", 27),
        ("p.left", "int", 28),
    ]
    text = wrapped(program, [look.wrap(number) for number, look in enumerate(looks)] + [look.wrap(90) for look in beside[:2]])
    assert '(lean_c_looked_at(90, (long long)(inside)), (lean_c_looked_at(90, (long long)(i)), __CPROVER_assert(0, "leanc_reach:" "loop")));' in text
    assert "__CPROVER_assert(((_Bool)lean_c_looked_at(0, (long long)(_Bool)(seen))), " in text
    assert "if (((int)lean_c_looked_at(1, (long long)(int)(sum(p.left, 2)))) == 3 && " in text
    assert "((float)lean_c_looked_at_float(5, (double)(float)(level))) > 0.5f" in text
