from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from integrity_support import SOURCE, compiled_integrity

from leanc.backends.integrity import SHARED_MTIME_SECOND, SHARED_SOURCE_FILE
from leanc.foundation.status import Outcome, Status
from leanc.pipeline.controller import _write_candidate_into_snapshot
from leanc.specs.loader import load_spec
from leanc.specs.model import Spec
from leanc.toolchain.context import NANOSECONDS_PER_SECOND, make_context, shared_mtime_seconds, snapshot_files

TWIN_HEADERS = ("include/pad_a.h", "include/pad_b.h")
TWIN_TEXT = "#pragma once\n+ 1\n"
EDITABLE = "src/impl.c"
EDITABLE_TEXT = 'int f(void)\n{\n    return 0\n#include "pad_a.h"\n#include "pad_b.h"\n    ;\n}\n'
SHARED_STAMP_NS = 1_000_000_000 * NANOSECONDS_PER_SECOND
ADDED_LINE = "+ 1"
SPEC_FILE = "spec.yaml"
INTEGRITY_HEADER = "include/safe_array.h"


def _twin_spec(root: Path) -> Spec:
    for rel, text in {EDITABLE: EDITABLE_TEXT, **{header: TWIN_TEXT for header in TWIN_HEADERS}}.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return Spec.model_validate({
        "spec_id": "snapshot-mtimes",
        "version": 1,
        "title": "snapshot mtimes",
        "requirement": "test",
        "target": {"function": "f", "signature": "int f(void)", "returns": {"type": "int"}},
        "sources": {"editable": [EDITABLE], "headers": list(TWIN_HEADERS), "include_dirs": ["include"]},
        "gates": ["compile"],
    })


def _hard_linked_twins(root: Path) -> Spec:
    spec = _twin_spec(root)
    first, second = (root / rel for rel in TWIN_HEADERS)
    second.unlink()
    os.link(first, second)
    return spec


def _seconds(snapshot: Path, rels: list[str]) -> list[int]:
    return [(snapshot / rel).stat().st_mtime_ns // NANOSECONDS_PER_SECOND for rel in rels]


def _share_one_second(snapshot: Path, rels: tuple[str, ...]) -> None:
    for rel in rels:
        os.utime(snapshot / rel, ns=(SHARED_STAMP_NS, SHARED_STAMP_NS))


def _gcc_added_lines(snapshot: Path) -> int:
    gcc = shutil.which("gcc")
    if gcc is None:
        pytest.skip("gcc not installed")
    proc = subprocess.run([gcc, "-E", "-Iinclude", EDITABLE], cwd=snapshot, capture_output=True, text=True, check=True)
    return sum(1 for line in proc.stdout.splitlines() if line.strip() == ADDED_LINE)


def test_every_snapshot_file_gets_its_own_modification_second(tmp_path):
    spec = _twin_spec(tmp_path / "proj")
    ctx = make_context(spec, tmp_path / "proj", tmp_path / "run")
    rels = snapshot_files(spec)
    seconds = _seconds(ctx.snapshot_dir, rels)
    assert len(rels) == 3 and len(set(seconds)) == len(seconds)
    assert shared_mtime_seconds(spec, ctx.snapshot_dir) == []


def test_a_shared_second_is_reported_whatever_the_nanoseconds(tmp_path):
    spec = _twin_spec(tmp_path / "proj")
    ctx = make_context(spec, tmp_path / "proj", tmp_path / "run")
    first, second = (ctx.snapshot_dir / rel for rel in TWIN_HEADERS)
    os.utime(first, ns=(SHARED_STAMP_NS, SHARED_STAMP_NS))
    os.utime(second, ns=(SHARED_STAMP_NS + 1, SHARED_STAMP_NS + 1))
    assert shared_mtime_seconds(spec, ctx.snapshot_dir) == [TWIN_HEADERS]


def test_gcc_enters_both_twin_headers_of_a_stamped_snapshot(tmp_path):
    spec = _twin_spec(tmp_path / "proj")
    ctx = make_context(spec, tmp_path / "proj", tmp_path / "run")
    assert _gcc_added_lines(ctx.snapshot_dir) == 2
    _share_one_second(ctx.snapshot_dir, TWIN_HEADERS)
    assert _gcc_added_lines(ctx.snapshot_dir) == 1


def test_a_written_candidate_keeps_every_second_distinct(tmp_path):
    spec = _twin_spec(tmp_path / "proj")
    ctx = make_context(spec, tmp_path / "proj", tmp_path / "run")
    _share_one_second(ctx.snapshot_dir, (EDITABLE, *TWIN_HEADERS))
    _write_candidate_into_snapshot(spec, ctx, {EDITABLE: EDITABLE_TEXT})
    assert shared_mtime_seconds(spec, ctx.snapshot_dir) == []


def test_integrity_is_an_error_when_two_snapshot_files_share_a_second(example_copy, tmp_path):
    root = example_copy("safe_array_get")
    ctx = make_context(load_spec(root / SPEC_FILE), root, tmp_path / "run")
    _share_one_second(ctx.snapshot_dir, (SOURCE, INTEGRITY_HEADER))
    result = compiled_integrity(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"{SOURCE}, {INTEGRITY_HEADER} {SHARED_MTIME_SECOND}" in result.summary
    assert [found.rule_id for found in result.diagnostics] == ["snapshot-mtime"]


def test_hard_linked_spec_files_are_recorded_as_one_file(tmp_path):
    root = tmp_path / "proj"
    assert make_context(_twin_spec(root), root, tmp_path / "copies").shared_sources == ()
    ctx = make_context(_hard_linked_twins(root), root, tmp_path / "links")
    assert ctx.shared_sources == (TWIN_HEADERS,)


@pytest.mark.usefixtures("needs_clang")
def test_integrity_is_an_error_for_hard_linked_spec_files(tmp_path):
    root = tmp_path / "proj"
    ctx = make_context(_hard_linked_twins(root), root, tmp_path / "run")
    result = compiled_integrity(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"{', '.join(TWIN_HEADERS)} {SHARED_SOURCE_FILE}" in result.summary
    assert [found.rule_id for found in result.diagnostics] == ["shared-source"]
