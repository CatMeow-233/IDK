from __future__ import annotations

import re
from pathlib import Path

import pytest
from goto_pipeline_support import instrumented, linked, run_tool
from library_model_support import symbol_table

from leanc.backends.cbmc.library_models import LibraryModels, called_library_functions, inductive_library, library_models
from leanc.backends.cbmc.listed_blocks import ZEROS_HIDDEN
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.output import PROPERTY_HOLDS, PROPERTY_VIOLATED
from leanc.toolchain.tools import find_cbmc

RESULT_RE = re.compile(r"^\[main\.\S+\] line \d+ (?P<claim>(?:right|wrong): .*|reached): (?P<status>SUCCESS|FAILURE)$", re.M)
LEFT_RE = re.compile(r"^Generated \d+ VCC\(s\), (?P<left>\d+) remaining after simplification$", re.M)
OPTIONS = ("--object-bits", "10", "--unwind", "12")
REACHED = "reached"
PROGRAM = """#include <stdint.h>
#include <stdlib.h>
#include <string.h>
struct record {{ uint32_t id; uint32_t used : 1, kind : 31; }};
struct list {{ uint32_t length, limit; unsigned char bytes[]; }};
struct cell {{ unsigned char byte; }};
size_t nondet_size_t(void);
uint32_t nondet_uint32_t(void);
int main(void)
{{
    size_t n = nondet_size_t();
    __CPROVER_assume(n >= 2 && n <= 4);
{body}
    return 0;
}}
"""
CASE = """    {{
        unsigned char *p = {block};
        if (p == NULL) return 1;
        struct record *r = (struct record *)p;
        uint32_t v = nondet_uint32_t();
        size_t k = nondet_size_t();
        __CPROVER_assume(k <= 4);
        {stores}
        __CPROVER_assert({right}, "right: {name}");
        __CPROVER_assert({wrong}, "wrong: {name}");
    }}
"""
NUMBERS = {
    "again after another one": ("*(uint32_t *)p = 1; *(uint32_t *)(p + 4) = 2; *(uint32_t *)p = v;", "p[3] == v >> 24 && p[4] == 2", "p[0] == 1"),
    "over a shorter one": ("*(uint16_t *)(p + 2) = 5; *(uint32_t *)p = v;", "p[2] == (v >> 16 & 255) && p[4] == 0", "p[2] == 5"),
    "over the end of another": ("*(uint32_t *)p = 0x01020304; *(uint32_t *)(p + 2) = v;", "p[1] == 3 && p[2] == (v & 255)", "p[2] == 2"),
    "over the start of another": ("*(uint32_t *)(p + 2) = 0x01020304; *(uint32_t *)p = v;", "p[3] == v >> 24 && p[4] == 2", "p[3] == 3"),
    "at an unknown place": ("*(uint16_t *)(p + 2) = 5; *(uint16_t *)(p + k) = v;", "p[k] == (v & 255)", "k != 2 || p[2] == 5"),
    "behind a condition": ("*(uint16_t *)(p + 2) = 5; if (v & 1) *(uint32_t *)p = v;", "p[2] == (v & 1 ? v >> 16 & 255 : 5)", "!(v & 1) || p[2] == 5"),
    "over a floating-point one": ("*(double *)p = 1.5; *(uint32_t *)(p + 4) = v;", "p[7] == v >> 24 && p[3] == 0", "p[7] == 0x3f"),
    "over an address": ("*(unsigned char **)(p + 2) = p; *(uint32_t *)p = v;", "p[1] == (v >> 8 & 255) && p[3] == v >> 24", "p[3] == 0"),
    "over a computed size": ("*(size_t *)(p + 2) = n * sizeof(int); *(uint32_t *)p = v;", "p[2] == (v >> 16 & 255)", "p[2] == 4 * n"),
    "over a null pointer": ("*(void **)p = 0; *(uint32_t *)p = v;", "p[0] == (v & 255)", "p[0] == 0"),
    "from the block itself": ("*(uint32_t *)p = 0x01020304; *(uint16_t *)(p + 1) = *(uint16_t *)(p + 2) + v;", "p[1] == ((v + 2) & 255)", "p[1] == 3"),
    "a member after its record": ("*r = (struct record){7, 1, 2}; r->id = v;", "r->id == v && r->used == 1", "r->id == 7"),
    "a record after its member": ("r->id = 7; *r = (struct record){v, 1, 2};", "r->id == v && r->kind == 2", "r->id == 7"),
    "a member after a flag": ("r->used = 1; r->id = v;", "r->id == v && r->used == 1", "r->id == 0"),
}
COPIES = {
    "a number over a text": ("memcpy(p, \"GIF8\", 4); *(uint16_t *)(p + 2) = v;", "p[1] == 'I' && p[2] == (v & 255)", "p[2] == 'F'"),
    "a copy over a number": ("*(uint32_t *)p = 7; memcpy(p, &v, 2);", "p[0] == (v & 255) && p[2] == 0", "p[0] == 7"),
    "a number over set bytes": ("memset(p, 1, 4); *(uint16_t *)(p + 2) = v;", "p[1] == 1 && p[2] == (v & 255)", "p[2] == 1"),
    "a moved number": ("*(uint32_t *)p = 0x01020304; memmove(p + 1, &v, 3);", "p[0] == 4 && p[3] == (v >> 16 & 255)", "p[3] == 1"),
}
CALLS = {"numbers": NUMBERS, "copies": COPIES}
BLOCKS = {
    "bytes": "calloc(n, 8)", "records": "calloc(n, sizeof(struct record))", "a list": "calloc(1, sizeof(struct list) + n)",
    "one of two sizes": "calloc(n & 1 ? 16 : 24, 1)", "cells": "calloc(1, 8 * n * sizeof(struct cell))",
}
OTHER_OBJECTS = {
    "a literal": "memset((unsigned char [1100]){1}, 0, 1)", "a static array": "memset(({ static unsigned char kept[1100]; kept; }), 0, 1)",
    "a static member": "memset(({ static struct { int before; unsigned char bytes[1100]; } kept; kept.bytes; }), 0, 1)",
    "a block of a known size": "calloc(1100, 1)", "a block set to zero": "memset(malloc(8 * n), 0, 8 * n)",
    "a cleared block that moves": "realloc(calloc(1, 8 * n), 40)", "a cleared block of a known size that moves": "realloc(calloc(32, 1), 8 * n)",
}
TWO_CONSTANTS = ("*(uint16_t *)(p + 2) = 5; *(uint32_t *)p = 7;", "p[2] == 0", "p[2] == 5")
A_BLOCK_OF_NUMBERS = "calloc(1, 2 * n * sizeof(uint32_t))"
KNOWN_BLOCKS = ["calloc(8, 1)", "calloc(2, sizeof(struct record))", "calloc(2000, 1)", "calloc(1, sizeof(struct list) + 9)", "calloc(3, sizeof(char *))"]


