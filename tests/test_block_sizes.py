from __future__ import annotations

from pathlib import Path

import pytest
from enum_operand_support import SOURCE, DirectRuns, enum_context
from front_end_words_support import run_in

from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.operand_conversions import operands_converted
from leanc.rules.block_sizes import may_misread_a_block_size
from leanc.toolchain.tools import find_cbmc

DECLARATIONS = """typedef unsigned long size_t;
void *malloc(size_t); void *calloc(size_t, size_t); void *realloc(void *, size_t); long labs(long); int printf(const char *, ...);
size_t nondet_size_t(void);
struct record { char kind; long value; short rest; }; struct box { size_t room, cells[2]; };
struct table { char row[8][(unsigned char)sizeof(char[260])]; }; union width { size_t room, cells[2]; };
size_t twice(size_t n); void *through(size_t n); void *(*get)(size_t);
"""
SIZES_READ_RIGHT = (
    "malloc(sizeof(struct record))", "malloc(k * sizeof(int))", "malloc(sizeof(struct record) * (k + 1))", "malloc((size_t)n * sizeof(int[3]))",
    "malloc((k ? k : 1) * sizeof(long))", "malloc(box.room * sizeof(int))", "malloc(at->cells[k & 1] * sizeof(int))", "malloc(*room * sizeof(int))",
    "malloc((2 * n + 2) * sizeof(int))", "malloc((size_t)(int)(2 * k) * sizeof(int))", "malloc((unsigned char)(3 * k) * sizeof(int))",
    "malloc(2 * 3 * sizeof(int))", "malloc(3 * sizeof(short) + 4)", "malloc(sizeof(struct record) + k * sizeof(int))",
    "malloc(k * sizeof(long) - 1)", "malloc(k * sizeof(long) + k * sizeof(int))", "malloc(2 * k)", "calloc(k, sizeof(struct record))",
    "calloc(1, k * sizeof(int))", "calloc(2 * k, sizeof(char))", "calloc(k * sizeof(int), 1)", "calloc(k * sizeof(int), sizeof(long))",
    "realloc(0, (k + 1UL) * sizeof(int))", "malloc(((struct box *)room)->cells[0] * sizeof(int))",
    "malloc(k * __builtin_offsetof(struct record, rest))", "malloc(k * (size_t)&((struct table *)0)->row[1])",
    "malloc((size_t)((char *)&table->row[k] - (char *)table))",
)
USES_THAT_END = (
    "if (k > (size_t)-1 / sizeof(int)) return;", "k = k / sizeof(int) + k % sizeof(int);", "(void)sizeof(int);", "if (sizeof(int) == 4) k++;",
    '_Static_assert(2 * sizeof(int) <= sizeof(struct record), "two fit");',
)
MISREAD = (
    "malloc((k + 1) * 2 * sizeof(int));", "malloc(2 * k * sizeof(int));", "malloc(k * sizeof(int) * 2);", "malloc(k * sizeof(int) * sizeof(long));",
    "malloc(k * (unsigned char)sizeof(char[260]));", "malloc((unsigned char)(k * sizeof(char[260])));", "malloc((k * sizeof(int) + 4) * 2);",
    "malloc((size_t)(at - boxes) * sizeof(int));", "malloc(twice(k) * sizeof(int));", "malloc(__builtin_expect(2 * k, 1) * sizeof(int));",
    "malloc((k > 1 ? 2 * k : 2) * sizeof(int));", "malloc((k << 1) * sizeof(int));", "malloc((size_t)(2 * k) * sizeof(int));", "malloc((2 * k + n) * sizeof(int));",
    "calloc(1, 2 * k * sizeof(int));", "realloc(0, 2 * k * sizeof(int));", "size_t width = sizeof(int); malloc(k * 2 * width);", "k *= sizeof(int);",
    "k = labs((long)sizeof(int));", "through(k * sizeof(int));", "get(k * sizeof(int));", "box.room = 2 * sizeof(int);", "k = k > 1 ? sizeof(int) : 1;",
    "k = sizeof(from) / sizeof(from[0]);", "int row[k * sizeof(int)]; malloc(2 * sizeof row);", "malloc(3 * sizeof(int[2][k]));",
    "malloc(k * __CPROVER_OBJECT_SIZE(from));", "k = __CPROVER_OBJECT_SIZE(from);", 'printf("%lu", sizeof(int));', "struct box other = {sizeof(int), {0}};",
    "malloc((k > 1 ? 2 : 2 * k) * sizeof(int));", "malloc((int)(n * sizeof(int)) * sizeof(int));", "(void)(k = sizeof(int));",
    "unsigned char w; malloc((w = (unsigned char)sizeof(char[260])) * sizeof(char));", "typedef int line[k][sizeof(int)]; malloc(2 * sizeof(line[1]));",
    "if ((k = sizeof(int)) == 4) k++;", "if (k == sizeof(int)) k++;", "if (k >= sizeof(int) && k <= sizeof(int)) k++;",
    "__CPROVER_assume(n == (unsigned char)sizeof(char[260]));", "while (k != 2 * sizeof(int)) k = nondet_size_t();",
    "switch (k) { case sizeof(int): k++; }", "malloc(2 * k * sizeof(int) + 0);", "malloc(sizeof(int) << k);",
    "malloc(__builtin_offsetof(struct table, row[k]));", "malloc(__builtin_offsetof(struct table, row[k]) + 4);",
    "malloc(__CPROVER_POINTER_OFFSET(&table->row[k]));", "__CPROVER_assume(k == (size_t)&table->row[n] - (size_t)table);",
    "malloc(((struct box){2 * k, {0}}).room * sizeof(int));", "malloc(((size_t[2]){2 * k, 1})[0] * sizeof(int));",
    "malloc(*(size_t[2]){2 * k, 1} * sizeof(int));", "malloc(((union width)(2 * k)).room * sizeof(int));",
    "malloc(((union width)(2 * k)).cells[0] * sizeof(int));",
)
MISREAD_OUTSIDE_THE_FUNCTION = (
    "static const size_t pair = 2 * sizeof(int);", "enum { PAIR = 2 * sizeof(int) };", "size_t width(void) { return sizeof(int); }",
    "void *malloc(size_t n) { return through(2 * n); }\nvoid g(void) { malloc(sizeof(int)); }",
)
FUNCTION = """{before}
void f(size_t k, unsigned n, struct box box, struct box *at, struct box *boxes, size_t *room, struct table *table)
{{
    int from[2] = {{0}};
    {body}
}}
"""
CHECKED = """int main(void)
{{
    struct box box = {{nondet_size_t(), {{nondet_size_t(), nondet_size_t()}}}}, *at = &box;
    struct table rows, *table = &rows;
    size_t k = nondet_size_t(), *room = &box.room;
    unsigned n = (unsigned)k;
    __CPROVER_assume(k > 0 && k < 4 && box.room < 4 && box.cells[0] < 4 && box.cells[1] < 4);
{checks}
    return 0;
}}
"""
CHECK = '    __CPROVER_assert(__CPROVER_OBJECT_SIZE({allocation}) == ({size}), "{allocation}");\n'


