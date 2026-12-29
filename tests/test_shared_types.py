from __future__ import annotations

import re
from collections.abc import Callable
from itertools import product
from pathlib import Path

import pytest
from front_end_words_support import run_in

from leanc.backends.cbmc.shared_definitions import UnitTable
from leanc.backends.cbmc.shared_types import constants_declared_as_variables, incompatible_declarations
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, parse_symbol_table
from leanc.toolchain.tools import find_cbmc, find_clang

pytestmark = pytest.mark.usefixtures("needs_cbmc")

HERE, THERE = "here.c", "there.c"
TYPES = (
    "#include <stdbool.h>\n#include <stddef.h>\n#include <stdint.h>\n"
    "enum color { RED, GREEN };\nenum side { LEFT = -1, RIGHT };\ntypedef enum color shade;\n"
    "struct point { int x; int y; };\nstruct hidden;\nunion word { int whole; char bytes[4]; };\n"
    "typedef struct { int x; int y; } spot;\ntypedef int row[3];\ntypedef int operation(int);\n"
)
KINDS = (
    "_Bool", "bool", "char", "signed char", "unsigned char", "short", "unsigned short", "int", "unsigned", "long", "size_t", "ptrdiff_t",
    "long long", "uint64_t", "int8_t", "uint32_t", "float", "double", "long double", "enum color", "shade", "enum side", "struct point",
    "union word", "spot", "const int", "int *", "const int *", "void *", "char *", "struct point *", "struct hidden *", "row *", "int **",
    "operation *", "int (*)(void)", "int (*)(int, ...)",
)
AS_WIDE_AS_AN_ENUM = {"int", "const int", "unsigned", "uint32_t", "enum color", "shade", "enum side"}
ENUMS = {"enum color", "shade", "enum side"}
WITHOUT_CONST = {"const int": "int", "const int *": "int *"}
PASSED_IN_THE_OLD_STYLE = {
    "_Bool": "int", "char": "int", "signed char": "int", "unsigned char": "int", "short": "int", "unsigned short": "int", "float": "double",
}
OLD_STYLE_KINDS = (*PASSED_IN_THE_OLD_STYLE, "int", "unsigned", "long", "double", "int *")
Declare = Callable[[str, str], str]


def _declared(kind: str, name: str) -> str:
    return kind.replace("(*)", f"(*{name})", 1) if "(*)" in kind else f"{kind} {name}"


PLACES: dict[str, tuple[Declare, str]] = {
    "result": (lambda kind, name: _declared(kind, f"{name}(int)"), "{name}"),
    "parameter": (lambda kind, name: f"int {name}({_declared(kind, 'given')})", "{name}"),
    "object": (lambda kind, name: f"extern {_declared(kind, name)}", "&{name}"),
}


def _table(directory: Path, name: str, text: str) -> UnitTable:
    (directory / name).write_text(text, encoding="utf-8")
    table = parse_symbol_table(run_in(directory, [str(find_cbmc()), name, *SHOW_SYMBOL_TABLE]).stdout)
    assert not isinstance(table, str), table
    return UnitTable(name, table)


def _refused_by_clang(directory: Path, declared: list[list[str]]) -> set[str]:
    (directory / "both.c").write_text(TYPES + "".join(f"{line};\n" for pair in declared for line in pair))
    shown = run_in(directory, [str(find_clang()), "-std=c17", "-fsyntax-only", "-ferror-limit=0", "both.c"]).stderr
    return set(re.findall(r"error: (?:conflicting types for|redefinition of|redeclaration of) '(\w+)'", shown))


def _refused_by_lean_c(directory: Path, declared: list[list[str]], names: list[str], use: str) -> set[str]:
    uses = f"void *{{user}}(int at)\n{{{{\n    void *used[] = {{{{ {', '.join('(void *)' + use.format(name=name) for name in names)} }}}};\n    return used[at];\n}}}}\n"
    units = [
        _table(directory, file, TYPES + "".join(f"{pair[side]};\n" for pair in declared) + uses.format(user=f"user_{side}"))
        for side, file in enumerate((HERE, THERE))
    ]
    return {item.split(" ")[0] for item in incompatible_declarations(units)}


def _are_alike_in_every_register(kinds: tuple[str, str]) -> bool:
    here, there = (WITHOUT_CONST.get(kind, kind) for kind in kinds)
    return here == there or (bool(ENUMS & set(kinds)) and AS_WIDE_AS_AN_ENUM.issuperset(kinds))


@pytest.mark.parametrize("place", PLACES)
def test_the_types_that_clang_refuses_in_one_file_are_refused_in_two(tmp_path, place):
    declare, use = PLACES[place]
    pairs = {f"name_{number}": kinds for number, kinds in enumerate(product(KINDS, repeat=2))}
    declared = [[declare(kind, name) for kind in kinds] for name, kinds in pairs.items()]
    refused, by_clang = _refused_by_lean_c(tmp_path, declared, list(pairs), use), _refused_by_clang(tmp_path, declared)
    assert len(refused) > len(pairs) / 2 and refused <= by_clang
    assert {name for name in by_clang if _are_alike_in_every_register(pairs[name])} == by_clang - refused


