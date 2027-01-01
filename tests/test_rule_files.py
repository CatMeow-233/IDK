from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
RULES_DIR = ".claude/rules"
ROOT_TEXT = (REPO / "CLAUDE.md").read_text(encoding="utf-8")
RULE_TEXTS = {path.relative_to(REPO).as_posix(): path.read_text(encoding="utf-8") for path in (REPO / RULES_DIR).rglob("*.md")}
ROOT_CHARACTERS = 30_000
ROOT_LINES = 200
RULE_FILE_CHARACTERS = 38_000
HEAD_MARK = "---\n"
RULE_FILE_RE = re.compile(rf"{re.escape(RULES_DIR)}/[\w\-]+\.md")
INDEX_ENTRY_RE = re.compile(rf"^- ({RULE_FILE_RE.pattern}): ", re.MULTILINE)
PACKAGES = "|".join(sorted(path.parent.name for path in (REPO / "leanc").glob("*/__init__.py")))
MODULE_RE = re.compile(rf"(?<![\w/.<\-])((?:{PACKAGES})(?:/[a-z]\w*)+)(?![\w/*<{{\-])")
TEST_RE = re.compile(r"(?<![\w/])(tests/test_\w+)")
every_rule_file = pytest.mark.parametrize("name", sorted(RULE_TEXTS))


def _head_and_rules(name: str) -> tuple[dict, str]:
    before, head, rules = RULE_TEXTS[name].split(HEAD_MARK, 2)
    assert before == ""
    return yaml.safe_load(head), rules


def _tracked_files() -> set[str]:
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True)
    return set(listed.stdout.split("\0"))


def _missing_modules_and_tests(text: str) -> set[str]:
    named = {f"leanc/{module}" for module in MODULE_RE.findall(text)} | set(TEST_RE.findall(text))
    return {path for path in named if not (REPO / f"{path}.py").is_file() and not (REPO / path / "__init__.py").is_file()}


def test_the_root_file_stays_below_its_limits():
    assert len(ROOT_TEXT) < ROOT_CHARACTERS
    assert len(ROOT_TEXT.splitlines()) < ROOT_LINES


def test_the_index_of_the_root_file_names_every_rule_file_once():
    assert sorted(INDEX_ENTRY_RE.findall(ROOT_TEXT)) == sorted(RULE_TEXTS)


@every_rule_file
def test_a_rule_file_stays_below_the_length_at_which_it_is_cut(name):
    assert len(RULE_TEXTS[name]) < RULE_FILE_CHARACTERS


@every_rule_file
def test_every_path_of_a_rule_file_matches_a_tracked_file(name, needs_git):
    head, _ = _head_and_rules(name)
    assert list(head) == ["paths"] and head["paths"]
    tracked = _tracked_files()
    matched = {glob: {path.relative_to(REPO).as_posix() for path in REPO.glob(glob)} & tracked for glob in head["paths"]}
    assert [glob for glob, files in matched.items() if not files] == []


@every_rule_file
def test_what_a_rule_file_names_exists(name):
    _, rules = _head_and_rules(name)
    assert _missing_modules_and_tests(rules) == set()
    assert set(RULE_FILE_RE.findall(rules)) <= set(RULE_TEXTS) - {name}


def test_what_the_root_file_names_exists():
    assert _missing_modules_and_tests(ROOT_TEXT) == set()


def test_a_name_without_a_file_is_found():
    text = "see rules/no_such_rule.NAME, backends/cbmc/gate.run_cbmc, backends/cbmc, build/rules/other and tests/test_no_such_test.py"
    assert _missing_modules_and_tests(text) == {"leanc/rules/no_such_rule", "tests/test_no_such_test"}
