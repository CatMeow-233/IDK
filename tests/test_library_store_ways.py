from __future__ import annotations

import re
from dataclasses import replace

import pytest
from library_model_support import (
    HOLDS, KNOWN_PLACES, LOST, RECORDS, SIZES_PROGRAM, UNWINDING, models_text, outcomes, run_tool, symbol_table,
)

from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.toolchain.tools import find_cbmc

COMPUTED_SIZES = """#include <stdlib.h>
#include <string.h>
#define MIN(a, b) ((a) < (b) ? (a) : (b))
__CPROVER_size_t nondet_size(void);
int main(void)
{
    __CPROVER_size_t n = nondet_size(), k = nondet_size(), three = 3;
    __CPROVER_assume(n <= 3 && k < 16);
@BLOCKS@
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
COMPUTED_SIZE = """    {
        int words[4] = {1, 2, 3, 4}, source[4] = {0x07070707, 0x07070707, 0x07070707, 7};
        unsigned char *place = (unsigned char *)&words[0], before = place[k];
        @WRITE@;
        __CPROVER_assert(k < (@SIZE@) ? place[k] == 7 : place[k] == before, "as the loop writes it");
    }"""
SIZES_CBMC_SIMPLIFIES_TWICE = (
    "MIN(n, 3) * sizeof *words", "sizeof *words * MIN(n, 3)", "(size_t)(n > 2) * sizeof *words", "(4 - n - (n < 4)) * sizeof *words",
    "MIN(MIN(n, 3), (size_t)(n > 1) + 1) * sizeof(int)", "MIN(n, 2) * sizeof *words + sizeof *words", "!n * sizeof *words",
    "three * sizeof *words", "n * sizeof *words",
)
WRITES = {
    "memcpy": "memcpy(words, source, @SIZE@)",
    "memmove": "memmove(words, source, @SIZE@)",
    "memset": "memset(words, 7, @SIZE@)",
    "builtin_memset": "__builtin_memset(words, 7, @SIZE@)",
    "havoc_slice": "__CPROVER_havoc_slice(words, @SIZE@); __CPROVER_assume(k >= (@SIZE@) || place[k] == 7)",
    "a block of that size": "char *block = malloc(@SIZE@); memcpy(block, source, @SIZE@); memcpy(words, block, @SIZE@); free(block)",
}
PLACEHOLDER_WRITTEN_RE = re.compile(r"^\(\d+\) invalid_object\S* ==", re.MULTILINE)
COPIES_WITHOUT = {
    "into a record longer than the window": ("leanc_with_both_ends", """#include <string.h>
