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
    replace_text,
    run_json,
)

from leanc.cli import main
from leanc.foundation.hashing import sha256_file
from leanc.foundation.models import VerificationResult
from leanc.foundation.status import Status
from leanc.foundation.workspace import Workspace
from leanc.pipeline import controller
from leanc.pipeline.commands import workflow
from leanc.pipeline.freshness import changed_files
from leanc.reports.json_report import read_run_record
from leanc.specs.loader import load_spec
from leanc.toolchain.context import make_context, snapshot_hashes

SOURCE = "src/safe_array.c"
HEADER = "include/safe_array.h"
SPEC = "spec.yaml"
ABSENT = "src/not_written_yet.c"
LIST_AN_ABSENT_FILE = replace_text(SPEC, f"editable: [{SOURCE}]", f"editable: [{SOURCE}, {ABSENT}]")
OFF_BY_ONE = replace_text(SOURCE, "idx >= len", "idx > len")


@pytest.fixture
def project(example_copy) -> Path:
    return example_copy("safe_array_get")


def _scripted(monkeypatch, *steps) -> None:
    monkeypatch.setattr(workflow, "verify", ScriptedVerify(steps))


def _assert_withdrawn(exit_status: int, data: dict, changed: list[str]) -> None:
    assert exit_status == data["exit_code"] == 20 and data["status"] == "UNKNOWN"
    assert data["changed_during_run"] == changed
    assert data["verification"]["status"] == "VERIFIED_BOUNDED" and data["verification"]["success"] is False
    assert any("not for the current workspace" in message for message in data["messages"])


def test_verify_withdraws_success_when_a_source_changes_while_the_gates_run(
    capsys, monkeypatch, project, needs_toolchain
):
    make_context = controller.make_context

    def make_context_then_edit(*args, **kwargs):
        ctx = make_context(*args, **kwargs)
        OFF_BY_ONE(project)
        return ctx

    monkeypatch.setattr(controller, "make_context", make_context_then_edit)
    exit_status, data = run_json(capsys, "verify", approved_spec(project))
    _assert_withdrawn(exit_status, data, [SOURCE])
    run_dir = Path(data["run_dir"])
    record = read_run_record(run_dir / "run.json")
    assert record.status is Status.UNKNOWN and record.changed_during_run == [SOURCE]
    report = (run_dir / "report.md").read_text()
    assert "**Workflow status: `UNKNOWN`** (exit code 20)" in report
    assert "snapshot reached `VERIFIED_BOUNDED`" in report
    assert "Final verification status" not in report and "exit code 0" not in report
    assert "verdict of the run directory's snapshot holds" in report and "verdict holds" not in report


@pytest.mark.parametrize(
    ("edit", "changed"),
    [
        (append_bytes(HEADER, b"\n"), HEADER),
        (append_bytes(SOURCE, b"/* \xff */\n"), SOURCE),
        (lambda root: (root / SOURCE).unlink(), SOURCE),
        (replace_text(SPEC, "unwind: 9", "unwind: 2"), "(spec content)"),
        (append_bytes(SPEC, b"\xff"), "(spec unreadable)"),
    ],
)
def test_every_kind_of_change_withdraws_success(capsys, monkeypatch, project, edit, changed):
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, edit))
    exit_status, data = run_json(capsys, "verify", approved_spec(project))
    _assert_withdrawn(exit_status, data, data["changed_during_run"])
    (only,) = data["changed_during_run"]
    assert only.endswith(changed)


@pytest.mark.parametrize(
    "command", [["verify"], ["run"], ["repair"], ["run", "--no-write"], ["repair", "--no-write"]], ids=" ".join
)
def test_every_command_checks_a_success_of_the_first_verification(capsys, monkeypatch, project, command):
    spec = approved_spec(project)
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, OFF_BY_ONE))
    exit_status, data = run_json(capsys, command[0], spec, *command[1:])
    _assert_withdrawn(exit_status, data, [SOURCE])
    assert not any("--no-write" in message for message in data["messages"])


