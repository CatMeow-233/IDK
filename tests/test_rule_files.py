from __future__ import annotations

import re
import subprocess
from fnmatch import fnmatch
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
OPENING_CHARACTERS = 102
HEAD_MARK = "---\n"
RULE_MARK = "- "
SEE_MARK = "- see "
NO_RULE_FILE_MARK = "- in no `paths`, exactly these"
FILES = [path.relative_to(REPO) for folder in ("leanc", "scripts", "tests") for path in (REPO / folder).rglob("*") if path.is_file() and not {"__pycache__", "fixtures"} & set(path.parts)]
MODULES = {path.as_posix() for path in FILES if path.parts[0] == "leanc" and path.suffix == ".py" and path.name != "__init__.py"}
PACKAGES = {path.parent.name for path in FILES if path.name == "__init__.py"} | {"scripts"}
ENDS_OF_PATHS = {"/".join(path.with_suffix("").parts[start:]) for path in FILES for start in range(len(path.parts))}
TESTS = {name for path in FILES if path.parts[0] == "tests" for name in (path.stem, *re.findall(r"def (test_\w+)", (REPO / path).read_text(encoding="utf-8")))}
MODULE_RE = re.compile(rf"(?<![\w/.<\-])((?:leanc/)?(?:(?:{'|'.join(sorted(PACKAGES - {'leanc'}))})/)+[a-z]\w*)(?![\w*<{{\-]|/[\w*<])")
TEST_RE = re.compile(r"(?<![\w/*])(?:tests/)?(test_\w+)(?![\w*])")
RULE_FILE_RE = re.compile(rf"{re.escape(RULES_DIR)}/[\w\-]+\.md")
INDEX_ENTRY_RE = re.compile(rf"^- ({RULE_FILE_RE.pattern}): (.+)$", re.MULTILINE)
SEE_RE = re.compile(rf"{re.escape(SEE_MARK)}({RULE_FILE_RE.pattern}): `(.+)`")
LINE_REFERENCE_RE = re.compile(r"\(line (?!above|below)([^()*/:;]+)\)")
TOPICS_RE = re.compile(r": ([a-z][a-z*\-]+(?:, [a-z][a-z*\-]+)*)(?: \([^)]*\))?\.$|\(([a-z]+(?:-[a-z]+)+)\)", re.MULTILINE)
every_rule_file = pytest.mark.parametrize("name", sorted(RULE_TEXTS))


def _head_and_lines(name: str) -> tuple[dict, list[str]]:
    before, head, rules = RULE_TEXTS[name].split(HEAD_MARK, 2)
    assert before == ""
    return yaml.safe_load(head), rules.splitlines()


def _rules(name: str) -> list[str]:
    return [line for line in _head_and_lines(name)[1] if line.startswith(RULE_MARK) and not line.startswith(SEE_MARK)]


def _files(globs: list[str]) -> set[str]:
    return {path.relative_to(REPO).as_posix() for glob in globs for path in REPO.glob(glob)}


def _loads_for(name: str) -> set[str]:
    return _files(_head_and_lines(name)[0]["paths"])


def _missing_modules_and_tests(text: str) -> set[str]:
    modules = {name for name in MODULE_RE.findall(text) if name.rpartition("/")[2] not in PACKAGES}
    return (modules - ENDS_OF_PATHS) | (set(TEST_RE.findall(text)) - TESTS)


def _modules_of_an_index_entry(entry: str) -> list[str]:
    groups = [group.split() for group in entry.rpartition("; ")[2].split(", ")]
    return [f"{first.rpartition('/')[0]}/{name}" for first, *others in groups for name in (first.rpartition("/")[2], *others)]


def _outside_the_paths(pattern: str, loads: set[str]) -> set[str]:
    matched = {path.as_posix() for path in FILES if path.name != "__init__.py" and (path.match(pattern) or path.with_suffix("").match(pattern))}
    return matched - loads if matched else {pattern}


def _opens_no_rule(name: str) -> bool:
    return not any(name.replace("`", "") in rule[:OPENING_CHARACTERS].replace("`", "") for file in RULE_TEXTS for rule in _rules(file))


