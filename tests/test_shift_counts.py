from __future__ import annotations

import re

import pytest
from front_end_words_support import cbmc_agrees, cbmc_disagrees
from record_layout_support import HEADER_FILE, PLAIN_HEADER, SIGNATURE, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import implicit_int, run_cbmc
from leanc.backends.cbmc.implicit_int import SHIFT_COUNT_CONSEQUENCE, SHIFT_COUNT_RULE_ID, SHIFT_NOT_CHECKED, parse_gcc_diagnostics
from leanc.foundation.status import Outcome
from leanc.rules.hidden_shifts import shifts_in_operand_enums

OVER = "h.c:3:9: warning: left shift count >= width of type [-Wshift-count-overflow]"
NEGATIVE = "h.c:4:9: error: right shift count is negative [-Werror=shift-count-negative]"
WIDER_THAN_THE_TYPE = "h.c:5:9: warning: result of '3 << 31' requires 34 bits to represent [-Wshift-overflow=]"
PROBE = "{before}\nstatic long probe(void)\n{{\n    return {value};\n}}\n"
UNLIKE_CLANG = {
    "enum { SPAN = 1 << 32 };": "SPAN",
    "enum { WIDTH = 40, SPAN = 1 << WIDTH };": "SPAN",
    "static int chosen(int x) { switch (x) { case 1 << 32: return 1; default: return 0; } }": "chosen(-2147483647 - 1)",
    "enum { KEPT = _Alignof(enum { SPAN = 1 << 32 }) };": "SPAN",
}
LIKE_CLANG = {
    "enum { SPAN = 1 << 31, WIDE = 1ull << 40 > 5, DOWN = 1u >> 31 };": "SPAN + WIDE + DOWN",
    "enum { TOP = 8 * sizeof(long) - 1 }; static const unsigned long high = 1ul << TOP;": "high >> 60",
    "enum { SPAN = 3 << 31, LOW = -1 << 3 };": "SPAN + LOW",
}
REFUSED = {
    "an enumerator": ("enum { SPAN = 1 << 32 };", "SPAN < 0 ? 9 : 0", f"{SOURCE_FILE}:2"),
    "a case label": (next(text for text in UNLIKE_CLANG if "case" in text), "chosen(-2147483647 - 1) * 9", f"{SOURCE_FILE}:2"),
    "an enum inside an operand": ("\nenum { KEPT = _Alignof(enum { SPAN = 1 << 32 }) };", "SPAN < 0 ? 9 : 0", f"{SOURCE_FILE}:3"),
}
IN_AN_OPERAND = [
    "int k = sizeof(enum { A = 1 << 40 });", "int k = 0 ? (enum { A = (1 << 40) })0 : 0;", "int k = _Alignof(struct { enum { A = 1 >> 40 } m; });",
    "int k = sizeof(enum tag <% A = 1 << 40 %>);", "int k = _Alignof(enum __attribute__((packed)) { A = 1 << 2 });",
]
OUTSIDE_AN_OPERAND = [
    "enum { A = 1 << 3, B = (1 << 4) };", "int f(void) { return ({ enum { A = 1 << 3 }; A; }) + sizeof(int) * (1 << 2); }",
    "int f(enum e x) { return (x) << 3; }", "int k = sizeof(struct { enum e x; int a[1 << 2]; });", 'int k = sizeof(enum { A }) + sizeof("<<{");',
    "enum e f(int a) { return (enum e)(a << 1); }", ") } ] enum { A = 1 << 2 };",
]
NO_MATCH_RE = re.compile(r"(?!)")


def test_gcc_messages_about_a_shift_count_are_told_apart():
    parsed = parse_gcc_diagnostics("\n".join([OVER, NEGATIVE, WIDER_THAN_THE_TYPE]))
    assert parsed.shift_counts == (OVER.rsplit(" [", 1)[0], NEGATIVE.rsplit(" [", 1)[0])
    assert parsed.errors == () and parsed.implicit_int == () and not parsed.unrecoverable


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("before", UNLIKE_CLANG)
def test_cbmc_gives_an_over_wide_constant_shift_another_value(tmp_path, before):
    assert cbmc_disagrees(tmp_path, PROBE.format(before=before, value=UNLIKE_CLANG[before]))


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("before", LIKE_CLANG)
def test_a_count_inside_the_width_has_one_value(tmp_path, before):
    assert cbmc_agrees(tmp_path, PROBE.format(before=before, value=LIKE_CLANG[before]))


@pytest.mark.parametrize("code", IN_AN_OPERAND)
def test_a_shift_of_an_enum_inside_an_operand_is_found(code):
    [offset] = shifts_in_operand_enums(code)
    assert code[offset : offset + 2] in ("<<", ">>")


@pytest.mark.parametrize("code", OUTSIDE_AN_OPERAND)
def test_any_other_shift_is_left_to_gcc(code):
    assert list(shifts_in_operand_enums(code)) == []


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("case", REFUSED)
def test_the_bounded_gate_does_not_pass_an_over_wide_constant_shift(tmp_path, monkeypatch, case):
    declarations, index, place = REFUSED[case]
    source = tally_source(declarations, index)
    result = run_cbmc(layout_project(tmp_path / "checked", source=source))
    assert result.outcome is Outcome.INCONCLUSIVE and place in result.summary and SHIFT_COUNT_CONSEQUENCE in result.summary, result.summary
    [found] = [item for item in result.diagnostics if item.rule_id == SHIFT_COUNT_RULE_ID]
    assert f"{found.location.file}:{found.location.line}" == place
    assert (SHIFT_NOT_CHECKED in found.message) == ("operand" in case)
    monkeypatch.setattr(implicit_int, "_SHIFT_COUNT_TAG_RE", NO_MATCH_RE)
    monkeypatch.setattr(implicit_int, "shifts_in_operand_enums", lambda text: ())
    assert run_cbmc(layout_project(tmp_path / "unchecked", source=source)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_protected_header_is_checked_and_a_valid_shift_passes(tmp_path):
    header = PLAIN_HEADER.replace(SIGNATURE, "enum { W_SPAN = 1 << 32 };\n" + SIGNATURE)
    result = run_cbmc(layout_project(tmp_path / "header", source=tally_source(""), header=header))
    assert result.outcome is Outcome.INCONCLUSIVE and f"{HEADER_FILE}:4" in result.summary, result.summary
    valid = tally_source("enum { W_SPAN = 1 << 31, W_KEPT = sizeof(enum { W_NONE }) };", "W_SPAN < 0 ? 0 : 9")
    passed = run_cbmc(layout_project(tmp_path / "valid", source=valid))
    assert passed.outcome is Outcome.PASS and passed.details["implicit_int_check"]["shift_counts"] == [], passed.summary
