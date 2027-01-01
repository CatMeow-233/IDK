from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from affected_tests_support import ALL_TESTS, ALWAYS_RUN_ONLY_PATHS, TREE, write_files

from scripts import affected_tests
from scripts.affected_tests import (
    ALWAYS_RUN,
    REPO,
    Attribution,
    Repository,
    Selection,
    attribution_of,
    select_tests,
)

REAL_ATTRIBUTIONS = {
    "tests/conftest.py": Attribution.FULL_SUITE,
    "tests/__init__.py": Attribution.FULL_SUITE,
    "pyproject.toml": Attribution.FULL_SUITE,
    ".gitignore": Attribution.FULL_SUITE,
    "leanc/data/runtime/ownership_trace.c": Attribution.FULL_SUITE,
    "leanc/data/include/leanc.h": Attribution.FULL_SUITE,
    "leanc/data/templates/c/tool.py": Attribution.FULL_SUITE,
    "tests/fixtures/README.md": Attribution.FULL_SUITE,
    "leanc/cli.py": Attribution.IMPORT_GRAPH,
    "leanc/backends/cbmc/__init__.py": Attribution.IMPORT_GRAPH,
    "scripts/corpus_pins.py": Attribution.IMPORT_GRAPH,
    "scripts/gate/steps.py": Attribution.IMPORT_GRAPH,
    "tests/test_cli.py": Attribution.TEST_FILE,
    "tests/cbmc_support.py": Attribution.TEST_SUPPORT,
    "tests/fixtures/corpus/pins.json": Attribution.FIXTURE_DATA,
    "tests/fixtures/corpus/projects/ctl/c_pass/spec.yaml": Attribution.FIXTURE_DATA,
    "tests/fixtures/integrity/divergence/driver.py": Attribution.FIXTURE_DATA,
    "examples/array_oob/spec.yaml": Attribution.EXAMPLE_DATA,
    "examples/array_oob/README.md": Attribution.EXAMPLE_DATA,
    "README.md": Attribution.ALWAYS_RUN_ONLY,
    "docs/trust-model.md": Attribution.ALWAYS_RUN_ONLY,
    "CLAUDE.md": Attribution.ALWAYS_RUN_ONLY,
    ".claude/rules/lean.md": Attribution.ALWAYS_RUN_ONLY,
    "constraints.toml": Attribution.ALWAYS_RUN_ONLY,
    "LICENSE": Attribution.ALWAYS_RUN_ONLY,
}
TESTS_OF_THE_SELECTION = {"tests/test_affected_tests.py", "tests/test_affected_tests_repository.py"}
RENAMED_TEXT = "int moved(void) { return 0; }\n" * 8
EXEMPT_DOCUMENT_NAMES = {
    *affected_tests.DOCUMENTS_NO_TEST_READS,
    *affected_tests.FILES_ONLY_ALWAYS_RUN_TESTS_READ,
    affected_tests.DOCS_DIR,
    affected_tests.AGENT_DIR,
}
DOCUMENT_NAMES_OF_A_CREATED_PROJECT = {"tests/test_cli.py": ["README.md"]}
NAMES_ONLY_THE_REPOSITORY_HAS = EXEMPT_DOCUMENT_NAMES - {"README.md", affected_tests.DOCS_DIR}
CORPUS_RUNNER_TESTS = {
    "tests/test_corpus_runner.py",
    "tests/test_corpus_runner_history.py",
    "tests/test_corpus_runner_pins.py",
}
OWNERSHIP_RUNTIME_TESTS = {
    "tests/test_ownership_process.py",
    "tests/test_ownership_reader.py",
    "tests/test_ownership_runtime.py",
    "tests/test_ownership_trace.py",
}
SUITE_EXIT_CODE = 3


@pytest.fixture
def tree(tmp_path):
    return write_files(tmp_path / "tree", TREE)


def _real_tests() -> set[str]:
    return {path.relative_to(REPO).as_posix() for path in (REPO / "tests").glob("test_*.py")}


def _tracked_files() -> list[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True)
    return [path for path in listed.stdout.split("\0") if path]