def test_only_the_parameter_types_that_an_old_style_definition_writes_are_accepted(tmp_path):
    pairs = {f"name_{number}": kinds for number, kinds in enumerate(product(OLD_STYLE_KINDS, repeat=2))}
    declared = [[f"int {name}(given) {written} given; {{ return given != 0; }}", f"int {name}({other})"] for name, (written, other) in pairs.items()]
    by_clang = {name for name, (written, other) in pairs.items() if other != PASSED_IN_THE_OLD_STYLE.get(written, written)}
    assert _refused_by_clang(tmp_path, declared) == by_clang
    refused = _refused_by_lean_c(tmp_path, declared, list(pairs), "{name}")
    assert refused == {name for name, (written, other) in pairs.items() if written != other or written == "float"}


NODE = "struct node { int v; struct node *next; };\nint f(struct node *n)"
ALIGNED = "struct __attribute__((aligned(16))) p { long a[4]; };\nint f(struct p n)"
NARROW_ENUM = "enum __attribute__((packed)) e { A, B };\n"
RECORD_FILE, ONE_RECORD = "record.h", '#define KIND {}\n#define NAME {}\n#include "record.h"\nint f(struct p *n)'
DIFFERING_RECORDS = {
    "same_again": (NODE, NODE, None),
    "only_declared": (NODE, "struct node;\nint f(struct node *n)", None),
    "behind_a_pointer": (NODE, NODE.replace("int v", "float v"), "member v of struct node is int in the one and float in the other"),
    "wider_member": (NODE, NODE.replace("int v", "long v"), "the members of struct node are not the same (here.c:1 and there.c:1)"),
    "other_order": ("struct p { int x; int y; };\nint f(struct p *n)", "struct p { int y; int x; };\nint f(struct p *n)", "the members of struct p"),
    "one_member_more": ("struct p { int x; };\nint f(struct p *n)", "struct p { int x; int y; };\nint f(struct p *n)", "the members of struct p"),
    "packed": ("struct p { char c; int x; };\nint f(struct p *n)", "struct __attribute__((packed)) p { char c; int x; };\nint f(struct p *n)", "the members of struct p"),
    "other_tag": ("struct p { int x; };\nint f(struct p *n)", "struct q { int x; };\nint f(struct q *n)", "is a pointer to struct p in the one and a pointer to struct q in the other"),
    "without_a_tag": ("typedef struct { int x; } p;\nint f(p *n)", "typedef struct { long x; } p;\nint f(p *n)", "member x of struct without a name"),
    "bit_field": ("struct p { unsigned x : 3; };\nint f(struct p *n)", "struct p { unsigned x : 4; };\nint f(struct p *n)", "p"),
    "length": ("int f(int (*n)[3])", "int f(int (*n)[4])", "its parameter 1 is a pointer to an array of 3 int in the one and a pointer to an array of 4 int in the other"),
    "open_length": ("int f(int (*n)[3])", "int f(int (*n)[])", None),
    "pointer": ("extern int *f", "extern void *f", "it is a pointer to int in the one and a pointer to void in the other"),
    "pointed_function": ("int f(int (*n)(int))", "int f(int (*n)(long))", "the parameter 1 of its parameter 1 is int in the one and long int in the other"),
    "empty_parentheses": ("int f(int n)", "int f()", None),
    "empty_parentheses_and_another_result": ("int f(int n)", "long f()", "its result is int in the one and long int in the other"),
    "no_parameters": ("int f(int n)", "int f(void)", "its parameters are not the same in number"),
    "more_parameters": ("int f(int n)", "int f(int n, ...)", "its parameters are not the same in number"),
    "function_and_object": ("int f(int n)", "extern int f", "it is a function in the one and int in the other"),
    "old_style_float": (
        "int f(n) float n; { return n > 1; }", "int f(float n)",
        "its parameter 1 is float in an old-style definition, to which C passes double, and float in the other",
    ),
    "old_style_narrow": ("int f(m, n) int m; short n; { return n + m; }", "int f(int, int)", "its parameter 2 is short int in an old-style definition"),
    "old_style_without_a_type_list": ("int f(n) float n; { return n > 1; }", "int f()", None),
    "narrow_enum": (f"{NARROW_ENUM}int f(enum e n)", "int f(unsigned char n)", None),
    "narrow_enum_and_another_sign": (f"{NARROW_ENUM}int f(enum e n)", "int f(signed char n)", "its parameter 1 is enum e in the one and signed char in the other"),
    "wide_enum_and_a_narrow_integer": ("enum e { A };\nint f(enum e n)", "int f(unsigned char n)", "its parameter 1 is enum e in the one"),
    "member_named_by_a_macro": (ONE_RECORD.format("int", "x"), ONE_RECORD.format("int", "y"), None),
    "member_typed_by_a_macro": (ONE_RECORD.format("int", "x"), ONE_RECORD.format("long", "x"), "member x of struct p is int in the one and long int in the other"),
    "aligned_record": (ALIGNED, ALIGNED.replace("16", "8"), "the alignment of struct p is not the same (here.c:1 and there.c:1)"),
    "aligned_member": (ALIGNED, "struct p { _Alignas(32) long a[4]; };\nint f(struct p n)", "the alignment of struct p is not the same"),
    "alignment_of_a_stack_slot": (ALIGNED.replace("16", "8"), ALIGNED.replace("__attribute__((aligned(16))) ", ""), None),
    "the_same_alignment_of_an_element": (ALIGNED, "struct p { _Alignas(16) long a[4]; };\nint f(struct p n)", None),
    "the_same_alignment_of_a_member": (ALIGNED, "typedef long row[4] __attribute__((aligned(16)));\nstruct p { row a; };\nint f(struct p n)", None),
    "aligned_object": ("extern int f[8] __attribute__((aligned(32)));\nint f[8] = {1}", "extern int f[8] __attribute__((aligned(32)))", None),
    "vector": ("typedef int v __attribute__((vector_size(8)));\nv f(v n)", "typedef int v __attribute__((vector_size(16)));\nv f(v n)", "its result is"),
}


