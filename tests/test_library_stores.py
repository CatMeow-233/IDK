from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from leanc.backends.cbmc.library_models import CHECKS_ON_AGAIN, called_library_functions, library_models, model_sections, stores_of_unknown_size
from leanc.backends.cbmc.object_sizes import ObjectSizes, object_sizes
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE, SymbolTable, parse_symbol_table
from leanc.toolchain.tools import find_cbmc, find_clang

STORES = Path(__file__).resolve().parent / "fixtures" / "library_models" / "stores.c"
TOOL_TIMEOUT_S = 480
UNWINDING = ("--unwind", "65", "--unwinding-assertions")
WRITTEN = "as the loop writes it"
REACHED = "reached"
HOLDS = {WRITTEN: "SUCCESS", REACHED: "FAILURE"}
LOST = {WRITTEN: "FAILURE", REACHED: "FAILURE"}
BLOCK_OF_ANY_SIZE = """#include <stdlib.h>
#include <string.h>
size_t nondet_size(void);
int main(void)
{
    size_t length = nondet_size(), at = nondet_size(), n = nondet_size(), k = nondet_size();
    TYPE added[4];
    __CPROVER_assume(length <= 6 && at <= length && n <= 4 && n <= length - at && k < length);
    TYPE *block = malloc(length * sizeof *block);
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
SHAPE_DEFINES = {
    "words": ("-DTYPE=int", "-DCOUNT=4"),
    "words_moved": ("-DTYPE=int", "-DCOUNT=3", "-DMOVE"),
    "words_filled": ("-DTYPE=int", "-DCOUNT=3", "-DFILL"),
    "words_of_the_heap": ("-DTYPE=int", "-DCOUNT=3", "-DHEAP"),
    "bit_fields": ("-DTYPE=struct field", "-DCOUNT=2"),
    "unions": ("-DTYPE=union either", "-DCOUNT=3"),
    "member_array": ("-DTYPE=short", "-DCOUNT=2", "-DMEMBER"),
    "records_from_the_middle": ("-DTYPE=struct mixed", "-DCOUNT=2", "-DAT=3"),
    "bytes_across_members": ("-DTYPE=struct wide", "-DCOUNT=1", "-DAT=4", "-DSIZE=17"),
    "one_of_two_objects": ("-DTYPE=int", "-DCOUNT=3", "-DTWO_OBJECTS", "-DAT=0"),
}
SHAPES = {name: (*defines, str(STORES)) for name, defines in SHAPE_DEFINES.items()}
SIZES_PROGRAM = """#include <stdlib.h>
#include <string.h>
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
    "no array": ("long one = 0; (void)one;", ObjectSizes(0, 8)),
    "bytes": ("char text[1000]; text[0] = 0;", ObjectSizes(1, 1000)),
    "more bytes than CBMC flattens": ("char text[1001]; text[0] = 0;", ObjectSizes(1, None)),
    "words": ("short one[2]; long two[3]; one[0] = 0; two[0] = 0;", ObjectSizes(8, 24)),
    "rows": ("int rows[2][5]; rows[0][0] = 0;", ObjectSizes(20, 40)),
    "records": ("struct record records[2]; records[0].id = 0;", ObjectSizes(16, 32)),
    "a record that ends in an array of any length": ("struct list one; (void)one.used;", ObjectSizes(0, 52)),
    "one record": ("struct record *one = malloc(sizeof *one); memset(one, 0, sizeof *one); free(one);", ObjectSizes(0, 16)),
    "one word": ("int *one = malloc(sizeof *one); free(one);", ObjectSizes(4, 8)),
    "a word with an address": ("int one = 0, other; int *place = &one; other = *place;", ObjectSizes(4, 8)),
    "a union with an address": ("union { char byte[6]; long word; } both, *place = &both; place->word = 0;", ObjectSizes(8, 8)),
    "a record with an address": ("struct record one, *place = &one; place->id = 0;", ObjectSizes(0, 16)),
    "one row": ("int (*row)[5] = malloc(sizeof *row); free(row);", ObjectSizes(4, 20)),
    "a size kept for later": ("n = 3 * sizeof(struct record); char *block = malloc(n); free(block);", ObjectSizes(16, None)),
    "block of records": ("struct record *block = malloc(2 * sizeof *block); free(block);", ObjectSizes(16, 32)),
    "block of any size": ("struct record *block = malloc(n * sizeof *block); free(block);", ObjectSizes(16, None)),
    "block of any number of bytes": ("char *block = calloc(n, 1); free(block);", ObjectSizes(0, None)),
    "record with room behind it": ("struct list *list = malloc(sizeof *list + 8); free(list);", ObjectSizes(52, 60)),
    "record with any room behind it": ("struct list *list = malloc(sizeof *list + n); free(list);", ObjectSizes(52, None)),
    "cleared block": ("char *block = calloc(5, 7); free(block);", ObjectSizes(0, 35)),
    "resized block": ("char *block = realloc(malloc(3), 12); free(block);", ObjectSizes(0, 12)),
    "long block": ("char *block = malloc(1001); free(block);", ObjectSizes(0, None)),
    "allocator behind a pointer": ("void *(*allocate)(__CPROVER_size_t) = malloc; free(allocate(4));", ObjectSizes(0, None)),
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


