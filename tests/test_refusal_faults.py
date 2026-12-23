from __future__ import annotations

import subprocess
import sys
import time

import pytest

from scripts import refusal_faults
from scripts.refusal_faults import SWITCH_MODULE, SWITCH_SOURCE, planted

MODULE = "leanc/rule.py"
JOBS = 2
OVERLAP_S = 0.05
RULE = '''from __future__ import annotations


class Reader:
    def name(self, text) -> str:
        if not text:
            raise ValueError(f"no name: {text!r}")
        return f"the name is {text}"


def problem(text) -> str | None:
    if text == "one" or text.startswith("two") or not text:
        return "this text is refused"
    elif text == "three":
        reason = "so is this one"
        return reason
    return None


def words(text) -> list[str]:
    found = [f"bad word {word}" for word in text.split() if word == "bad"]
    for word in text.split():
        found.append(f"counted {word}")
    if "!" not in text:
        return found
    return [*found, "a shout is refused"]


def count(text) -> int:
    if not text:
        return 0
    return len(text)


def shown(text) -> str:
    return f"the text {text} is refused"


def helped(text) -> list[str]:
    found = []
    if text == "bad":
        found.append(shown(text))
    return found
'''
REFUSALS = [
    f"{MODULE}:{place}"
    for place in (
        "Reader.name:6", "problem:12", "problem:12#2", "problem:12#3", "problem:14", "words:21", "words:23", "words:26",
        "helped:41",
    )
]
FAILING_TESTS = (
    "test_reader", "test_problem[one]", "test_problem[two]", "test_problem[]", "test_problem[three]",
    "test_words", "test_words", "test_words", "test_helped",
)
TESTS = '''import pytest

from leanc import rule


def test_reader():
    with pytest.raises(ValueError):
        rule.Reader().name("")


@pytest.mark.parametrize("text", ["one", "", "three", "two"])
def test_problem(text):
    assert rule.problem(text)


def test_words():
    assert rule.words("bad") == ["bad word bad", "counted bad"]
    assert len(rule.words("ok!")) == 2


def test_helped():
    assert rule.helped("bad") == ["the text bad is refused"]
'''
WEAKER_TESTS = TESTS.replace(', "two"', "").replace("    assert len(rule.words(\"ok!\")) == 2\n", "")
TESTS_THAT_STOP_WHEN_IMPORTED = """from leanc import rule

assert rule.problem("three")


def test_nothing():
    pass
"""
ONLY_AN_ALONE_TEST_FAILS = '''import os

import pytest

from leanc import rule


@pytest.mark.alone
def test_that_fails_with_any_fault():
    assert "LEANC_REFUSAL_OFF" not in os.environ


def test_that_needs_no_refusal():
    rule.problem("three")
'''
ONLY_REPEATED_OR_REORDERED_TESTS_FAIL = '''from leanc import rule

RAN = []


def test_that_runs_first():
    RAN.append(1)
    assert len(RAN) == 1


def test_that_needs_no_refusal():
    rule.problem("three")
    assert RAN
'''
TESTS_THAT_FAIL = """from leanc import rule


def test_that_fails_without_a_fault():
    assert not rule.problem("three")
"""


@pytest.fixture
def judged(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(refusal_faults, "REPO", tmp_path / "repo")

    def _judged(tests: str, *files: str) -> tuple[int, list[str]]:
        for path, text in {"leanc/__init__.py": "", MODULE: RULE, "tests/test_rule.py": tests}.items():
            (tmp_path / "repo" / path).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / "repo" / path).write_text(text)
        code = refusal_faults.main([MODULE, "--jobs", str(JOBS), "--tests", *(files or ["tests/test_rule.py"])])
        return code, capsys.readouterr().out.splitlines()

    return _judged


def test_every_refusal_is_planted_and_the_code_behaves_as_before(tmp_path):
    text, refusals = planted(RULE, MODULE)
    assert refusals == REFUSALS
    (tmp_path / f"{SWITCH_MODULE}.py").write_text(SWITCH_SOURCE)
    (tmp_path / "leanc").mkdir()
    (tmp_path / "leanc" / "__init__.py").write_text("")
    (tmp_path / MODULE).write_text(text)
    (tmp_path / "test_rule.py").write_text(TESTS)
    argv = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "test_rule.py"]
    assert subprocess.run(argv, cwd=tmp_path, capture_output=True, check=False).returncode == 0


