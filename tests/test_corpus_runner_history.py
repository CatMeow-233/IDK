from __future__ import annotations

import json
import shutil

import pytest

from scripts.corpus_history import PINS_RELATIVE, git_env, rev_problem

from corpus_support import (
    DIGEST_B,
    FAILED_GATES,
    OTHER_REASON,
    REASON,
    FakePipeline,
    commit_all,
    git,
    init_repo,
    pin_entry,
    pins_file,
    run_main,
    write_pins,
    write_raw_pins,
)

NEW_CORPUS_LINE = "needs owner decision: no pins file at {rev}: the corpus is new"


def _since(repo, rev, capsys, *extra):
    pipeline = FakePipeline()
    code, lines = run_main(repo, ["--pin-changes-since", rev, *extra], pipeline, capsys)
    assert pipeline.calls == []
    return code, lines


@pytest.fixture
def history(tmp_path):
    seed = init_repo(tmp_path)
    write_pins(tmp_path, {"atk/a": pin_entry(pin_class="attack"), "m/b": pin_entry()})
    base = commit_all(tmp_path, "pins")
    return tmp_path, seed, base


def test_revision_without_pins_needs_owner_decision(history, capsys):
    repo, seed, _ = history
    code, lines = _since(repo, seed, capsys)
    assert code == 1 and lines == [NEW_CORPUS_LINE.format(rev=seed)]


def test_revision_without_pins_needs_owner_decision_in_json(history, capsys):
    repo, seed, _ = history
    code, lines = _since(repo, seed, capsys, "--json")
    assert code == 1 and NEW_CORPUS_LINE.format(rev=seed) in "\n".join(lines)


def test_unchanged_pins_pass(history, capsys):
    repo, _, base = history
    commit_all(repo, "empty")
    code, lines = _since(repo, base, capsys)
    assert code == 0 and lines == ["PIN CHANGES PASS allowed=0"]


def test_reports_owner_decisions(history, capsys):
    repo, _, base = history
    write_pins(repo, {"atk/a": pin_entry("COUNTEREXAMPLE_FOUND", 13, "attack"), "m/b": pin_entry("PROVED", 0),
                      "m/c": pin_entry()})
    commit_all(repo)
    code, lines = _since(repo, base, capsys)
    assert code == 1
    assert lines == [
        "allowed: atk/a: attack entry changed: status VERIFIED_BOUNDED -> COUNTEREXAMPLE_FOUND; reason cbmc:assertion only new",
        "needs owner decision: m/b: pinned entry changed: status VERIFIED_BOUNDED -> PROVED",
        "allowed: m/c: project added",
        "PIN CHANGES FAIL owner-decisions=1 allowed=2",
    ]


def test_old_pins_without_digest_count_as_digest_change(tmp_path, capsys):
    init_repo(tmp_path)
    write_raw_pins(tmp_path, json.dumps({"atk/a": pin_entry(pin_class="attack", digest=None)}))
    base = commit_all(tmp_path, "old format")
    write_pins(tmp_path, {"atk/a": pin_entry(pin_class="attack")})
    commit_all(tmp_path)
    code, lines = _since(tmp_path, base, capsys)
    assert code == 1 and lines[0].startswith("needs owner decision: atk/a: attack entry changed: digest - -> ")


def _refused(pin_class="pinned", **changed):
    return pin_entry("COUNTEREXAMPLE_FOUND", 13, pin_class, FAILED_GATES) | changed


def test_pins_from_before_the_reasons_get_them_without_the_owner(tmp_path, capsys):
    init_repo(tmp_path)
    old = _refused()
    del old["reasons"]
    write_raw_pins(tmp_path, json.dumps({"m/b": old, "m/c": pin_entry()}))
    base = commit_all(tmp_path, "old format")
    write_pins(tmp_path, {"m/b": _refused(), "m/c": pin_entry()})
    commit_all(tmp_path)
    code, lines = _since(tmp_path, base, capsys)
    assert code == 0 and lines == [f"allowed: m/b: pinned entry changed: reasons recorded: {REASON}", "PIN CHANGES PASS allowed=1"]