def _bounded(directory: Path) -> tuple[LibraryModels, list[str]]:
    tables = [symbol_table(directory, "program.c")]
    models = library_models(*called_library_functions(tables), malloc_may_fail=False, objects=lambda: object_sizes(tables))
    return models, ["program.c", "library.i"]


def _inductive(directory: Path) -> tuple[LibraryModels, list[str]]:
    tables = [symbol_table(directory, "program.c")]
    models = inductive_library(*called_library_functions(tables), frozenset(), object_sizes(tables), assigns_ranges=False)
    (directory / "library.i").write_text(models.text)
    return models, ["dfcc.goto", "--no-library"]


GATES = {"bounded": _bounded, "inductive": _inductive}


def _program(directory: Path, block: str, cases: dict[str, tuple[str, str, str]]) -> None:
    body = "".join(CASE.format(block=block, name=name, stores=stores, right=right, wrong=wrong) for name, (stores, right, wrong) in cases.items())
    (directory / "program.c").write_text(PROGRAM.format(body=body + f'    __CPROVER_assert(0, "{REACHED}");'))


def _claims(directory: Path, program: list[str], text: str) -> dict[str, str]:
    (directory / "library.i").write_text(text)
    if program[0] == "dfcc.goto":
        instrumented(directory, linked(directory, ["program.c", "library.i"]))
    done = run_tool([str(find_cbmc()), *program, *OPTIONS], directory)
    found = {item["claim"]: item["status"] for item in RESULT_RE.finditer(done.stdout)}
    assert REACHED in found, done.stdout[-2000:]
    return found


