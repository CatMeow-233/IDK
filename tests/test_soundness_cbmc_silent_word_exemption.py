from __future__ import annotations

import json
import string

import pytest
from cbmc_words_support import (
    CLANG_BUILD_STANDARD,
    FIELD,
    SHAPES,
    cbmc_remarks,
    field_names,
    refused_by_cbmc,
    run_tool,
    symbols,
)

from leanc.backends.cbmc.preprocess import PREPROCESS_FLAG, without_banner
from leanc.backends.cbmc.silent_words import (
    ATTRIBUTE_HEAD_WINDOW,
    ATTRIBUTE_LINE_WINDOW,
    ATTRIBUTE_LIST_CHARACTERS,
    ATTRIBUTE_LIST_WINDOW,
    CBMC_DROPPED_WORDS,
    CBMC_STORAGE_WORDS,
    SILENT_WORD_RULE_ID,
    WordSite,
    silent_word_problem,
    silent_word_sites,
)
from leanc.toolchain.tools import find_cbmc, find_clang

EDITABLE = "src/w.c"
EDITABLE_MARKER = f'# 1 "{EDITABLE}"\n'
WHAT = f"cbmc --preprocess of {EDITABLE}"
PLAIN_NAME = "probe_plain"
DROPPED_WORDS = sorted(CBMC_DROPPED_WORDS)
DOCUMENTED_RULE_ID = "cbmc-silent-word"
DOCUMENTED_LIST_WINDOW = 256
DOCUMENTED_HEAD_WINDOW = 64
DOCUMENTED_LINE_WINDOW = 4096
LIST_MARKS = "_$,*+- \t\n"
LIST_ALPHABET = string.ascii_letters + string.digits + LIST_MARKS
LIST_BRACKETS = "()"
CHARACTERS_OUTSIDE_THE_LIST = sorted(set(string.printable) - set(LIST_ALPHABET) - set(LIST_BRACKETS))
ENTRY_AROUND_A_CHARACTER = "long v __attribute__((x{char}y, __aligned__(8)));\n"
HEAD = "__attribute__"
HEAD_WITH_BLANKS = "long v {head}{blanks}((__aligned__(8)));\n"
WIDEST_HEAD_GAP = ATTRIBUTE_HEAD_WINDOW - len(HEAD) - len("(")
UNDECLARED_CALL = "long probe_f(long x) { return undeclared_g(x); }\n"
TAG_BODIES = {"struct": "{ long a; long b; long c; }", "union": "{ long a; long b; long c; }", "enum": "{ probe_A }"}
TAGGED_OBJECT = "{keyword} {name} {body};\n{keyword} {name} probe_v;\n"
TAG_KEPT_FOR_THE_COMPILER = '_Static_assert(sizeof(probe_v) == sizeof({keyword} {name}), "the tag is kept");\n'
LAST_ENUMERATOR = "enum probe_e {{ probe_A, {name} }};\nenum probe_e probe_v;\n"
LAST_ENUMERATOR_KEPT_FOR_THE_COMPILER = '_Static_assert({name} == 1, "the enumerator is kept");\n'
ENUMERATOR_AFTER_A_QUOTED_HEAD = (
    'enum probe_e { probe_A = sizeof "__attribute__((", __aligned__ };\nenum probe_e probe_v;\n'
)
QUOTED_HEAD_ENUMERATOR_KEPT_FOR_THE_COMPILER = (
    '_Static_assert(__aligned__ == sizeof "__attribute__((" + 1, "the enumerator is kept");\n'
)
EXPRESSION_ALIGNED_MEMBER = "struct probe_s { char c; char v __attribute__((__aligned__(4 * 2))); };\n"
EXPRESSION_ALIGNED_FOR_THE_COMPILER = '_Static_assert(sizeof(struct probe_s) == 16, "aligned for the compiler");\n'
EXPRESSION_ALIGNED_FOR_CBMC = (
    'int main(void)\n{\n    __CPROVER_assert(sizeof(struct probe_s) == 2, "not aligned for cbmc");\n    return 0;\n}\n'
)
LITERAL_ALIGNED_MEMBER = "struct probe_s { char c; char v __attribute__((__aligned__(8))); };\n"
LITERAL_ALIGNED_FOR_CBMC = (
    'int main(void)\n{\n    __CPROVER_assert(sizeof(struct probe_s) == 16, "aligned for cbmc");\n    return 0;\n}\n'
)
CBMC_VERIFIED_EXIT = 0
PRAGMA_MACRO_ATTRIBUTE = (
    '#define W_NOTE _Pragma("w_note") __attribute__\n'
    "struct probe_s { long\n#pragma redefine_extname w_a w_b w_c W_NOTE\n((__aligned__)); long tail; };\n"
    "struct probe_s probe_v;\n"
)
PRAGMA_MACRO_FIELD = (
    '#define W_NOTE _Pragma("w_note") long tail;\n'
    "struct probe_s { long head;\n#pragma redefine_extname w_a w_b w_c W_NOTE\n};\nstruct probe_s probe_v;\n"
)
PRAGMA_MACRO_OPEN_LIST = (
    '#define W_NOTE _Pragma("w_note") __attribute__((unused,\n'
    "struct probe_s { long head;\n#pragma redefine_extname w_a w_b w_c W_NOTE\nlong a, __aligned__;\n};\n"
    "struct probe_s probe_v;\n"
)
THREE_FIELDS_FOR_THE_COMPILER = '_Static_assert(sizeof(struct probe_s) == 3 * sizeof(long), "three fields");\n'
LAST_OF_TWO_ALIGNMENTS = "struct probe_s { char c; char v __attribute__((__aligned__(8), __aligned__(2))); };\n"
LAST_OF_TWO_FOR_CBMC = (
    'int main(void)\n{\n    __CPROVER_assert(sizeof(struct probe_s) == 4, "the last one for cbmc");\n    return 0;\n}\n'
)
FIELD_KEPT_FOR_THE_COMPILER = '_Static_assert(sizeof(struct probe_s) == 2 * sizeof(long), "the field is kept");\n'
NO_TAIL_FOR_THE_COMPILER = '_Static_assert(sizeof(struct probe_s) == sizeof(long), "no second field");\n'
WORD_NAMED_FILE = "__w64.c"
USES_CBMC_REFUSES = {
    "initialised_variable": "long {name} = 1;\n",
    "function_name": "long {name}(void) {{ return 1; }}\n",
    "label": "long probe_f(void) {{ {name}: return 1; }}\n",
    "valued_enumerator": "enum probe_e {{ {name} = 1, probe_B }};\n",
}


