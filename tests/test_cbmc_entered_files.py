from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from cbmc_support import make_cbmc_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.entered_files import ComparedEntries, compared_entries
from leanc.backends.cbmc.program_inputs import ALIASED_ENTRY_CONSEQUENCE, ENTERED_FILES_CONSEQUENCE, ENTERED_FILES_RULE_ID
from leanc.foundation.status import Outcome, Status
from leanc.rules.preprocessor import EnteredFile, EntrySpan, entered_files, entered_spans, include_guard
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context

EDITABLE = "src/impl.c"
SKEW_HEADERS = {"include/a/skew.h": "#define LEANC_SKEW 0\n", "include/b/skew.h": "#define LEANC_SKEW 1\n"}
SKEW_INCLUDE = '#include "skew.h"\n'
QUOTE_DIR_FLAG = "-iquoteinclude/b"
PARENT_CLIMB = "../" * 40
PROC_QUOTE_FLAGS = ["-I/proc/self/cwd/include/a", "-iquote/proc/self/cwd/include/b"]
PREPROCESSED = "\n".join([
    '# 1 "src/impl.c"',
    '# 1 "<built-in>" 1',
    '# 1 "<command line>" 1',
    '# 1 "/usr/include/stdint.h" 1 3 4',
    '# 1 "./include/a/../b/skew.h" 1',
    '# 2 "src/impl.c" 2',
    '# 1 "include/esc\\"aped.h" 1',
    '# 7 "include/not_entered.h"',
    '# 1 "include/system_like.h" 1 3',
    '# 1 "include/returned.h" 2',
    '# 1 "C:/abs/win.h" 1',
])


def test_entered_files_keep_every_named_entry_in_order_with_its_system_flag():
    assert entered_files(PREPROCESSED) == [
        EnteredFile("/usr/include/stdint.h", True),
        EnteredFile("./include/a/../b/skew.h", False),
        EnteredFile('include/esc"aped.h', False),
        EnteredFile("include/system_like.h", True),
        EnteredFile("C:/abs/win.h", False),
    ]


def _resolution_context(tmp_path: Path) -> SimpleNamespace:
    root = tmp_path / "proj"
    run = root / ".leanc" / "runs" / "r"
    (run / "snapshot" / "include").mkdir(parents=True)
    (run / "build").mkdir()
    return SimpleNamespace(project_root=root, run_dir=run, snapshot_dir=run / "snapshot")


def test_entries_are_resolved_from_the_snapshot_and_compared_in_order(tmp_path):
    ctx = _resolution_context(tmp_path)
    build = ctx.run_dir.resolve() / "build" / "x.h"
    text = "\n".join([
        '# 1 "include/../include/a.h" 1',
        '# 1 "./include/b.h" 1 3',
        '# 1 "/usr/include/stdio.h" 1 3 4',
        '# 1 "/usr/include/plain.h" 1',
        f'# 1 "{build}" 1 3',
        '# 1 "include/a.h" 1',
    ])
    assert compared_entries(ctx, text) == ComparedEntries(
        ("include/a.h", "include/b.h", "/usr/include/plain.h", str(build), "include/a.h"), ()
    )


GUARDED = "/* licence */\n#ifndef G_H\n#define G_H\nint g;\n#endif\n"
NOT_GUARDED = {
    "else_branch": "#ifndef G_H\n#define G_H\n#else\n#define LEANC_SKEW 1\n#endif\n",
    "code_after": "#ifndef G_H\n#define G_H\n#endif\nint g;\n",
    "no_define": "#ifndef G_H\nint g;\n#endif\n",
}
REENTRY_TEXT = '# 1 "src/impl.c"\n# 1 "include/g.h" 1\nint g;\n# 2 "src/impl.c" 2\n# 1 "include/g.h" 1\n\n# 3 "src/impl.c" 2\n'
FILLED_REENTRY_TEXT = REENTRY_TEXT.replace('1\n\n# 3', '1\nint g;\n# 3')


def test_entry_spans_know_whether_they_produced_text():
    text = '# 1 "src/impl.c"\n# 1 "<built-in>" 1\n# 1 "src/impl.c" 2\n# 1 "a.h" 1\n# 1 "b.h" 1\n\n# 2 "a.h" 2\n# 1 "c.h" 1 3\nint c;\n'
    assert entered_spans(text) == [EntrySpan("a.h", False, False), EntrySpan("b.h", False, True), EntrySpan("c.h", True, False)]


@pytest.mark.parametrize("text", [GUARDED, GUARDED.replace("#ifndef G_H", "#if !defined(G_H)")])
def test_a_whole_file_include_guard_is_recognised(text):
    assert include_guard(text) == "G_H"


@pytest.mark.parametrize("name", sorted(NOT_GUARDED))
def test_a_file_with_text_outside_its_guard_is_not_guarded(name):
    assert include_guard(NOT_GUARDED[name]) is None


def test_only_an_empty_reentry_of_a_guarded_header_is_left_out(tmp_path):
    ctx = _resolution_context(tmp_path)
    (ctx.snapshot_dir / "include" / "g.h").write_text(GUARDED)
    assert compared_entries(ctx, REENTRY_TEXT).files == ("include/g.h",)
    assert compared_entries(ctx, FILLED_REENTRY_TEXT).files == ("include/g.h", "include/g.h")
    (ctx.snapshot_dir / "include" / "g.h").write_text(NOT_GUARDED["else_branch"])
    assert compared_entries(ctx, REENTRY_TEXT).files == ("include/g.h", "include/g.h")


@pytest.mark.parametrize("release", ["#undef G_H\n", '#pragma pop_macro("G_H")\n'])
def test_a_guard_some_snapshot_file_releases_keeps_every_entry(tmp_path, release):
    ctx = _resolution_context(tmp_path)
    (ctx.snapshot_dir / "include" / "g.h").write_text(GUARDED)
    (ctx.snapshot_dir / "include" / "other.h").write_text(release)
    assert compared_entries(ctx, REENTRY_TEXT).files == ("include/g.h", "include/g.h")

@pytest.mark.parametrize("name", ["/proc/self/cwd/include/a.h", "/proc/1/cwd/include/a.h", "/dev/fd/3", PARENT_CLIMB + "proc/self/cwd/a.h"])
def test_entries_through_proc_or_dev_cannot_be_compared(tmp_path, name):
    entries = compared_entries(_resolution_context(tmp_path), f'# 1 "{name}" 1 3')
    assert entries == ComparedEntries((), (name,))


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
    assert "(clang: include/b/skew.h, include/cbmc_fx.h; cbmc: include/a/skew.h, include/cbmc_fx.h)" in result.summary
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
    assert "from entry 3 (clang: include/b/skew.h, include/cbmc_fx.h; cbmc: include/a/skew.h, include/cbmc_fx.h)" in result.summary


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