@pytest.mark.parametrize(("path", "expected"), sorted(REAL_ATTRIBUTIONS.items()), ids=sorted(REAL_ATTRIBUTIONS))
def test_a_path_of_this_repository_has_the_attribution_of_its_class(path, expected):
    assert attribution_of(path) is expected


def test_every_tracked_file_without_a_narrower_attribution_is_a_known_one(needs_git):
    unattributed = {path for path in _tracked_files() if attribution_of(path) is Attribution.FULL_SUITE}
    package_data = {path for path in unattributed if path.startswith("leanc/data/")}
    assert unattributed == package_data | {"tests/conftest.py", "pyproject.toml", ".gitignore"}


def test_the_tracked_files_that_select_no_test_are_the_documents_the_rule_files_and_the_constraints(needs_git):
    exempt = {path for path in _tracked_files() if attribution_of(path) is Attribution.ALWAYS_RUN_ONLY}
    documents = {path.relative_to(REPO).as_posix() for folder in ("docs", ".claude/rules") for path in (REPO / folder).glob("*.md")}
    assert exempt == documents | set(ALWAYS_RUN_ONLY_PATHS)


def test_no_other_test_names_a_document_whose_change_selects_no_test():
    selection = Selection(Repository(REPO), ())
    others = set(selection.closures) - set(ALWAYS_RUN) - TESTS_OF_THE_SELECTION
    named = {test: sorted(EXEMPT_DOCUMENT_NAMES & selection.closures[test].uses.string_parts) for test in others}
    assert {test: names for test, names in named.items() if names} == DOCUMENT_NAMES_OF_A_CREATED_PROJECT


def test_no_module_another_test_loads_names_a_file_only_the_always_run_tests_may_read():
    repository = Repository(REPO)
    selection = Selection(repository, ())
    modules = repository.modules.items()
    naming = {name for name, source in modules if NAMES_ONLY_THE_REPOSITORY_HAS & source.string_parts}
    assert naming
    assert selection.tests_loading(naming) <= set(ALWAYS_RUN) | TESTS_OF_THE_SELECTION


def test_every_fixture_directory_of_this_repository_is_named_by_a_test():
    repository = Repository(REPO)
    for directory in sorted(path for path in (REPO / "tests" / "fixtures").iterdir() if path.is_dir()):
        probe = f"tests/fixtures/{directory.name}/added"
        assert Selection(repository, (probe,)).full_suite_causes == [], directory.name


def test_the_corpus_and_its_pins_select_the_corpus_runner_tests():
    for path in ("tests/fixtures/corpus/pins.json", "tests/fixtures/corpus/projects/ctl/c_pass/spec.yaml"):
        selected = set(select_tests([path]))
        assert CORPUS_RUNNER_TESTS <= selected and selected != _real_tests()


def test_a_corpus_script_selects_the_corpus_runner_tests():
    assert CORPUS_RUNNER_TESTS <= set(select_tests(["scripts/corpus_pins.py"]))
    assert "tests/test_glibc_names.py" in select_tests(["scripts/glibc_names.py"])


def test_the_ownership_runtime_source_selects_the_tests_that_compile_it():
    assert OWNERSHIP_RUNTIME_TESTS <= set(select_tests(["leanc/data/runtime/ownership_trace.c"]))


def test_an_example_of_this_repository_selects_the_tests_that_copy_examples_through_the_conftest():
    repository = Repository(REPO)
    through_the_fixture = {
        test
        for test in repository.test_files
        if "example_copy" in repository.test_dir_sources[test].identifiers
        and not repository.test_dir_sources[test].mentions_examples
    }
    assert through_the_fixture and through_the_fixture <= set(select_tests(["examples/array_oob/spec.yaml"]))


def test_a_module_a_test_of_this_repository_loads_through_importorskip_selects_it():
    assert "tests/test_llm_mock.py" in select_tests(["leanc/repair/patch/apply.py"])


def test_a_script_the_merge_gate_starts_by_file_path_depends_on_it():
    repository = Repository(REPO)
    assert "scripts.merge_gate" in repository.impacted_by({"scripts.run_experiments"})


def test_a_new_test_file_selects_the_tests_that_check_every_test_of_this_repository():
    assert "tests/test_affected_tests_repository.py" in select_tests(["tests/test_brand_new.py"])