def test_verify_json_names_the_verified_text_of_every_file(capsys, monkeypatch, project):
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, no_edit))
    _, data = run_json(capsys, "verify", approved_spec(project))
    hashes = data["verification"]["source_hashes"]
    assert {SOURCE, HEADER} < set(hashes)
    assert hashes == {rel: sha256_file(project / rel) for rel in hashes}


def test_a_change_that_leaves_the_verified_text_alone_keeps_success(capsys, monkeypatch, project):
    def rewrite_same_text_and_comment_the_spec(root: Path) -> None:
        (root / SOURCE).write_bytes((root / SOURCE).read_bytes())
        append_bytes(SPEC, b"# reviewed\n")(root)

    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, rewrite_same_text_and_comment_the_spec))
    exit_status, data = run_json(capsys, "verify", approved_spec(project))
    assert exit_status == 0 and data["status"] == "VERIFIED_BOUNDED" and data["verification"]["success"] is True
    assert "changed_during_run" not in data


def test_a_failure_keeps_its_status_when_the_workspace_changed(capsys, monkeypatch, project):
    _scripted(monkeypatch, (Status.COUNTEREXAMPLE_FOUND, OFF_BY_ONE))
    exit_status, data = run_json(capsys, "verify", approved_spec(project))
    assert exit_status == 13 and data["status"] == "COUNTEREXAMPLE_FOUND"


def test_a_changed_spec_does_not_hide_a_changed_file(capsys, monkeypatch, project):
    def edit_both(root: Path) -> None:
        OFF_BY_ONE(root)
        append_bytes(SPEC, b"\xff")(root)

    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, edit_both))
    _, data = run_json(capsys, "verify", approved_spec(project))
    assert data["changed_during_run"] == [f"{(project / SPEC).resolve()} (spec unreadable)", SOURCE]


def test_a_listed_file_that_appears_while_the_gates_run_withdraws_success(capsys, monkeypatch, project):
    LIST_AN_ABSENT_FILE(project)
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, lambda root: (root / ABSENT).write_text("int added;\n")))
    exit_status, data = run_json(capsys, "verify", approved_spec(project))
    _assert_withdrawn(exit_status, data, [ABSENT])


def test_report_is_stale_when_a_listed_file_appears_after_the_run(capsys, monkeypatch, project):
    LIST_AN_ABSENT_FILE(project)
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, no_edit))
    exit_status, data = run_json(capsys, "verify", approved_spec(project))
    assert exit_status == 0 and _report(capsys, data["run_dir"], "json")[0] == 0
    (project / ABSENT).write_text("int added;\n")
    exit_status, shown = _report(capsys, data["run_dir"], "json")
    assert exit_status == 20 and json.loads(shown)["stale_files"] == [ABSENT]


def test_a_listed_symlink_that_no_gate_read_is_no_change(capsys, monkeypatch, project):
    LIST_AN_ABSENT_FILE(project)
    (project / ABSENT).symlink_to(project / SOURCE)
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, no_edit))
    exit_status, data = run_json(capsys, "verify", approved_spec(project))
    assert exit_status == 0 and "changed_during_run" not in data


def test_report_md_is_true_when_only_the_spec_changed(capsys, monkeypatch, project):
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, replace_text(SPEC, "unwind: 9", "unwind: 12")))
    _, data = run_json(capsys, "verify", approved_spec(project))
    report = (Path(data["run_dir"]) / "report.md").read_text()
    assert "snapshot reached `VERIFIED_BOUNDED`. The workspace files or the spec changed during the run" in report


def test_side_files_of_a_tool_in_the_snapshot_are_not_verified_files(project, tmp_path):
    ctx = make_context(load_spec(project / SPEC), project, tmp_path / "run")
    before = snapshot_hashes(ctx)
    (ctx.snapshot_dir / "safe_array.d").write_text("safe_array.o: src/safe_array.c\n")
    (ctx.snapshot_dir / "src/safe_array.opt.yaml").write_text("--- !Passed\n")
    assert snapshot_hashes(ctx) == before == {rel: sha256_file(project / rel) for rel in before}
    assert {SOURCE, HEADER} < set(before)