@pytest.mark.parametrize("case", DIFFERING_RECORDS)
def test_types_are_compared_member_by_member(tmp_path, case):
    here, there, expected = DIFFERING_RECORDS[case]
    (tmp_path / RECORD_FILE).write_text("struct p { KIND NAME; };\n", encoding="utf-8")
    units = [
        _table(tmp_path, file, f"{text};\nvoid *user_{side}(void) {{ return (void *)&f; }}\n")
        for side, (file, text) in enumerate(((HERE, here), (THERE, there)))
    ]
    found = incompatible_declarations(units)
    assert (found == []) if expected is None else (len(found) == 1 and expected in found[0]), found


def test_the_definition_is_named_first(tmp_path):
    use = "int user_{side}(void) {{ return f(1) ? 1 : 0; }}\n"
    units = [
        _table(tmp_path, "a.c", "long f(int n);\n" + use.format(side=0)),
        _table(tmp_path, "b.c", "long f(int n);\n" + use.format(side=1)),
        _table(tmp_path, "c.c", "double f(int n) { return n; }\n"),
    ]
    assert incompatible_declarations(units) == ["f (c.c c.c:1, a.c a.c:1): its result is double in the one and long int in the other"]


def test_every_file_is_compared_with_every_other(tmp_path):
    use = "void *user_{side}(void) {{ return (void *)&f; }}\n"
    lengths = {"a.c": "", "b.c": "3", "c.c": "4"}
    units = [_table(tmp_path, name, f"extern int f[{length}];\n{use.format(side=length)}") for name, length in lengths.items()]
    assert incompatible_declarations(units) == ["f (b.c b.c:1, c.c c.c:1): it is an array of 3 int in the one and an array of 4 int in the other"]


CONSTANTS = {
    "number": ("const int limit = 10;", "extern int limit;", True),
    "array": ("const int limit[2] = {1, 2};", "extern int limit[];", True),
    "pointer": ("static int kept;\nint *const limit = &kept;", "extern int *limit;", True),
    "rows": ("const int limit[2][2] = {{1}};", "extern int limit[2][2];", True),
    "record": ("struct pair { int x; };\nconst struct pair limit = {1};", "struct pair { int x; };\nextern struct pair limit;", True),
    "typedef": ("typedef const int fixed;\nfixed limit = 1;", "extern int limit;", True),
    "typedef_of_an_array": ("typedef int row[2];\nconst row limit = {1};", "extern int limit[2];", True),
    "both_const": ("const int limit = 10;", "extern const int limit;", False),
    "read_only_view": ("int limit = 10;", "extern const int limit;", False),
    "pointer_to_const": ("const int *limit;", "extern const int *limit;", False),
}


@pytest.mark.parametrize("case", CONSTANTS)
@pytest.mark.parametrize("is_defined_last", [False, True])
def test_a_const_object_is_const_in_every_file(tmp_path, case, is_defined_last):
    definition, declaration, is_refused = CONSTANTS[case]
    texts = {"b.c": f"{definition}\n", "a.c" if is_defined_last else "c.c": f"{declaration}\nvoid *user(void) {{ return (void *)&limit; }}\n"}
    found = constants_declared_as_variables([_table(tmp_path, name, texts[name]) for name in sorted(texts)])
    assert [item.startswith("limit (b.c b.c:") for item in found] == [True] * is_refused