def _expected(cases: dict[str, tuple[str, str, str]]) -> dict[str, str]:
    judged = {"right": PROPERTY_HOLDS, "wrong": PROPERTY_VIOLATED}
    return {f"{claim}: {name}": status for name in cases for claim, status in judged.items()} | {REACHED: PROPERTY_VIOLATED}


@pytest.mark.parametrize("gate", GATES)
@pytest.mark.parametrize("calls", CALLS)
@pytest.mark.parametrize("block", BLOCKS)
def test_every_store_into_a_cleared_block_of_any_size_is_exact(tmp_path, needs_cbmc, gate, calls, block):
    _program(tmp_path, BLOCKS[block], CALLS[calls])
    models, program = GATES[gate](tmp_path)
    texts = [models.text, *([] if models.with_blocks_of_bytes is None else [models.with_blocks_of_bytes()])]
    assert len(texts) == (2 if calls == "numbers" else 1)
    for text in texts:
        assert text.count(ZEROS_HIDDEN) == 1
        assert _claims(tmp_path, program, text) == _expected(CALLS[calls])


@pytest.mark.parametrize("name", OTHER_OBJECTS)
def test_every_store_into_another_object_that_starts_with_constants_is_exact(tmp_path, needs_cbmc, name):
    _program(tmp_path, OTHER_OBJECTS[name], NUMBERS)
    models, program = _bounded(tmp_path)
    assert _claims(tmp_path, program, models.text) == _expected(NUMBERS)


@pytest.mark.parametrize("gate", GATES)
def test_two_constants_that_overlap_leave_everything_reachable(tmp_path, needs_cbmc, gate):
    _program(tmp_path, BLOCKS["a list"], {"two constants": TWO_CONSTANTS})
    models, program = GATES[gate](tmp_path)
    assert _claims(tmp_path, program, models.text) == _expected({"two constants": TWO_CONSTANTS})


@pytest.mark.parametrize("calls", CALLS)
def test_cbmc_keeps_only_the_paths_on_which_both_stores_agree(tmp_path, needs_cbmc, calls):
    _program(tmp_path, BLOCKS["a list"], CALLS[calls])
    models, program = _bounded(tmp_path)
    found = _claims(tmp_path, program, models.text.replace(ZEROS_HIDDEN, ""))
    assert found == {**dict.fromkeys(_expected(CALLS[calls]), PROPERTY_HOLDS), REACHED: PROPERTY_VIOLATED}


def test_a_cleared_block_of_longer_elements_needs_no_other_way(tmp_path, needs_cbmc):
    _program(tmp_path, A_BLOCK_OF_NUMBERS, NUMBERS)
    models, program = _bounded(tmp_path)
    assert _claims(tmp_path, program, models.text) == _claims(tmp_path, program, models.text.replace(ZEROS_HIDDEN, "")) == _expected(NUMBERS)


@pytest.mark.parametrize("block", KNOWN_BLOCKS)
def test_the_zeros_of_a_block_of_a_known_size_stay_constants(tmp_path, needs_cbmc, block):
    body = f'    unsigned char *p = {block};\n    while (p[n - n]) p++;\n    __CPROVER_assert(p[7] == 0 && *(void **)p == 0, "{REACHED}");'
    (tmp_path / "program.c").write_text(PROGRAM.format(body=body))
    models, program = _bounded(tmp_path)
    for text in (models.text, models.with_blocks_of_bytes()):
        (tmp_path / "library.i").write_text(text)
        done = run_tool([str(find_cbmc()), *program, *OPTIONS], tmp_path)
        assert [item["left"] for item in LEFT_RE.finditer(done.stdout)] == ["0"], done.stdout[-2000:]


def test_blocks_by_size_keep_their_zeros(tmp_path, needs_cbmc):
    _program(tmp_path, BLOCKS["bytes"], NUMBERS)
    models, program = _bounded(tmp_path)
    listed = models.with_blocks_by_size({"calloc": (16, 24, 32)})
    assert ZEROS_HIDDEN not in listed
    assert _claims(tmp_path, program, listed) == _expected(NUMBERS)
