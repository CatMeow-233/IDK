from __future__ import annotations

import re
import subprocess

import pytest
from enum_operand_support import SOURCE, converted, enum_context, refuted_forms, without_index_checks

from leanc.rules.pointer_checks import CLOSING, OPENING, RESULT

HEAD = f'# 1 "{SOURCE}"\n'
OBJECTS = (
    "unsigned long nondet_ulong(void); _Bool nondet_bool(void);\n"
    "static char left[8], right[8]; static struct { char head[2]; char tail[2]; } pair; static int row[2][3]; static char empty[0];\n"
)
CLAIMS = {
    "left + 8 != right": True,
    "right + 8 != left": True,
    "right != left + 8": True,
    "!(left + 8 == right)": True,
    "&left[8] != &right[0]": True,
    "(void *)(row + 2) != (void *)left": True,
    "at != left": True,
    "left + 8 == right": True,
    "left + 7 != right": False,
    "left + 8 != right + 1": False,
    "left + 8 != right + 8": False,
    "left != right": False,
    "left + 8 == &left[8]": False,
    "left + 8 != left": False,
    "&pair.head[2] == &pair.tail[0]": False,
    "&row[0][3] == &row[1][0]": False,
    "left + 8 != none": False,
    "empty != left": False,
    "((left == right) ?: 2) == 2": False,
    "((left != right) ?: 2) == 1": False,
}
PREDICATE = (
    "void __CPROVER_assume(_Bool); static _Bool same(char *p, char *q) { return p == q; } "
    "static _Bool both(char *p, char *q) { return same(p, q) && *p; }"
)
NOT_COMPARED = [
    "int f(char *p) { return p == 0 || p != (void *)0 || !p; }",
    "int f(char *p) { return p == (void *)-1 || (char *)0x1000 == p; }",
    "int g(int); int f(int (*p)(int), int (*const q)(int)) { return p == g || p != q; }",
    "int f(char *p, char *q) { return (int)sizeof(p == q); }",
    "static int a[2]; static int x = &a[0] == &a[1]; int f(void) { static int y = &a[0] != &a[1]; return x + y; }",
    "void __CPROVER_assume(_Bool); int f(char *p, char *q) { __CPROVER_assume(p == q || p == q + 1); return *p; }",
    "void __CPROVER_assume(_Bool); static int a[4]; int f(int *p, int i) { __CPROVER_assume(p == &a[i]); return *p; }",
    "int f(int a, int b) { return a == b; }",
    f"{PREDICATE} int f(char *p, char *q) {{ __CPROVER_assume(both(p, q)); return *p; }}",
]
COMPARED_ELSEWHERE = [
    f"{PREDICATE} int f(char *p, char *q) {{ __CPROVER_assume(both(p, q)); return both(q, p); }}",
    f"{PREDICATE} int f(char *p, char *q) {{ __CPROVER_assume(both(p, q)); return same(q, p); }}",
    f"{PREDICATE} _Bool (*const check)(char *, char *) = both; int f(char *p, char *q) {{ __CPROVER_assume(both(p, q)); return *p; }}",
    f"{PREDICATE.replace('static', '')} int f(char *p, char *q) {{ __CPROVER_assume(both(p, q)); return *p; }}",
]
WRAPPING = "(nondet_ulong() & 0xff) << 56"
WRAPPING_LITERAL = "0x100000000000000"
ADDRESSES = {
    "char *p = &left[k];": "(left + 0)[k]",
    f"char *p = nondet_bool() ? &left[{WRAPPING_LITERAL}] : &left[1];": f"&(left + 0)[{WRAPPING_LITERAL}]",
    "struct s *p = &many[k];": "(many + 0)[k]",
    "int *p = &many[k].n;": "(many + 0)[k].n",
    "char *p = many[k].name;": "(many + 0)[k].name",
    "int *p = row[k];": "(row + 0)[k]",
    "int *p = &row[k][1];": "((row + 0)[k] + 0)[1]",
    "char *p = &one->name[k];": "(one->name + 0)[k]",
    "char *p = &(*names)[k];": "((*names) + 0)[k]",
}
NO_INDEXED_ADDRESS = [
    "struct s { int n; int in[4]; }; unsigned long f(void) { return (unsigned long)&((struct s *)0)->in[3]; }",
    "static char a[4]; char f(unsigned long k) { return a[k] + (char)sizeof(&a[k]); }",
    "char *f(char *p, unsigned long k) { return &p[k]; }",
    "static int a[2][2]; int f(unsigned long k) { return a[k][1]; }",
]
HAVOC = " __CPROVER_havoc_object(&{});"
HARNESS_HEAD = (
    "void __CPROVER_assume(_Bool); struct view { int *cell; }; extern struct view shared; int fill(int **cell); "
    "typedef struct view view_t, views[2]; typedef view_t rows[2]; typedef int *cell_t; typedef unsigned char byte_t; "
    "typedef struct { int cell[3]; } cube; typedef cube cubes[2];"
)
ARBITRARY = {
    "struct view v;": f"struct view v;{HAVOC.format('v')}",
    "view_t pair[2];": f"view_t pair[2];{HAVOC.format('pair')}",
    "rows table[2]; cell_t cells[2];": f"rows table[2];{HAVOC.format('table')} cell_t cells[2];{HAVOC.format('cells')}",
    "cube one; cubes two;": f"cube one;{HAVOC.format('one')} cubes two;{HAVOC.format('two')}",
    "int *p, n, *q[2], *r = &n;": f"int *p, n, *q[2], *r = &n;{HAVOC.format('q')}{HAVOC.format('p')}",
    "struct view v, *at = &v; int *p, set = fill(&at->cell);": f"struct view v, *at = &v;{HAVOC.format('v')} int *p, set = fill(&at->cell);{HAVOC.format('p')}",
    "{ views w; for (union { int *cell; long number; } u;;) break; }": (
        f"{{ views w;{HAVOC.format('w')} for (union {{ int *cell; long number; }} u;;) break; }}"
    ),
}
LEFT_AS_DECLARED = [
    "int n; long numbers[4]; byte_t bytes[4]; static struct view kept; extern struct view shared; struct view set = {0}; int *at = 0;",
    "int *p, set = fill(&p);",
    "int n = 0; switch (n) { struct view early; case 0: early.cell = 0; }",
]
FAILED_ARITHMETIC_RE = re.compile(r"pointer arithmetic: pointer outside object bounds in .*: FAILURE$", re.MULTILINE)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_the_end_of_an_object_may_be_the_start_of_another(tmp_path):
    claims = " ".join(f'__CPROVER_assert({claim}, "form {index}");' for index, claim in enumerate(CLAIMS))
    pointers = "char *none = 0, *at = nondet_bool() ? left : right + 8;"
    text = f"{HEAD}{OBJECTS}int main(void) {{ {pointers} {claims} return 0; }}\n"
    result, _ = converted(enum_context(tmp_path), text)
    assert result.count("\n") == text.count("\n") and result.count(OPENING) == len(CLAIMS)
    assert refuted_forms(tmp_path, result) == {index for index, may_fail in enumerate(CLAIMS.values()) if may_fail}
    assert refuted_forms(tmp_path, text) == {list(CLAIMS).index("at != left"), list(CLAIMS).index("left + 8 == right")}


