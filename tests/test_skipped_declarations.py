from __future__ import annotations

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at, refuted_forms

from leanc.rules.skipped_declarations import SKIPPED_DECLARATION

HEAD = f'# 1 "{SOURCE}"\n'
INPUT = "int nondet_int(void);\n"
JUMP_PAST_FIVE = "int c = nondet_int(); if (c == 3) goto in; int x = 5; in:"
USED_AFTER_A_SKIPPED_DECLARATION = {
    "int f(int c) {\nif (c) goto in; unsigned x = 5;\nin: return x == 5; }": 4,
    "int f(int c) {\nif (c) goto in; unsigned x; x = 5;\nin: return x == 5; }": 4,
    "int f(int c) {\nif (c) goto in; { int x[2] = {5, 5};\nin: return x[1]; } }": 4,
    "int f(int c) { switch (c) {\ncase 0:; int x = 1;\ncase 1: return x; default: return 0; } }": 4,
    "int f(int c) { switch (c) { int x, y;\ncase 0: x = 1; y = 2;\ncase 1: return x + y; default: return 0; } }": 3,
    "int f(int c) { switch (c) { case 0: { int x = 1;\n\ndefault: return x; } } return 0; }": 4,
    "int f(int c) { if (c) goto in; switch (c) { int x; case 0: x = 1;\n\nin: return x; } return 0; }": 4,
    "int f(int c) { if (c) goto in; for (int x = 1; x < 2; x++) {\n\nin: c += x; } return c; }": 4,
    "int f(int c) { if (c) goto in; { int x = 1; while (c < 9) { c += x;\n\nin: c++; } } return c; }": 4,
    "int f(int c) { if (c) goto in; int x = 1; back: c += x;\n\nin: if (c++ < 9) goto back; return c; }": 4,
    "int f(int c) { if (c == 3) goto in; for (int x = 5; x < 7; x++) { c++;\n\nin: c++; } return c; }": 4,
    "int f(int c) { if (c == 3) goto in; for (int x = 2, n = 5; n < 7; n += x) { c++;\n\nin: c++; } return c; }": 4,
    "int f(int c) { switch (c) { case 0: for (int x = 5; x < 7; x++) {\n\ncase 1: c++; } } return c; }": 4,
    "int f(int c) { for (int x = 5; x < 7; x++) {\n\nin: c++; } if (c < 90) goto in; return c; }": 4,
    "int f(int c) { if (c) goto in; int x = 1; first: c += x; second: if (c == 7) goto first; c++;\n\nin: if (c < 9) goto second; return c; }": 4,
    "int f(int c) { static void *to[] = {&&out, &&in}; goto *to[c & 1]; out: return 0; int x = 1;\n\nin: return x; }": 4,
}
HONEST_JUMPS = [
    "int f(int c) { int rc = 1; if (c) goto out; int x = c + 1; rc = x; out: return rc; }",
    "int f(int c) { int x = 0; if (c) goto in; x = 5; in: return x; }",
    "int f(int c) { switch (c) { case 0:; int x = 1; return x; case 1: return 2; default: return 0; } }",
    "int f(int c) { switch (c) { int x; case 0: x = 1; return x; case 1: x = 2; return x; default: return 0; } }",
    "int f(int c) { switch (c) { case 0: { int x = 1; return x; } case 1: { int x = 2; return x; } } return 0; }",
    "int f(int c) { again:; int x = c; if (x < 3) { c++; goto again; } return x; }",
    "int f(int c) { { again:; if (c == 3) goto in; int x = 5; c -= x; in: c--; if (c > 0) goto again; } return c; }",
    "int f(int c) { switch (c & 1) { case 0: for (; c > 0; c--) { int x = 5; c -= x; case 1: c--; } } return c; }",
    "int f(int c) { for (int i = 0; i < 3; i++) { int x = i; if (x == c) goto out; } out: return c; }",
    "int f(int c) { for (int x = 0; x < c; x++) { if (x == 3) goto next; c--; next:; } return c; }",
    "int f(int c) { if (c) goto in; static int x = 5; in: return x; }",
    "int f(int c) { if (c) goto in; int x = 5; c = x; in: return (int)sizeof x; }",
]
IN_A_SWITCH = {
    "switch (nondet_int()) { int x; case 0: x = 5; case 1: SAME }": True,
    "switch (nondet_int()) { int x = 5; case 0: SAME }": True,
    "switch (nondet_int()) { int x, y; case 0: x = 5; y = 5; case 1: SAME }": False,
    "switch (nondet_int()) { case 0:; int x = 5; case 1: SAME }": False,
}


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", USED_AFTER_A_SKIPPED_DECLARATION)
def test_a_variable_used_after_a_jump_past_its_declaration_is_refused_at_the_label(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + "\n" + text)
    assert is_refused_at(problem, USED_AFTER_A_SKIPPED_DECLARATION[text], SKIPPED_DECLARATION.format(name="x")), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", HONEST_JUMPS)
def test_jumps_that_skip_no_declaration_in_use_are_accepted(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + text)
    assert result == HEAD + text, result


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_gives_a_skipped_variable_the_value_of_its_declaration(tmp_path):
    program = f'{INPUT}int main(void) {{ {JUMP_PAST_FIVE} __CPROVER_assert(x == 5, "form 0"); return 0; }}\n'
    assert refuted_forms(tmp_path, program) == set()


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
@pytest.mark.parametrize("switch", IN_A_SWITCH)
def test_cbmc_moves_only_single_declarations_in_front_of_a_switch(tmp_path, switch):
    program = f'{INPUT}int main(void) {{ {switch.replace("SAME", "__CPROVER_assert(x == 5, %sform 0%s);" % (chr(34), chr(34)))} return 0; }}\n'
    is_arbitrary = refuted_forms(tmp_path, program) == {0}
    result, _ = converted(enum_context(tmp_path / "gate"), HEAD + program)
    assert is_arbitrary is IN_A_SWITCH[switch] and (result == HEAD + program) is is_arbitrary, result