def test_a_reason_that_no_project_has_any_more_needs_the_owner(tmp_path, capsys):
    init_repo(tmp_path)
    write_pins(tmp_path, {"atk/a": _refused("attack"), "atk/b": _refused("attack")})
    base = commit_all(tmp_path, "pins")
    write_pins(tmp_path, {"atk/a": _refused("attack", reasons=[OTHER_REASON]), "atk/b": _refused("attack")})
    commit_all(tmp_path, "one left")
    changed = f"atk/a: attack entry changed: reason {REASON} only old; reason {OTHER_REASON} only new"
    assert _since(tmp_path, base, capsys) == (0, [f"allowed: {changed}", "PIN CHANGES PASS allowed=1"])
    write_pins(tmp_path, {"atk/a": _refused("attack", reasons=[OTHER_REASON]), "atk/b": _refused("attack", reasons=[OTHER_REASON])})
    commit_all(tmp_path, "none left")
    code, lines = _since(tmp_path, base, capsys)
    assert code == 1 and lines[-2:] == [
        f"needs owner decision: {REASON}: no project is refused for this reason any more, before: atk/a, atk/b",
        "PIN CHANGES FAIL owner-decisions=1 allowed=2",
    ]


@pytest.mark.parametrize("rev", ["HEAD", "no-such-revision", "HEAD~5"])
def test_bad_revision_is_usage_error(history, capsys, rev):
    repo, _, _ = history
    commit_all(repo, "empty")
    code, lines = _since(repo, rev, capsys)
    assert code == 2 and lines == []


def test_revision_that_is_not_an_ancestor_is_usage_error(history, capsys):
    repo, seed, _ = history
    git(repo, "checkout", "-q", "-b", "side", seed)
    side = commit_all(repo, "side")
    git(repo, "checkout", "-q", "-")
    commit_all(repo, "main")
    code, lines = _since(repo, side, capsys)
    assert code == 2 and lines == []


def test_tree_object_is_not_a_commit(history, capsys):
    repo, _, _ = history
    commit_all(repo, "empty")
    code, _ = _since(repo, git(repo, "rev-parse", "HEAD~1^{tree}"), capsys)
    assert code == 2


def test_symlinked_pins_file_is_refused(history, capsys):
    repo, _, base = history
    real = repo / "real.json"
    write_pins(repo, {"atk/a": pin_entry(pin_class="attack", digest=DIGEST_B)})
    shutil.move(pins_file(repo), real)
    pins_file(repo).symlink_to(real)
    commit_all(repo)
    pipeline = FakePipeline()
    code, lines = run_main(repo, ["--pin-changes-since", base], pipeline, capsys)
    assert code == 2 and lines == [] and "pins.json is a symlink" in pipeline.stderr


def test_moved_pins_file_is_never_read(history, capsys):
    repo, _, base = history
    git(repo, "mv", str(pins_file(repo).relative_to(repo)), "pins2.json")
    commit_all(repo)
    code, lines = _since(repo, base, capsys)
    assert code == 2 and lines == []


def test_symlinked_pins_file_at_revision_is_refused(tmp_path, capsys):
    init_repo(tmp_path)
    pins_file(tmp_path).parent.mkdir(parents=True)
    write_pins(tmp_path, {"m/b": pin_entry()})
    shutil.move(pins_file(tmp_path), tmp_path / "real.json")
    pins_file(tmp_path).symlink_to(tmp_path / "real.json")
    base = commit_all(tmp_path, "symlinked")
    pins_file(tmp_path).unlink()
    write_pins(tmp_path, {"m/b": pin_entry()})
    commit_all(tmp_path)
    pipeline = FakePipeline()
    code, lines = run_main(tmp_path, ["--pin-changes-since", base], pipeline, capsys)
    assert code == 2 and lines == [] and "is not a regular file (mode 120000)" in pipeline.stderr


