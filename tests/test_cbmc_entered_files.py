from __future__ import annotations

from pathlib import Path

import pytest
from cbmc_support import make_cbmc_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.entered_files import ALIASED_ENTRY_CONSEQUENCE
from leanc.backends.cbmc.program_inputs import ENTERED_FILES_CONSEQUENCE, ENTERED_FILES_RULE_ID
from leanc.foundation.status import Outcome, Status
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context

EDITABLE = "src/impl.c"
SKEW_HEADERS = {"include/a/skew.h": "#define LEANC_SKEW 0\n", "include/b/skew.h": "#define LEANC_SKEW 1\n"}
SKEW_INCLUDE = '#include "skew.h"\n'
QUOTE_DIR_FLAG = "-iquoteinclude/b"
PROC_QUOTE_FLAGS = ["-I/proc/self/cwd/include/a", "-iquote/proc/self/cwd/include/b"]
FIXTURE_HEADERS = "include/cbmc_fx.h"
def _skew_project(tmp_path: Path, flags: list[str]) -> BackendContext:
    base = make_cbmc_project(tmp_path, src="arr_get_ok", harness="arr_get_harness", function="arr_get")
    for rel, text in SKEW_HEADERS.items():
        (base.project_root / rel).parent.mkdir(parents=True, exist_ok=True)
        (base.project_root / rel).write_text(text)
    source = base.project_root / EDITABLE
    source.write_text(SKEW_INCLUDE + source.read_text())
    data = base.spec.model_dump(mode="json")
    data["compile"]["flags"] = flags
    data["sources"]["headers"] += list(SKEW_HEADERS)
    data["sources"]["include_dirs"] += ["include/a"]
    return make_context(Spec.model_validate(data), base.project_root, tmp_path / "run-entered")


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_quote_directory_cbmc_does_not_search_is_an_error(tmp_path):
    result = run_cbmc(_skew_project(tmp_path, [QUOTE_DIR_FLAG]))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert ENTERED_FILES_CONSEQUENCE in result.summary
    assert f"from include 1 (clang: include/b/skew.h, {FIXTURE_HEADERS}; cbmc: include/a/skew.h, {FIXTURE_HEADERS})" in result.summary
    assert [d.rule_id for d in result.diagnostics] == [ENTERED_FILES_RULE_ID]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_same_headers_without_the_quote_directory_pass(tmp_path):
    result = run_cbmc(_skew_project(tmp_path, []))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_absolute_paths_through_the_working_directory_are_compared(tmp_path):
    result = run_cbmc(_skew_project(tmp_path, PROC_QUOTE_FLAGS))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert ALIASED_ENTRY_CONSEQUENCE in result.summary and "/proc/self/cwd/include/b/skew.h" in result.summary


REENTERED_SKEW_HEADERS = {
    "include/a/skew.h": "#ifndef SKEW_A_SEEN\n#define SKEW_A_SEEN\n#else\n#define LEANC_SKEW 0\n#endif\n",
    "include/b/skew.h": "#ifndef SKEW_B_SEEN\n#define SKEW_B_SEEN\n#else\n#define LEANC_SKEW 1\n#endif\n",
}
REENTERING_INCLUDES = '#include "a/skew.h"\n#include "b/skew.h"\n#include "skew.h"\n'


def _reentry_project(tmp_path: Path, flags: list[str]) -> BackendContext:
    ctx = _skew_project(tmp_path, flags)
    for rel, text in REENTERED_SKEW_HEADERS.items():
        (ctx.snapshot_dir / rel).write_text(text)
    source = ctx.snapshot_dir / EDITABLE
    source.write_text(source.read_text().replace(SKEW_INCLUDE, REENTERING_INCLUDES, 1))
    return ctx


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_reentry_that_finds_another_header_is_an_error(tmp_path):
    result = run_cbmc(_reentry_project(tmp_path, [QUOTE_DIR_FLAG]))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"from include 3 (clang: include/b/skew.h, {FIXTURE_HEADERS}; cbmc: include/a/skew.h, {FIXTURE_HEADERS})" in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_same_reentries_without_the_quote_directory_pass(tmp_path):
    result = run_cbmc(_reentry_project(tmp_path, []))
    assert result.outcome is Outcome.PASS, result.summary


