from __future__ import annotations

import os
from pathlib import Path

import pytest
from review_support import (
    DRIVER_LABEL,
    FULL_GATES,
    HARNESS,
    HARNESS_LABEL,
    ORACLE,
    TARGET,
    TOOL_ERROR_EXIT,
    Project,
    approve_interactively,
    names,
    program,
    review,
    review_json,
    tree_digest,
    write_project,
)

from leanc.backends.approved_programs import (
    INDUCTIVE_HARNESS_NEVER_READ,
    approved_program_definitions,
    inductive_harness_label,
    stripped_spec,
)
from leanc.foundation.workspace import Workspace
from leanc.rules.editable_definitions import LIMITS, NO_PROGRAM, ProgramTool
from leanc.specs.approval import check_approval, protected_file_hashes
from leanc.specs.loader import load_spec
from leanc.toolchain.context import BackendContext, VerifyOptions, make_context

INDUCTIVE_HARNESS = "inductive/crc_inductive.c"
INDUCTIVE_CONTRACTS = "inductive/loops.json"
INDUCTIVE_LABEL = inductive_harness_label(INDUCTIVE_HARNESS)
INDUCTIVE_ONLY_NAME = "crc_check"
INDUCTIVE_SECTION = (
    f"inductive:\n  harness: {INDUCTIVE_HARNESS}\n  contracts: {INDUCTIVE_CONTRACTS}\n  functions: [{TARGET}]\n"
)
SHARED_HARNESS_SECTION = f"inductive:\n  harness: {HARNESS}\n  contracts: {INDUCTIVE_CONTRACTS}\n  functions: [{TARGET}]\n"
INDUCTIVE_GATES = "gates: [compile, sanitizer, cbmc, inductive]\n"
INDUCTIVE_HARNESS_TEXT = """#include <assert.h>
#include "leanc.h"
#include "crc.h"
int main(void)
{
    unsigned char b[2];
    b[0] = (unsigned char)nondet_char();
    b[1] = (unsigned char)nondet_char();
    unsigned long r = crc_two(b);
    LEANC_REACH("called");
    assert(crc_check(r));
    return 0;
}
"""
CONTRACTS_TEXT = '{"loops": []}\n'
HEADER_EXTRA = f"int {INDUCTIVE_ONLY_NAME}(unsigned long crc);\n"
LARGE_CONTRACTS_BYTES = 70 * 1024 * 1024
NEVER_READ_LIMIT = "the inductive harness (inductive.harness) is never read"


def _inductive_project(root: Path, gates: str = INDUCTIVE_GATES, contracts: str | None = CONTRACTS_TEXT) -> Project:
    files = {INDUCTIVE_HARNESS: INDUCTIVE_HARNESS_TEXT}
    if contracts is not None:
        files[INDUCTIVE_CONTRACTS] = contracts
    return write_project(
        root,
        header_extra=HEADER_EXTRA,
        spec_edits=((FULL_GATES, INDUCTIVE_SECTION + gates),),
        extra_files=files,
    )


def _recorded_tool_runs(monkeypatch) -> list[list[str]]:
    runs: list[list[str]] = []
    original = BackendContext.run

    def recording(self, argv, **options):
        runs.append(list(argv))
        return original(self, argv, **options)

    monkeypatch.setattr(BackendContext, "run", recording)
    return runs


def _tool_names(runs: list[list[str]]) -> list[str]:
    return [os.path.basename(argv[0]) for argv in runs]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_inductive_harness_is_a_not_read_row_and_the_list_is_not_complete(capsys, tmp_path):
    rc, definitions = review_json(capsys, _inductive_project(tmp_path / "p"))
    assert rc == TOOL_ERROR_EXIT and definitions["complete"] is False
    row = program(definitions, INDUCTIVE_LABEL)
    assert row == {
        "program": INDUCTIVE_LABEL,
        "tool": ProgramTool.NEVER_READ.value,
        "read": False,
        "reason": INDUCTIVE_HARNESS_NEVER_READ,
        "names": [],
        "replaceable": [],
    }
    assert [p["program"] for p in definitions["programs"]] == [HARNESS_LABEL, INDUCTIVE_LABEL, DRIVER_LABEL]
    assert program(definitions, HARNESS_LABEL)["read"] and program(definitions, DRIVER_LABEL)["read"]
    assert names(definitions) == [TARGET, ORACLE]
    assert INDUCTIVE_ONLY_NAME not in names(definitions)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_review_text_names_the_unread_inductive_harness_and_the_limit(capsys, tmp_path):
    rc, out, _ = review(capsys, _inductive_project(tmp_path / "p"))
    assert rc == TOOL_ERROR_EXIT and isinstance(out, str)
    flat = " ".join(out.split())
    expected = f"NOT READ: {INDUCTIVE_LABEL} ({ProgramTool.NEVER_READ.value}): {INDUCTIVE_HARNESS_NEVER_READ}; "
    assert " ".join(expected.split()) in flat
    assert NEVER_READ_LIMIT in flat
    assert f"Read: {HARNESS_LABEL} with {ProgramTool.CBMC.value}; {DRIVER_LABEL} with {ProgramTool.NATIVE.value}." in flat


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_inductive_harness_costs_no_tool_run(capsys, monkeypatch, tmp_path):
    runs = _recorded_tool_runs(monkeypatch)
    rc, _ = review_json(capsys, write_project(tmp_path / "plain", header_extra=HEADER_EXTRA))
    plain = list(runs)
    runs.clear()
    assert rc == 0 and plain
    rc, _ = review_json(capsys, _inductive_project(tmp_path / "inductive"))
    assert rc == TOOL_ERROR_EXIT
    assert _tool_names(runs) == _tool_names(plain)
    assert not any(INDUCTIVE_HARNESS in argument for argv in runs for argument in argv)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_inductive_harness_at_the_verification_harness_path_costs_no_tool_run(capsys, monkeypatch, tmp_path):
    runs = _recorded_tool_runs(monkeypatch)
    rc, _ = review_json(capsys, write_project(tmp_path / "plain", header_extra=HEADER_EXTRA))
    plain = list(runs)
    runs.clear()
    assert rc == 0 and plain
    shared = write_project(
        tmp_path / "shared",
        header_extra=HEADER_EXTRA,
        spec_edits=((FULL_GATES, SHARED_HARNESS_SECTION + INDUCTIVE_GATES),),
        extra_files={INDUCTIVE_CONTRACTS: CONTRACTS_TEXT},
    )
    rc, definitions = review_json(capsys, shared)
    assert rc == TOOL_ERROR_EXIT
    assert _tool_names(runs) == _tool_names(plain)
    assert program(definitions, inductive_harness_label(HARNESS))["read"] is False
    assert program(definitions, HARNESS_LABEL)["read"]


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_gate_note_when_no_gate_uses_the_inductive_harness(capsys, tmp_path):
    rc, definitions = review_json(capsys, _inductive_project(tmp_path / "p", gates=FULL_GATES))
    assert rc == TOOL_ERROR_EXIT
    reason = program(definitions, INDUCTIVE_LABEL)["reason"]
    assert reason.startswith(INDUCTIVE_HARNESS_NEVER_READ) and "no gate in spec.gates uses it" in reason


