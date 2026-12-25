from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest
from library_model_support import models_text, run_tool, symbol_table

from leanc.backends.cbmc.library_models import memory_text, model_sections
from leanc.backends.cbmc.object_sizes import ObjectSizes, object_sizes
from leanc.backends.cbmc.symbol_table import SymbolTable
from leanc.toolchain.tools import find_cbmc, find_clang

STORES = Path(__file__).resolve().parent / "fixtures" / "library_models" / "stores.c"
TYPED_BLOCKS = ("leanc_no_typed_blocks", "leanc_noted_typed_blocks", "leanc_unknown_typed_blocks")
UNWINDING = ("--unwind", "65", "--unwinding-assertions")
ARITHMETIC_CHECKS = ("--unsigned-overflow-check", "--signed-overflow-check", "--conversion-check", "--pointer-overflow-check")
WRITTEN = "as the loop writes it"
REACHED = "reached"
HOLDS = {WRITTEN: "SUCCESS", REACHED: "FAILURE"}
LOST = {WRITTEN: "FAILURE", REACHED: "FAILURE"}
BLOCK_OF_ANY_SIZE = """#include <stdlib.h>
#include <string.h>
void *__CPROVER_allocate(__CPROVER_size_t, __CPROVER_bool);
size_t nondet_size(void);
#ifndef LENGTH
#define LENGTH nondet_size()
#endif
int main(void)
{
    size_t length = LENGTH, at = nondet_size(), n = nondet_size(), k = nondet_size();
    TYPE added[4];
    __CPROVER_assume(length <= MOST && at <= length && n <= 4 && n <= length - at && k < length);
    BLOCK;
    TYPE before = block[k];
    memcpy(block + at, added, n * sizeof *block);
    __CPROVER_assert(block[k] == (k >= at && k < at + n ? added[k - at] : before), "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
ARBITRARY_SLICE = """__CPROVER_size_t nondet_size(void);
int main(void)
{
    int words[4] = {0, 0, 0, 0};
    __CPROVER_size_t n = nondet_size(), k = nondet_size();
    __CPROVER_assume(n >= 1 && n <= 4 && k < 4);
    __CPROVER_havoc_slice(words, n * sizeof *words);
    __CPROVER_assert(k < n || words[k] == 0, "as the loop writes it");
    __CPROVER_assert(words[n - 1] != 7, "reached");
    return 0;
}
"""
BLOCKS = {
    "malloc": "TYPE *block = malloc(length * sizeof *block)",
    "calloc": "TYPE *block = calloc(length, sizeof *block)",
    "realloc": "TYPE *block = realloc(malloc(1), length * sizeof *block)",
    "alloca": "TYPE *block = __builtin_alloca(length * sizeof *block)",
    "allocate": "TYPE *block = __CPROVER_allocate(length * sizeof *block, 0)",
    "array": "TYPE block[length]",
}
BLOCK_OF_A_KNOWN_SIZE = """#include <stdlib.h>
#include <string.h>
struct node { struct node *next; long value; };
int main(void)
{
    size_t count = 1;
    struct node *node = malloc(count * sizeof *node);
    memset(node, 0, sizeof *node);
    node->value = 7;
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
SINGLE_COPIES = {
    "across the members of a long record": """#include <string.h>
struct record { unsigned long first; unsigned second; int words[300]; };
int main(void)
{
    struct record record;
    char source[8];
    __CPROVER_assume((record.first >> 62) == 0 && source[1] == -1);
    memcpy((char *)&record + 6, source, 6);
    __CPROVER_assert((record.first >> 56) == 0xff, "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
""",
    "from a long member array to the end of its record": """#include <string.h>
struct record { short words[70]; int last; };
int main(void)
{
    struct record record;
    short source[5];
    memcpy(&record.words[67], source, sizeof source);
    __CPROVER_assert(record.words[67] == source[0] && record.words[69] == source[2], "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
""",
    "into a record with a filled flexible array": """#include <string.h>
struct record { short first; int second; short more[]; };
static struct record record = {1, 2, {3, 4, 5}};
int main(void)
{
    unsigned char source[7];
    memcpy((char *)&record + 1, source, sizeof source);
    __CPROVER_assert(((unsigned char *)&record)[1] == source[0], "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
""",
    "into an array longer than the window": """#include <string.h>
__CPROVER_size_t nondet_size(void);
int main(void)
{
    static int words[300];
    __CPROVER_size_t n = nondet_size(), k = nondet_size();
    __CPROVER_assume(n <= 8 && k < 9);
    memset(words, 1, n * sizeof *words);
    __CPROVER_assert(words[k] == (k < n ? 0x01010101 : 0), "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
""",
    "into a word as long as an array of bytes": """#include <string.h>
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
""",
    "behind the end of the shorter of two objects": """#include <string.h>
_Bool nondet_flag(void);
int main(void)
{
    int words[8], source = 7;
    char text[8];
    _Bool longer = nondet_flag();
    char *place = longer ? (char *)words : text;
    if (longer) {
        memcpy(place + 16, &source, sizeof source);
        __CPROVER_assert(words[4] == 7, "as the loop writes it");
    }
    __CPROVER_assert(0, "reached");
    return 0;
}
""",
    "from the longer of two objects": """#include <string.h>
__CPROVER_size_t nondet_size(void);
_Bool nondet_flag(void);
int main(void)
{
    int words[3];
    char text[8], copy[5];
    __CPROVER_size_t n = nondet_size();
    _Bool longer = nondet_flag();
    __CPROVER_assume(n >= 1 && n <= (longer ? 5 : 1));
    const char *source = longer ? (char *)words + 7 : text + 7;
    memcpy(copy, source, n);
    __CPROVER_assert(copy[n - 1] == source[n - 1], "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
""",
}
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
CUT_RECORD_RE = re.compile(r"^    if \(size .*\n", re.M)
LONG_COPIES = {
    "into a record longer than the window": """#include <string.h>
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
""",
    "into a long array of bytes beside words": """#include <string.h>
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
""",
}
SHAPE_DEFINES = {
    "words": ("-DTYPE=int", "-DCOUNT=4"),
    "words_from_the_first": ("-DTYPE=int", "-DCOUNT=4", "-DAT=0"),
    "words_moved": ("-DTYPE=int", "-DCOUNT=3", "-DMOVE"),
    "words_filled": ("-DTYPE=int", "-DCOUNT=3", "-DFILL"),
    "words_of_the_heap": ("-DTYPE=int", "-DCOUNT=3", "-DHEAP"),
    "bit_fields": ("-DTYPE=struct field", "-DCOUNT=2"),
    "unions": ("-DTYPE=union either", "-DCOUNT=3"),
    "member_array": ("-DTYPE=short", "-DCOUNT=2", "-DMEMBER"),
    "records_from_the_middle": ("-DTYPE=struct mixed", "-DCOUNT=2", "-DAT=3"),
    "bytes_across_members": ("-DTYPE=struct wide", "-DCOUNT=1", "-DAT=4", "-DSIZE=17"),
    "words_in_a_record": ("-DTYPE=struct words", "-DCOUNT=1", "-DSINGLE"),
    "words_deep_in_a_record": ("-DTYPE=struct nested", "-DCOUNT=1", "-DSINGLE"),
    "words_in_a_union": ("-DTYPE=union wide_union", "-DCOUNT=1", "-DSINGLE"),
    "a_size_across_members": ("-DTYPE=struct wide", "-DCOUNT=1", "-DAT=4"),
    "a_truth_value_in_a_record": ("-DTYPE=struct flagged", "-DCOUNT=1", "-DSINGLE"),
    "one_of_two_objects": ("-DTYPE=int", "-DCOUNT=3", "-DTWO_OBJECTS", "-DAT=0"),
    "the_longer_of_two_objects": ("-DTYPE=struct wide", "-DCOUNT=2", "-DTWO_OBJECTS", "-DAT=0", "-DSIZE=32"),
}


def _sizes(*, element: int = 0, block: int = 0, window: int, fits: bool = True, named_fits: bool = True, other: bool = False) -> ObjectSizes:
    return ObjectSizes(element, block, window, fits, named_fits, other)


KNOWN_PLACES = """#include <stdlib.h>
#include <string.h>
RECORD;
enum { SIZE = sizeof(struct record) * COUNT };
int main(void)
{
    for (int at = 0; at < SIZE; at++) {
        for (int n = 1; n <= SIZE - at; n++) {
            unsigned char before[SIZE], source[SIZE];
#ifdef HEAP
            unsigned char *bytes = malloc(COUNT * sizeof(struct record));
#else
            struct record records[COUNT];
            unsigned char *bytes = (unsigned char *)records;
#endif
            for (int i = 0; i < SIZE; i++) bytes[i] = before[i];
            memcpy(bytes + at, source, n);
            for (int i = 0; i < SIZE; i++)
                __CPROVER_assert(bytes[i] == (i >= at && i < at + n ? source[i - at] : before[i]), "as the loop writes it");
        }
    }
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
RECORDS = {
    "members of several sizes": ("struct record { short a; int b; char c; }", 1),
    "an array of records": ("struct record { int a; short b, c; }", 2),
    "a record of the heap": ("struct record { long a; char b[3]; short c; }", 1, "-DHEAP"),
    "records of the heap": ("struct record { short a; char b, c; }", 3, "-DHEAP"),
    "records in a record": ("struct record { struct { short a, b; } v[2]; int c; }", 1),
    "a complex number": ("struct record { short a; _Complex float b; }", 1),
    "a packed record": ("struct __attribute__((packed)) record { char a; long b; short c; }", 1),
}
PLACES_THAT_LOSE_BYTES = {
    "members of several sizes": RECORDS["members of several sizes"],
    "words at the end of a record": ("struct record { int used; short words[4]; }", 1),
    "records at the end of a record of the heap": ("struct record { int used; struct { short a; char b; } in[2]; }", 1, "-DHEAP"),
    "a union at the end of a record": ("struct record { int used; union { short words[3]; char c; } in; }", 1),
    "bit-fields before the store": ("struct record { short a : 5; unsigned char b : 7; char text[3]; }", 1),
}
JOURNAL = """#include <string.h>
struct entry { const char *name; int number; short tag; };
int main(void)
{
    static struct entry journal[70];
    for (int i = 0; i < 40; i++) {
        struct entry next = {"x", i, 1};
        memcpy(&journal[i], &next, sizeof next);
    }
    __CPROVER_assert(journal[39].number == 39 && *journal[0].name == 'x' && journal[40].tag == 0, "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
SHAPES = {name: (*defines, str(STORES)) for name, defines in SHAPE_DEFINES.items()}
SIZES_PROGRAM = """#include <stdlib.h>
#include <string.h>
void *__CPROVER_allocate(__CPROVER_size_t, __CPROVER_bool);
struct record { int id; char name[12]; };
struct list { int used; struct record records[3]; char note[]; };
int main(void)
{
    __CPROVER_size_t n;
    %s
    return 0;
}
"""
SIZES = {
    "no array": ("long one = 0; (void)one;", _sizes(window=8)),
    "bytes": ("char text[1000]; text[0] = 0;", _sizes(element=1, window=1000)),
    "more bytes than CBMC flattens": ("char text[1001]; text[0] = 0;", _sizes(element=1, window=8, fits=False, named_fits=False)),
    "words": ("short one[2]; long two[3]; one[0] = 0; two[0] = 0;", _sizes(element=8, window=24)),
    "rows": ("int rows[2][5]; rows[0][0] = 0;", _sizes(element=20, window=40)),
    "records": ("struct record records[2]; records[0].id = 0;", _sizes(element=16, window=32)),
    "one record": ("struct record one, *place = &one; place->id = 0;", _sizes(window=16)),
    "a record that is one array": ("struct { struct { short words[5]; } in; } one; one.in.words[0] = 0;", _sizes(element=2, window=10)),
    "a record that is one array and no byte more": (
        "struct { short words[5]; short none[]; } one; one.words[0] = 0;", _sizes(element=2, window=10)
    ),
    "a union with an array": ("union { char byte; short words[5]; } one; one.byte = 0;", _sizes(element=2, window=10)),
    "a union with a word": ("union { char byte[6]; long word; } one; one.word = 0;", _sizes(element=8, window=8)),
    "a truth value in a record": ("struct { char text[5]; _Bool set; } one; one.set = 0;", _sizes(element=2, window=8)),
    "truth values": ("_Bool set[9]; set[0] = 0;", _sizes(element=2, window=9)),
    "truth values of the heap": ("_Bool *set = malloc(n * sizeof *set); free(set);", _sizes(element=2, block=2, window=8, fits=False)),
    "one word": ("int *one = malloc(sizeof *one); free(one);", _sizes(element=4, block=4, window=8)),
    "one block": ("struct record *one = malloc(sizeof *one); memset(one, 0, sizeof *one); free(one);", _sizes(window=16)),
    "a word with an address": ("int one = 0, other; int *place = &one; other = *place;", _sizes(element=4, window=8)),
    "one row": ("int (*row)[5] = malloc(sizeof *row); free(row);", _sizes(element=4, block=4, window=20)),
    "a size kept for later": (
        "n = 3 * sizeof(struct record); char *block = malloc(n); free(block);", _sizes(element=16, block=16, window=8, fits=False)
    ),
    "a size kept in an argument": (
        "char text[96]; memmove(text, text, n = 3 * sizeof(struct record)); char *block = malloc(n); free(block);",
        _sizes(element=16, block=16, window=96, fits=False),
    ),
    "block of records": ("struct record *block = malloc(2 * sizeof *block); free(block);", _sizes(element=16, block=16, window=32)),
    "block of any size": (
        "struct record *block = malloc(n * sizeof *block); free(block);", _sizes(element=16, block=16, window=8, fits=False)
    ),
    "block of any number of bytes": ("char *block = calloc(n, 1); free(block);", _sizes(window=8, fits=False)),
    "record with room behind it": ("struct list *list = malloc(sizeof *list + 8); free(list);", _sizes(element=52, block=52, window=60)),
    "record with any room behind it": (
        "struct list *list = malloc(sizeof *list + n); free(list);", _sizes(element=52, block=52, window=8, fits=False)
    ),
    "cleared block": ("char *block = calloc(5, 7); free(block);", _sizes(window=35)),
    "resized block": ("char *block = realloc(malloc(3), 12); free(block);", _sizes(window=12)),
    "long block": ("char *block = malloc(1001); free(block);", _sizes(window=8, fits=False)),
    "allocator behind a pointer": ("void *(*allocate)(__CPROVER_size_t) = malloc; free(allocate(4));", _sizes(window=8, fits=False)),
    "block on the stack": (
        "int *block = __builtin_alloca(6 * sizeof *block); block[0] = 0;", _sizes(element=4, block=4, window=24, other=True)
    ),
    "block of the harness": (
        "int *block = __CPROVER_allocate(6 * sizeof *block, 0); block[0] = 0;", _sizes(element=4, block=4, window=24, other=True)
    ),
    "block of the harness of any size": (
        "int *block = __CPROVER_allocate(n * sizeof *block, 0); block[0] = 0;",
        _sizes(element=4, block=4, window=8, fits=False, other=True),
    ),
    "an array of any length": ("int block[n]; block[0] = 0;", _sizes(element=4, window=8, fits=False, named_fits=False, other=True)),
    "a product that can overflow": (
        "if (__builtin_mul_overflow(n, 3, &n) || n > 9) { return n ? 1 : 2; }", _sizes(element=8, window=8)
    ),
}


def _sizes_found(table: SymbolTable) -> ObjectSizes:
    return replace(object_sizes([table]), cut_records=ObjectSizes.cut_records, without_elements=frozenset(), lossy_places=frozenset())


def _outcomes(directory: Path, program: tuple[str, ...], text: str | None) -> dict[str, str]:
    unit = directory / "library_models.i"
    if text is not None:
        unit.write_text(text)
    argv = [str(find_cbmc()), *program, *([] if text is None else [str(unit)]), *UNWINDING, "--json-ui"]
    proc = run_tool(argv, directory)
    listed = [message["result"] for message in json.loads(proc.stdout) if "result" in message]
    assert len(listed) == 1, proc.stdout[-2000:]
    failed = {result["description"] for result in listed[0] if result["status"] != "SUCCESS"}
    assert failed <= HOLDS.keys(), failed
    return {name: "FAILURE" if name in failed else "SUCCESS" for name in HOLDS}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_build_writes_the_bytes_the_loop_writes(tmp_path, needs_clang, shape):
    built = run_tool([str(find_clang()), "-w", *SHAPES[shape], "-o", "stores"], tmp_path)
    assert built.returncode == 0, built.stderr
    assert run_tool(["./stores"], tmp_path).returncode == 0


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_own_models_write_every_byte_for_every_size_and_place(tmp_path, needs_cbmc, shape):
    assert _outcomes(tmp_path, SHAPES[shape], models_text(symbol_table(tmp_path, *SHAPES[shape]))) == HOLDS


@pytest.mark.parametrize("shape", ["words", "bytes_across_members", "one_of_two_objects"])
def test_cbmc_loses_bytes_with_its_own_models(tmp_path, needs_cbmc, shape):
    assert _outcomes(tmp_path, SHAPES[shape], None) == LOST


@pytest.mark.parametrize("allocation", sorted(BLOCKS))
def test_a_block_of_any_size_is_written_up_to_its_end(tmp_path, needs_cbmc, allocation):
    (tmp_path / "block.c").write_text(BLOCK_OF_ANY_SIZE)
    other = allocation in ("alloca", "allocate", "array")
    program = ("-DTYPE=int", f"-DBLOCK={BLOCKS[allocation]}", f"-DMOST={2 if other else 6}", "block.c")
    table = symbol_table(tmp_path, *program)
    assert _sizes_found(table) == _sizes(element=4, block=0 if allocation == "array" else 4, window=16, fits=False, named_fits=allocation != "array", other=other)
    assert _outcomes(tmp_path, program, models_text(table)) == HOLDS
    assert _outcomes(tmp_path, program, None) == (HOLDS if allocation == "calloc" else LOST)


@pytest.mark.parametrize("allocation", ["malloc", "calloc", "realloc"])
def test_a_block_whose_size_only_cbmc_knows_is_written_up_to_its_end(tmp_path, needs_cbmc, allocation):
    (tmp_path / "block.c").write_text(BLOCK_OF_ANY_SIZE)
    program = ("-DTYPE=int", f"-DBLOCK={BLOCKS[allocation]}", "-DLENGTH=3", "-DMOST=3", "block.c")
    table = symbol_table(tmp_path, *program)
    assert not object_sizes([table]).every_object_fits
    assert _outcomes(tmp_path, program, models_text(table)) == HOLDS


@pytest.mark.parametrize("name", sorted(RECORDS))
def test_a_store_of_a_known_size_writes_every_byte_at_every_known_place(tmp_path, needs_cbmc, name):
    record, count, *defines = RECORDS[name]
    (tmp_path / "places.c").write_text(KNOWN_PLACES)
    program = (f"-DRECORD={record}", f"-DCOUNT={count}", *defines, "--object-bits", "12", "places.c")
    models = models_text(symbol_table(tmp_path, *program))
    assert _outcomes(tmp_path, program, models) == HOLDS
    assert _outcomes(tmp_path, program, CUT_RECORD_RE.sub("", models)) == LOST


def test_a_store_of_whole_records_keeps_constants_and_does_not_copy_the_array(tmp_path, needs_cbmc):
    (tmp_path / "journal.c").write_text(JOURNAL)
    (tmp_path / "library_models.i").write_text(models_text(symbol_table(tmp_path, "journal.c")))
    output = run_tool([str(find_cbmc()), "journal.c", "library_models.i", *UNWINDING, *ARITHMETIC_CHECKS, "--trace"], tmp_path).stdout
    assert re.search(r"Generated \d+ VCC\(s\), 1 remaining after simplification", output) and "1 of" in output, output[:2000]
    assert "journal[40l]" not in output


def test_a_block_of_a_known_size_keeps_its_type(tmp_path, needs_cbmc):
    (tmp_path / "node.c").write_text(BLOCK_OF_A_KNOWN_SIZE)
    (tmp_path / "library_models.i").write_text(models_text(symbol_table(tmp_path, "node.c")))
    assert "dynamic_object.value=7l" in run_tool([str(find_cbmc()), "node.c", "library_models.i", "--trace"], tmp_path).stdout


@pytest.mark.parametrize("copy", sorted(SINGLE_COPIES))
def test_a_single_copy_holds_what_the_loop_writes(tmp_path, needs_cbmc, copy):
    (tmp_path / "copy.c").write_text(SINGLE_COPIES[copy])
    assert _outcomes(tmp_path, ("copy.c",), models_text(symbol_table(tmp_path, "copy.c"))) == HOLDS


@pytest.mark.parametrize("write", sorted(WRITES))
def test_a_size_that_cbmc_simplifies_twice_does_not_crash_it(tmp_path, needs_cbmc, write):
    blocks = [COMPUTED_SIZE.replace("@WRITE@", WRITES[write]).replace("@SIZE@", size) for size in SIZES_CBMC_SIMPLIFIES_TWICE]
    (tmp_path / "sizes.c").write_text(COMPUTED_SIZES.replace("@BLOCKS@", "\n".join(blocks)))
    models = models_text(symbol_table(tmp_path, "sizes.c"))
    assert _outcomes(tmp_path, ("sizes.c",), models) == HOLDS
    (tmp_path / "library_models.i").write_text(models.replace("return (n & 1) == 2 ? leanc_any_size : n;", "return n;"))
    crashed = run_tool([str(find_cbmc()), "sizes.c", "library_models.i", *UNWINDING], tmp_path)
    assert crashed.returncode < 0 and "assignments must be type consistent" in crashed.stdout + crashed.stderr


@pytest.mark.parametrize("longest, expected", [(24, HOLDS), (8, LOST)])
def test_the_ends_must_be_as_long_as_two_of_the_longest_elements(tmp_path, needs_cbmc, longest, expected):
    shape = SHAPES["one_of_two_objects"]
    assert _outcomes(tmp_path, shape, models_text(symbol_table(tmp_path, *shape), _sizes(element=longest, block=longest, window=1, fits=False, named_fits=False, other=True))) == expected


def test_an_arbitrary_slice_of_any_size_reaches_its_last_word_and_no_other(tmp_path, needs_cbmc):
    (tmp_path / "slice.c").write_text(ARBITRARY_SLICE)
    models = models_text(symbol_table(tmp_path, "slice.c"))
    assert models.startswith(model_sections()["__CPROVER_havoc_slice"])
    assert _outcomes(tmp_path, ("slice.c",), models) == HOLDS
    assert _outcomes(tmp_path, ("slice.c",), None) == {WRITTEN: "SUCCESS", REACHED: "SUCCESS"}


def _memory(objects: ObjectSizes, blocks_are_bytes: bool = True, blocks_apart: bool = True) -> str:
    return memory_text(objects, blocks_are_bytes=blocks_are_bytes, blocks_apart=blocks_apart)


def test_the_longest_end_covers_two_elements():
    for element in range(2, 70):
        text = _memory(_sizes(element=element, window=1))
        longest = int(text.split("if (n >= ", 1)[1].split(")", 1)[0])
        assert 2 * element <= longest < 4 * element
        assert f"typedef struct leanc_bytes_{longest} leanc_end;" in text


def test_the_window_is_the_longest_object_that_fits():
    text = _memory(_sizes(element=4, window=24))
    assert "struct leanc_bytes_24 { char byte[24]; };" in text and "typedef struct leanc_bytes_24 leanc_window;" in text


def test_the_memory_helpers_know_which_blocks_have_a_type():
    def used(text: str) -> tuple[str, bool]:
        [section] = [name for name in TYPED_BLOCKS if model_sections()[name] in text]
        return section, "leanc_blocks_apart = 1" in text

    words, bytes_only = _sizes(element=4, block=4, window=24), _sizes(element=4, block=1, window=24)
    assert used(_memory(words)) == ("leanc_noted_typed_blocks", True)
    assert used(_memory(words, blocks_are_bytes=False)) == ("leanc_unknown_typed_blocks", True)
    assert used(_memory(bytes_only)) == used(_memory(bytes_only, blocks_are_bytes=False)) == ("leanc_no_typed_blocks", True)
    assert used(_memory(words, blocks_apart=False)) == used(_memory(_sizes(window=8))) == ("leanc_unknown_typed_blocks", False)


@pytest.mark.parametrize("name", sorted(SIZES))
def test_the_sizes_of_the_objects_of_a_program(tmp_path, needs_cbmc, name):
    body, expected = SIZES[name]
    (tmp_path / "program.c").write_text(SIZES_PROGRAM % body)
    assert _sizes_found(symbol_table(tmp_path, "program.c")) == expected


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


@pytest.mark.parametrize("name", sorted(WITHOUT_ELEMENTS))
def test_a_size_that_no_object_with_longer_elements_has(tmp_path, needs_cbmc, name):
    body, expected = WITHOUT_ELEMENTS[name]
    (tmp_path / "program.c").write_text(SIZES_PROGRAM % body)
    assert object_sizes([symbol_table(tmp_path, "program.c")]).without_elements == expected


def test_a_word_among_the_objects_without_elements_would_lose_bytes(tmp_path, needs_cbmc):
    (tmp_path / "copy.c").write_text(SINGLE_COPIES["into a word as long as an array of bytes"])
    table = symbol_table(tmp_path, "copy.c")
    wrong = replace(object_sizes([table]), without_elements=frozenset({8}))
    assert _outcomes(tmp_path, ("copy.c",), models_text(table, wrong)) == LOST


@pytest.mark.parametrize("name", sorted(RECORDS.keys() | PLACES_THAT_LOSE_BYTES))
def test_a_store_of_any_size_writes_every_byte_at_every_known_place(tmp_path, needs_cbmc, name):
    record, count, *defines = (RECORDS | PLACES_THAT_LOSE_BYTES)[name]
    (tmp_path / "places.c").write_text(PLACES_OF_ANY_SIZE)
    program = (f"-DRECORD={record}", f"-DCOUNT={count}", *defines, "--object-bits", "12", "places.c")
    table = symbol_table(tmp_path, *program)
    objects = object_sizes([table])
    assert _outcomes(tmp_path, program, models_text(table, objects)) == HOLDS
    if name in PLACES_THAT_LOSE_BYTES:
        assert _outcomes(tmp_path, program, models_text(table, replace(objects, lossy_places=frozenset()))) == LOST


@pytest.mark.parametrize("copy", sorted(LONG_COPIES))
def test_a_long_object_without_elements_is_written_without_the_ends(tmp_path, needs_cbmc, copy):
    (tmp_path / "copy.c").write_text(LONG_COPIES[copy])
    models = models_text(symbol_table(tmp_path, "copy.c"))
    without_ends = models.replace("return leanc_with_both_ends;", '__CPROVER_assert(0, "both ends"); return leanc_with_both_ends;')
    assert without_ends != models and _outcomes(tmp_path, ("copy.c",), without_ends) == HOLDS
