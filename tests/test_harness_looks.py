from __future__ import annotations

import subprocess

from leanc.backends.syntax_trees import AST_DUMP_FLAGS, project_unit
from leanc.rules.clang_tree import parsed_tree, wrapped
from leanc.rules.harness_looks import looks_at_the_assertions

UNIT = "unit.c"
PROGRAM = """#include <assert.h>
void __CPROVER_assert(_Bool, const char *);
enum colour { RED, BLUE };
struct pair { int left; unsigned flag : 1; const char *name; };
int sum(int, int);
long counted(void);
int main(void)
{
    struct pair p = { 1, 1, 0 };
    float level = 2;
    enum colour seen = BLUE;
    int values[3] = { 1, 2, 3 }, *first = values;
    if (sum(1, 2) == 3) values[0] = 4;
    assert(sum(p.left, 2) == 3 && (values[1] < counted() || !p.flag));
    assert(p.name == 0 && level > 0.5f);
    __CPROVER_assert(seen == BLUE, "blue");
    assert(counted());
    assert(first && (_Bool)(p.left != 4));
    __CPROVER_assert(0, "leanc_reach:" "end");
    return 0;
}
"""


def test_every_number_that_an_assertion_compares_is_looked_at_once(tmp_path, needs_clang):
    def clang(*flags: str, text: str) -> str:
        (tmp_path / UNIT).write_text(text)
        return subprocess.run(["clang", "-std=gnu17", *flags, UNIT], cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    program = clang("-E", text=PROGRAM)
    unit = project_unit(UNIT, parsed_tree(clang(*AST_DUMP_FLAGS, text=program)), program, tmp_path)
    looks = looks_at_the_assertions(unit.declarations, program)
    assert [(look.code, look.type, look.line) for look in looks] == [
        ("sum(p.left, 2)", "int", 14),
        ("values[1]", "long", 14),
        ("counted()", "long", 14),
        ("p.flag", "unsigned int", 14),
        ("level", "float", 15),
        ("seen", "unsigned int", 16),
        ("counted()", "long", 17),
        ("p.left", "int", 18),
    ]
    text = wrapped(program, [look.wrap(number) for number, look in enumerate(looks)])
    assert "if (((int)lean_c_looked_at(0, (long long)(sum(p.left, 2)))) == 3 && " in text
    assert "((float)lean_c_looked_at_float(4, (double)(level))) > 0.5f" in text
