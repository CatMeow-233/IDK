from __future__ import annotations

import json
from pathlib import Path

import pytest
from workspace_drift_support import (
    ScriptedVerify,
    append_bytes,
    approved_spec,
    move_behind_a_symlink,
    no_edit,
    run_json,
)

from leanc.cli import main
from leanc.foundation.status import Status
from leanc.foundation.workspace import Workspace
from leanc.pipeline import controller
from leanc.pipeline import repair_loop as repair_loop_module
from leanc.pipeline.commands import workflow
from leanc.pipeline.write_back import write_back_sources

REPAIRED_FILE = "src/ring.c"
OTHER_FILE = "src/ring_stats.c"
PROTECTED_FILE = "harness/ring_harness.c"
REPAIR_MARK = "/* repaired */\n"
USER_EDIT = b"/* my edit */\n"
NOT_UTF8 = b"/* \xff */\n"
MOCK_REPAIR = ("--provider", "mock")
FOUND_BUG = Status.COUNTEREXAMPLE_FOUND
FIXED = Status.VERIFIED_BOUNDED


@pytest.fixture
def project(example_copy) -> Path:
    return example_copy("ring_buffer")


def _script(monkeypatch, root: Path, *steps, files: dict[str, str] | None = None) -> ScriptedVerify:
    files = files or {REPAIRED_FILE: (root / REPAIRED_FILE).read_text() + REPAIR_MARK}
    rounds = root / "mock/repair"
    rounds.mkdir(parents=True, exist_ok=True)
    (rounds / "round-1.json").write_text(json.dumps({"root_cause": "r", "rationale": "r", "files": files}))
    scripted = ScriptedVerify(steps)
    monkeypatch.setattr(workflow, "verify", scripted)
    monkeypatch.setattr(repair_loop_module, "verify", scripted)
    return scripted


def _sources(root: Path) -> dict[str, bytes]:
    return {rel: (root / rel).read_bytes() for rel in (REPAIRED_FILE, OTHER_FILE) if (root / rel).exists()}


def _after(edit, root: Path) -> dict[str, bytes]:
    before = _sources(root)
    edit(root)
    after = _sources(root)
    for rel, data in before.items():
        (root / rel).write_bytes(data)
    return after


def _delete(rel: str):
    return lambda root: (root / rel).unlink()