def test_a_changed_rule_file_selects_the_test_that_reads_the_rule_files():
    assert "tests/test_rule_files.py" in select_tests([".claude/rules/lean.md"])


def test_this_selection_script_selects_its_own_tests():
    assert TESTS_OF_THE_SELECTION <= set(select_tests(["scripts/affected_tests.py"]))
    assert TESTS_OF_THE_SELECTION <= set(select_tests(["tests/affected_tests_support.py"]))


def _git(root: Path, *arguments: str) -> None:
    subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True)


def _committed(root: Path, files: dict[str, str]) -> Path:
    _git(root, "init", "-q")
    _git(root, "config", "user.email", "probe@example.invalid")
    _git(root, "config", "user.name", "probe")
    write_files(root, files)
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "seed")
    return root


def test_changed_files_keep_a_path_with_a_space_or_a_letter_outside_ascii_whole(tmp_path, monkeypatch, needs_git):
    changed = {"kept file.txt": "two\n", "données.txt": "two\n", "new file.txt": "new\n", "größe.txt": "new\n"}
    _committed(tmp_path, {"kept file.txt": "one\n", "données.txt": "one\n", "plain.txt": "one\n"})
    write_files(tmp_path, changed)
    monkeypatch.setattr(affected_tests, "REPO", tmp_path)
    assert affected_tests._changed_files("HEAD") == sorted(changed)


def test_changed_files_list_both_names_of_a_renamed_file(tmp_path, monkeypatch, needs_git):
    _committed(tmp_path, {"tests/fixtures/area_a/moved.c": RENAMED_TEXT, "plain.txt": "one\n"})
    (tmp_path / "tests/fixtures/area_b").mkdir()
    _git(tmp_path, "mv", "tests/fixtures/area_a/moved.c", "tests/fixtures/area_b/moved.c")
    monkeypatch.setattr(affected_tests, "REPO", tmp_path)
    assert affected_tests._changed_files("HEAD") == ["tests/fixtures/area_a/moved.c", "tests/fixtures/area_b/moved.c"]


def test_a_revision_git_does_not_know_stops_the_command_with_gits_message(tmp_path, monkeypatch, capfd, needs_git):
    _committed(tmp_path, {"plain.txt": "one\n"})
    monkeypatch.setattr(affected_tests, "REPO", tmp_path)
    with pytest.raises(subprocess.CalledProcessError):
        affected_tests._changed_files("no-such-revision")
    assert "no-such-revision" in capfd.readouterr().err


def test_the_command_names_the_path_that_forces_the_full_suite(tree, monkeypatch, capsys):
    monkeypatch.setattr(affected_tests, "REPO", tree)
    monkeypatch.setattr(affected_tests, "_changed_files", lambda base: ["Makefile", "README.md"])
    monkeypatch.setattr("sys.argv", ["affected_tests.py"])
    assert affected_tests.main() == 0
    captured = capsys.readouterr()
    assert captured.err == "full suite: no narrower attribution for Makefile\n"
    assert set(captured.out.split()) == ALL_TESTS


def test_the_command_becomes_a_sharded_suite_run_of_the_selection(tree, monkeypatch, capsys):
    started = []

    def record(program, argv, env):
        started.append((program, argv, Path.cwd(), env["PYTHONPATH"]))
        raise SystemExit(SUITE_EXIT_CODE)

    monkeypatch.chdir(tree.parent)
    monkeypatch.setattr(affected_tests, "REPO", tree)
    monkeypatch.setattr(affected_tests, "_changed_files", lambda base: ["tests/test_plain.py"])
    monkeypatch.setattr(affected_tests.os, "execve", record)
    monkeypatch.setenv("PYTHONPATH", "/another/checkout")
    monkeypatch.setattr("sys.argv", ["affected_tests.py", "--run"])
    with pytest.raises(SystemExit) as ended:
        affected_tests.main()
    assert ended.value.code == SUITE_EXIT_CODE
    selected = sorted([*ALWAYS_RUN, "tests/test_plain.py"])
    assert started == [(sys.executable, [sys.executable, "-m", "scripts.sharded_suite", *selected], tree, str(tree))]
    assert capsys.readouterr().out.split() == selected
