from __future__ import annotations

import time

import pytest
from front_end_words_support import EDITABLE, HARNESS, HEADER, cbmc_agrees, cbmc_disagrees, window_context

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.front_end_words import FRONT_END_WORD_RULE_ID
from leanc.foundation.status import Outcome
from leanc.lang.c_lexer import CSource
from leanc.rules.c_text import UNREADABLE_LIST
from leanc.rules.front_end_words import FRONT_END_WORD_RULE, editable_word_findings, verified_text_word_sites
from leanc.rules.typeof_operands import SHIFT_IN_A_SIZE, typeof_uses

DECLARATIONS = """
struct item { char mark; short pair[2]; unsigned char low; _Bool set; struct { long wide; } in; };
static struct item one; static struct item *at = &one; static struct item copy(void) { return one; }
static unsigned char low = 3; static signed char tiny = 2; static short pair[2]; static unsigned word = 5; static long wide = 7;
static float half = 0.5f; static double most = 9.5; static int grid[2][3]; static const char *text = "text";
static _Bool is_set(void) { return 1; } static char letter(int c) { return (char)c; } static int (*step)(int);
"""
TYPE_OF = "{{ typedef __typeof__({operand}) T; T *p = 0; found = 100 * found + 10 * sizeof(T) + ({value}); (void)p; }}"
AS_A_NUMBER = "((T)-1 < 0) * 4 + ((T)6 == 6) * 2 + ((T)0.5 > 0)"
NUMBERS = [
    "low", "one.mark", "at->low", "one.pair[1]", "at->in.wide", "copy().low", "copy().pair[0]", "pair[low > 1]", "*pair", "grid[1][2]",
    "**grid", "(low)", "((tiny))", "+low", "-tiny", "~low", "low + tiny", "low * word", "tiny - wide", "low / half", "word % tiny",
    "low & tiny", "tiny | wide", "low ^ 1", "low << wide", "tiny >> word", "half + 1", "half * most", "is_set()", "letter(low > 1)",
    "(*letter)(1)", "step(low && 1)", "(char)word", "(unsigned char)(low > 1)", "(short)1 + 1", "sizeof(low)", "sizeof low + 1",
    "&pair[1] - pair", "text - text", "'a'", "1u", "0x80000000", "2147483648", "100000000000", "1ull", "1.0f", "1.5", ".5f + 1",
    "\"text\"[0]", "*\"text\"", "unsigned", "const signed char", "long long", "_Bool", "__typeof__(low + 1)", "__extension__ low",
    "__extension__ (low + 1)", "is_set() + is_set()", "((struct item *)0)->low", "*&low",
]
OBJECTS = [
    "one", "*at", "at", "&one.pair", "one.pair", "pair", "grid", "grid[1]", "&grid[1]", "text", "\"text\"", "copy()", "int (*)[3]",
    "struct item", "const char *", "short [7]", "step", "&letter", "pair + 1", "&pair", "(unsigned char *)at", "*(int (*)[3])grid",
]
REFUSED = {
    "low > 1": ">", "low == tiny": "==", "low != 1": "!=", "low <= 1": "<=", "low >= 1": ">=", "low < 1": "<", "!low": "!",
    "low && 1": "&&", "low || 0": "||", "low ? low : tiny": "?", "low ?: tiny": "?", "(low > 1)": ">", "-(low > 1)": ">",
    "__extension__ (low > 1)": ">", "(0, pair)": ",", "__builtin_choose_expr(1, pair, 0)": "__builtin_choose_expr",
    "low = 1": "=", "low += 1": "+=", "low++": "++", "--low": "--", "({ low; })": "{", "(char){1}": "{",
}
NARROW_TYPED = ["low > 1", "low == tiny", "!low", "low && 1", "low || 0", "low ? low : low", "low ?: low", "__extension__ (low > 1)"]
ARRAYS = ["(0, pair)", "__builtin_choose_expr(1, pair, 0)"]
SHIFTED_SIZES = ["char (*)[5 + ((1 << 33) < 0)]", "char [sizeof(char [1 >> 40])]", "__typeof__(char [1 << 33]) *"]
MANY = 20000
SCAN_BUDGET_S = 20
LONG_TEXTS = {
    "side_by_side": ("__typeof__(low + 1) a; " * MANY, 0),
    "in_each_other": ("__typeof__(" * MANY + "low" + ")" * MANY, 0),
    "each_refused": ("__typeof__(" * MANY + "low > 1" + ")" * MANY, 1),
    "without_an_end": ("__typeof__(" * MANY, 1),
    "words_only": ("typeof " * MANY, 0),
}
HEADER_MARKER = f'# 1 "{HEADER}"\n'
LEVEL_HEADER = "static inline size_t w_slot(void)\n{\n    unsigned char level = 1;\n    __typeof__(level > 0) slot = 3;\n    return slot * 3;\n}\n"


def refused_tokens(code: str) -> list[str]:
    return [use.what for use in typeof_uses(code, [])]


