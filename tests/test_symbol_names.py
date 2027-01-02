from __future__ import annotations

import re
import subprocess

import pytest
from clang_tree_support import UNIT, problems_at_lines, syntax_tree
from front_end_words_support import cbmc_agrees, cbmc_disagrees, native_value

from leanc.backends.syntax_trees import AST_DUMP_FLAGS, is_read, project_unit
from leanc.lang.clang_ast import placed_declarations
from leanc.rules.clang_nodes import Unit
from leanc.rules.clang_tree import parsed_tree
from leanc.rules.symbol_names import (
    CALLING_CONVENTIONS,
    FILE_SCOPE_ASSEMBLY,
    NAMES_OF_THE_LINKER,
    OTHER_SYMBOL,
    SECOND_NAMES_IN_GLIBC,
    TWO_CONVENTIONS,
    TWO_SECTIONS,
    WEAK_WITHOUT_A_DEFINITION,
    names_cbmc_may_misread,
    names_every_verifier_may_misread,
)
from leanc.toolchain.tools import find_clang

IN_SIZEOF = "static unsigned long size(void) {{ return sizeof(({{ {} 1; }})); }}\n"
IN_AN_ARRAY_LENGTH = "static unsigned long size(void) {{ int held[sizeof(({{ {} 1; }}))]; return sizeof held; }}\n"
SECOND_NAMES_OF_AN_OBJECT = {
    "an asm label": 'int first; extern int second __asm__("first");',
    "an asm label from a macro": '#define SAME(name) __asm__(#name)\nint first; extern int second SAME(first);',
    "an asm label with the mark of a literal name": 'int first; extern int second __asm__("\\01first");',
    "an alias": 'int first; extern int second __attribute__((alias("first")));',
    "a renaming pragma": "int first;\n#pragma redefine_extname second first\nextern int second;",
    "a renaming pragma after the declaration": "int first; extern int second;\n#pragma redefine_extname second first\n",
    "a renaming pragma from a macro": '#define SAME(text) _Pragma(#text)\nint first; SAME(redefine_extname second first) extern int second;',
    "a static object with an asm label": 'extern int first; int first; static int second __asm__("first");',
    "an asm label inside sizeof": "int first; " + IN_SIZEOF.format('extern int second __asm__("first");') + "extern int second;",
    "an asm label inside an array length": "int first; " + IN_AN_ARRAY_LENGTH.format('extern int second __asm__("first");') + "extern int second;",
    "the start of a section": '#define second __start_kept\nint first __attribute__((section("kept"))); extern int second;',
    "assembly": 'int first; extern int second;\n__asm__(".globl second\\n.set second, first");',
}
CBMC_KEEPS_ONE_OBJECT = {"an asm label", "an asm label from a macro", "an alias", "a static object with an asm label"}
STORED_AND_READ = "\nstatic long probe(void) { first = 1; second = 5; return first; }\n"
NAMES = {
    "a register": ('register unsigned long second __asm__("rsp");', "second"),
    "an asm label of a function": ('int first(int); int second(int) __asm__("first");', "second"),
    "a label from a macro of the system headers": ("#include <stdlib.h>\nextern int __REDIRECT(second, (int), abs);", "second"),
    "an asm label of a declaration in a block": ('int first; static int f(void) { extern int second __asm__("first"); return second; }', "second"),
    "an asm label of a static variable in a block": ('int first; static int f(void) { static int second __asm__("first"); return second; }', "second"),
    "a weak pragma": ("#pragma weak second = first\nint first(int a) { return a; }", "second"),
    "a weak pragma for an object": ("extern int first; extern int second;\n#pragma weak second = first\nint first;", "second"),
    "a weak reference": ('static int second(int) __attribute__((weakref("first")));', "second"),
    "a function chosen at start": (
        'static int one(int a) { return a; }\nstatic int (*pick(void))(int) { return one; }\nint second(int) __attribute__((ifunc("pick")));',
        "second",
    ),
    "an object of its own in every file": ("extern int second __attribute__((internal_linkage));", "second"),
    "a second name in glibc": ("#define _GNU_SOURCE\n#include <time.h>\nstatic void put(long v) { __timezone = v; }", "__timezone"),
    "a second name in glibc that the project declares": ("extern char **__environ;", "__environ"),
    "a name of the linker": ("extern char end[]; static char *f(void) { return end; }", "end"),
    "a weak name of the linker": ("extern int __stop_kept __attribute__((weak));", "__stop_kept"),
}
NO_OTHER_NAME = {
    "an asm label that repeats the name": 'int first __asm__("first");',
    "a register for one variable of a function": 'static int f(int a) { register int held __asm__("ebx") = a; int other __asm__("ecx") = a; return held + other; }',
    "a system function that the project declares again": "#include <stdio.h>\nextern int sscanf(const char *restrict, const char *restrict, ...);",
    "assembly without a text": '__asm__("");',
    "the plain name of a glibc variable": "extern char **environ; static char *f(void) { return environ[0]; }",
    "a section in every declaration": 'extern int first __attribute__((section(".data.x"))); int first; static int f(void) { extern int first; return first; }',
    "a name of the linker with a definition": "int end; int __start_first; static int f(int etext) { int edata = etext; return edata + end; }",
    "an inline function with the attribute weak": "__attribute__((weak)) inline int first(int a) { return a; }",
    "a weak name with a definition": "int first(int) __attribute__((weak)); int first(int a) { return a; } int second __attribute__((weak));",
    "a local variable called like an object in a section": 'extern int first __attribute__((section(".data.x"))); static int f(int a) { int first = a; return first; }',
}
SECTION_AFTER_A_FUNCTION = {
    "an object of the file": 'int first; static void put(int v) { first = v; }\nextern int first __attribute__((section(".data.x")));\n',
    "a declaration in the function": 'static void put(int v) { extern int first; first = v; }\nextern int first __attribute__((section(".data.x"))); int first;\n',
}
CALLED_AFTER_A_STORE = "static long probe(void) { first = 1; put(5); return first; }\n"

