from __future__ import annotations

import time

import pytest
from front_end_words_support import EDITABLE, HARNESS, HEADER, cbmc_agrees, cbmc_disagrees, native_value, window_context
from record_layout_support import layout_project, layout_spec, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.front_end_words import FRONT_END_WORD_RULE_ID
from leanc.foundation.status import Outcome
from leanc.lang.c_lexer import CSource
from leanc.rules.c_rules import c_source_violations
from leanc.rules.front_end_words import FRONT_END_WORD_RULE, verified_text_word_sites
from leanc.rules.literal_escapes import ESCAPE_CHARACTER, LONG_OCTAL, NOT_OCTAL, UNSIGNED_CONSTANT, WITH_BRACES, escape_uses

UNSIGNED_CHAR = "-funsigned-char"
CHECKSUM = "static long probe(void) {{ static const char text[] = {literal}; unsigned sum = sizeof(text); for (unsigned i = 0; i < sizeof(text); i++) sum = sum * 31 + (unsigned char)text[i]; return (long)(sum % 1000003); }}\n"
VALUE = "static long probe(void) {{ return {constant}; }}\n"
MISREAD_IN_STRINGS = {
    r'"\1011"': (r"\101", LONG_OCTAL), r'"\08"': (r"\0", LONG_OCTAL), r'"\129"': (r"\12", LONG_OCTAL), r'"a\\\0123"': (r"\012", LONG_OCTAL),
    r'"\8"': (r"\8", NOT_OCTAL), r'"x\9"': (r"\9", NOT_OCTAL), r'"\e[0m"': (r"\e", ESCAPE_CHARACTER), r'"\\\E"': (r"\E", ESCAPE_CHARACTER),
    r'"\x{41}"': (r"\x{", WITH_BRACES), r'"\o{101}"': (r"\o{", WITH_BRACES), r'"\u{e9}"': (r"\u{", WITH_BRACES),
    r'"\N{LATIN SMALL LETTER E WITH ACUTE}"': (r"\N{", WITH_BRACES),
}
MISREAD_CONSTANTS = {r"'\1011'": r"\101", r"'\08'": r"\0", r"'\8'": r"\8", r"'\e'": r"\e"}
READ_ALIKE = [
    r'"\101"', r'"\0"', r'"\12a"', r'"\101" "1"', r'"\1" "2"', r'"\x1e" "1"', r'"\x01"', r'"\\101"', r'"\\\\8\\e"', r'"\033[1m"',
    r'"\a\b\f\n\r\t\v\\\'\"\?"', r'"a\0b"', r'"\u00e9\U0001F600\u20ac"', '"\u00e9"', r'"\377\200"', "{ '\\377', 'a', 0 }", r'"%d%%\n"',
]
SIGNED_CONSTANTS = [r"'\377'", r"'\xff'", r"'\x80'", "'a'", "'ab'", r"'\0'", r"'\177'", r"'\377a'", r"'\''"]
ABOVE_127 = [r"'\377'", r"'\200'", r"'\xff'", r"'\x80'", r"'\x0A5'"]
SAME_WITH_UNSIGNED_CHAR = ["'a'", r"'\177'", r"'\x7f'", r"'\0'", r"'\n'"]
HEADER_MARKER = f'# 1 "{HEADER}"\n'
SLOT = "static const unsigned char w_slots[4] = {{{values}}};\nstatic inline size_t w_slot(void)\n{{\n    return {index};\n}}\n"
LONG_OCTAL_SLOT = SLOT.format(values="1, 1, 1, 1", index=r'sizeof("\1011") * 3')
MANY = 200000
SCAN_BUDGET_S = 20


def uses(text: str, *, char_is_unsigned: bool = False) -> list[tuple[str, str]]:
    return [(use.word, use.what) for use in escape_uses(text, char_is_unsigned=char_is_unsigned)]


@pytest.mark.parametrize("literal", MISREAD_IN_STRINGS)
def test_an_escape_cbmc_reads_otherwise_is_found_at_its_backslash(literal):
    [use] = escape_uses(f"int a; char b[] = {literal};")
    assert (use.word, use.what) == MISREAD_IN_STRINGS[literal]
    assert f"int a; char b[] = {literal};"[use.offset :].startswith(use.word)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("literal", MISREAD_IN_STRINGS)