@pytest.mark.parametrize("rev", ["", " ", "\t", "-x", "--all", "-"])
def test_rev_shape_problems(rev):
    assert rev_problem(rev) is not None


@pytest.mark.parametrize("rev", ["HEAD~1", "main", "853ba23"])
def test_rev_shape_accepted(rev):
    assert rev_problem(rev) is None


def _repo_with_pins(root, *statuses):
    root.mkdir()
    init_repo(root)
    for status in statuses:
        write_pins(root, {"m/b": pin_entry(status)})
        commit_all(root, status)
    return root


def test_foreign_git_environment_does_not_change_the_judged_repository(tmp_path, capsys, monkeypatch):
    repo = _repo_with_pins(tmp_path / "repo", "VERIFIED_BOUNDED", "PROVED")
    foreign = _repo_with_pins(tmp_path / "foreign", "PROVED")
    commit_all(foreign, "empty")
    monkeypatch.setenv("GIT_DIR", str(foreign / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(foreign))
    code, lines = _since(repo, "HEAD~1", capsys)
    assert code == 1
    assert lines == ["needs owner decision: m/b: pinned entry changed: status VERIFIED_BOUNDED -> PROVED",
                     "PIN CHANGES FAIL owner-decisions=1 allowed=0"]


GIT_VARIABLES = [
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_INDEX_FILE",
    "GIT_NAMESPACE",
    "GIT_CONFIG_COUNT",
    "GIT_CONFIG_GLOBAL",
    "GIT_NO_REPLACE_OBJECTS",
]


@pytest.mark.parametrize("name", GIT_VARIABLES)
def test_git_env_drops_every_git_variable(monkeypatch, name):
    monkeypatch.setenv(name, "x")
    monkeypatch.setenv("CORPUS_KEPT", "kept")
    assert name not in git_env() and git_env()["CORPUS_KEPT"] == "kept"


def test_replace_ref_does_not_change_the_pins_read_at_the_revision(tmp_path, capsys):
    repo = _repo_with_pins(tmp_path / "repo", "VERIFIED_BOUNDED", "PROVED")
    old_blob = git(repo, "rev-parse", f"HEAD~1:{PINS_RELATIVE.as_posix()}")
    new_blob = git(repo, "rev-parse", f"HEAD:{PINS_RELATIVE.as_posix()}")
    git(repo, "replace", old_blob, new_blob)
    code, lines = _since(repo, "HEAD~1", capsys)
    assert code == 1
    assert lines == ["needs owner decision: m/b: pinned entry changed: status VERIFIED_BOUNDED -> PROVED",
                     "PIN CHANGES FAIL owner-decisions=1 allowed=0"]


def test_pins_at_revision_may_be_non_canonical(tmp_path, capsys):
    init_repo(tmp_path)
    write_raw_pins(tmp_path, json.dumps({"m/b": pin_entry()}, indent=4) + "\n")
    base = commit_all(tmp_path, "non-canonical")
    write_pins(tmp_path, {"m/b": pin_entry()})
    commit_all(tmp_path)
    code, lines = _since(tmp_path, base, capsys)
    assert code == 0 and lines == ["PIN CHANGES PASS allowed=0"]


def test_non_canonical_work_tree_pins_are_refused(history, capsys):
    repo, _, base = history
    write_raw_pins(repo, json.dumps({"atk/a": pin_entry(pin_class="attack"), "m/b": pin_entry()}, indent=4) + "\n")
    commit_all(repo)
    pipeline = FakePipeline()
    code, lines = run_main(repo, ["--pin-changes-since", base], pipeline, capsys)
    assert code == 2 and lines == [] and "not in canonical form" in pipeline.stderr
