from __future__ import annotations

import json
from pathlib import Path

import pytest

from leanc.foundation.errors import ApprovalError
from leanc.foundation.workspace import Workspace
from leanc.specs import approval
from leanc.specs.approval import KEY_FILE, LEDGER_FILE, approve_spec, check_approval, leanc_home, load_key
from leanc.specs.loader import load_spec, parse_spec_text

SPEC_FILE = "spec.yaml"
RECORD = ".leanc/approvals/safe-array-get.json"
HARNESS = "harness/safe_array_get_harness.c"
LONE_SURROGATE = "\udc80"
BAD_SIGNATURE = json.dumps({"entries": {}, "signature": "0" * 64})


@pytest.fixture
def project(example_copy) -> Path:
    root = example_copy("safe_array_get")
    _approve(root)
    return root


def _approve(root: Path, text: str | None = None, **changed: str) -> None:
    spec = parse_spec_text(text) if text else load_spec(root / SPEC_FILE)
    approve_spec(spec, SPEC_FILE, Workspace(root), **{"approved_by": "alice", **changed})


def _reasons(root: Path) -> str:
    check = check_approval(load_spec(root / SPEC_FILE), Workspace(root))
    assert check.approved == (not check.reasons)
    return " | ".join(check.reasons)


def _behind_a_link(path: Path) -> None:
    real = path.with_name(f"{path.name}.real")
    path.rename(real)
    path.symlink_to(real)


@pytest.mark.parametrize("text, problem", [("not hexadecimal", "corrupt approval key"), ("ab" * 8, "too short")])
def test_a_corrupt_or_short_key_is_refused(project, text, problem):
    (leanc_home() / KEY_FILE).write_text(text)
    with pytest.raises(ApprovalError, match=problem):
        load_key()
    assert problem in _reasons(project)


def test_a_key_behind_a_symbolic_link_is_refused(project):
    _behind_a_link(leanc_home() / KEY_FILE)
    assert "key must not be a symbolic link" in _reasons(project)


@pytest.mark.parametrize("text", ['["current"]', '{"history": []}', "not json"])
def test_a_corrupt_record_is_no_approval_and_is_not_replaced(project, text):
    (project / RECORD).write_text(text)
    assert "corrupt approval record" in _reasons(project)
    with pytest.raises(ApprovalError, match="corrupt approval record"):
        _approve(project)
    assert (project / RECORD).read_text() == text


def test_a_record_without_a_current_approval_is_no_approval(project):
    (project / RECORD).write_text('{"current": null, "history": []}')
    assert "no approval record" in _reasons(project)


def test_a_record_behind_a_symbolic_link_is_no_approval(project):
    _behind_a_link(project / RECORD)
    assert "must not be a symlink" in _reasons(project)


@pytest.mark.parametrize("directory", [".leanc", ".leanc/approvals"])
def test_no_record_is_written_through_a_symbolic_link(project, directory):
    _behind_a_link(project / directory)
    with pytest.raises(ApprovalError, match="must not be a symbolic link"):
        _approve(project)


def test_a_deleted_protected_file_revokes_the_approval(project):
    (project / HARNESS).unlink()
    assert f"protected file {HARNESS} unreadable" in _reasons(project)


def test_a_record_of_other_protected_files_is_no_approval(project, monkeypatch):
    hashes = approval.protected_file_hashes
    monkeypatch.setattr(approval, "protected_file_hashes", lambda spec, ws: {**hashes(spec, ws), "extra.h": "0" * 64})
    (project / RECORD).unlink()
    _approve(project)
    assert "set of protected files differs" in _reasons(project)


def test_a_changed_version_is_named_as_not_approved(project):
    spec = project / SPEC_FILE
    spec.write_text(spec.read_text().replace("version: 1", "version: 2", 1))
    assert "spec version 2 is not the approved version 1" in _reasons(project)


def test_a_record_copied_to_another_spec_id_is_no_approval(project):
    spec = project / SPEC_FILE
    spec.write_text(spec.read_text().replace("spec_id: safe-array-get", "spec_id: other-id", 1))
    (project / RECORD).rename((project / RECORD).with_name("other-id.json"))
    assert "approval record is for a different spec id" in _reasons(project)


def test_changed_content_needs_a_new_version_when_the_ledger_is_lost(project):
    (leanc_home() / LEDGER_FILE).unlink()
    with pytest.raises(ApprovalError, match="spec content changed since version 1"):
        _approve(project, (project / SPEC_FILE).read_text().replace("unwind: 9", "unwind: 2"))


def test_a_bad_ledger_is_refused_before_the_record_is_written(project):
    record = (project / RECORD).read_text()
    (leanc_home() / LEDGER_FILE).write_text(BAD_SIGNATURE)
    with pytest.raises(ApprovalError, match="refusing to approve"):
        _approve(project)
    assert (project / RECORD).read_text() == record


def test_a_ledger_that_turns_bad_during_an_approval_is_not_rewritten(project, monkeypatch):
    ledger = leanc_home() / LEDGER_FILE
    monkeypatch.setattr(approval, "_write_store", lambda *_: ledger.write_text(BAD_SIGNATURE))
    with pytest.raises(ApprovalError, match="refusing to rewrite it"):
        _approve(project)
    assert ledger.read_text() == BAD_SIGNATURE


@pytest.mark.parametrize("field", ["approved_by", "note"])
def test_text_that_cannot_be_signed_is_refused(project, field):
    with pytest.raises(ApprovalError, match="valid Unicode"):
        _approve(project, **{field: f"alice{LONE_SURROGATE}"})