MS = "__attribute__((ms_abi))"
MS_CALL = f"typedef int {MS} call(int);\n"
CALLED_IN_TWO_WAYS = {
    "a function": (f"int {MS} first(int a) {{ return a; }}", "int first(int);", "first"),
    "a function declared by a type": (f"{MS_CALL}call first;", "int first(int);", "first"),
    "an old-style definition": (f"int {MS} first(a) int a; {{ return a; }}", "int first();", "first"),
    "another attribute": (f"int {MS} first(int);", "int __attribute__((vectorcall)) first(int);", "first"),
    "a declaration in a function": (f"int {MS} first(int);", "static int f(void) { extern int first(int); return first(1); }", "first"),
    "a pointer that a function takes": (f"int first(int (*given)(int) {MS});", "int first(int (*given)(int));", "first"),
    "two pointers in another order": (
        f"{MS_CALL}int first(call *given, int (*other)(int));", f"int first(int (*given)(int), int (*other)(int) {MS});", "first",
    ),
    "a pointer that a function returns": (f"{MS_CALL}call *first(void);", "int (*first(void))(int);", "first"),
    "an object": (f"int (*first[2])(int) {MS};", "extern int (*first[2])(int);", "first"),
    "a size that the build passes unseen": (
        "int first(char *const at __attribute__((pass_object_size(0))), int n) { return (at != 0) + n; }", "int first(char *const at, int n);", "first",
    ),
    "a member": (f"struct ops {{ int (*run)(int) {MS}; }};", "struct ops { int (*run)(int); };", "ops.run"),
    "a member of a record with a type name": (f"{MS_CALL}typedef struct {{ call *run; }} ops;", "typedef struct { int (*run)(int); } ops;", "ops.run"),
    "the same name with another meaning": (f"{MS_CALL}extern call *first;", "typedef int call(int);\nextern call *first;", "first"),
}
CALLED_IN_ONE_WAY = {
    "the same attribute": (f"int {MS} first(int a) {{ return a; }}", f"int {MS} first(int);"),
    "the same attribute in a type": (f"{MS_CALL}typedef call *user;\nextern user first;", f"extern int (*first)(int) {MS};"),
    "the convention of the target": ("int __attribute__((sysv_abi)) first(int);", "int first(int);"),
    "a convention of another target": ("int (*first)(int) __attribute__((stdcall));", "extern int (*first)(int);"),
    "a size that every caller passes": ("int first(char *const at __attribute__((pass_object_size(0))));",) * 2,
    "a function that does not return": ("void first(int) __attribute__((noreturn));", "void first(int);"),
    "a static function": (f"static int {MS} first(int a) {{ return a; }}", "int first(int);"),
    "a record without its members": (f"struct ops {{ int (*run)(int) {MS}; }};\nint first(struct ops *);", "struct ops;\nint first(struct ops *);"),
    "two records without a name": (f"struct {{ int (*run)(int) {MS}; }} first;", "struct { int (*run)(int); } second;"),
    "a type that names itself": ("typedef struct call call;\nstruct call { call *next; };\nint first(call *);", "struct call;\nint first(struct call *);"),
}
OTHER_CONVENTIONS = {
    "aarch64_sve_pcs", "aarch64_vector_pcs", "amdgpu_kernel", "anyregcc", "cdecl", "fastcall", "m68k_rtd", "pascal", "pcs(\"aapcs\")",
    "regparm(3)", "riscv_vector_cc", "stdcall", "sysv_abi", "thiscall",
}
NOT_IN_THIS_CLANG, SPELLED_IN_A_TYPE_ONLY = {"preserve_none"}, {"inteloclbicc"}
MANY_REGISTERS = (
    "struct pair {{ long a; double b; }};\nstruct big {{ long a[3]; }};\ndouble other(double);\n"
    "double {way} first(int i, double d, _Bool b, struct pair p, struct big g, int j, int k, int m, float q)\n"
    "{{ return other(i + d + b + p.a + p.b + g.a[2] + j + k + m + q) + i; }}\n"
    "double second(int i) {{ struct pair p = {{i, i}}; struct big g = {{{{i}}}}; return first(i, 1, 1, p, g, 4, 5, 6, 7) + other(i); }}\n"
)