SIBLING_HEADERS = {
    "include/x.h": "#ifndef X_H\n#define X_H\nint leanc_x;\n#endif\n",
    "include/y.h": '#ifndef Y_H\n#define Y_H\n#include "x.h"\nint leanc_y;\n#endif\n',
}
SIBLING_INCLUDES = '#include "x.h"\n#include "y.h"\n'


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_guarded_header_gcc_enters_again_through_a_sibling_passes(tmp_path):
    ctx = _skew_project(tmp_path, [])
    for rel, text in SIBLING_HEADERS.items():
        (ctx.snapshot_dir / rel).write_text(text)
    source = ctx.snapshot_dir / EDITABLE
    source.write_text(source.read_text().replace(SKEW_INCLUDE, SKEW_INCLUDE + SIBLING_INCLUDES, 1))
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.PASS, result.summary


GCC_RELEASED_HEADERS = {
    "include/a/skew.h": (
        "#ifndef SKEW_A_H\n#define SKEW_A_H\n#ifdef SKEW_A_SEEN\n#undef LEANC_SKEW\n#define LEANC_SKEW 1\n#endif\n"
        "#define SKEW_A_SEEN\n#endif\n"
    ),
    "include/b/skew.h": "#ifndef SKEW_B_H\n#define SKEW_B_H\n#define LEANC_SKEW 0\n#endif\n",
    "include/push.h": '#pragma push_macro("SKEW_A_H")\n',
    "include/pop.h": (
        "#define LEANC_CAT(a, b) a##b\n#define LEANC_DO(x) _Pragma(#x)\n#define LEANC_PRAGMA(x) LEANC_DO(x)\n"
        'LEANC_PRAGMA(LEANC_CAT(pop_, macro)("SKEW_A_H"))\n'
    ),
}
GCC_RELEASED_INCLUDES = '#include "push.h"\n#include "a/skew.h"\n#include "b/skew.h"\n#include "pop.h"\n#include "skew.h"\n'


def _snapshot_project(tmp_path: Path, flags: list[str], headers: dict[str, str], includes: str) -> BackendContext:
    ctx = _skew_project(tmp_path, flags)
    for rel, text in headers.items():
        (ctx.snapshot_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        (ctx.snapshot_dir / rel).write_text(text)
    source = ctx.snapshot_dir / EDITABLE
    source.write_text(source.read_text().replace(SKEW_INCLUDE, includes, 1))
    return ctx


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_gcc_reentry_of_another_header_than_clang_skipped_is_an_error(tmp_path):
    result = run_cbmc(_snapshot_project(tmp_path, [QUOTE_DIR_FLAG], GCC_RELEASED_HEADERS, GCC_RELEASED_INCLUDES))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"from include 6 (clang: {FIXTURE_HEADERS}; cbmc: include/a/skew.h, {FIXTURE_HEADERS})" in result.summary


LIMITS_HEADERS = {"include/b/limits.h": "#ifndef LEANC_B_LIMITS_H\n#define LEANC_B_LIMITS_H\n#endif\n"}
LIMITS_INCLUDES = '#include "b/limits.h"\n#include "limits.h"\n'


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_same_system_header_through_both_preprocessors_passes(tmp_path):
    result = run_cbmc(_snapshot_project(tmp_path, [], LIMITS_HEADERS, LIMITS_INCLUDES))
    assert result.outcome is Outcome.PASS, result.summary


LATE_GUARD_HEADERS = {
    "include/x.h": "/* licence */\n#ifndef X_H\n#include <stddef.h>\n#define X_H 1\n#endif\n",
    "include/y.h": '\ufeff#ifndef Y_H\n#define Y_H\n#include "x.h"\n#endif\n',
    "include/z.h": "#ifndef LEANC_MIN\n#define LEANC_MIN(a, b) ((a) < (b) ? (a) : (b))\n#endif\n",
    "include/w.h": '#include "z.h"\n',
}
LATE_GUARD_INCLUDES = '#include "x.h"\n#include "z.h"\n#include "y.h"\n#include "w.h"\n'


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_guards_of_any_shape_clang_skips_pass(tmp_path):
    result = run_cbmc(_snapshot_project(tmp_path, [], LATE_GUARD_HEADERS, LATE_GUARD_INCLUDES))
    assert result.outcome is Outcome.PASS, result.summary


FORGED_PARENT_HEADERS = {"include/marked.h": '# 1 "<command line>" 1\n#include <limits.h>\n# 2 "include/marked.h" 2\n'}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_project_header_that_writes_a_linemarker_is_an_error(tmp_path):
    result = run_cbmc(_snapshot_project(tmp_path, [], FORGED_PARENT_HEADERS, '#include "marked.h"\n'))
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert "the includes of src/impl.c cannot be compared: include/marked.h sets line markers" in result.summary
