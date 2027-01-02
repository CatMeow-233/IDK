from __future__ import annotations

import subprocess

import pytest

from leanc.rules.asm_names import OtherName, names_bound_differently
from leanc.toolchain.tools import find_clang

PLAIN = "extern long first(const char *);"
SPELLINGS = {
    "of glibc": 'extern long first (const char *s, char **e) __asm__ ("" "second") __attribute__ ((__nothrow__ ));',
    "after an attribute": 'extern long first(int (*f)(int), int) __attribute__((nothrow, nonnull(1)))\n  __asm("sec" "ond");',
    "after an attribute before the type": '__attribute__((cold)) extern long first(void) asm ( "second" );',
    "of an object": 'extern long first __asm__("second");',
    "of an array": 'extern long *first __attribute((aligned(8))) __asm__("second");',
}
HEADERS = ("error", "inttypes", "pthread", "signal", "stdio", "stdlib", "string", "unistd", "wchar")


@pytest.mark.parametrize("labelled", SPELLINGS.values(), ids=SPELLINGS)
def test_a_name_that_one_text_binds_to_another_symbol_is_found(labelled):
    assert names_bound_differently(labelled, PLAIN, {"first"}) == OtherName("first", "second", "first")
    assert names_bound_differently(PLAIN, labelled, {"first"}) == OtherName("first", "first", "second")
    assert names_bound_differently(labelled, labelled, {"first"}) is None
    assert names_bound_differently(labelled, PLAIN, {"second", "extern", "long"}) is None


def test_assembly_that_labels_nothing_is_no_name():
    text = '__asm__("nop"); static void f(void) { __asm__("nop"); if (1) { asm volatile("nop" : : : "memory"); } else asm ("nop"); }'
    assert names_bound_differently(text, "", {"f", "if", "void", "static", "volatile"}) is None


@pytest.mark.usefixtures("needs_clang")
def test_every_name_a_feature_macro_binds_in_glibc_is_found(tmp_path):
    (tmp_path / "unit.c").write_text("".join(f"#include <{header}.h>\n" for header in HEADERS))
    argv = [str(find_clang()), "-std=c17", "-E", "unit.c"]
    plain, gnu = (subprocess.run([*argv, *more], cwd=tmp_path, capture_output=True, text=True, check=True).stdout for more in ([], ["-D_GNU_SOURCE"]))
    c23 = {name: f"__isoc23_{name}" for name in ("strtol", "strtoll", "strtoul", "strtoull", "strtoimax", "wcstol", "wcstoull")}
    assert {name: names_bound_differently(plain, gnu, {name}) for name in c23} == {name: OtherName(name, name, bound) for name, bound in c23.items()}
    assert names_bound_differently(plain, gnu, {"scanf"}) == OtherName("scanf", "__isoc99_scanf", "__isoc23_scanf")
    assert names_bound_differently(plain, gnu, {"atoi", "strtod", "memcpy", "printf", "qsort"}) is None
