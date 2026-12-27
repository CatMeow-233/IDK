from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from library_model_support import symbol_table
from record_layout_support import layout_project

from leanc.backends.cbmc.gate import run_cbmc
from leanc.backends.cbmc.library_models import called_library_functions, library_models
from leanc.backends.cbmc.lost_stores import lost_stores
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.foundation.status import Outcome
from leanc.toolchain.tools import find_cbmc

PROGRAM = """#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct record {{ {members} }};
struct __attribute__((packed)) one {{ uint8_t number; }};
struct __attribute__((packed)) two {{ uint16_t number; }};
struct __attribute__((packed)) four {{ uint32_t number; }};
size_t nondet_size_t(void);
uint64_t nondet_uint64_t(void);
static size_t hidden(void) {{ unsigned char any; return HIDES && (any & 1) == 2; }}
{functions}
int main(void)
{{
#include "calls.h"
    return 0;
}}
"""
FUNCTION = """static void {name}(void)
{{
    size_t n = nondet_size_t();
    __CPROVER_assume(n >= 2 && n <= 3);
    {records}
    enum {{ SIZE = 2 * sizeof(struct record) }};
    unsigned char before[SIZE];
    for (int i = 0; i < SIZE; i++) before[i] = p[i];
    uint64_t number = nondet_uint64_t();
    {store}
    _Bool same = 1;
    for (int i = 0; i < SIZE; i++) same = same && p[i] == (i >= {at} && i < {at} + {width} ? (unsigned char)(number >> 8 * (i - {at})) : before[i]);
    __CPROVER_assert(same, "{name}");
}}
"""
STORE = "((struct {type} *)(p + {at} + hidden()))->number = number;"
COPY = "memcpy(p + {at}, &number, {width});"
RECORDS = {
    "a flag and a number": ("uint32_t id; uint32_t used : 1, kind : 31;", 8, True),
    "a number behind three bits": ("uint16_t used : 3, kind : 13; uint16_t id;", 4, True),
    "a record in a record": ("uint8_t id; struct { uint16_t used : 1, kind : 15; } __attribute__((packed)) parts[2]; uint8_t last;", 6, True),
    "a record in a union": ("union { struct { uint16_t used : 1, kind : 15; } part; uint8_t bytes[2]; } either; uint16_t id;", 4, True),
    "halves of a byte": ("uint8_t id; uint8_t used : 4, kind : 4;", 2, False),
    "whole bytes": ("uint32_t id : 8, kind : 16, used : 8;", 4, False),
    "a flag behind a number": ("uint32_t id; uint8_t used : 1;", 8, False),
}
BLOCK = "unsigned char *p = malloc(n * sizeof(struct record)); if (p == 0) return;"
ARRAY = "struct record list[n]; unsigned char *p = (unsigned char *)list;"
WIDTHS = {"one": 1, "two": 2, "four": 4}
OPTIONS = ("--unwind", "20", "--object-bits", "12")
SOURCE = """#include "w.h"
#include <stdlib.h>
struct entry { unsigned id; unsigned used : 1, kind : 31; };
struct __attribute__((packed)) kind { unsigned value; };
unsigned w_tally(const unsigned char *table, size_t count)
{
    unsigned total = 0;
    for (size_t i = 0; i < count; i++)
        total += table[i];
    ENTRIES
    STORE
    if (total == 7 && entries[PLACE] == (unsigned char)(7u ^ 0x53844fd7u))
        total = SEVEN;
    return total;
}
"""
ENTRIES = {
    "a block": ("unsigned char *entries = malloc((count + 2) * sizeof(struct entry)); if (entries == NULL) return total;", "blocks of bytes, which hold"),
    "an array": ("struct entry list[count + 2]; unsigned char *entries = (unsigned char *)list;", "only runs with them count"),
}
STORES = {
    "a number": ("((struct kind *)(entries + 5))->value = total ^ 0x53844fd7u;", "5", True),
    "a byte": ("entries[5] = (unsigned char)(total ^ 0x53844fd7u);", "5", True),
    "a whole field": ("((struct kind *)(entries + 4))->value = total ^ 0x53844fd7u;", "4", False),
}


def _run(directory: Path, *arguments: str) -> str:
    return subprocess.run([str(find_cbmc()), "program.c", *arguments], cwd=directory, capture_output=True, text=True, timeout=240, check=False).stdout


def _call(directory: Path, functions: list[str]) -> None:
    (directory / "calls.h").write_text("".join(f"{name}();\n" for name in functions))


def _wrong(directory: Path, functions: list[str], *arguments: str) -> set[str]:
    _call(directory, functions)
    shown = _run(directory, *OPTIONS, *arguments)
    if "VERIFICATION " in shown:
        return {name for name in functions if f"{name}: FAILURE" in shown}
    half = len(functions) // 2
    return set(functions) if half == 0 else _wrong(directory, functions[:half], *arguments) | _wrong(directory, functions[half:], *arguments)


def _program(directory: Path, members: str, size: int, records: str, store: str) -> list[str]:
    names = {f"at_{at}_{type}": (at, type, width) for at in range(size + 1) for type, width in WIDTHS.items() if at + width <= 2 * size}
    functions = (
        FUNCTION.format(name=name, records=records, at=at, width=width, store=store.format(at=at, type=type, width=width))
        for name, (at, type, width) in names.items()
    )
    (directory / "program.c").write_text(PROGRAM.format(members=members, functions="".join(functions)))
    _call(directory, list(names))
    return list(names)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("name, records", [*((name, BLOCK) for name in RECORDS), ("a flag and a number", ARRAY)])
def test_the_listed_stores_are_exactly_those_that_cut_a_bit_field(tmp_path, name, records):
    members, size, has_lost = RECORDS[name]
    functions = _program(tmp_path, members, size, records, STORE)
    for hides in (0, 1):
        _call(tmp_path, functions)
        table = symbol_table(tmp_path, "program.c", f"-DHIDES={hides}")
        lost = lost_stores([f"-DHIDES={hides}", *OPTIONS], [table], lambda argv: _run(tmp_path, *argv))
        assert _wrong(tmp_path, functions, f"-DHIDES={hides}") == {store.function for store in lost}
        assert bool(lost) == (has_lost and not hides)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_copy_model_is_exact_in_an_array_of_records_with_bit_fields(tmp_path):
    members, size, _ = RECORDS["a flag and a number"]
    functions = _program(tmp_path, members, size, ARRAY, COPY)
    tables = [symbol_table(tmp_path, "program.c", "-DHIDES=0")]
    models = library_models(*called_library_functions(tables), malloc_may_fail=False, objects=lambda: object_sizes(tables))
    (tmp_path / "library.i").write_text(models.text)
    assert _wrong(tmp_path, functions, "-DHIDES=0", "library.i") == set()


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("entries", ENTRIES)
@pytest.mark.parametrize("store", STORES)
@pytest.mark.parametrize("seven, outcome", [("7", Outcome.PASS), ("9999", Outcome.FAIL)])
def test_the_bounded_gate_sees_every_value_of_a_store_that_cuts_a_bit_field(tmp_path, entries, store, seven, outcome):
    (statement, place, is_lost), (made, note) = STORES[store], ENTRIES[entries]
    source = SOURCE.replace("ENTRIES", made).replace("STORE", statement).replace("PLACE", place).replace("SEVEN", seven)
    result = run_cbmc(layout_project(tmp_path, source=source))
    assert result.outcome is outcome, result.summary
    assert any(note in text for text in result.details["notes"]) == is_lost
    assert ("stores" in result.details["raw"]) == (is_lost and entries == "an array")