def test_cbmc_reads_another_string(tmp_path, literal):
    assert cbmc_disagrees(tmp_path, CHECKSUM.format(literal=literal))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("constant", MISREAD_CONSTANTS)
def test_cbmc_reads_another_character(tmp_path, constant):
    assert [word for word, _ in uses(constant)] == [MISREAD_CONSTANTS[constant]]
    assert cbmc_disagrees(tmp_path, VALUE.format(constant=constant))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_accepted_escapes_are_read_alike(tmp_path):
    for program, texts in ((CHECKSUM, READ_ALIKE), (VALUE, SIGNED_CONSTANTS)):
        for text in texts:
            assert uses(text) == []
            assert cbmc_agrees(tmp_path, program.format(literal=text, constant=text)), text


@pytest.mark.usefixtures("needs_clang")
def test_a_constant_above_127_is_refused_only_with_an_unsigned_char(tmp_path):
    for constant in ABOVE_127:
        assert uses(constant) == [] and uses(constant, char_is_unsigned=True) == [(constant, UNSIGNED_CONSTANT)]
        text = VALUE.format(constant=constant)
        assert native_value(tmp_path, text) < 0 < native_value(tmp_path, text, UNSIGNED_CHAR)
    for constant in SAME_WITH_UNSIGNED_CHAR:
        text = VALUE.format(constant=constant)
        assert uses(constant, char_is_unsigned=True) == [] and native_value(tmp_path, text) == native_value(tmp_path, text, UNSIGNED_CHAR)


def test_editable_code_is_searched_outside_its_comments():
    text = 'const char *w_a = "\\1011"; /* "\\1011" */\nconst char *w_b = "\\101" "1";\n'
    [found] = [v for v in c_source_violations(layout_spec(), EDITABLE, text) if v.rule == FRONT_END_WORD_RULE]
    assert found.line == 1 and LONG_OCTAL in found.message
    assert CSource(text).nocomment.count("1011") == 1


def test_a_system_header_of_the_verified_text_is_left_out():
    text = f'{HEADER_MARKER}# 1 "/usr/include/w.h" 1 3\nchar a[] = "\\e";\n# 2 "{HEADER}" 2\nchar b[] = "\\8";\n'
    assert [site.origin.line for site in verified_text_word_sites(text, lambda file: file == HEADER)] == [2]


def test_a_long_run_of_backslashes_is_read_within_the_budget():
    started = time.perf_counter()
    assert uses('"' + "\\" * MANY + '"') == [] and len(uses('"' + "\\e" * MANY + '"')) == MANY
    assert uses("'" + "\\x0" + "0" * MANY + "'", char_is_unsigned=True) == []
    assert time.perf_counter() - started < SCAN_BUDGET_S


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
@pytest.mark.parametrize(("place", "file"), [("header", HEADER), ("harness", HARNESS)])
def test_the_bounded_gate_does_not_pass_with_an_escape_cbmc_reads_otherwise(tmp_path, place, file):
    project = {"header": LONG_OCTAL_SLOT, "index": "w_slot()"} if place == "header" else {"harness": LONG_OCTAL_SLOT, "bound": "w_slot()"}
    result = run_cbmc(window_context(tmp_path, **project))
    assert result.outcome is not Outcome.PASS
    assert {d.location.file for d in result.diagnostics if d.rule_id == FRONT_END_WORD_RULE_ID} == {file}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
@pytest.mark.parametrize(("flags", "outcome"), [([], Outcome.PASS), ([UNSIGNED_CHAR], Outcome.INCONCLUSIVE)], ids=["signed", "unsigned"])
def test_the_gate_judges_a_character_constant_by_the_sign_of_char(tmp_path, flags, outcome):
    result = run_cbmc(layout_project(tmp_path, source=tally_source("#define W_LAST '\\377'\n", "W_LAST == -1 ? 0 : 0"), flags=flags))
    assert result.outcome is outcome, result.summary
    assert [d.location.file for d in result.diagnostics if d.rule_id == FRONT_END_WORD_RULE_ID] == [EDITABLE] * bool(flags)