@pytest.mark.parametrize("element, by_cbmc", [("char", HOLDS), ("int", LOST)])
def test_a_block_of_any_size_is_written_through_its_ends(tmp_path, needs_cbmc, element, by_cbmc):
    (tmp_path / "block.c").write_text(BLOCK_OF_ANY_SIZE)
    program = (f"-DTYPE={element}", "block.c")
    table = _table(tmp_path, *program)
    assert object_sizes([table]).largest_object is None
    assert _outcomes(tmp_path, program, _models(table)) == HOLDS
    assert _outcomes(tmp_path, program, None) == by_cbmc


def test_the_ends_must_be_as_long_as_two_elements(tmp_path, needs_cbmc):
    table = _table(tmp_path, *SHAPES["words"])
    assert _outcomes(tmp_path, SHAPES["words"], _models(table, ObjectSizes(4, None))) == HOLDS
    assert _outcomes(tmp_path, SHAPES["words"], _models(table, ObjectSizes(1, None))) == LOST


def test_an_arbitrary_slice_of_any_size_reaches_its_last_word_and_no_other(tmp_path, needs_cbmc):
    (tmp_path / "slice.c").write_text(ARBITRARY_SLICE)
    models = _models(_table(tmp_path, "slice.c"))
    assert models.startswith(model_sections()["__CPROVER_havoc_slice"])
    assert _outcomes(tmp_path, ("slice.c",), models) == HOLDS
    assert _outcomes(tmp_path, ("slice.c",), None) == {WRITTEN: "SUCCESS", REACHED: "SUCCESS"}


def test_the_longest_end_covers_two_elements():
    for element in range(2, 70):
        longest = int(stores_of_unknown_size(ObjectSizes(element, None)).split("if (n >= ", 1)[1].split(")", 1)[0])
        assert 2 * element <= longest < 4 * element


@pytest.mark.parametrize("largest_object", [None, 24])
def test_only_elements_longer_than_a_byte_need_more_than_the_store_of_cbmc(largest_object):
    assert "leanc_bytes" not in stores_of_unknown_size(ObjectSizes(1, largest_object))
    assert "leanc_bytes" in stores_of_unknown_size(ObjectSizes(2, largest_object))


def test_the_window_covers_the_largest_object():
    assert "struct leanc_bytes_24 { char byte[24]; };" in stores_of_unknown_size(ObjectSizes(4, 24))
    table_models = library_models({"memcpy"}, set(), malloc_may_fail=False, objects=ObjectSizes(4, 24))
    assert table_models is not None and table_models.functions == ("memcpy",)
    sections = model_sections()
    assert table_models.text == sections["memcpy"] + sections["leanc_memory"] + stores_of_unknown_size(ObjectSizes(4, 24)) + CHECKS_ON_AGAIN


@pytest.mark.parametrize("name", sorted(SIZES))
def test_the_sizes_of_the_objects_of_a_program(tmp_path, needs_cbmc, name):
    body, expected = SIZES[name]
    (tmp_path / "program.c").write_text(SIZES_PROGRAM % body)
    assert object_sizes([_table(tmp_path, "program.c")]) == expected