def _misread(tmp_path: Path, body: str, before: str = "") -> bool:
    ctx = enum_context(tmp_path)
    text = f'# 1 "{SOURCE}"\n{DECLARATIONS}{FUNCTION.format(before=before, body=body)}'
    tree = operands_converted(ctx, cbmc_limits(ctx), SOURCE, text, ctx.build_dir / "tree", DirectRuns(ctx, []), ()).tree
    assert tree is not None
    return may_misread_a_block_size([tree])


def _size(allocation: str) -> str:
    size = allocation.partition("(")[2].removesuffix(")")
    if allocation.startswith("calloc"):
        count, size = size.split(", ")
        return f"({count}) * ({size})"
    return size.removeprefix("0, ")


@pytest.mark.usefixtures("needs_clang")
def test_the_usual_sizes_are_read_right(tmp_path):
    assert not _misread(tmp_path, "\n    ".join([*USES_THAT_END, *(f"{allocation};" for allocation in SIZES_READ_RIGHT)]))


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_own_allocators_give_these_blocks_the_right_size(tmp_path):
    checks = "".join(CHECK.format(allocation=allocation, size=_size(allocation)) for allocation in SIZES_READ_RIGHT)
    (tmp_path / "sizes.c").write_text(DECLARATIONS + CHECKED.format(checks=checks))
    done = run_in(tmp_path, [str(find_cbmc()), "sizes.c"])
    assert "VERIFICATION SUCCESSFUL" in done.stdout, [line for line in done.stdout.splitlines() if "FAILURE" in line]
    assert all(f"{allocation}: SUCCESS" in done.stdout for allocation in SIZES_READ_RIGHT)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("body", MISREAD)
def test_a_sizeof_that_may_become_another_factor_is_not_trusted(tmp_path, body):
    assert _misread(tmp_path, body)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("before", MISREAD_OUTSIDE_THE_FUNCTION)
def test_a_sizeof_outside_the_function_is_not_trusted(tmp_path, before):
    assert _misread(tmp_path, "", before)
