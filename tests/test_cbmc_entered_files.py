from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from cbmc_support import make_cbmc_project

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.entered_files import ComparedEntries, compared_entries
from leanc.backends.cbmc.program_inputs import ALIASED_ENTRY_CONSEQUENCE, ENTERED_FILES_CONSEQUENCE, ENTERED_FILES_RULE_ID
from leanc.foundation.status import Outcome, Status
from leanc.rules.preprocessor import EnteredFile, entered_files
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


def test_entries_are_resolved_from_the_snapshot_and_compared_once(tmp_path):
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
        ("include/a.h", "include/b.h", "/usr/include/plain.h", str(build)), ()
    )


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