__CPROVER_size_t nondet_size(void);
struct packet { short count; char body[1100]; int sum; };
int main(void)
{
    static struct packet packet;
    int words[2] = {7, 9};
    char source[5];
    __CPROVER_size_t n = nondet_size(), k = nondet_size();
    __CPROVER_assume(n <= 5 && k < 1100);
    packet.sum = words[1];
    memcpy(packet.body + 1, source, n);
    __CPROVER_assert(packet.body[k] == (k >= 1 && k < n + 1 ? source[k - 1] : 0), "as the loop writes it");
    __CPROVER_assert(packet.count == 0 && packet.sum == 9, "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""),
    "into a long array of bytes beside words": ("leanc_with_both_ends", """#include <string.h>
__CPROVER_size_t nondet_size(void);
int main(void)
{
    static char text[1100];
    int words[2] = {7, 9};
    char source[5];
    __CPROVER_size_t n = nondet_size(), k = nondet_size();
    __CPROVER_assume(n <= 5 && k < 1100);
    memcpy(text + words[0], source, n);
    __CPROVER_assert(text[k] == (k >= 7 && k < n + 7 ? source[k - 7] : 0), "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""),
    "into a text that grows beside a record of the heap": ("leanc_with_both_ends", """#include <stdlib.h>
#include <string.h>
struct text { char *bytes; __CPROVER_size_t used; };
__CPROVER_size_t nondet_size(void);
_Bool nondet_flag(void);
int main(void)
{
    char source[4];
    __CPROVER_size_t length = nondet_size(), n = nondet_size(), k = nondet_size();
    __CPROVER_assume(1 <= length && length <= 4 && n <= length && k < length);
    struct text *text = malloc(sizeof *text);
    int *lines = calloc(2, sizeof *lines);
    if (text == 0 || lines == 0) return 0;
    text->bytes = calloc(length, 1);
    if (nondet_flag()) text->bytes = calloc(length, 1);
    if (text->bytes == 0) return 0;
    memcpy(text->bytes, source, n);
    __CPROVER_assert(text->bytes[k] == (k < n ? source[k] : 0), "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""),
    "to any place of a program without elements": ("leanc_plain_store", """#include <string.h>
__CPROVER_size_t nondet_size(void);
int main(void)
{
    static char text[24];
    char source[5];
    __CPROVER_size_t at = nondet_size(), n = nondet_size(), k = nondet_size();
    __CPROVER_assume(at <= 19 && n <= 5 && k < 24);
    memcpy(text + at, source, n);
    __CPROVER_assert(text[k] == (k >= at && k < at + n ? source[k - at] : 0), "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""),
}
WORD_AS_LONG_AS_BYTES = """#include <string.h>
__CPROVER_size_t nondet_size(void);
int main(void)
{
    long word;
    char text[8] = {0}, source[7];
    __CPROVER_size_t n = nondet_size(), k = nondet_size();
    __CPROVER_assume(n <= 7 && k < 8);
    char *place = (char *)&word, before = place[k];
    memcpy(place + 1, source, n);
    __CPROVER_assert(place[k] == (k >= 1 && k < n + 1 ? source[k - 1] : before) && text[k] == 0, "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
PLACES_OF_ANY_SIZE = KNOWN_PLACES.replace("for (int n = 1; n <= SIZE - at; n++) {", "{").replace(
    "unsigned char before", "__CPROVER_size_t n;\n            __CPROVER_assume(n <= SIZE - at);\n            unsigned char before"
).replace("            struct record records[COUNT];\n", """#if COUNT == 1
            struct record records;
            unsigned char *bytes = (unsigned char *)&records;
#else
            struct record records[COUNT];
""").replace("(unsigned char *)records;\n#endif", "(unsigned char *)records;\n#endif\n#endif")
PLACES_THAT_LOSE_BYTES = {
    "members of several sizes": RECORDS["members of several sizes"],
    "words at the end of a record": ("struct record { int used; short words[4]; }", 1),
    "records at the end of a record of the heap": ("struct record { int used; struct { short a; char b; } in[2]; }", 1, "-DHEAP"),
    "a union at the end of a record": ("struct record { int used; union { short words[3]; char c; } in; }", 1),
    "a word behind bytes in a union": ("struct record { int used; union { char c[3]; int word; } in; char text[4]; }", 1),
    "bit-fields before the store": ("struct record { short a : 5; unsigned char b : 7; char text[3]; }", 1),
    "bit-fields in an array": (
        "struct record { unsigned a : 6; struct __attribute__((packed)) { short b : 6; unsigned char c : 7; } in[5]; }", 1,
    ),
}
WITHOUT_ELEMENTS = {
    "bytes": ("char text[1500], *place = text; place[0] = 0;", {1500}),
    "bytes as long as words": ("char text[12]; int words[3]; text[0] = 0; words[0] = 0;", set()),
    "bytes as long as a word": ("char text[8]; long word = 0; text[0] = 0; (void)word;", set()),
    "a record": ("struct record one, *place = &one; place->id = 0;", {16}),
    "a record of words": ("struct { int words[6]; } one; one.words[0] = 0;", set()),
    "a record of words and a byte": ("struct { int words[6]; char last; } one; one.words[0] = 0;", {28}),
    "a union with a word": ("union { char text[24]; int word; } one; one.word = 0;", set()),
    "truth values": ("_Bool set[24]; set[0] = 0;", set()),
    "a record with bit-fields": ("struct { unsigned a : 3, b : 9; char text[20]; } one; one.a = 0;", {24}),
    "a record with a truth value": ("struct { char text[23]; _Bool set; } one; one.set = 0;", set()),
    "rows of bytes": ("char rows[3][24]; rows[0][0] = 0;", set()),
    "bytes beside words of any length": ("char text[24]; int words[n]; text[0] = 0; words[0] = 0;", set()),
    "bytes beside a filled flexible array": ("char text[24]; static struct list list = {1, {{1}}, {2, 3}}; text[0] = 0; list.used = 0;", set()),
}


@pytest.mark.parametrize("write", sorted(WRITES))
def test_a_size_that_cbmc_simplifies_twice_does_not_crash_it(tmp_path, needs_cbmc, write):
    blocks = [COMPUTED_SIZE.replace("@WRITE@", WRITES[write]).replace("@SIZE@", size) for size in SIZES_CBMC_SIMPLIFIES_TWICE]
    (tmp_path / "sizes.c").write_text(COMPUTED_SIZES.replace("@BLOCKS@", "\n".join(blocks)))
    models = models_text(symbol_table(tmp_path, "sizes.c"))
    assert outcomes(tmp_path, ("sizes.c",), models) == HOLDS
    (tmp_path / "library_models.i").write_text(models.replace("return (n & 1) == 2 ? leanc_any_size : n;", "return n;"))
    crashed = run_tool([str(find_cbmc()), "sizes.c", "library_models.i", *UNWINDING], tmp_path)
    assert crashed.returncode < 0 and "assignments must be type consistent" in crashed.stdout + crashed.stderr


@pytest.mark.parametrize("name", sorted(WITHOUT_ELEMENTS))
def test_a_size_that_no_object_with_longer_elements_has(tmp_path, needs_cbmc, name):
    body, expected = WITHOUT_ELEMENTS[name]
    (tmp_path / "program.c").write_text(SIZES_PROGRAM % body)
    assert object_sizes([symbol_table(tmp_path, "program.c")]).without_elements == expected


def test_a_word_among_the_objects_without_elements_would_lose_bytes(tmp_path, needs_cbmc):
    (tmp_path / "copy.c").write_text(WORD_AS_LONG_AS_BYTES)
    table = symbol_table(tmp_path, "copy.c")
    wrong = replace(object_sizes([table]), without_elements=frozenset({8}))
    assert outcomes(tmp_path, ("copy.c",), models_text(table, wrong)) == LOST


@pytest.mark.parametrize("name", sorted(RECORDS.keys() | PLACES_THAT_LOSE_BYTES))
def test_a_store_of_any_size_writes_every_byte_at_every_known_place(tmp_path, needs_cbmc, name):
    record, count, *defines = (RECORDS | PLACES_THAT_LOSE_BYTES)[name]
    (tmp_path / "places.c").write_text(PLACES_OF_ANY_SIZE)
    program = (f"-DRECORD={record}", f"-DCOUNT={count}", *defines, "--object-bits", "12", "places.c")
    table = symbol_table(tmp_path, *program)
    objects = object_sizes([table])
    assert outcomes(tmp_path, program, models_text(table, objects)) == HOLDS
    if name in PLACES_THAT_LOSE_BYTES:
        assert outcomes(tmp_path, program, models_text(table, replace(objects, lossy_places=frozenset()))) == LOST


@pytest.mark.parametrize("malloc_may_fail", [False, True])
@pytest.mark.parametrize("copy", sorted(COPIES_WITHOUT))
def test_a_copy_that_does_not_need_a_way_that_costs_more(tmp_path, needs_cbmc, copy, malloc_may_fail):
    way, program = COPIES_WITHOUT[copy]
    (tmp_path / "copy.c").write_text(program)
    models = models_text(symbol_table(tmp_path, "copy.c"), malloc_may_fail=malloc_may_fail)
    without = models.replace(f"return {way};", f'__CPROVER_assert(0, "{way}"); return {way};')
    assert without != models and outcomes(tmp_path, ("copy.c",), without) == HOLDS


def test_a_store_beside_a_record_of_the_heap_writes_no_placeholder(tmp_path, needs_cbmc):
    (tmp_path / "copy.c").write_text(COPIES_WITHOUT["into a text that grows beside a record of the heap"][1])
    (tmp_path / "library_models.i").write_text(models_text(symbol_table(tmp_path, "copy.c")))
    listed = run_tool([str(find_cbmc()), "copy.c", "library_models.i", *UNWINDING, "--program-only"], tmp_path).stdout
    assert "dynamic_object" in listed and "byte_update" in listed and not PLACEHOLDER_WRITTEN_RE.search(listed)