def test_an_untouched_workspace_receives_the_repair(capsys, monkeypatch, project):
    before = _sources(project)
    _script(monkeypatch, project, (FOUND_BUG, no_edit), (FIXED, no_edit))
    exit_status, data = run_json(capsys, "run", approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 0 and data["status"] == "VERIFIED_BOUNDED" and "changed_during_run" not in data
    assert _sources(project) == {**before, REPAIRED_FILE: before[REPAIRED_FILE] + REPAIR_MARK.encode()}


@pytest.mark.parametrize(
    ("edit", "changed"),
    [
        (append_bytes(REPAIRED_FILE, USER_EDIT), REPAIRED_FILE),
        (append_bytes(REPAIRED_FILE, NOT_UTF8), REPAIRED_FILE),
        (append_bytes(OTHER_FILE, USER_EDIT), OTHER_FILE),
        (_delete(OTHER_FILE), OTHER_FILE),
    ],
)
@pytest.mark.parametrize("command", ["run", "repair"])
def test_an_edit_made_during_a_round_is_never_overwritten(capsys, monkeypatch, project, command, edit, changed):
    edited = _after(edit, project)
    _script(monkeypatch, project, (FOUND_BUG, no_edit), (FIXED, edit))
    exit_status, data = run_json(capsys, command, approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 20 and data["status"] == "UNKNOWN" and data["changed_during_run"] == [changed]
    assert _sources(project) == edited
    assert data["verification"]["success"] is False
    assert any("nothing was written back" in message for message in data["messages"])
    run_dir = Path(data["run_dir"])
    assert (run_dir / "verified-candidate" / REPAIRED_FILE).read_text().endswith(REPAIR_MARK)
    report = (run_dir / "report.md").read_text()
    assert "→ repaired snapshot: `VERIFIED_BOUNDED`" in report
    assert not any(text in report for text in ("Final verification status", "exit code 0", "verdict holds"))


@pytest.mark.parametrize("no_write", [[], ["--no-write"]])
@pytest.mark.parametrize("rel", [REPAIRED_FILE, OTHER_FILE])
def test_an_edit_made_during_the_initial_verification_stops_the_repair(capsys, monkeypatch, project, rel, no_write):
    edit = append_bytes(rel, USER_EDIT)
    edited = _after(edit, project)
    _script(monkeypatch, project, (FOUND_BUG, edit))
    exit_status, data = run_json(capsys, "run", approved_spec(project), *MOCK_REPAIR, *no_write)
    assert exit_status == 13 and data["status"] == "COUNTEREXAMPLE_FOUND" and data["changed_during_run"] == [rel]
    assert _sources(project) == edited and "repair_rounds" not in data
    assert any("repair not started" in message for message in data["messages"])


def test_a_protected_file_edited_during_the_initial_verification_stops_the_repair(capsys, monkeypatch, project):
    _script(monkeypatch, project, (FOUND_BUG, append_bytes(PROTECTED_FILE, USER_EDIT)))
    exit_status, data = run_json(capsys, "repair", approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 13 and data["changed_during_run"] == [PROTECTED_FILE] and "repair_rounds" not in data
    assert any(f"repair not started: {PROTECTED_FILE} changed" in message for message in data["messages"])


@pytest.mark.parametrize(
    ("edit", "changed"), [(append_bytes(PROTECTED_FILE, USER_EDIT), [PROTECTED_FILE]), (no_edit, [])], ids=["edited", "revoked"]
)
def test_a_round_that_finds_the_approval_void_is_the_last_one(capsys, monkeypatch, project, edit, changed):
    before = _sources(project)
    _script(monkeypatch, project, (FOUND_BUG, no_edit), (Status.SPEC_UNAPPROVED, edit))
    exit_status, data = run_json(capsys, "repair", approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 50 and len(data["repair_rounds"]) == 1 and _sources(project) == before
    assert data.get("changed_during_run", []) == changed
    (message,) = [message for message in data["messages"] if repair_loop_module.APPROVAL_LOST_NOTE in message]
    assert (PROTECTED_FILE in message) == bool(changed)


def test_a_file_the_user_creates_during_the_repair_is_never_overwritten(capsys, monkeypatch, project):
    text = (project / OTHER_FILE).read_text()
    (project / OTHER_FILE).unlink()
    steps = ((Status.COMPILE_ERROR, no_edit), (FIXED, lambda root: (root / OTHER_FILE).write_bytes(USER_EDIT)))
    _script(monkeypatch, project, *steps, files={OTHER_FILE: text})
    exit_status, data = run_json(capsys, "repair", approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 20 and data["changed_during_run"] == [OTHER_FILE]
    assert (project / OTHER_FILE).read_bytes() == USER_EDIT


def _assert_stopped_by_the_symlink(capsys, project: Path, rel: str) -> None:
    capsys.readouterr()
    assert main(["repair", str(project / "spec.yaml"), *MOCK_REPAIR, "--json"]) == 2
    assert f"symbolic links are not allowed in workspace paths: {rel}" in capsys.readouterr().err
    (run_json_file,) = (project / ".leanc/runs").glob("*/run.json")
    record = run_json_file.read_text()
    assert '"changed_during_run": []' in record and "run again" not in record
    assert (project / rel).is_symlink()


def test_a_symlinked_source_is_named_as_the_cause(capsys, monkeypatch, project):
    _script(monkeypatch, project, (Status.COMPILE_ERROR, no_edit), (FIXED, no_edit))
    move_behind_a_symlink(REPAIRED_FILE)(project)
    approved_spec(project)
    _assert_stopped_by_the_symlink(capsys, project, REPAIRED_FILE)


def test_a_symlink_the_repair_does_not_touch_is_no_change(capsys, monkeypatch, project):
    _script(monkeypatch, project, (FOUND_BUG, no_edit), (FIXED, no_edit))
    move_behind_a_symlink(OTHER_FILE)(project)
    exit_status, data = run_json(capsys, "repair", approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 0 and "changed_during_run" not in data
    assert (project / REPAIRED_FILE).read_text().endswith(REPAIR_MARK)


def test_no_file_is_written_when_one_target_became_a_symlink(capsys, monkeypatch, project):
    texts = {rel: (project / rel).read_text() + REPAIR_MARK for rel in (REPAIRED_FILE, OTHER_FILE)}
    before = (project / REPAIRED_FILE).read_bytes()
    (project / OTHER_FILE).unlink()
    steps = ((Status.COMPILE_ERROR, no_edit), (FIXED, lambda root: (root / OTHER_FILE).symlink_to(root / REPAIRED_FILE)))
    _script(monkeypatch, project, *steps, files=texts)
    approved_spec(project)
    _assert_stopped_by_the_symlink(capsys, project, OTHER_FILE)
    assert (project / REPAIRED_FILE).read_bytes() == before


def test_an_edit_after_the_write_back_withdraws_success(capsys, monkeypatch, project):
    def write_back_then_edit(*args):
        written = write_back_sources(*args)
        append_bytes(REPAIRED_FILE, USER_EDIT)(project)
        return written

    _script(monkeypatch, project, (FOUND_BUG, no_edit), (FIXED, no_edit))
    monkeypatch.setattr(repair_loop_module, "write_back_sources", write_back_then_edit)
    exit_status, data = run_json(capsys, "run", approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 20 and data["status"] == "UNKNOWN" and data["changed_during_run"] == [REPAIRED_FILE]


def test_no_write_keeps_the_verdict_of_a_repaired_candidate(capsys, monkeypatch, project):
    edit = append_bytes(REPAIRED_FILE, USER_EDIT)
    edited = _after(edit, project)
    _script(monkeypatch, project, (FOUND_BUG, no_edit), (FIXED, edit))
    exit_status, data = run_json(capsys, "run", approved_spec(project), *MOCK_REPAIR, "--no-write")
    assert exit_status == 0 and data["status"] == "VERIFIED_BOUNDED" and _sources(project) == edited
    assert any("the workspace is NOT verified" in message for message in data["messages"])


def test_write_back_compares_bytes(tmp_path):
    (tmp_path / "a.c").write_bytes(NOT_UTF8)
    (tmp_path / "b.c").write_bytes(b"int b;\n")
    written = write_back_sources(Workspace(tmp_path), {"a.c": "int a;\n", "b.c": "int b;\n"}, tmp_path / "backup")
    assert written == ["a.c"] and (tmp_path / "a.c").read_text() == "int a;\n"
    assert (tmp_path / "backup/a.c").read_bytes() == NOT_UTF8


def test_a_real_repair_keeps_an_edit_made_during_its_round(capsys, monkeypatch, example_copy, needs_toolchain):
    project = example_copy("array_oob")
    source = project / "src/array_lookup.c"
    edited = source.read_bytes() + USER_EDIT
    make_context = controller.make_context

    def make_context_then_edit_in_round_1(spec, root, run_dir, *args, **kwargs):
        ctx = make_context(spec, root, run_dir, *args, **kwargs)
        if run_dir.parent.name == "round-1":
            source.write_bytes(edited)
        return ctx

    monkeypatch.setattr(controller, "make_context", make_context_then_edit_in_round_1)
    exit_status, data = run_json(capsys, "run", approved_spec(project), *MOCK_REPAIR)
    assert exit_status == 20 and data["changed_during_run"] == ["src/array_lookup.c"]
    assert source.read_bytes() == edited and data["verification"]["status"] == "VERIFIED_BOUNDED"