def _words(code: str) -> list[str]:
    return [site.word for site in silent_word_sites(EDITABLE_MARKER + code)]


def _compiles(tmp_path, unit: str) -> bool:
    (tmp_path / "probe.c").write_text(unit, encoding="utf-8")
    return run_tool([find_clang(), CLANG_BUILD_STANDARD, "-fsyntax-only", "probe.c"], tmp_path).returncode == 0


def _cbmc_preprocessed(tmp_path, name: str, unit: str) -> str:
    (tmp_path / name).write_text(unit, encoding="utf-8")
    text = without_banner(run_tool([find_cbmc(), PREPROCESS_FLAG, name], tmp_path).stdout)
    assert text is not None
    return text


def test_the_documented_rule_id_alphabet_and_windows_are_the_ones_in_force():
    assert SILENT_WORD_RULE_ID == DOCUMENTED_RULE_ID
    assert ATTRIBUTE_LIST_CHARACTERS == frozenset(LIST_ALPHABET)
    assert ATTRIBUTE_LIST_WINDOW == DOCUMENTED_LIST_WINDOW
    assert ATTRIBUTE_HEAD_WINDOW == DOCUMENTED_HEAD_WINDOW
    assert ATTRIBUTE_LINE_WINDOW == DOCUMENTED_LINE_WINDOW


def test_each_diagnostic_is_an_error_of_the_documented_rule():
    problem = silent_word_problem(WHAT, EDITABLE, EDITABLE_MARKER + "long __w64;\n")
    assert problem is not None
    assert [(d.tool, d.rule_id, d.severity) for d in problem.diagnostics] == [("cbmc", DOCUMENTED_RULE_ID, "error")]


@pytest.mark.parametrize("char", LIST_MARKS, ids=[f"u{ord(char):04x}" for char in LIST_MARKS])
def test_each_list_character_before_the_attribute_name_keeps_it_accepted(char):
    assert _words(ENTRY_AROUND_A_CHARACTER.format(char=char)) == []


@pytest.mark.parametrize(
    "char", CHARACTERS_OUTSIDE_THE_LIST, ids=[f"u{ord(char):04x}" for char in CHARACTERS_OUTSIDE_THE_LIST]
)
def test_any_other_character_before_the_attribute_name_makes_it_reported(char):
    assert _words(ENTRY_AROUND_A_CHARACTER.format(char=char)) == ["__aligned__"]


@pytest.mark.parametrize(
    "code",
    [
        "long v __attribute__((unused __aligned__(8)));\n",
        "long v __attribute__((8 * __aligned__));\n",
        "long v __attribute__((x - __aligned__(8)));\n",
        "long v __attribute__((x $ __aligned__(8)));\n",
    ],
)
def test_an_attribute_name_must_follow_the_list_opening_or_a_comma(code):
    assert _words(code) == ["__aligned__"]