def _library(name: str) -> str:
    return subprocess.run([str(find_clang()), f"-print-file-name={name}"], capture_output=True, text=True, check=True).stdout.strip()


def _found(tmp_path, *texts: str, rule=names_cbmc_may_misread) -> dict[str, set[str]]:
    places = rule([Unit(name, syntax_tree(tmp_path, text + "\n", name)) for name, text in zip((UNIT, "other.c"), texts, strict=False)])
    return {problem: set(named.values()) for problem, named in places.items() if named}


@pytest.mark.parametrize("kind", SECOND_NAMES_OF_AN_OBJECT)
def test_a_second_name_of_an_object_is_found_and_is_one_object_in_the_compiled_program(kind, tmp_path, needs_clang, needs_cbmc):
    text = SECOND_NAMES_OF_AN_OBJECT[kind]
    (problem,) = _found(tmp_path, text, rule=names_every_verifier_may_misread)
    assert problem == (FILE_SCOPE_ASSEMBLY if kind == "assembly" else OTHER_SYMBOL)
    assert native_value(tmp_path, text + STORED_AND_READ) == 5
    follows = cbmc_agrees if kind in CBMC_KEEPS_ONE_OBJECT else cbmc_disagrees
    assert follows(tmp_path, text + STORED_AND_READ)


@pytest.mark.parametrize(("text", "name"), NAMES.values(), ids=NAMES)
def test_every_way_to_another_symbol_is_found(text, name, tmp_path, needs_clang):
    assert _found(tmp_path, text, rule=names_every_verifier_may_misread) == {OTHER_SYMBOL: {name}}


@pytest.mark.parametrize("text", NO_OTHER_NAME.values(), ids=NO_OTHER_NAME)
def test_a_name_with_its_own_symbol_is_not_reported(text, tmp_path, needs_clang):
    assert _found(tmp_path, text) == {}


def test_the_second_names_of_glibc_are_those_of_this_library(needs_clang):
    listed = "".join(
        subprocess.run(["nm", "-D", "--defined-only", _library(name)], capture_output=True, text=True, check=True).stdout for name in ("libc.so.6", "libm.so.6")
    )
    by_place: dict[str, set[str]] = {}
    for place, kind, name in (line.split() for line in listed.splitlines()):
        if kind in "BDRV" and "@@" in name:
            by_place.setdefault(place, set()).add(name.split("@@")[0])
    groups = [names for names in by_place.values() if len(names) > 1 and not any(name.startswith("_thread_db_") for name in names)]
    assert {name for names in groups for name in names if name.startswith("_")} == SECOND_NAMES_IN_GLIBC
    assert all(sum(not name.startswith("_") for name in names) == 1 for names in groups)


