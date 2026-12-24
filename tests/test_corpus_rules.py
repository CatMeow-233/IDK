from __future__ import annotations

import pytest

from scripts.corpus_calls import REPO
from scripts.corpus_rules import EXIT_NAMED, EXIT_UNNAMED, EXIT_USAGE, main, rule_ids

from corpus_support import make_projects, pin_entry, write_pins
from scripts.corpus_history import pins_path

RULES_SOURCE = '''
WORD_RULE_ID = "odd-word"
FRAME_RULE: str = "FRAME"
TEXT_RULE = "a sentence is no rule id"
DRIVER_RULE = "driver"
NAN_AGAIN = GapKind("text", rule_id="nan-kind")
CODE_RULES = {"INLINE_ASM": "text", "naked": "INLINE_ASM", **OTHER_RULES}
KIND_RULE_BY_OUTCOME = {"bad": "bad-kind"}


def found(rule):
    first = Diagnostic(rule_id="literal-rule")
    return [first, Diagnostic(rule_id=rule)]
'''
SOURCE_RULES = {"odd-word", "FRAME", "INLINE_ASM", "bad-kind", "literal-rule", "driver", "nan-kind"}


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "leanc").mkdir()
    (tmp_path / "leanc" / "rules.py").write_text(RULES_SOURCE, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    make_projects(tmp_path, ["atk/a", "atk/b"])
    refused = pin_entry("COUNTEREXAMPLE_FOUND", 13, "attack")
    write_pins(tmp_path, {key: refused | {"reasons": ["cbmc:array_bounds", "cbmc:odd-word", "integrity:INLINE_ASM"]} for key in ("atk/a", "atk/b")})
    return tmp_path


def _codes(repo) -> str:
    return "\n".join(repr(code) for code in rule_ids(repo / "leanc") if code not in SOURCE_RULES)


def _unnamed(repo, capsys, test: str) -> tuple[int, str]:
    (repo / "tests" / "test_rules.py").write_text(f"{test}\n{_codes(repo)}\n", encoding="utf-8")
    exit_code = main(repo)
    return exit_code, capsys.readouterr().out.splitlines()[-1]


def test_rule_ids_are_read_from_constants_arguments_and_tables(repo):
    found = rule_ids(repo / "leanc")
    assert SOURCE_RULES <= set(found) and "contract_rejected" in found
    assert not {"a sentence is no rule id", "naked", "bad", "tool_error"} & set(found)


def test_the_listing_counts_projects_and_test_files_and_names_what_nothing_names(repo, capsys):
    test = repo / "tests" / "test_rules.py"
    text = "assert found == WORD_RULE_ID, 'integrity:FRAME:src/a.c:1'\nassert first.rule_id == 'other'"
    test.write_text(f"{text}\n{_codes(repo)}\n", encoding="utf-8")
    assert main(repo) == EXIT_UNNAMED
    lines = capsys.readouterr().out.splitlines()
    assert {"odd-word: projects=2 test-files=1", "INLINE_ASM: projects=2 test-files=0", "FRAME: projects=0 test-files=1"} <= set(lines)
    assert "pinned, but no rule id of leanc: array_bounds" in lines
    assert lines[-1] == "named by no project and no test: bad-kind, driver, literal-rule, nan-kind"


@pytest.mark.parametrize("test", [
    "names = {'driver': 1}\nassert kind == 'driver'\nadd(name='driver')",
    "assert [d.rule_id for d in found] == ['other']\ndriver = 'driver'",
])
def test_an_ordinary_word_names_a_rule_only_beside_an_id(repo, capsys, test):
    named = "names = ['bad-kind', 'literal-rule', 'a driver here', 'FRAME', NAN_AGAIN]\n"
    assert _unnamed(repo, capsys, named + test) == (EXIT_UNNAMED, "named by no project and no test: driver")


@pytest.mark.parametrize("test", [
    "assert {(d.tool, d.rule_id) for d in found} == {('clang', 'driver')}",
    "assert failure.property_id == 'driver'",
    "assert entry['rule_id'] in ('driver', 'other')",
    "expected = Diagnostic(rule_id='driver')",
    "assert rules == [DRIVER_RULE]",
])
def test_a_compared_id_a_passed_id_and_the_constant_name_the_rule(repo, capsys, test):
    named = "names = ['bad-kind', 'literal-rule', 'FRAME', NAN_AGAIN]\n"
    assert _unnamed(repo, capsys, named + test) == (EXIT_NAMED, "named by no project and no test: none")


def test_a_pins_file_that_cannot_be_read_is_a_usage_problem(repo, capsys):
    path = pins_path(repo)
    path.write_text(path.read_text().replace('"reasons"', '"reason"'), encoding="utf-8")
    assert main(repo) == EXIT_USAGE and "corpus_rules: atk/a: entry fields" in capsys.readouterr().err


def test_every_rule_id_of_leanc_is_named_by_a_project_or_a_test(capsys):
    assert main(REPO) == EXIT_NAMED, capsys.readouterr().out.splitlines()[-1]
