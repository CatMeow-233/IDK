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
    FILE_SCOPE_ASSEMBLY,
    NAMES_OF_THE_LINKER,
    OTHER_SYMBOL,
    SECOND_NAMES_IN_GLIBC,
    SYMBOL_NAME_RULE_ID,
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
        (2, (f"second: {OTHER_SYMBOL}", SYMBOL_NAME_RULE_ID)),
        (3, (f'".set third, first": {FILE_SCOPE_ASSEMBLY}', SYMBOL_NAME_RULE_ID)),
    ]
