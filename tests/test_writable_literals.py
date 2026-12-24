from __future__ import annotations

import re
import signal

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import run_in
from record_layout_support import HARNESS, HARNESS_FILE, SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.writable_literals import WRITABLE_LITERAL
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
DECLARED = (
    "int printf(const char *, ...); int fprintf(void *, const char *, ...); struct s { char *name; const char *text; }; "
    "void fill(char *); void show(const char *, ...); void read_all(const void *); struct t { char text[4]; }; struct t make(char *); struct t *pick(const char *); char (*row(const char *))[4];\n"
)
WRITABLE = {
    'void f(void) { char *p = "ab"; p[0] = 0; }': '"ab"',
    'void f(int k) { char *p; p = k ? "ab" : 0; fill(p); }': '"ab"',
    'char *f(void) { return "ab"; }': '"ab"',
    'void f(void) { fill("ab"); }': '"ab"',
    'void f(void) { fill((char *)"ab" + 1); }': '"ab"',
    'static char *names[] = {"ab"};': '"ab"',
    'static struct s made = {.name = "ab", .text = "cd"};': '"ab"',
    'void f(void) { "ab"[0] = 0; }': '"ab"',
    'void f(int k) { "ab"[k]++; }': '"ab"',
    'void f(int k) { fill(&"ab"[k]); }': '"ab"',
    'void f(void) { void *p = "ab"; fill(p); }': '"ab"',
    'void f(void) { show("%s", "ab"); }': '"ab"',
    'void f(void) { fill((show("cd"), ("ab"))); }': '"ab"',
    'int f(void) { return make("ab").text[0]; }': '"ab"',
    'int f(struct t a) { return (fill("ab"), a).text[0]; }': '"ab"',
    'void f(void) { char *p = __extension__ "ab"; p[0] = 0; }': '"ab"',
    'void f(void) { fill(__builtin_choose_expr(1, ("ab"), "cd")); }': '"ab"',
    'void f(int k) { fill(_Generic(k, int: "ab", default: 0)); }': '"ab"',
    'void f(void) { char(*p)[3] = &"ab"; (*p)[0] = 0; }': '"ab"',
}
READ_ONLY = [
    'const char *f(int k) { const char *p = "ab"; p = k ? "cd" : (show("x"), "ef"); return "gh" + 1; }',
    'static const char *const names[] = {"ab", "cd"}; static const struct s made = {.text = "ab"};',
    'int f(int k) { return "0123"[k & 3] + ("ab" == "cd") + sizeof "ab" + (k && "why"); }',
    'void f(void) { char p[] = "ab"; char q[4] = {"cd"}; p[0] = q[0]; fill(p); }',
    'void f(void) { read_all("ab"); const unsigned char *p = (const unsigned char *)"ab"; read_all(p); }',
    'void f(void) { printf("%s", "ab"); fprintf((void *)0, "%s %s", "ab", "cd"); (void)"ab"; }',
    'void f(int k) { __CPROVER_assert(k, "ab"); }',
    'int f(int k) { if ("ab") k++; while (!"cd") k--; for (; !k && "ef";) k = ("gh" ? 1 : 2); return ("not zero", k != 0); }',
    'static char rows[2][4]; void f(int k) { fill(rows["ab"[k] & 1]); fill((char[]){"ab"}); fill(pick("ab")->text); fill(*row("ab")); fill((&(struct t){"ab"})->text); }',
    'int f(void) { const char *p = __extension__ "ab"; show(__func__); return *"ab" + *p + *("cd" + 1); }',
]
WRITER = 'static unsigned w_first(unsigned level)\n{\n    char *digits = "0123";\n    if (level == 0xA7)\n        digits[0] = \'0\';\n    return 0;\n}\n'


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", WRITABLE)
def test_a_literal_behind_a_pointer_that_can_write_is_refused(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + DECLARED + text)
    assert is_refused_at(problem, 2, WRITABLE_LITERAL.format(code=WRITABLE[text])), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", READ_ONLY)
def test_a_literal_that_nothing_can_write_is_accepted(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + DECLARED + text)
    assert result == HEAD + DECLARED + text, result


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_drops_the_write_that_stops_the_compiled_program(tmp_path):
    (tmp_path / "unit.c").write_text('int main(void) { char *p = "ab"; p[0] = \'x\'; return p[0] == \'a\' ? 0 : 1; }\n', encoding="utf-8")
    checked = run_in(tmp_path, [str(find_cbmc()), "unit.c", "--pointer-check", "--bounds-check"])
    assert "VERIFICATION SUCCESSFUL" in checked.stdout and re.search(r"\[main\.pointer_dereference\.\d+\]", checked.stdout)
    assert run_in(tmp_path, [str(find_clang()), "-O0", "-o", "unit", "unit.c"]).returncode == 0
    assert run_in(tmp_path, ["./unit"]).returncode == -signal.SIGSEGV


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_a_write_to_a_literal(tmp_path, monkeypatch):
    source = tally_source(WRITER, "w_first(table[1])")
    refused = run_cbmc(layout_project(tmp_path / "refused", source=source))
    assert refused.outcome is Outcome.ERROR and f"{SOURCE_FILE}:4: the string literal" in refused.summary, refused.summary
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_messages_of_harness_assertions_are_no_writable_literals(tmp_path):
    harness = HARNESS.replace("assert(total <= 4u * 255u);", 'assert(total <= 4u * 255u && "the sum of four bytes");')
    assert run_cbmc(layout_project(tmp_path / "honest", source=tally_source(""), harness=harness)).outcome is Outcome.PASS
    writing = HARNESS.replace("    return 0;", '    char *note = "ab";\n    note[1] = 0;\n    return 0;')
    refused = run_cbmc(layout_project(tmp_path / "refused", source=tally_source(""), harness=writing))
    assert refused.outcome is Outcome.ERROR and f"{HARNESS_FILE}:" in refused.summary