def _report(capsys, run_dir: str, output_format: str) -> tuple[int, str]:
    capsys.readouterr()
    exit_status = main(["report", run_dir, "--format", output_format])
    return exit_status, capsys.readouterr().out


def test_report_states_the_current_status_of_a_changed_workspace(capsys, monkeypatch, project):
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, no_edit))
    _, data = run_json(capsys, "verify", approved_spec(project))
    exit_status, shown = _report(capsys, data["run_dir"], "json")
    fresh = json.loads(shown)
    assert exit_status == 0 and fresh["current_status"] == "VERIFIED_BOUNDED" and fresh["summary"]["success"] is True
    assert "STALE" not in _report(capsys, data["run_dir"], "md")[1]
    OFF_BY_ONE(project)
    exit_status, shown = _report(capsys, data["run_dir"], "json")
    stale = json.loads(shown)
    assert exit_status == 20 and stale["status"] == "VERIFIED_BOUNDED" and stale["stale_files"] == [SOURCE]
    assert stale["current_status"] == "UNKNOWN" and stale["summary"]["success"] is False
    exit_status, shown = _report(capsys, data["run_dir"], "md")
    assert exit_status == 20 and shown.startswith("**STALE:") and SOURCE in shown.splitlines()[0]


def test_the_report_of_a_failed_run_keeps_its_status_after_the_next_edit(capsys, monkeypatch, project):
    _scripted(monkeypatch, (Status.COUNTEREXAMPLE_FOUND, no_edit))
    _, data = run_json(capsys, "verify", approved_spec(project))
    OFF_BY_ONE(project)
    exit_status, shown = _report(capsys, data["run_dir"], "json")
    report = json.loads(shown)
    assert exit_status == 13 and report["current_status"] == "COUNTEREXAMPLE_FOUND" and report["stale_files"] == [SOURCE]


def test_a_withdrawn_success_stays_withdrawn_when_the_edit_is_undone(capsys, monkeypatch, project):
    text = (project / SOURCE).read_bytes()
    _scripted(monkeypatch, (Status.VERIFIED_BOUNDED, OFF_BY_ONE))
    _, data = run_json(capsys, "verify", approved_spec(project))
    (project / SOURCE).write_bytes(text)
    exit_status, shown = _report(capsys, data["run_dir"], "json")
    report = json.loads(shown)
    assert exit_status == 20 and report["stale_files"] == [] and report["changed_during_run"] == [SOURCE]
    assert report["current_status"] == "UNKNOWN" and report["summary"]["success"] is False


@pytest.fixture
def verified_file(tmp_path) -> tuple[Workspace, VerificationResult]:
    (tmp_path / "a.c").write_bytes(b"int a;\n")
    hashes = {"a.c": sha256_file(tmp_path / "a.c")}
    return Workspace(tmp_path), VerificationResult(run_id="r", status=Status.UNKNOWN, source_hashes=hashes)


def test_a_file_that_is_no_regular_file_any_more_counts_as_changed(verified_file):
    ws, verified = verified_file
    assert changed_files(ws, verified, ["a.c", "absent.c", "dir/absent.c"]) == []
    (ws.root / "absent.c").mkdir()
    (ws.root / "dir").write_bytes(b"")
    assert changed_files(ws, verified, ["a.c", "absent.c", "dir/absent.c"]) == ["absent.c", "dir/absent.c"]
    move_behind_a_symlink("a.c")(ws.root)
    assert changed_files(ws, verified, ["a.c"]) == ["a.c"]


def test_a_file_the_system_refuses_to_read_counts_as_changed(monkeypatch, verified_file):
    ws, verified = verified_file

    def refuse(_self, rel, *_limits):
        raise PermissionError(13, "Permission denied", rel)

    monkeypatch.setattr(Workspace, "read_bytes", refuse)
    assert changed_files(ws, verified, ["a.c", "absent.c"]) == ["a.c"]