@pytest.mark.parametrize("operand", [*NUMBERS, *OBJECTS])
def test_an_operand_whose_type_both_tools_read_alike_is_accepted(operand):
    assert refused_tokens(f"__typeof__({operand}) a;") == []


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_gives_every_accepted_operand_the_type_of_the_build(tmp_path):
    for name, operands, value in (("numbers", NUMBERS, AS_A_NUMBER), ("objects", OBJECTS, "sizeof(*(T *)p) & 1")):
        for start in range(0, len(operands), 8):
            body = " ".join(TYPE_OF.format(operand=operand, value=value) for operand in operands[start : start + 8])
            text = f"{DECLARATIONS}static long probe(void) {{ unsigned long found = 0; {body} return (long)(found % 1000000007); }}\n"
            assert cbmc_agrees(tmp_path, text), (name, operands[start : start + 8])


@pytest.mark.parametrize("operand", REFUSED)
def test_an_operand_with_another_operator_is_refused(operand):
    [what] = refused_tokens(f"static int a; __typeof__({operand}) b; int c;")
    assert f"`{REFUSED[operand]}` in its operand" in what


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("operand", [*NARROW_TYPED, *ARRAYS])
def test_cbmc_gives_a_refused_operand_another_type(tmp_path, operand):
    body = f"__typeof__({operand}) v[1]; found = sizeof(v);" if operand in ARRAYS else f"__typeof__({operand}) v = 600; found = v;"
    assert cbmc_disagrees(tmp_path, f"{DECLARATIONS}static long probe(void) {{ long found; {body} return found; }}\n")


@pytest.mark.parametrize("operand", SHIFTED_SIZES)
def test_a_shift_in_an_array_size_is_refused(operand):
    assert SHIFT_IN_A_SIZE in refused_tokens(f"__typeof__({operand}) b;")


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_gives_a_shifted_size_another_value(tmp_path):
    body = f"static char all[64]; __typeof__({SHIFTED_SIZES[0]}) at = (void *)all; return (char *)(at + 1) - all;"
    assert cbmc_disagrees(tmp_path, f"static long probe(void) {{ {body} }}\n")


def test_the_operand_is_shown_and_each_typeof_is_judged_on_its_own():
    code = "typeof(f(low > 1)) a; __typeof(__typeof__(low > 1) *) b; __typeof__ (low + (tiny || 1)) c; int typeof_low, typeof;"
    assert [(use.word, use.offset) for use in typeof_uses(code, [])] == [
        ("__typeof__(low > 1)", code.index("__typeof__")), ("__typeof__ (low + (tiny || 1))", code.index("__typeof__ (")),
    ]


@pytest.mark.parametrize("line", ["#pragma once", '# 5 "a)b.c"', "??)", "'", '"'])
def test_an_operand_that_reaches_an_unreadable_line_is_refused(line):
    [site] = verified_text_word_sites(f"{HEADER_MARKER}__typeof__(low +\n{line}\n1) a;\n", lambda file: file == HEADER)
    assert UNREADABLE_LIST in site.message


def test_code_with_unmatched_brackets_is_left_to_the_compiler():
    assert refused_tokens("__typeof__(low]] + 1) a; __typeof__(low > 1) b;")[-1].startswith("a type that CBMC can read otherwise")


def test_editable_code_is_judged_as_written_and_after_expansion():
    found = editable_word_findings(CSource("#define W_MOST(a, b) ({ __typeof__(a) x = (a); x > (b) ? x : (b); })\nint r = W_MOST(1 + 2, 4);\n"))
    assert found == []
    [found] = editable_word_findings(CSource("int r = ({ __typeof__(a > b) x = (a > b); x; });\n"), " after macro expansion")
    assert found.rule == FRONT_END_WORD_RULE and found.message.startswith("'__typeof__(a > b)' after macro expansion is a type that CBMC")


@pytest.mark.parametrize("shape", sorted(LONG_TEXTS))
def test_long_operands_are_read_within_the_budget(shape):
    text, count = LONG_TEXTS[shape]
    started = time.perf_counter()
    assert len(refused_tokens(text)) == count
    assert time.perf_counter() - started < SCAN_BUDGET_S


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
@pytest.mark.parametrize(
    ("project", "file"),
    [
        ({"header": LEVEL_HEADER, "index": "w_slot()"}, HEADER),
        ({"source": LEVEL_HEADER, "index": "w_slot()"}, EDITABLE),
        ({"harness": LEVEL_HEADER, "bound": "w_slot() + 1"}, HARNESS),
    ],
    ids=["header", "editable", "harness"],
)
def test_the_bounded_gate_does_not_pass_with_a_typeof_cbmc_reads_otherwise(tmp_path, project, file):
    result = run_cbmc(window_context(tmp_path, **project))
    assert result.outcome is Outcome.INCONCLUSIVE and result.failures == [], result.summary
    assert {d.location.file for d in result.diagnostics if d.rule_id == FRONT_END_WORD_RULE_ID} == {file}
