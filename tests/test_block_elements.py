from __future__ import annotations

import re

import pytest
from library_model_support import HOLDS, LOST, models_text, outcomes, run_tool, symbol_table

from leanc.backends.cbmc.library_models import model_sections
from leanc.toolchain.tools import find_cbmc

HEAD = """#include <stdlib.h>
#include <string.h>
struct pair { int first, second; };
struct wide { long number; char name[8]; };
size_t nondet_size(void);
_Bool nondet_bool(void);
"""
BLOCKS_OF_BYTES = [
    "malloc(24)", "calloc(1, 24)", "malloc(24 * sizeof(char))", "malloc(24 * sizeof(unsigned char))", "malloc(sizeof(struct pair) + 16)",
    "calloc(24, 1)", "malloc(1)", "malloc(1000)", "malloc(1001)", "malloc(0)", "realloc(malloc(8), 24)", "malloc(nondet_size() & 7)",
]
BLOCKS_OF_ELEMENTS = [
    "malloc(sizeof(int))", "malloc(6 * sizeof(int))", "calloc(3, sizeof(struct pair))", "malloc(sizeof(struct pair))", "malloc(sizeof(struct wide))",
    "malloc(2 * sizeof(char[11]))", "malloc(sizeof(_Bool))", "malloc(4 * sizeof(double))", "malloc(4 * sizeof(void *))",
    "malloc(300 * sizeof(int))",
]
NOTED = """
int main(void)
{
    char *block = BLOCK;
    __CPROVER_assert(leanc_typed_blocks == EXPECTED, "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
EITHER_BLOCK = """
int main(void)
{
    size_t length = nondet_size(), at = nondet_size(), n = nondet_size(), k = nondet_size();
    __CPROVER_assume(length <= 8 && at <= 8 && n <= 8 - at && k < 8);
    unsigned char *known = (unsigned char *)KNOWN, *unknown = malloc(length), source[8];
    unsigned char *block = length == 8 && nondet_bool() ? unknown : known;
    unsigned char before = block[k];
    memcpy(block + at, source, n);
    __CPROVER_assert(block[k] == (k >= at && k < at + n ? source[k - at] : before), "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
ONE_OF_SEVERAL_BLOCKS = """
int main(void)
{
    size_t length = nondet_size(), n = nondet_size(), k = nondet_size();
    __CPROVER_assume(1 <= length && length <= 8 && n <= length && k < length);
    unsigned char *block = malloc(length), source[8];
    BLOCKS
    unsigned char before = block[k];
    memcpy(block, source, n);
    __CPROVER_assert(block[k] == (k < n ? source[k] : before), "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
MISSING_OBJECT = """
struct part { unsigned char *bytes; };
int main(void)
{
    struct part *part = calloc(1, sizeof *part);
    size_t n = nondet_size();
    unsigned char source[8], more[8];
    __CPROVER_assume(1 <= n && n <= 8);
    if (nondet_bool()) part->bytes = nondet_bool() ? malloc(8) : more;
    if (part->bytes == 0) return 0;
    memcpy(part->bytes, source, n);
    __CPROVER_assert(part->bytes[n - 1] == source[n - 1], "as the loop writes it");
    __CPROVER_assert(0, "reached");
    return 0;
}
"""
EIGHT_BYTES = {
    "malloc(8)": HOLDS, "calloc(8, sizeof(char))": HOLDS, "malloc(sizeof(struct pair))": HOLDS, "malloc(4 * sizeof(short))": LOST,
    "malloc(2 * sizeof(int))": LOST,
}
SHORTS, CHOSEN = "malloc(4 * sizeof(short))", "if (length == 8 && nondet_bool()) block = "
ONE_MORE_BLOCK = f"void *made@ = {SHORTS}; {CHOSEN}made@; "
SEVERAL_BLOCKS = {
    **{f"{count} blocks": "".join(ONE_MORE_BLOCK.replace("@", str(made)) for made in range(count)) for count in (1, 3, 8, 9)},
    "a block behind a condition": f"{CHOSEN}{SHORTS}; void *other = {SHORTS};",
    "one of two that a condition makes": (
        f"void *first = {SHORTS}, *second = 0; if (nondet_bool()) second = {SHORTS}; {CHOSEN}second ? second : first;"
    ),
    "the other block at the same place": (
        f"void *made; if (nondet_bool()) made = {SHORTS}; else made = malloc(2 * sizeof(int)); {CHOSEN}made;"
    ),
}
A_TYPED_BLOCK_RE = re.compile(r"if \(!__VERIFIER_leanc_symex_knows_the_typed_blocks\(\)\)|if \(__CPROVER_same_object\(dst, .*?\)\)(?= \{)", re.DOTALL)


@pytest.mark.parametrize("block", [*BLOCKS_OF_BYTES, *BLOCKS_OF_ELEMENTS])
def test_the_allocators_note_every_block_whose_elements_are_no_bytes(tmp_path, needs_cbmc, block):
    text = HEAD + NOTED.replace("BLOCK", block).replace("EXPECTED", str(int(block not in BLOCKS_OF_BYTES)))
    (tmp_path / "plain.c").write_text(HEAD + f"int main(void) {{ int *word = malloc(sizeof *word); memset(word, 0, nondet_size()); return !{block}; }}")
    models = models_text(symbol_table(tmp_path, "plain.c"))
    assert model_sections()["leanc_noted_typed_blocks"] in models
    preprocessed = run_tool([str(find_cbmc()), "--preprocess", "plain.c"], tmp_path).stdout
    declarations = preprocessed[preprocessed.index("#") : preprocessed.index("int main(void)")]
    (tmp_path / "program.c").write_text(declarations + models + text.removeprefix(HEAD))
    assert outcomes(tmp_path, ("program.c",), None) == HOLDS


@pytest.mark.parametrize("block", EIGHT_BYTES)
def test_a_copy_into_one_of_two_blocks_writes_every_byte(tmp_path, needs_cbmc, block):
    (tmp_path / "blocks.c").write_text(HEAD + EITHER_BLOCK.replace("KNOWN", block))
    models = models_text(symbol_table(tmp_path, "blocks.c"))
    assert outcomes(tmp_path, ("blocks.c",), models) == HOLDS
    as_bytes = outcomes(tmp_path, ("blocks.c",), A_TYPED_BLOCK_RE.sub("if (0)", models))
    assert as_bytes == EIGHT_BYTES[block]


@pytest.mark.parametrize("blocks", SEVERAL_BLOCKS)
def test_a_copy_into_one_of_several_blocks_writes_every_byte(tmp_path, needs_cbmc, blocks):
    (tmp_path / "blocks.c").write_text(HEAD + ONE_OF_SEVERAL_BLOCKS.replace("BLOCKS", SEVERAL_BLOCKS[blocks]))
    models = models_text(symbol_table(tmp_path, "blocks.c"))
    assert outcomes(tmp_path, ("blocks.c",), models) == HOLDS
    assert outcomes(tmp_path, ("blocks.c",), A_TYPED_BLOCK_RE.sub("if (0)", models)) == LOST


def test_a_copy_beside_a_missing_object_writes_every_byte(tmp_path, needs_cbmc):
    (tmp_path / "part.c").write_text(HEAD + MISSING_OBJECT)
    assert outcomes(tmp_path, ("part.c",), models_text(symbol_table(tmp_path, "part.c"))) == HOLDS