@pytest.mark.usefixtures("needs_clang")
def test_a_comparison_keeps_its_line_and_its_operands(tmp_path):
    result, _ = converted(enum_context(tmp_path), f"{HEAD}int f(char *p, char *q) {{ return p\n== q; }}\n")
    first, second = ("(lean_c_pointer_%s = (const void *)(%s))" % pair for pair in (("first", "p"), ("second", "q")))
    assert result == f"{HEAD}int f(char *p, char *q) {{ return {OPENING}{first}\n== {second}{CLOSING}; }}\n"


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", [*NOT_COMPARED, *NO_INDEXED_ADDRESS])
def test_other_comparisons_and_addresses_stay_as_written(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    assert without_index_checks(result) == HEAD + text, result


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", COMPARED_ELSEWHERE)
def test_a_predicate_that_other_code_uses_too_is_compared_like_that_code(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    assert result.count(OPENING) == 1 and RESULT not in result.partition("int f(")[2], result


def harness(statements: str, assumption: str) -> str:
    return f"{HEAD}{HARNESS_HEAD} int main(void) {{ {statements} {assumption} return 0; }}\n"


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("declared", [*ARBITRARY, *LEFT_AS_DECLARED])
def test_an_uninitialised_pointer_in_a_unit_with_assumptions_starts_arbitrary(tmp_path, declared):
    result, _ = converted(enum_context(tmp_path), harness(declared, "__CPROVER_assume(1);"))
    assert result == harness(ARBITRARY.get(declared, declared), "__CPROVER_assume(1);")
    unchanged, _ = converted(enum_context(tmp_path / "other"), harness(declared, ""))
    assert unchanged == harness(declared, "")


@pytest.mark.usefixtures("needs_clang")
def test_a_function_that_several_units_may_define_starts_alike_with_and_without_an_assumption(tmp_path):
    text = f"{HEAD}inline int *left(int n) {{ int *at; if (n) at = &n; return at; }} static inline int *kept(int n) {{ int *at; at = &n; return at; }}"
    alike = text.replace("int *at;", f"int *at;{HAVOC.format('at')}", 1)
    assert converted(enum_context(tmp_path), text)[0] == alike
    assumed = f"{text} void __CPROVER_assume(_Bool); int main(void) {{ __CPROVER_assume(1); }}"
    assert converted(enum_context(tmp_path / "assumed"), assumed)[0].count(HAVOC.format("at")) == 2


def failed_arithmetic(directory, text: str) -> bool:
    (directory / "unit.c").write_text(text, encoding="utf-8")
    argv = ["cbmc", "unit.c", "--bounds-check", "--pointer-check", "--pointer-overflow-check"]
    done = subprocess.run(argv, cwd=directory, capture_output=True, text=True, timeout=120, check=False)
    assert "VERIFICATION" in done.stdout, done.stdout + done.stderr
    return FAILED_ARITHMETIC_RE.search(done.stdout) is not None


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("address", ADDRESSES)
def test_an_index_that_leaves_the_offset_bits_of_cbmc_is_reported(tmp_path, address):
    records = "struct s { int n; char name[4]; }; static struct s many[2], *one = &many[0]; static char (*names)[8] = &left;\n"
    text = f"{HEAD}{OBJECTS}{records}int main(void) {{ unsigned long k = {WRAPPING}; {address} *(char *)p = 1; return 0; }}\n"
    result, _ = converted(enum_context(tmp_path), text)
    without_the_store, _ = converted(enum_context(tmp_path / "without_the_store"), text.replace("*(char *)p = 1;", "(void)p;"))
    assert ADDRESSES[address] in without_index_checks(without_the_store)
    assert failed_arithmetic(tmp_path, result) and not failed_arithmetic(tmp_path, text)
    in_range = result.replace(WRAPPING, "nondet_ulong() & 1").replace(WRAPPING_LITERAL, "1")
    assert not failed_arithmetic(tmp_path, in_range)
