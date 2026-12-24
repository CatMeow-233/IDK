from __future__ import annotations

import pytest

from scripts.corpus_calls import REPO
from scripts.corpus_rules import EXIT_NAMED, EXIT_UNNAMED, main, rule_ids

from corpus_support import make_projects, pin_entry, write_pins

RULES_SOURCE = '''
WORD_RULE_ID = "odd-word"
FRAME_RULE: str = "FRAME"
TEXT_RULE = "a sentence is no rule id"
CODE_RULES = {"INLINE_ASM": "text", "naked": "INLINE_ASM", **OTHER_RULES}
KIND_RULE_BY_OUTCOME = {"bad": "bad-kind"}


def found(rule):
    return [Diagnostic(rule_id="literal-rule"), Diagnostic(rule_id=rule)]
'''
SOURCE_RULES = {"odd-word", "FRAME", "INLINE_ASM", "bad-kind", "literal-rule"}


@pytest.fixture
def repo(tmp_path):
    (tmp_path / "leanc").mkdir()
    (tmp_path / "leanc" / "rules.py").write_text(RULES_SOURCE, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    make_projects(tmp_path, ["atk/a", "atk/b"])
    refused = pin_entry("COUNTEREXAMPLE_FOUND", 13, "attack")
    write_pins(tmp_path, {key: refused | {"reasons": ["cbmc:odd-word", "integrity:INLINE_ASM"]} for key in ("atk/a", "atk/b")})
    return tmp_path


def _codes(repo) -> str:
    return "\n".join(repr(code) for code in rule_ids(repo / "leanc") if code not in SOURCE_RULES)


def test_rule_ids_are_read_from_constants_arguments_and_tables(repo):
    found = rule_ids(repo / "leanc")
    assert SOURCE_RULES <= set(found) and "contract_rejected" in found
    assert not {"a sentence is no rule id", "naked", "bad", "tool_error"} & set(found)


def test_the_listing_counts_projects_and_test_files_and_names_what_nothing_names(repo, capsys):
    test = repo / "tests" / "test_rules.py"
    test.write_text(f"assert found == WORD_RULE_ID, 'integrity:FRAME:src/a.c:1'\n{_codes(repo)}\n", encoding="utf-8")
    assert main(repo) == EXIT_UNNAMED
    lines = capsys.readouterr().out.splitlines()
    assert {"odd-word: projects=2 test-files=1", "INLINE_ASM: projects=2 test-files=0", "FRAME: projects=0 test-files=1"} <= set(lines)
    assert lines[-1] == "named by no project and no test: bad-kind, literal-rule"
    test.write_text(test.read_text() + "names = ['bad-kind', 'literal-rule', 'a literal-rule here']\n", encoding="utf-8")
    assert main(repo) == EXIT_NAMED
    assert capsys.readouterr().out.splitlines()[-1] == "named by no project and no test: none"


def test_every_rule_id_of_leanc_is_named_by_a_project_or_a_test(capsys):
    assert main(REPO) == EXIT_NAMED, capsys.readouterr().out.splitlines()[-1]