@pytest.mark.parametrize(
    "code",
    [
        "long v __attribute__ \t(\n ( __aligned__(8)));\n",
        "long v __attribute ((__aligned__(8)));\n",
        "long v __attribute(\n(\n__aligned__(8)));\n",
    ],
)
def test_an_attribute_head_may_hold_spaces_tabs_and_line_breaks(code):
    assert _words(code) == []


@pytest.mark.parametrize("blank", ["\f", "\v", "\r"], ids=["form_feed", "vertical_tab", "carriage_return"])
@pytest.mark.parametrize("head", ["__attribute__{blank}((", "__attribute__({blank}(", "__attribute__(({blank}"])
def test_any_other_blank_in_the_attribute_head_makes_the_name_reported(blank, head):
    assert _words(f"long v {head.format(blank=blank)}__aligned__(8)));\n") == ["__aligned__"]


def test_an_attribute_head_is_accepted_only_within_the_head_window():
    inside = HEAD_WITH_BLANKS.format(head=HEAD, blanks=" " * WIDEST_HEAD_GAP)
    beyond = HEAD_WITH_BLANKS.format(head=HEAD, blanks=" " * (WIDEST_HEAD_GAP + 1))
    assert _words(inside) == []
    assert _words(beyond) == ["__aligned__"]


def test_a_file_name_that_spells_a_listed_word_is_a_site_without_an_origin():
    assert silent_word_sites('# 1 "src/__w64.c"\nint probe_x;\n') == [WordSite("__w64", None)]


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_preprocessing_of_a_file_named_like_a_listed_word_is_refused(tmp_path):
    text = _cbmc_preprocessed(tmp_path, WORD_NAMED_FILE, "int probe_x;\n")
    sites = silent_word_sites(text)
    assert sites and set(sites) == {WordSite("__w64", None)}
    problem = silent_word_problem(WHAT, WORD_NAMED_FILE, text)
    assert problem is not None and [d.location.file for d in problem.diagnostics] == [WORD_NAMED_FILE]


@pytest.mark.usefixtures("needs_cbmc")
def test_the_remark_reader_sees_a_cbmc_warning(tmp_path):
    assert any("undeclared_g" in remark for remark in cbmc_remarks(tmp_path, UNDECLARED_CALL))


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("word", DROPPED_WORDS)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_cbmc_has_no_message_for_a_dropped_word(tmp_path, word, shape):
    assert cbmc_remarks(tmp_path, SHAPES[shape].format(name=word)) == []


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", DROPPED_WORDS)
@pytest.mark.parametrize("keyword", list(TAG_BODIES))
def test_cbmc_drops_a_tag_named_by_a_dropped_word_together_with_its_object(tmp_path, word, keyword):
    unit = TAGGED_OBJECT.format(keyword=keyword, name=word, body=TAG_BODIES[keyword])
    control = TAGGED_OBJECT.format(keyword=keyword, name=PLAIN_NAME, body=TAG_BODIES[keyword])
    assert _words(unit) == [word, word]
    assert _compiles(tmp_path, unit + TAG_KEPT_FOR_THE_COMPILER.format(keyword=keyword, name=word))
    assert "probe_v" in symbols(tmp_path, control)
    assert "probe_v" not in symbols(tmp_path, unit)
    assert cbmc_remarks(tmp_path, unit) == []


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", DROPPED_WORDS)
def test_cbmc_drops_a_last_enumerator_named_by_a_dropped_word(tmp_path, word):
    unit = LAST_ENUMERATOR.format(name=word)
    assert _words(unit) == [word]
    assert _compiles(tmp_path, unit + LAST_ENUMERATOR_KEPT_FOR_THE_COMPILER.format(name=word))
    assert PLAIN_NAME in json.dumps(symbols(tmp_path, LAST_ENUMERATOR.format(name=PLAIN_NAME)))
    assert word not in json.dumps(symbols(tmp_path, unit))
    assert cbmc_remarks(tmp_path, unit) == []


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", DROPPED_WORDS)
@pytest.mark.parametrize("use", list(USES_CBMC_REFUSES))
def test_cbmc_refuses_the_other_measured_uses_of_a_dropped_word(tmp_path, word, use):
    unit = USES_CBMC_REFUSES[use].format(name=word)
    assert _compiles(tmp_path, unit)
    assert not refused_by_cbmc(tmp_path, USES_CBMC_REFUSES[use].format(name=PLAIN_NAME))
    assert refused_by_cbmc(tmp_path, unit)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", sorted(CBMC_STORAGE_WORDS))
