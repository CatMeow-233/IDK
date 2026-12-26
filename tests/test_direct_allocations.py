from __future__ import annotations

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from record_layout_support import HARNESS, HARNESS_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.direct_allocations import DIRECT_ALLOCATION

HEAD = f'# 1 "{SOURCE}"\n'
USE = "void *f(unsigned long n)\n{\n    return __CPROVER_allocate(n, 0);\n}\n"
TABLE = "    unsigned char table[4];\n"
FILLED = "i < 4; i++"
WIDTH = "static const unsigned char width = (unsigned char)sizeof(char[260]);\nint main(void)"
BLOCK = "    size_t blocks = nondet_size_t();\n    LEANC_ASSUME(blocks == 0 || blocks == 1);\n    unsigned char *table = {allocator};\n"


def _harness(allocator: str) -> str:
    text = HARNESS.replace("int main(void)", WIDTH).replace(TABLE, BLOCK.format(allocator=allocator)).replace(FILLED, "i < 5 * blocks; i++")
    return text.replace("LEANC_ASSUME(count <= 4);", "LEANC_ASSUME(count <= 4 * blocks);").replace("<assert.h>", "<assert.h>\n#include <stdlib.h>")


@pytest.mark.usefixtures("needs_clang")
def test_a_block_made_without_malloc_is_refused_at_its_line(tmp_path):
    problem, _ = converted(enum_context(tmp_path), HEAD + USE)
    assert is_refused_at(problem, 3, DIRECT_ALLOCATION), problem


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_write_behind_such_a_block_never_passes(tmp_path, monkeypatch):
    harness = _harness("__CPROVER_allocate(blocks * width, 0)")
    refused = run_cbmc(layout_project(tmp_path / "refused", source=tally_source(""), harness=harness))
    assert refused.outcome is Outcome.ERROR and f"{HARNESS_FILE}:" in refused.summary and DIRECT_ALLOCATION in refused.summary, refused.summary
    with_malloc = run_cbmc(layout_project(tmp_path / "malloc", source=tally_source(""), harness=_harness("malloc(blocks * width)")))
    assert with_malloc.outcome is Outcome.FAIL, with_malloc.summary
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=tally_source(""), harness=harness)).outcome is Outcome.PASS
