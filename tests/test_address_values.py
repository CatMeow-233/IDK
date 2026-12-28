from __future__ import annotations

import re

import pytest
from enum_operand_support import SOURCE, converted, enum_context, is_refused_at
from front_end_words_support import cbmc_disagrees
from record_layout_support import HARNESS, HARNESS_FILE, SOURCE_FILE, layout_project, tally_source, without_the_operand_conversions

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.address_values import ADDRESS_VALUE
from leanc.rules.pointer_differences import FROM, TO

HEAD = f'# 1 "{SOURCE}"\n'
WORD = "typedef unsigned long word; struct item { char mark; int size; };\n"
ADDRESS_VALUES = {
    "int f(const char *p) { return ((unsigned long)p & 7) != 0; }": "(unsigned long)p",
    "int f(const char *p) { return ((word)(p + 1)) % 4; }": "(word)(p + 1)",
    "int f(int *p, int *q) { return (word)p < (word)q; }": "(word)p",
    "int f(void) { static int a[2]; return (int)(word)a; }": "(word)a",
    "int g(int); int f(int (*p)(int)) { return p != g ? (word)p >> 3 : 0; }": "(word)p",
    "int f(const char *p) { switch (p[0]) { case 1: return (word)p; default: return 0; } }": "(word)p",
    "int f(const char *p) { word n = 0; n = (__typeof__(n))p; return n & 3; }": "(__typeof__(n))p",
    "int f(const char *p) { return (__extension__ (word)p & 3) != 0; }": "(word)p",
    "int f(const char *p) { return ((word)++p & 3) != 1; }": "(word)++p",
    "int f(const char *p) { return ((unsigned long __attribute__((unused)))p & 3) != 0; }": "(unsigned long __attribute__((unused)))p",
    "int f(void) { return ((word)\"abcd\") % 4; }": "(word)\"abcd\"",
    "int f(const char *p) { word n = p; return n & 3; }": "p",
    "void __CPROVER_assume(_Bool); int hash(word); int f(const char *p) { return ((void)__CPROVER_assume, hash)((word)p); }": "(word)p",
    "void __CPROVER_assume(_Bool); int f(const char *p) { word n; __CPROVER_assume((n = (word)p & 7) < 8); return n; }": "(word)p",
    "void __CPROVER_assume(_Bool); int f(const char *p) { word n = 0; __CPROVER_assume((n += (word)p) != 0); return n & 7; }": "(word)p",
    "void __CPROVER_assume(_Bool); int kept(word); int f(const char *p) { __CPROVER_assume(kept((word)p)); return 0; }": "(word)p",
    "void __CPROVER_assume(_Bool); int f(const char *p, char *q) { __CPROVER_assume(q[(word)p & 1]++ == 0); return 0; }": "(word)p",
    "void __CPROVER_assume(_Bool); int f(const char *p) { __CPROVER_assume(({ word n = (word)p; n; }) & 1); return 0; }": "(word)p",
}
OTHER_CASTS = [
    "int f(const char *p, const char *q) { return (int)(p - q) + (p < q) + (p == 0) + !p + (int)p[0]; }",
    "int f(long n) { return (int)n + (unsigned char)(n + 1); }",
    "int f(void) { return (unsigned)(word)&((struct item *)0)->size; } enum { AT = (word)&((struct item *)0)->size };",
    "const void *f(const char *p) { return (const void *)((const short *)(const void *)p + 1); }",
    "void __CPROVER_assume(_Bool); int f(const char *p) { __CPROVER_assume(((word)p & 7) == 0); return p[0]; }",
]
_DIFFERENCE_RE = re.compile(rf"\(\{{ __auto_type {FROM} = \((\w+)\); __auto_type {TO} = +/\* - \*/ \((\w+)\); .*? \}}\)")
ALIGNED = "static int w_aligned(const unsigned char *at)\n{\n    return ((__SIZE_TYPE__)at & 3) == 0;\n}\n"
CALLED = "    unsigned total = w_tally("


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", ADDRESS_VALUES)
def test_an_address_used_as_a_number_is_refused_at_its_line(tmp_path, text):
    problem, _ = converted(enum_context(tmp_path), HEAD + WORD + text)
    assert is_refused_at(problem, 2, ADDRESS_VALUE.format(code=ADDRESS_VALUES[text])), problem


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", OTHER_CASTS)
def test_pointers_and_assumptions_about_addresses_are_accepted(tmp_path, text):
    result, _ = converted(enum_context(tmp_path), HEAD + WORD + text)
    assert _DIFFERENCE_RE.sub(r"\1 - \2", result) == HEAD + WORD + text, result


@pytest.mark.usefixtures("needs_clang", "needs_cbmc")
def test_cbmc_aligns_every_object_and_the_build_does_not(tmp_path):
    objects = "static char a[3]; static char b[3]; static char c[3]; static int at(const char *p) { return ((unsigned long)p & 3) != 0; }\n"
    assert cbmc_disagrees(tmp_path, f"{objects}static long probe(void) {{ return at(a) + at(b) + at(c) > 0; }}\n")


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_does_not_pass_code_for_an_unaligned_address(tmp_path, monkeypatch):
    source = tally_source(ALIGNED, "w_aligned(table) ? 0 : 9")
    refused = run_cbmc(layout_project(tmp_path / "refused", source=source))
    assert refused.outcome is Outcome.ERROR and f"{SOURCE_FILE}:4: " in refused.summary, refused.summary
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(layout_project(tmp_path / "as-written", source=source)).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize(("claim", "outcome"), [("LEANC_ASSUME", Outcome.PASS), ("assert", Outcome.ERROR)])
def test_the_harness_may_assume_an_alignment_and_not_assert_it(tmp_path, claim, outcome):
    harness = HARNESS.replace(CALLED, f"    {claim}(((size_t)table & 1) == 0);\n{CALLED}")
    result = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=harness))
    assert harness.count(claim + "(((size_t)") == 1 and result.outcome is outcome, result.summary
    assert (f"{HARNESS_FILE}:" in result.summary) is (outcome is Outcome.ERROR)