def _topics_of_the_root(text: str) -> set[str]:
    return {topic for behind, inside in TOPICS_RE.findall(text) for topic in (behind or inside).split(", ")}


def _is_no_topic(topic: str) -> bool:
    return not any(fnmatch(name, f"{RULES_DIR}/{topic}.md") for name in RULE_TEXTS)


def test_the_root_file_stays_below_its_limits():
    assert len(ROOT_TEXT) < ROOT_CHARACTERS
    assert len(ROOT_TEXT.splitlines()) < ROOT_LINES


def test_the_index_of_the_root_file_names_every_rule_file_once():
    assert sorted(name for name, _ in INDEX_ENTRY_RE.findall(ROOT_TEXT)) == sorted(RULE_TEXTS)


@pytest.mark.parametrize(("name", "entry"), INDEX_ENTRY_RE.findall(ROOT_TEXT))
def test_an_index_entry_names_only_modules_that_load_its_file(name, entry):
    loads = _loads_for(name)
    assert {module: outside for module in _modules_of_an_index_entry(entry) if (outside := _outside_the_paths(module, loads))} == {}


def test_every_module_loads_a_rule_file_or_stands_in_the_list_of_those_without():
    listed = next(line for line in ROOT_TEXT.splitlines() if line.startswith(NO_RULE_FILE_MARK))
    without = _files(re.findall(r"leanc/[\w/*]+\.py", listed)) & MODULES
    assert MODULES - set().union(*map(_loads_for, RULE_TEXTS)) == without


@every_rule_file
def test_a_rule_file_stays_below_the_length_at_which_it_is_cut(name):
    assert len(RULE_TEXTS[name]) < RULE_FILE_CHARACTERS


@every_rule_file
def test_every_path_of_a_rule_file_matches_a_tracked_file(name, needs_git):
    head, _ = _head_and_lines(name)
    assert list(head) == ["paths"] and head["paths"]
    listed = subprocess.run(["git", "ls-files", "-z"], cwd=REPO, capture_output=True, text=True, check=True)
    tracked = set(listed.stdout.split("\0"))
    assert [glob for glob in head["paths"] if not _files([glob]) & tracked] == []


@every_rule_file
def test_what_a_rule_file_names_exists(name):
    _, lines = _head_and_lines(name)
    text = "\n".join(lines)
    assert _missing_modules_and_tests(text) == set()
    assert set(RULE_FILE_RE.findall(text)) <= set(RULE_TEXTS) - {name}


@every_rule_file
def test_a_reference_to_a_rule_leads_to_its_opening(name):
    _, lines = _head_and_lines(name)
    for line in (line for line in lines if line.startswith(SEE_MARK)):
        target, names = SEE_RE.fullmatch(line).groups()
        assert [opening for opening in names.split("`, `") if not any(rule.startswith(f"{RULE_MARK}{opening}") for rule in _rules(target))] == []
    assert [reference for reference in LINE_REFERENCE_RE.findall("\n".join(lines)) if _opens_no_rule(reference)] == []


def test_what_the_root_file_names_exists():
    assert _missing_modules_and_tests(ROOT_TEXT) == set()
    assert {topic for topic in _topics_of_the_root(ROOT_TEXT) if _is_no_topic(topic)} == set()


def test_a_name_that_leads_nowhere_is_found():
    text = "see rules/no_such_rule.NAME, leanc/rules/gone.py, cbmc/gone, scripts/gone.py, backends/cbmc/gate.run_cbmc, backends/cbmc, build/cbmc/other, test_gone and tests/test_gone_*"
    assert _missing_modules_and_tests(text) == {"rules/no_such_rule", "leanc/rules/gone", "cbmc/gone", "scripts/gone", "test_gone"}
    assert _topics_of_the_root("- a short form: lean, no-such-topic.\n- b (wp-runs)") == {"lean", "no-such-topic", "wp-runs"}
    assert _is_no_topic("no-such-topic") and not _is_no_topic("wp-*")
    assert _opens_no_rule("no such line") and not _opens_no_rule("private names")
    assert _outside_the_paths("rules/no_such_rule", set()) == {"rules/no_such_rule"}
    assert _outside_the_paths("cbmc/gate", {"leanc/backends/cbmc/gate.py"}) == set()