def test_two_names_of_a_glibc_variable_are_two_objects_for_cbmc(tmp_path, needs_clang, needs_cbmc):
    probe = "#define _GNU_SOURCE\n#include <time.h>\nstatic long probe(void) { timezone = 0; __timezone = 5; return timezone; }\n"
    assert native_value(tmp_path, probe) == 5 and cbmc_disagrees(tmp_path, probe)


WEAK = {
    "an object": ("extern int first __attribute__((weak));", "&first"),
    "a function": ("int first(int) __attribute__((weak));", "first"),
    "a pragma": ("extern int first;\n#pragma weak first", "&first"),
    "an attribute inside sizeof": (IN_SIZEOF.format("extern int first __attribute__((weak));") + "extern int first;", "&first"),
    "a name that a local variable has too": ("extern int first __attribute__((weak)); static int f(void) { int first = 1; return first; }", "&first"),
}


@pytest.mark.parametrize(("text", "address"), WEAK.values(), ids=WEAK)
def test_a_weak_name_without_a_definition_has_the_address_0_only_in_the_compiled_program(text, address, tmp_path, needs_clang, needs_cbmc):
    assert _found(tmp_path, text, rule=names_every_verifier_may_misread) == {WEAK_WITHOUT_A_DEFINITION: {"first"}}
    probe = f"{text}\nstatic long probe(void) {{ return {address} != 0; }}\n"
    assert native_value(tmp_path, probe) == 0 and cbmc_disagrees(tmp_path, probe)


@pytest.mark.parametrize("other", ["static int first;", "static int first(void) { return 1; }", "inline int first(void) { return 1; }"])
def test_no_other_file_can_define_a_weak_name_with_a_name_of_its_own(other, tmp_path, needs_clang):
    weak = "extern int first __attribute__((weak));" if other.endswith("first;") else "int first(void) __attribute__((weak));"
    assert _found(tmp_path, weak, other) == {WEAK_WITHOUT_A_DEFINITION: {"first"}}
    assert _found(tmp_path, weak, other.replace("static ", "").replace("inline ", "")) == {}


def test_the_names_of_the_linker_are_those_that_a_link_gives(tmp_path, needs_clang):
    clang, program = str(find_clang()), str(tmp_path / "program")
    declared = "".join(f"extern char {name}[];\n" for name in NAMES_OF_THE_LINKER)
    code = f"{declared}int main(void) {{ return {' + '.join(f'!{name}' for name in NAMES_OF_THE_LINKER)}; }}\n"
    subprocess.run([clang, "-w", "-no-pie", "-x", "c", "-", "-o", program], input=code, text=True, check=True)
    linker = subprocess.run([clang, "-print-prog-name=ld"], capture_output=True, text=True, check=True).stdout.strip()
    script = subprocess.run([linker, "--verbose"], capture_output=True, text=True, check=True).stdout
    listed = subprocess.run(["nm", "--defined-only", program], capture_output=True, text=True, check=True).stdout
    given = {name for _, kind, name in (line.split() for line in listed.splitlines()) if kind in "BDRVW"}
    assert given | set(re.findall(r"\b([A-Za-z_]\w*) = ", script)) <= NAMES_OF_THE_LINKER


@pytest.mark.parametrize("text", SECTION_AFTER_A_FUNCTION.values(), ids=SECTION_AFTER_A_FUNCTION)
def test_a_section_in_some_declarations_only_is_two_objects_for_cbmc_alone(text, tmp_path, needs_clang, needs_cbmc):
    assert _found(tmp_path, text) == {TWO_SECTIONS: {"first"}}
    assert _found(tmp_path, text, rule=names_every_verifier_may_misread) == {}
    assert native_value(tmp_path, text + CALLED_AFTER_A_STORE) == 5 and cbmc_disagrees(tmp_path, text + CALLED_AFTER_A_STORE)


def test_a_section_that_one_file_leaves_out_is_found_unless_the_files_have_objects_of_their_own(tmp_path, needs_clang):
    section = 'int first __attribute__((section(".data.x")));'
    assert _found(tmp_path, f"extern {section}", "extern int first;") == {TWO_SECTIONS: {"first"}}
    assert _found(tmp_path, f"static {section}", "static int first;") == {}


