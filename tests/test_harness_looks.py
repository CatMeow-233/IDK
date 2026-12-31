from __future__ import annotations

import subprocess

from leanc.backends.syntax_trees import AST_DUMP_FLAGS, project_unit
from leanc.rules.clang_tree import CODE_IN_A_TYPE, parsed_tree, wrapped
from leanc.rules.harness_looks import Look, looks_in_the_harness, types_named_in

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


WITH_NAMED_TYPES = """typedef unsigned char byte;
typedef struct { byte low, high; } half;
typedef half halves[2];
typedef enum { LOW, HIGH } part;
struct part { __typeof__(1 + 1) count; __typeof__(sizeof(int)) sizes[2]; byte letters[2]; half named[2]; };
double weighed(void);
void __CPROVER_assert(_Bool, const char *);
int main(void)
{
    part end = HIGH;
    struct part part = { 1, { 2, 3 }, { 4, 5 }, { { 6, 7 } } };
    __typeof__(part) other = part;
    __typeof__(part.sizes) list = { 1, 2 };
    __typeof__(&part) first = &other;
    __typeof__(part) row[2] = { part, part };
    __typeof__(weighed()) weight = weighed();
    __typeof__(struct { int left; }) box = { 4 };
    halves both = { { 1, 2 } };
    union parts { int whole; byte first; } either = { 1 };
    typedef long own; own mine[1] = { 3 };
    typedef short twofold; { typedef char twofold; twofold inner = 1; }
    twofold outer[1] = { 1 };
    __CPROVER_assert(weight + (__typeof__(part.count))2 > first->count, "sum");
    __CPROVER_assert(0, "leanc_reach:" "end");
    return 0;
}
"""


def looks_of(tmp_path, text: str) -> tuple[str, list[Look]]:
    def clang(*flags: str, text: str) -> str:
        (tmp_path / UNIT).write_text(text)
        return subprocess.run(["clang", "-std=gnu17", *flags, UNIT], cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    program = clang("-E", text=text)
    tree = clang(*AST_DUMP_FLAGS, text=program)
    unit = project_unit(UNIT, parsed_tree(tree), program, tmp_path)
    return program, looks_in_the_harness(unit.declarations, program, types_named_in(parsed_tree(tree)))


def test_a_typedef_is_read_and_no_look_writes_the_name_of_the_code_in_a_typeof(tmp_path, needs_clang):
    program, looks = looks_of(tmp_path, WITH_NAMED_TYPES)
    text = wrapped(program, [look.wrap(number) for number, look in enumerate(looks)])
    parts = ["count", "letters[0]", "letters[1]", "named[0].low", "named[0].high", "named[1].low", "named[1].high"]
    seen = [look.code for look in looks if look.is_beside]
    assert seen == ["mine[0]", *(f"both[{at}].{half}" for at in (0, 1) for half in ("low", "high")), "weight", *(f"{name}.{part}" for name in ("other", "part") for part in parts)]
    assert CODE_IN_A_TYPE not in text and {look.type for look in looks} == {"int", "long", "unsigned char", "double"}


def test_every_number_that_an_assertion_compares_and_every_number_that_a_probe_sees_is_looked_at(tmp_path, needs_clang):
    program, looks = looks_of(tmp_path, PROGRAM)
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