def test_tests_that_need_every_refusal_give_exit_0(judged):
    code, lines = judged(TESTS)
    assert code == 0, lines
    assert lines[0] == f"{MODULE}: {len(REFUSALS)} refusals"
    for refusal, test in zip(REFUSALS, FAILING_TESTS, strict=True):
        assert any(line.startswith(f"noticed {refusal}: FAILED tests/test_rule.py::{test}") for line in lines), lines
    assert lines[-1] == f"REFUSAL FAULTS {len(REFUSALS)} refusals, 0 not noticed"


def test_an_unneeded_refusal_is_named_and_gives_exit_1(judged):
    code, lines = judged(WEAKER_TESTS)
    assert code == 1
    assert sorted(line for line in lines if line.startswith("NOT NOTICED")) == [
        f"NOT NOTICED {REFUSALS[2]}: not reached by any test",
        f"NOT NOTICED {REFUSALS[7]}: not reached by any test",
    ]


@pytest.mark.parametrize("tests", [ONLY_AN_ALONE_TEST_FAILS, ONLY_REPEATED_OR_REORDERED_TESTS_FAIL])
def test_a_test_that_would_fail_for_another_reason_notices_nothing(judged, tests):
    code, lines = judged(tests)
    assert code == 1 and f"NOT NOTICED {REFUSALS[4]}: no test fails without it" in lines


def test_no_more_fault_runs_than_jobs_at_the_same_time(judged, monkeypatch):
    running: list[str] = []
    counted: list[int] = []

    def record(root, selection, reached, refusal):
        running.append(refusal)
        counted.append(len(running))
        time.sleep(OVERLAP_S)
        running.remove(refusal)
        return True

    monkeypatch.setattr(refusal_faults, "_is_noticed", record)
    assert judged(TESTS)[0] == 0
    assert len(counted) == len(REFUSALS) and max(counted) <= JOBS


def test_a_fault_that_stops_pytest_without_a_failed_test_is_not_noticed(judged):
    code, lines = judged(TESTS_THAT_STOP_WHEN_IMPORTED)
    assert code == 1
    assert f"NOT NOTICED {REFUSALS[4]}: pytest exit 2: " in "\n".join(lines)


def test_a_fault_run_out_of_time_is_not_noticed(judged, monkeypatch):
    monkeypatch.setattr(refusal_faults, "FAULT_TIMEOUT_S", 0)
    code, lines = judged(TESTS)
    assert code == 1
    assert sum("timed out after 0 seconds" in line for line in lines) == len(REFUSALS), lines


def test_a_module_without_a_refusal_gives_exit_2(judged, capsys):
    judged(TESTS_THAT_FAIL)
    assert refusal_faults.main([MODULE, "leanc/__init__.py", "--tests", "tests/test_rule.py"]) == 2
    assert capsys.readouterr().out.splitlines()[-1].endswith("finds no refusal in leanc/__init__.py")


def test_a_pytest_that_cannot_be_started_gives_exit_2(judged, monkeypatch):
    monkeypatch.setattr(sys, "executable", "/nonexistent/python")
    code, lines = judged(TESTS)
    assert code == 2 and "could not run" in lines[-1]


@pytest.mark.parametrize("tests", [TESTS_THAT_FAIL, "def test_reaches_no_refusal():\n    pass\n"])
def test_a_run_that_says_nothing_gives_exit_2(judged, tests):
    code, lines = judged(tests)
    assert code == 2 and "could not run" in lines[-1]


def test_only_a_module_path_inside_the_copy_is_changed(judged, tmp_path):
    judged(TESTS_THAT_FAIL)
    module = tmp_path / "repo" / MODULE
    for path in (str(module), f"leanc/../{MODULE}", "leanc/none.py", "tests/test_rule.py"):
        with pytest.raises(SystemExit) as stopped:
            refusal_faults.main([path, "--tests", "tests/test_rule.py"])
        assert stopped.value.code == 2
    assert module.read_text() == RULE
    assert not (tmp_path / "repo" / f"{SWITCH_MODULE}.py").exists()
