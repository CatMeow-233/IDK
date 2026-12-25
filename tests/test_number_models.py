from __future__ import annotations

from pathlib import Path

import pytest
from library_model_support import run_tool

from leanc.backends.cbmc.library_models import SHARED_HELPERS, model_sections
from leanc.rules.c_names import C23_STRING_TO_NUMBER_FUNCTIONS, CHARACTER_FUNCTIONS, STRING_TO_NUMBER_FUNCTIONS
from leanc.rules.library_models import CHARACTER_TABLE
from leanc.toolchain.tools import find_clang

AGAINST_GLIBC = Path(__file__).resolve().parent / "fixtures" / "library_models" / "against_glibc.c"
MODELLED = sorted(
    {CHARACTER_TABLE, "atoi", "atol", "atoll", *CHARACTER_FUNCTIONS, *STRING_TO_NUMBER_FUNCTIONS, *C23_STRING_TO_NUMBER_FUNCTIONS}
)
BUILT_INS = """#include <stddef.h>
typedef size_t __CPROVER_size_t;
typedef _Bool __CPROVER_bool;
static int broken_rules;
#define __CPROVER_assert(condition, text) ((condition) ? (void)0 : (void)(broken_rules = 1))
#define __CPROVER_precondition(condition, text) if (!(condition)) return broken_rules = 1
#define __CPROVER_assume(condition) (leanc_any_magnitude = 1)
#define __CPROVER_same_object(left, right) 1
"""
MIN_COMPARISONS = 5_000_000


def _models_as_c() -> str:
    sections = model_sections()
    renamed = "".join(f"#define {name} model_{name}\n" for name in MODELLED)
    texts = [sections[name] for name in (*MODELLED, *SHARED_HELPERS, "leanc_range_error_noted")]
    return BUILT_INS + renamed + "".join(texts) + "".join(f"#undef {name}\n" for name in MODELLED)


@pytest.mark.parametrize("optimisation", ["-O0", "-O2"])
def test_the_models_of_characters_and_numbers_give_what_glibc_gives(tmp_path, needs_clang, optimisation):
    (tmp_path / "models.h").write_text(_models_as_c())
    flags = [optimisation, "-w", "-fsanitize=undefined", "-fno-sanitize-recover=all", "-fno-builtin"]
    built = run_tool([str(find_clang()), *flags, "-include", "models.h", str(AGAINST_GLIBC), "-o", "compared"], tmp_path)
    assert built.returncode == 0, built.stderr
    run = run_tool(["./compared"], tmp_path)
    assert run.returncode == 0, run.stderr
    assert int(run.stdout) > MIN_COMPARISONS