def _review_of_contracts_shape(capsys, root: Path, shape) -> tuple[int, dict]:
    project = _inductive_project(root, contracts=None)
    shape(project.root / INDUCTIVE_CONTRACTS)
    before = tree_digest(project.root)
    result = review_json(capsys, project)
    assert tree_digest(project.root) == before
    return result


def _as_directory(path: Path) -> None:
    path.mkdir(parents=True)


def _as_large_file(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        handle.truncate(LARGE_CONTRACTS_BYTES)


def _as_dangling_link(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to("nowhere.json")


def _as_missing(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("shape", [_as_directory, _as_large_file, _as_dangling_link, _as_missing])
def test_contracts_file_never_shapes_the_list(capsys, tmp_path, shape):
    rc, control = review_json(capsys, _inductive_project(tmp_path / "control"))
    assert rc == TOOL_ERROR_EXIT
    rc, shaped = _review_of_contracts_shape(capsys, tmp_path / "shaped", shape)
    assert rc == TOOL_ERROR_EXIT and shaped == control
    assert program(shaped, HARNESS_LABEL)["read"] and program(shaped, DRIVER_LABEL)["read"]


def test_review_snapshot_holds_protected_files_and_no_contracts_file(tmp_path):
    project = _inductive_project(tmp_path / "p")
    spec = load_spec(project.spec)
    stripped = stripped_spec(spec)
    assert stripped.editable_paths() == [INDUCTIVE_CONTRACTS]
    assert stripped.protected_paths() == spec.protected_paths() and INDUCTIVE_HARNESS in stripped.protected_paths()
    options = VerifyOptions(sandbox_preference="none")
    review_ctx = make_context(stripped, project.root, tmp_path / "review", options, copied=stripped.protected_paths())
    assert not (review_ctx.snapshot_dir / INDUCTIVE_CONTRACTS).exists()
    assert all((review_ctx.snapshot_dir / rel).is_file() for rel in spec.protected_paths())
    verify_ctx = make_context(spec, project.root, tmp_path / "verify", options)
    assert (verify_ctx.snapshot_dir / INDUCTIVE_CONTRACTS).is_file()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_changed_inductive_harness_is_still_noticed(tmp_path):
    project = _inductive_project(tmp_path / "p")
    spec = load_spec(project.spec)
    shown = {**protected_file_hashes(spec, Workspace(project.root)), INDUCTIVE_HARNESS: "0" * 64}
    definitions = approved_program_definitions(spec, project.root, shown, VerifyOptions())
    changed = f"{INDUCTIVE_HARNESS} changed while it was read, or is also an editable path; run again"
    reasons = {view.label: view.reason for view in definitions.programs}
    assert not definitions.complete and not any(view.read for view in definitions.programs)
    assert reasons[HARNESS_LABEL] == changed and reasons[DRIVER_LABEL] == changed
    assert reasons[INDUCTIVE_LABEL] == INDUCTIVE_HARNESS_NEVER_READ


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_interactive_approval_shows_the_row_and_still_approves(capsys, monkeypatch, tmp_path):
    project = _inductive_project(tmp_path / "p")
    rc, err = approve_interactively(monkeypatch, capsys, project)
    assert rc == 0 and f"NOT READ: {INDUCTIVE_LABEL}" in " ".join(err.split())
    assert check_approval(load_spec(project.spec), Workspace(project.root)).approved


def test_no_program_text_and_limits_name_the_inductive_harness():
    assert "no inductive harness" in NO_PROGRAM
    assert any(limit.startswith(NEVER_READ_LIMIT) for limit in LIMITS)
