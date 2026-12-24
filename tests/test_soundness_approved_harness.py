from __future__ import annotations

from pathlib import Path

import pytest
from interface_support import HARNESS, HARNESS_TEXT, HEADER, LOOP_SOURCE, MACRO_HEADER, SOURCE, InterfaceProject

from leanc.backends.approved_view import EDITABLE_DEPENDENCE_RULE_ID, ENTRY_REMEDY, PRESENCE_REMEDY
from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.gate import APPROVED_MEANING
from leanc.foundation.runner import Limits
from leanc.foundation.status import Outcome
from leanc.specs.loader import load_spec
from leanc.toolchain.context import VerifyOptions, make_context
from leanc.toolchain.tools import find_clang

LIMITS = Limits(timeout_s=60)
ABSENT = "is another one when the editable files are absent"
SECOND_SOURCE = "src/oracle.c"
SECOND_TEXT = "static int answer(void) { return 42; }\n"
GUARDED_HEADER = MACRO_HEADER.removesuffix("#endif\n") + (
    '#if __has_include("../src/nocase.c")\n#define CHECK(c) assert(c)\n#else\n#define CHECK(c) assert(1)\n#endif\n#endif\n'
)
GUARDED_HARNESS = HARNESS_TEXT.replace("assert(r == ", "CHECK(r == ")
INCLUDING_HARNESS = HARNESS_TEXT.replace("int main(void)", f'#include "../{SECOND_SOURCE}"\nint main(void)').replace("assert(r", "assert(answer() == 42 && r")
WRONG_SOURCE = LOOP_SOURCE.replace("return 1;", "return 0;")


def _context(project: InterfaceProject, tmp_path: Path, sandbox: str = "auto"):
    root = tmp_path / "project"
    options = VerifyOptions(sandbox_preference=sandbox, allow_unsandboxed=True)
    return make_context(load_spec(project.write(root)), root, tmp_path / "run", options)


def test_the_approved_view_holds_the_protected_files_only(tmp_path):
    ctx = _context(InterfaceProject(sources={SOURCE: LOOP_SOURCE, "gen/table.c": SECOND_TEXT}), tmp_path)
    held = {path.relative_to(ctx.approved_dir).as_posix(): path for path in ctx.approved_dir.rglob("*") if path.is_file()}
    assert set(held) == set(ctx.spec.protected_paths()) and (ctx.approved_dir / "gen").is_dir()
    for rel, path in held.items():
        assert path.read_bytes() == (ctx.snapshot_dir / rel).read_bytes()
        assert path.stat().st_mtime_ns == (ctx.snapshot_dir / rel).stat().st_mtime_ns


def test_no_path_reaches_an_editable_file_from_the_approved_view(needs_clang, needs_bwrap, tmp_path):
    ctx = _context(InterfaceProject(sources={SOURCE: LOOP_SOURCE}), tmp_path)
    probe = ctx.approved_dir / "tests" / "probe.c"
    for name, reached in ((HEADER, True), (SOURCE, False), (f"snapshot/{SOURCE}", False), (ctx.project_root / SOURCE, False), (ctx.snapshot_dir / SOURCE, False)):
        spelled = name if isinstance(name, Path) else f"../{'../' if name.startswith('snapshot') else ''}{name}"
        probe.write_text(f'#if __has_include("{spelled}")\nreached\n#endif\n')
        proc = ctx.run_approved([find_clang(), "-E", "-P", "tests/probe.c"], limits=LIMITS)
        assert proc.ok and ("reached" in proc.stdout) is reached, spelled


@pytest.mark.parametrize(
    "header, harness, second, reason, remedy",
    [
        pytest.param(MACRO_HEADER, INCLUDING_HARNESS, SECOND_TEXT, f"enters the editable file {SECOND_SOURCE}", ENTRY_REMEDY, id="include"),
        pytest.param(GUARDED_HEADER, GUARDED_HARNESS, "", ABSENT, PRESENCE_REMEDY, id="presence"),
    ],
)
def test_a_harness_whose_text_needs_an_editable_file_never_passes(needs_cbmc, needs_clang, tmp_path, header, harness, second, reason, remedy):
    project = InterfaceProject(header=header, harness=harness, sources={SOURCE: LOOP_SOURCE, SECOND_SOURCE: second})
    result = run_cbmc(_context(project, tmp_path))
    assert result.outcome is Outcome.ERROR and f"the text of the harness {HARNESS} {reason}" in result.summary, result.summary
    assert result.summary.endswith(remedy)
    assert EDITABLE_DEPENDENCE_RULE_ID in {diagnostic.rule_id for diagnostic in result.diagnostics}


@pytest.mark.parametrize(
    "path, outcome, reason",
    [
        pytest.param(f"../../snapshot/{SECOND_SOURCE}", Outcome.ERROR, f"enters the editable file {SECOND_SOURCE}", id="snapshot"),
        pytest.param(f"/proc/self/cwd/../snapshot/{SECOND_SOURCE}", Outcome.INCONCLUSIVE, "through /proc or /dev", id="proc"),
        pytest.param(f"/proc/self/cwd/../../project/{SECOND_SOURCE}", Outcome.INCONCLUSIVE, "through /proc or /dev", id="proc-above-its-root"),
    ],
)
def test_without_a_sandbox_an_entered_editable_file_is_still_refused(needs_cbmc, needs_clang, tmp_path, path, outcome, reason):
    harness = INCLUDING_HARNESS.replace(f"../{SECOND_SOURCE}", path)
    project = InterfaceProject(harness=harness, sources={SOURCE: LOOP_SOURCE, SECOND_SOURCE: SECOND_TEXT})
    result = run_cbmc(_context(project, tmp_path, sandbox="none"))
    assert result.outcome is outcome and reason in result.summary, result.summary


def test_the_text_with_the_editable_files_present_decides_a_counterexample(needs_cbmc, needs_clang, tmp_path):
    project = InterfaceProject(header=GUARDED_HEADER, harness=GUARDED_HARNESS, sources={SOURCE: WRONG_SOURCE})
    result = run_cbmc(_context(project, tmp_path))
    assert result.outcome is Outcome.FAIL, result.summary
    assert EDITABLE_DEPENDENCE_RULE_ID in {diagnostic.rule_id for diagnostic in result.diagnostics}
    assert ABSENT in result.details[APPROVED_MEANING.detail_key]