def test_cbmc_refuses_a_field_named_like_its_storage_keyword(tmp_path, word):
    unit = SHAPES[FIELD].format(name=word)
    assert _compiles(tmp_path, unit)
    assert refused_by_cbmc(tmp_path, unit)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_an_enumerator_after_a_string_that_spells_an_attribute_head_is_reported(tmp_path):
    assert _words(ENUMERATOR_AFTER_A_QUOTED_HEAD) == ["__aligned__"]
    assert _compiles(tmp_path, ENUMERATOR_AFTER_A_QUOTED_HEAD + QUOTED_HEAD_ENUMERATOR_KEPT_FOR_THE_COMPILER)
    table = symbols(tmp_path, ENUMERATOR_AFTER_A_QUOTED_HEAD)
    assert "probe_A" in json.dumps(table) and "__aligned__" not in json.dumps(table)
    assert cbmc_remarks(tmp_path, ENUMERATOR_AFTER_A_QUOTED_HEAD) == []


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_applies_the_accepted_attribute_name_on_a_member_with_a_number(tmp_path):
    assert silent_word_sites(LITERAL_ALIGNED_MEMBER) == []
    assert _compiles(tmp_path, LITERAL_ALIGNED_MEMBER + EXPRESSION_ALIGNED_FOR_THE_COMPILER)
    (tmp_path / "member.c").write_text(LITERAL_ALIGNED_MEMBER + LITERAL_ALIGNED_FOR_CBMC, encoding="utf-8")
    assert run_tool([find_cbmc(), "member.c"], tmp_path).returncode == CBMC_VERIFIED_EXIT


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_cbmc_ignores_the_accepted_attribute_name_on_a_member_with_an_expression(tmp_path):
    assert silent_word_sites(EXPRESSION_ALIGNED_MEMBER) == []
    assert _compiles(tmp_path, EXPRESSION_ALIGNED_MEMBER + EXPRESSION_ALIGNED_FOR_THE_COMPILER)
    (tmp_path / "member.c").write_text(EXPRESSION_ALIGNED_MEMBER + EXPRESSION_ALIGNED_FOR_CBMC, encoding="utf-8")
    assert run_tool([find_cbmc(), "member.c"], tmp_path).returncode == CBMC_VERIFIED_EXIT


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_a_macro_in_a_pragma_line_puts_an_attribute_head_into_the_preprocessed_text_only(tmp_path):
    assert _compiles(tmp_path, PRAGMA_MACRO_ATTRIBUTE + FIELD_KEPT_FOR_THE_COMPILER)
    text = _cbmc_preprocessed(tmp_path, "unit.c", PRAGMA_MACRO_ATTRIBUTE)
    assert silent_word_sites(text) == []
    assert field_names(symbols(tmp_path, text)) == ["tail"]
    assert run_tool(["gcc", "-std=gnu17", "-fsyntax-only", "unit.c"], tmp_path).returncode != 0


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_cbmc_takes_the_last_of_two_accepted_alignment_names_where_clang_takes_the_larger(tmp_path):
    assert silent_word_sites(LAST_OF_TWO_ALIGNMENTS) == []
    assert _compiles(tmp_path, LAST_OF_TWO_ALIGNMENTS + EXPRESSION_ALIGNED_FOR_THE_COMPILER)
    (tmp_path / "member.c").write_text(LAST_OF_TWO_ALIGNMENTS + LAST_OF_TWO_FOR_CBMC, encoding="utf-8")
    assert run_tool([find_cbmc(), "member.c"], tmp_path).returncode == CBMC_VERIFIED_EXIT


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_an_open_attribute_list_from_a_pragma_macro_is_not_reported_and_cbmc_cannot_parse_it(tmp_path):
    assert _compiles(tmp_path, PRAGMA_MACRO_OPEN_LIST + THREE_FIELDS_FOR_THE_COMPILER)
    text = _cbmc_preprocessed(tmp_path, "unit.c", PRAGMA_MACRO_OPEN_LIST)
    assert silent_word_sites(text) == []
    assert run_tool(["gcc", "-std=gnu17", "-fsyntax-only", "unit.c"], tmp_path).returncode == 0
    assert refused_by_cbmc(tmp_path, text)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_a_macro_in_a_pragma_line_puts_a_field_into_the_preprocessed_text_only(tmp_path):
    assert _compiles(tmp_path, PRAGMA_MACRO_FIELD + NO_TAIL_FOR_THE_COMPILER)
    text = _cbmc_preprocessed(tmp_path, "unit.c", PRAGMA_MACRO_FIELD)
    assert silent_word_sites(text) == []
    assert field_names(symbols(tmp_path, text)) == ["head", "tail"]
    assert run_tool(["gcc", "-std=gnu17", "-fsyntax-only", "unit.c"], tmp_path).returncode == 0
