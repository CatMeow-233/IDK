from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from leanc.backends.cbmc.library_models import called_library_functions, library_models, memory_text, model_sections
from leanc.backends.cbmc.object_sizes import ObjectSizes, object_sizes
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.toolchain.tools import find_cbmc, find_clang

STORES = Path(__file__).resolve().parent / "fixtures" / "library_models" / "stores.c"
TYPED_BLOCKS = ("leanc_no_typed_blocks", "leanc_noted_typed_blocks", "leanc_unknown_typed_blocks")
TOOL_TIMEOUT_S = 480
UNWINDING = ("--unwind", "65", "--unwinding-assertions")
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


def _sizes(
    *, element: int = 0, block: int = 0, window: int, fits: bool = True, named_fits: bool = True, other: bool = False, stay: bool = False
) -> ObjectSizes:
    return ObjectSizes(element, block, window, fits, named_fits, other, stay)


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
        "n = 3 * sizeof(struct record); char *block = malloc(n); free(block);", _sizes(element=16, block=16, window=8, fits=False, stay=True)
    ),
    "a size kept in an argument": (
        "char text[96]; memmove(text, text, n = 3 * sizeof(struct record)); char *block = malloc(n); free(block);",
        _sizes(element=16, block=16, window=96, fits=False, stay=True),
    ),
    "block of records": ("struct record *block = malloc(2 * sizeof *block); free(block);", _sizes(element=16, block=16, window=32, stay=True)),
    "block of any size": (
        "struct record *block = malloc(n * sizeof *block); free(block);", _sizes(element=16, block=16, window=8, fits=False, stay=True)
    ),
    "block of records beside a list that grows": (
        "long *list = 0; list = realloc(list, n * sizeof *list); struct record *block = malloc(n * sizeof *block); free(list); free(block);",
        _sizes(element=16, block=16, window=8, fits=False, stay=True),
    ),
    "block of records that grows": (
        "struct record *block = realloc(malloc(1), n * sizeof *block); free(block);", _sizes(element=16, block=16, window=8, fits=False)
    ),
    "block of records with a truth value": (
        "struct { long id[2]; _Bool set; } *block = malloc(n * sizeof *block); free(block);",
        _sizes(element=24, block=24, window=8, fits=False),
    ),
    "block of any number of bytes": ("char *block = calloc(n, 1); free(block);", _sizes(window=8, fits=False)),
    "record with room behind it": ("struct list *list = malloc(sizeof *list + 8); free(list);", _sizes(element=52, block=52, window=60, stay=True)),
    "record with any room behind it": (
        "struct list *list = malloc(sizeof *list + n); free(list);", _sizes(element=52, block=52, window=8, fits=False, stay=True)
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


def _run(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd=cwd, capture_output=True, text=True, timeout=TOOL_TIMEOUT_S, check=False)


def _table(directory: Path, *arguments: str) -> SymbolTable:
    table = parse_symbol_table(_run([str(find_cbmc()), *arguments, *SHOW_SYMBOL_TABLE], directory).stdout)
    assert not isinstance(table, str), table
    return table


def _models(table: SymbolTable, objects: ObjectSizes | None = None) -> str:
    called, defined = called_library_functions([table])
    models = library_models(called, defined, malloc_may_fail=False, objects=objects or object_sizes([table]))
    assert models is not None
    return models.text


def _outcomes(directory: Path, program: tuple[str, ...], text: str | None) -> dict[str, str]:
    unit = directory / "library_models.i"
    if text is not None:
        unit.write_text(text)
    argv = [str(find_cbmc()), *program, *([] if text is None else [str(unit)]), *UNWINDING, "--json-ui"]
    proc = _run(argv, directory)
    listed = [message["result"] for message in json.loads(proc.stdout) if "result" in message]
    assert len(listed) == 1, proc.stdout[-2000:]
    failed = {result["description"] for result in listed[0] if result["status"] != "SUCCESS"}
    assert failed <= HOLDS.keys(), failed
    return {name: "FAILURE" if name in failed else "SUCCESS" for name in HOLDS}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_build_writes_the_bytes_the_loop_writes(tmp_path, needs_clang, shape):
    built = _run([str(find_clang()), "-w", *SHAPES[shape], "-o", "stores"], tmp_path)
    assert built.returncode == 0, built.stderr
    assert _run(["./stores"], tmp_path).returncode == 0


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_the_own_models_write_every_byte_for_every_size_and_place(tmp_path, needs_cbmc, shape):
    assert _outcomes(tmp_path, SHAPES[shape], _models(_table(tmp_path, *SHAPES[shape]))) == HOLDS


@pytest.mark.parametrize("shape", ["words", "bytes_across_members", "one_of_two_objects"])
def test_cbmc_loses_bytes_with_its_own_models(tmp_path, needs_cbmc, shape):
    assert _outcomes(tmp_path, SHAPES[shape], None) == LOST


@pytest.mark.parametrize("allocation", sorted(BLOCKS))
def test_a_block_of_any_size_is_written_up_to_its_end(tmp_path, needs_cbmc, allocation):
    (tmp_path / "block.c").write_text(BLOCK_OF_ANY_SIZE)
    other = allocation in ("alloca", "allocate", "array")
    program = ("-DTYPE=int", f"-DBLOCK={BLOCKS[allocation]}", f"-DMOST={2 if other else 6}", "block.c")
    table = _table(tmp_path, *program)
    assert object_sizes([table]) == _sizes(element=4, block=0 if allocation == "array" else 4, window=16, fits=False, named_fits=allocation != "array", other=other)
    assert _outcomes(tmp_path, program, _models(table)) == HOLDS
    assert _outcomes(tmp_path, program, None) == (HOLDS if allocation == "calloc" else LOST)


@pytest.mark.parametrize("allocation", ["malloc", "calloc", "realloc"])
def test_a_block_whose_size_only_cbmc_knows_is_written_up_to_its_end(tmp_path, needs_cbmc, allocation):
    (tmp_path / "block.c").write_text(BLOCK_OF_ANY_SIZE)
    program = ("-DTYPE=int", f"-DBLOCK={BLOCKS[allocation]}", "-DLENGTH=3", "-DMOST=3", "block.c")
    table = _table(tmp_path, *program)
    assert not object_sizes([table]).every_object_fits
    assert _outcomes(tmp_path, program, _models(table)) == HOLDS


def test_a_block_of_a_known_size_keeps_its_type(tmp_path, needs_cbmc):
    (tmp_path / "node.c").write_text(BLOCK_OF_A_KNOWN_SIZE)
    (tmp_path / "library_models.i").write_text(_models(_table(tmp_path, "node.c")))
    assert "dynamic_object.value=7l" in _run([str(find_cbmc()), "node.c", "library_models.i", "--trace"], tmp_path).stdout


@pytest.mark.parametrize("copy", sorted(SINGLE_COPIES))
def test_a_single_copy_holds_what_the_loop_writes(tmp_path, needs_cbmc, copy):
    (tmp_path / "copy.c").write_text(SINGLE_COPIES[copy])
    assert _outcomes(tmp_path, ("copy.c",), _models(_table(tmp_path, "copy.c"))) == HOLDS


@pytest.mark.parametrize("longest, expected", [(24, HOLDS), (8, LOST)])
def test_the_ends_must_be_as_long_as_two_of_the_longest_elements(tmp_path, needs_cbmc, longest, expected):
    shape = SHAPES["one_of_two_objects"]
    assert _outcomes(tmp_path, shape, _models(_table(tmp_path, *shape), _sizes(element=longest, block=longest, window=1, fits=False, named_fits=False, other=True))) == expected


def test_an_arbitrary_slice_of_any_size_reaches_its_last_word_and_no_other(tmp_path, needs_cbmc):
    (tmp_path / "slice.c").write_text(ARBITRARY_SLICE)
    models = _models(_table(tmp_path, "slice.c"))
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
    assert object_sizes([_table(tmp_path, "program.c")]) == expected