@pytest.mark.parametrize(
    ("text", "problem", "name"),
    [
        ("#include <stdlib.h>\n#pragma redefine_extname abs labs\n", OTHER_SYMBOL, "abs"),
        ("#pragma redefine_extname abs labs\n#include <stdlib.h>\n", OTHER_SYMBOL, "abs"),
        ("#include <stdlib.h>\n#pragma weak abs\n", WEAK_WITHOUT_A_DEFINITION, "abs"),
        (IN_SIZEOF.format('int atoi(const char *) __asm__("mine");') + "#include <stdlib.h>\n", OTHER_SYMBOL, "atoi"),
        (IN_SIZEOF.format("int atoi(const char *) __attribute__((weak));") + "#include <stdlib.h>\n", WEAK_WITHOUT_A_DEFINITION, "atoi"),
        ("#include <unistd.h>\nstatic char *f(int at) { return __environ[at]; }\n", OTHER_SYMBOL, "__environ"),
    ],
)
def test_a_changed_name_of_the_library_is_found_and_no_label_of_the_system_headers_is(text, problem, name, tmp_path, needs_clang):
    clang = [str(find_clang()), "-std=gnu17"]

    def dumped(file: str) -> str:
        return subprocess.run([*clang, *AST_DUMP_FLAGS, file], cwd=tmp_path, capture_output=True, text=True, check=True).stdout

    (tmp_path / "w.c").write_text("#define _GNU_SOURCE\n#include <stdio.h>\n#include <string.h>\n" + text, encoding="utf-8")
    preprocessed = subprocess.run([*clang, "-E", "w.c"], cwd=tmp_path, capture_output=True, text=True, check=True).stdout
    (tmp_path / "unit.i").write_text(preprocessed, encoding="utf-8")
    dump = dumped("unit.i")
    assert dump.count('"AsmLabelAttr"') > 1
    of_wp = [node for node in placed_declarations(dumped("w.c")) if is_read(node, tmp_path)]
    for unit in (project_unit("w.c", parsed_tree(dump), preprocessed, tmp_path), Unit("w.c", of_wp)):
        places = names_every_verifier_may_misread([unit])
        assert {(kind, file, found) for kind, named in places.items() for (file, _), found in named.items()} == {(problem, "w.c", name)}


def test_the_wp_rule_names_the_line(tmp_path, needs_clang):
    text = 'extern int first;\nextern int second __asm__("first");\n__asm__(".set third, first");\n'
    assert problems_at_lines(tmp_path, text) == [
        (2, f"second: {OTHER_SYMBOL}"), (3, f'".set third, first": {FILE_SCOPE_ASSEMBLY}'),
    ]


@pytest.mark.parametrize("case", CALLED_IN_TWO_WAYS)
def test_an_attribute_for_the_way_of_calling_is_in_every_declaration(case, tmp_path, needs_clang):
    first, second, name = CALLED_IN_TWO_WAYS[case]
    for texts in ((first, second), (second, first)):
        assert _found(tmp_path, *texts, rule=names_every_verifier_may_misread) == {TWO_CONVENTIONS: {name}}


@pytest.mark.parametrize("texts", CALLED_IN_ONE_WAY.values(), ids=CALLED_IN_ONE_WAY)
def test_a_call_that_the_build_makes_in_one_way_is_not_reported(texts, tmp_path, needs_clang):
    assert _found(tmp_path, *texts) == _found(tmp_path, *reversed(texts)) == {}


def _machine_code(directory, way: str, level: str) -> str:
    (directory / "way.c").write_text(MANY_REGISTERS.format(way=way), encoding="utf-8")
    argv = [str(find_clang()), "-w", level, "-S", "-o", "-", "way.c"]
    return subprocess.run(argv, cwd=directory, capture_output=True, text=True, check=True).stdout


def test_the_list_holds_every_attribute_that_changes_how_this_build_calls(tmp_path, needs_clang):
    def changes(name: str) -> bool:
        return any(_machine_code(tmp_path, way, level) != _machine_code(tmp_path, "", level) for way in [f"__attribute__(({name}))"] for level in ("-O0", "-O2"))

    named = CALLING_CONVENTIONS - SPELLED_IN_A_TYPE_ONLY
    assert {name for name in named | OTHER_CONVENTIONS if changes(name)} == named - NOT_IN_THIS_CLANG
