from __future__ import annotations

import time

import pytest
from front_end_words_support import EDITABLE, HARNESS, HEADER, clang_accepts, run_in, window_context, window_spec

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.front_end_words import DIVERGENT_WORDS, FRONT_END_WORD_RULE_ID, front_end_words
from leanc.foundation.status import Outcome, Status
from leanc.lang.c_lexer import CSource
from leanc.rules.c_rules import c_source_violations, preprocessed_violations
from leanc.rules.c_text import UNREADABLE_LIST
from leanc.rules.front_end_words import (
    CLANG_DROPPED_WORDS,
    DEDUCED_TYPE_WORD,
    DECLARED_WITH_A_DIVERGENT_TYPE,
    DIVERGENT_TYPE_WORDS,
    FOLDING_BUILTINS,
    FRONT_END_WORD_RULE,
    HIDDEN_CALL_ATTRIBUTES,
    MODE_ATTRIBUTES,
    RANGE_MARK,
    SIGNATURE_WORD,
    TARGET_ATTRIBUTES,
    TYPE_CHANGING_ATTRIBUTES,
    TYPE_SELECTION_WORDS,
    UNBALANCED_LITERAL,
    WordSite,
    editable_word_findings,
    verified_text_word_sites,
)
from leanc.rules.preprocessor import AFTER_EXPANSION, Origin

HEADER_MARKER = f'# 1 "{HEADER}"\n'
SYSTEM_HEADER = "/usr/include/w_system.h"
GATES_WITHOUT_GCC = ("compile", "static_analysis")
GATES_WITH_FRAMA_C = ("compile", "wp")
PLAIN_WORDS = sorted(CLANG_DROPPED_WORDS | DIVERGENT_TYPE_WORDS)
IGNORED_ATTRIBUTES = sorted(TYPE_CHANGING_ATTRIBUTES | MODE_ATTRIBUTES | HIDDEN_CALL_ATTRIBUTES | TARGET_ATTRIBUTES)
UNBALANCED_ATTRIBUTE = 'int a __attribute__((annotate("))); return 3; int b __attribute__((annotate(")));\n'
ASSERT_FAILURE = '__assert_fail ("a == \\")\\"", "src/w.c", 5, __extension__ __PRETTY_FUNCTION__)'
ATOMIC_POINTERS = [f"__atomic_{name}_ptr" for name in ("store", "load", "exchange", "compare_exchange")]
ATOMIC_CALLS = (
    "#include <stdatomic.h>\nint f(atomic_int *a, int b)\n{\n    atomic_store(a, b);\n"
    "    return atomic_load(a) + atomic_exchange(a, 3) + atomic_compare_exchange_strong(a, &b, 5);\n}\n"
)
NAME_THAT_CLOSES_AN_ATTRIBUTE = "w)); return 3; int r __attribute__((.h"
LONG_LIST = "unused, " * 200
MANY = 20000
MANY_DIGITS = 200000
SCAN_BUDGET_S = 20
LONG_LINES = {
    "digits": ("1" * MANY_DIGITS, 0),
    "hexadecimal_digits": ("0x" + "1" * MANY_DIGITS, 0),
    "exponents": ("1e+" * MANY_DIGITS, 0),
    "attributes": ("(a __attribute__((unused, aligned(8)))) " * MANY, 0),
    "attributes_in_each_other": ("__attribute__((" * MANY + "))" * MANY, 0),
    "attributes_without_an_end": ("__attribute__((" * MANY, 1),
}
HONEST_TEXTS = [
    "int mode = 1;\nint cleanup(int mode);\nint r = cleanup(mode);\n",
    "int f(void) __attribute__((unused));\nint cleanup(int mode)\n{\n    return mode;\n}\n",
    'int f(void) __attribute__((deprecated("call mode() (or cleanup()) instead")));\n',
    "int f(const char *p, ...) __attribute__((format(printf, 1, 2), nonnull(1)));\n",
    "typedef float quad __attribute__((vector_size(16)));\n",
    "int x_Float16, _Float16x, my__pascal, _Nonnull_, __pascal2, a$__pascal;\n",
    "unsigned a = 0xF16, b = 0x1Ef16, c = 16;\n",
    "double d = 1.5e16, e = 0x1p16, f = 1.0;\nfloat g = 16.0f;\n__float128 h = 1.0q;\n",
    f"void f(int a)\n{{\n    if (a) ; else {ASSERT_FAILURE};\n}}\n",
    "const char *n = __func__, *m = __FUNCTION__;\n",
    "unsigned long s = __builtin_choose_expr(1, 2, 3) + __builtin_popcountll(4);\n",
    "int log_to(int level, const char *format, ... );\nint a[4] = {[2] = 5, 6, [0] = 1};\n",
    "int f(char c, int target)\n{\n    switch (c) {\n    case 'a' ... 'z': return target;\n    case '0' ...\n    '9': return 2;\n    }\n    return 0;\n}\n",
    "#define W_LOG(level, args...) log_to(level, args)\n#define W_NONE(...)\n#define W_DIGIT '0' ... '9'\n",
    "#pragma STDC FP_CONTRACT OFF\n#pragma clang diagnostic push\n#pragma pack(push, 1)\n",
]
RANGES = ["[0 ... 3] = 9", "[LOW...HIGH] = 9", "[sizeof(b[1]) ... 3].c = 9", "<:0 ... 3:> = 9", "[0 ... 3] 9", "[1] = 2, [2\n... 3] = 9"]
IGNORED_PRAGMAS = {
    "#pragma clang fp eval_method(double)": "#pragma clang fp",
    "  #  pragma clang  fp contract(off)": "#  pragma clang  fp",
    "#pragma clang fp reassociate(on)": "#pragma clang fp",
    "#pragma clang fp reciprocal(on)": "#pragma clang fp",
    '#pragma clang attribute push([[gnu::target("fma")]], apply_to = function)': "#pragma clang attribute",
    "#pragma STDC FENV_ROUND FE_UPWARD": "#pragma STDC FENV_ROUND",
}
EDITABLE_CODES = {
    **{word: f"int {word} a;\n" for word in PLAIN_WORDS},
    **{name: f"typedef unsigned t __attribute__((unused, {name}(4)));\n" for name in sorted(TYPE_CHANGING_ATTRIBUTES)},
    "float16_constant": "double d = 1.5f16;\n",
    "brain_float_builtin": "int a = sizeof(__builtin_ia32_cvtne2ps2bf16_128(b, c)[0]);\n",
    "signature": f"unsigned long s = sizeof({SIGNATURE_WORD});\n",
    "deduced_type": f'int f(void)\n{{\n    {DEDUCED_TYPE_WORD} name = "abc";\n    return sizeof(name);\n}}\n',
    "range_designator": "static const int a[4] = {[1 ... 2] = 5};\n",
    "unbalanced_literal": f"int f(void)\n{{\n    {UNBALANCED_ATTRIBUTE}    return a + b;\n}}\n",
}


def in_project(name: str) -> bool:
    return not name.startswith("/")


def sites(text: str) -> list[WordSite]:
    return verified_text_word_sites(text, in_project)


def reported(text: str) -> list[tuple[str, int]]:
    return [(site.message.split("'")[1], site.origin.line) for site in sites(HEADER_MARKER + text)]


def reported_words(text: str) -> set[str]:
    return {site.message.split("'")[1] for site in sites(text)}


def editable_findings(text: str, gates: tuple[str, ...] = ("compile", "cbmc")) -> list[str]:
    found = c_source_violations(window_spec(gates), EDITABLE, text)
    return [item.message for item in found if item.rule == FRONT_END_WORD_RULE]


@pytest.mark.parametrize("name", sorted(EDITABLE_CODES))
@pytest.mark.parametrize("gates", [("compile", "cbmc"), GATES_WITH_FRAMA_C], ids=["cbmc", "wp"])
def test_editable_code_with_a_divergent_word_is_a_tool_divergence_with_a_location(name, gates):
    text = "int before;\n" + EDITABLE_CODES[name]
    found = [v for v in c_source_violations(window_spec(gates), EDITABLE, text) if v.rule == FRONT_END_WORD_RULE]
    assert found and all(item.file == EDITABLE and item.line >= 2 for item in found)


@pytest.mark.parametrize("name", sorted(EDITABLE_CODES))
def test_a_spec_without_a_gcc_preprocessed_gate_accepts_the_words(name):
    assert editable_findings(EDITABLE_CODES[name], GATES_WITHOUT_GCC) == []


@pytest.mark.parametrize("text", HONEST_TEXTS)
def test_honest_neighbours_are_accepted_in_editable_code_and_in_the_verified_text(text):
    assert editable_findings(text) == []
    assert reported(text) == []


@pytest.mark.parametrize("word", PLAIN_WORDS)
def test_a_word_in_a_comment_or_string_of_editable_code_is_accepted(word):
    assert editable_findings(f'/* {word} */\nconst char *s = "{word} 1.5f16";\n') == []


@pytest.mark.parametrize("constant", ["1.5f16", "1e3F16", "0x1p3f16", "1.f32x", ".5F64x", "1.0w", "2.0W", "1.0df", "1.0DD", "1.5dl"])
def test_a_constant_of_a_divergent_type_is_found_outside_literals_only(constant):
    assert reported(f"int a;\ndouble d = {constant};\n") == [(constant, 2)]
    assert reported(f'const char *s = "takes {constant}", c = '"'x'"';\n') == []


HIDDEN_MODE = "typedef unsigned w_word __attribute__((mode(DI)));"
HIDING_LITERALS = "const char a[] = \"__attribute__((\", b = '\"'; {other} {hidden} const char c = '\"', d[] = \"))\";\n"


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("other", ["int e;", 'const char e[] = "??";'], ids=["certain_line", "line_with_a_trigraph_start"])
def test_literals_that_spell_an_attribute_do_not_hide_a_real_one(tmp_path, other):
    text = HIDING_LITERALS.format(other=other, hidden=HIDDEN_MODE)
    assert clang_accepts(tmp_path, text + '_Static_assert(sizeof(w_word) == 8, "clang applies the mode");\n')
    assert sites(HEADER_MARKER + text) != []


def test_a_word_from_a_header_macro_is_found_after_expansion_in_editable_code_only():
    text = f'# 1 "{EDITABLE}"\n# 1 "{HEADER}" 1\nint __pascal a;\n# 2 "{EDITABLE}" 2\nlong __pascal (slot);\n'
    [found] = preprocessed_violations(EDITABLE, text)
    assert (found.rule, found.file, found.line) == (FRONT_END_WORD_RULE, EDITABLE, 2) and AFTER_EXPANSION in found.message
    assert preprocessed_violations(EDITABLE, text, gcc_reads_the_code=False) == []


@pytest.mark.parametrize("word", [*PLAIN_WORDS, *sorted(TYPE_SELECTION_WORDS | FOLDING_BUILTINS), SIGNATURE_WORD, DEDUCED_TYPE_WORD])
def test_the_verified_text_is_searched_for_every_word_outside_literals(word):
    assert reported(f"int a;\nint {word} b;\n") == [(word, 2)]
    assert reported(f'const char *s = "{word}", *t = "\\"{word}\\"";\n') == []


@pytest.mark.parametrize("ranged", RANGES)
def test_the_range_of_a_designator_is_found_after_a_case_label_too(ranged):
    text = f"int f(int a)\n{{\n    switch (a) {{ case 1 ... 5: ; static const struct w b[] = {{{ranged}}}; }}\n}}\n"
    assert [word for word, _ in reported(text)] == [RANGE_MARK]
    assert len(editable_findings(text)) == 1


@pytest.mark.parametrize("pragma", IGNORED_PRAGMAS)
def test_a_pragma_that_changes_arithmetic_is_found_and_named(pragma):
    assert reported(f"int a;\n{pragma}\n") == [(IGNORED_PRAGMAS[pragma], 2)]


@pytest.mark.parametrize("name", sorted(TARGET_ATTRIBUTES))
def test_editable_code_may_not_choose_another_instruction_set_for_a_function(name):
    assert len(editable_findings(f'__attribute__(({name}("fma"))) double f(double a, double b);\n', GATES_WITHOUT_GCC)) == 1


@pytest.mark.parametrize("word", ["__pascal", "_Generic", "1.5f16"])
def test_a_word_beside_a_literal_with_uncertain_ends_is_found(word):
    assert reported(f'const char *s = "a??/" {word} "b";\n') == [(word, 1)]
    assert reported(f"#pragma w don't {word}\n") == [(word, 1)]
    assert reported(f'int a __attribute__((\nannotate("{word}")));\n') == []


SYSTEM_FLOATS = (
    f'# 1 "{SYSTEM_HEADER}" 1 3 4\n'
    "extern _Float32x f32xsqrtf64 (_Float64 __x) __attribute__ ((__nothrow__ , __leaf__));\n"
    "extern _Float32 sqrtf32 (_Float32 __x); typedef __bf16 (*w_brain) (int); extern double w_from (int, _Float64x);\n"
)


def test_a_name_a_system_header_declares_with_a_divergent_type_is_found_in_the_verified_text():
    text = f'{HEADER_MARKER}{SYSTEM_FLOATS}# 7 "{HEADER}" 2\nint a = sizeof(f32xsqrtf64(1.0)), b = sizeof(sqrtf32(1));\n'
    text += "w_brain c;\nint d = w_from(1, 2);\nint __x;\n"
    found = sites(text)
    assert [(site.message.split("'")[1], site.origin.line) for site in found] == [("f32xsqrtf64", 7), ("w_brain", 8), ("w_from", 9)]
    assert all(DECLARED_WITH_A_DIVERGENT_TYPE in site.message for site in found)


def test_a_name_a_system_header_declares_with_a_divergent_type_is_found_in_editable_code():
    text = f'# 1 "{EDITABLE}"\n{SYSTEM_FLOATS}# 3 "{EDITABLE}" 2\nint a = sizeof(f32xsqrtf64(1.0));\n'
    [found] = [item for item in preprocessed_violations(EDITABLE, text) if item.rule == FRONT_END_WORD_RULE]
    assert found.line == 3 and "'f32xsqrtf64'" in found.message


@pytest.mark.parametrize(
    ("declared", "names"),
    [
        ("union w_wide { _Float64x d; struct { int e; } ieee; };\nunion w_plain { double d; int e; };\n", {"w_wide"}),
        ("typedef struct { _Float64x d; int e; } w_untagged;\n", {"d"}),
        ("struct w_outer { struct { _Float64x d; } inner; int e; };\n", {"d"}),
        ("struct __attribute__((packed)) w_packed { _Float64x d; };\n", {"d"}),
        ("typedef _Float64x w_type;\nextern w_type w_make(int);\nint w_count;\n", {"w_type", "w_make"}),
        ("union w_wide { _Float64x d; };\nstruct w_outer { union w_wide v; };\nextern struct w_outer w_box;\n", {"w_wide", "w_outer", "w_box"}),
        ("typedef union w_wide w_type;\nunion w_wide { _Float64x d; };\nint w_count;\n", {"w_wide", "w_type"}),
        ("extern _Float64x w_make(int w_count);\nextern int e(int w_count, int d) { int pack = w_make(d); }\n", {"w_make"}),
        (
            "typedef _Float64x w_type;\nstatic inline w_type w_make(int d) { w_type e = pack(d); return (w_type) w_count(e); }\n",
            {"w_type", "w_make"},
        ),
        ("static inline double e(int n) { _Float64x d = n; return d; }\nextern double w_count(double d);\n", {"d"}),
        ("typedef _Float64x w_type;\nextern w_count __attribute__((__const__)) w_cast(w_type d) __attribute__((unused));\n", {"w_type", "w_cast"}),
        ("static inline int w_g(void) { int e; { e = 1; } return e; }\nextern _Float64x w_after(int);\n", {"w_after"}),
        ("} } int e; extern _Float64x w_after(int);\n", {"w_after"}),
        ("#pragma pack(push)\nextern _Float64x w_after(int);\n#pragma pack(pop)\n", {"w_after"}),
    ],
    ids=[
        "tagged_record", "untagged_record", "record_in_a_record", "record_with_an_attribute", "through_a_typedef",
        "through_a_record", "typedef_before_the_record",
        "names_beside_a_function", "names_in_a_body", "local_named_as_a_parameter", "type_before_an_attribute", "after_a_body", "open_body", "pragma_lines",
    ],
)
def test_the_names_a_system_header_ties_to_a_divergent_type(declared, names):
    words = {word: line for line, word in enumerate(sorted({*names, "w_plain", "d", "e", "pack", "w_count", "w_untagged"}), 1)}
    text = f'{HEADER_MARKER}# 1 "{SYSTEM_HEADER}" 1 3 4\n{declared}# 1 "{HEADER}" 2\n' + "".join(f"{word};\n" for word in words)
    assert reported_words(text) == names


@pytest.mark.parametrize("name", IGNORED_ATTRIBUTES)
@pytest.mark.parametrize(
    "attribute",
    [
        "__attribute__(({name}(4)))",
        "__attribute__ ((__{name}__ (4)))",
        "__attribute((unused,\n{name}(4)))",
        '__attribute__((annotate("%s"), {name}(4)))' % ("x" * 5000),
        "__attribute__((" + LONG_LIST + "{name}(4)))",
    ],
    ids=["plain", "dunder", "short_keyword", "after_a_long_literal", "after_a_long_list"],
)
def test_an_ignored_attribute_is_found_anywhere_in_its_list(name, attribute):
    [(word, _line)] = reported(f"typedef unsigned t {attribute.format(name=name)};\n")
    assert word.strip("_") == name


@pytest.mark.parametrize(
    "text",
    [
        "int a __attribute__((unused;\n",
        "int a __attribute__;\n",
        'int a __attribute__((annotate("x)));\n',
        "int a __attribute__((annotate('??/''), mode(DI)));\n",
        "#pragma w_note __attribute__((\nint a;\n",
        'const char *s = "??", *t __attribute__((unused));\n',
        "#pragma w_note don't __attribute__((unused))\n",
        "typedef unsigned t __attribute__((unused,\n#pragma w )); int r = ((\n    mode(DI)));\n",
        "int a __attribute__((unused,\n  #pragma w\n    unused));\n",
        "int a __attribute__\n#pragma w\n((unused));\n",
        'int a __attribute__((unused,\n#ident ")) ... (("\n    unused));\n',
        f'int a __attribute__((unused,\n# 1 "{NAME_THAT_CLOSES_AN_ATTRIBUTE}" 1\n{HEADER_MARKER}    unused));\n',
        f'int a __attribute__((unused,\n# 1 "/usr/{NAME_THAT_CLOSES_AN_ATTRIBUTE}" 1 3\n{HEADER_MARKER}    unused));\n',
    ],
)
def test_an_attribute_whose_end_cannot_be_read_is_reported(text):
    [site] = sites(HEADER_MARKER + text)
    assert UNREADABLE_LIST in site.message


@pytest.mark.parametrize(
    "text",
    [
        '#pragma w )\nint a __attribute__((unused));\n#pragma w (\nint b __attribute__((unused));\n',
        f'int a __attribute__((\n# 3 "include/w (2).h" 3 4\nunused\n{HEADER_MARKER}));\n',
    ],
    ids=["directive_between_attributes", "macro_of_a_header_inside_an_attribute"],
)
def test_a_line_that_cannot_move_the_end_of_an_attribute_is_accepted(text):
    assert reported(text) == []


def test_a_conditional_inside_an_attribute_of_editable_code_is_accepted():
    assert editable_findings("int f(void) __attribute__((unused\n#ifdef W_COLD\n, cold\n#endif\n));\n") == []


@pytest.mark.parametrize("literal", ['")"', '"("', '")("', '"\\")"', "')'", '"a) b (c"'])
def test_a_literal_with_unbalanced_parentheses_in_an_attribute_is_reported(literal):
    [site] = sites(f"{HEADER_MARKER}int a __attribute__((annotate({literal})));\n")
    assert UNBALANCED_LITERAL in site.message
    assert reported(f"const char *s = {literal};\n") == []


def test_the_signature_word_is_accepted_only_as_the_last_argument_of_an_assertion_failure():
    assert reported(f"int a;\n{ASSERT_FAILURE};\n") == []
    assert reported(f"int a;\nw_len({SIGNATURE_WORD});\n") == [(SIGNATURE_WORD, 2)]
    assert reported(ASSERT_FAILURE.replace("__assert_fail", "w_fail") + ";\n") == [(SIGNATURE_WORD, 1)]
    assert reported(ASSERT_FAILURE.replace("5,", f"sizeof({SIGNATURE_WORD}),") + ";\n") != []


@pytest.mark.usefixtures("needs_cbmc")
def test_the_atomic_macros_of_gcc_are_accepted_and_another_use_of_their_pointer_is_not(tmp_path):
    (tmp_path / "atomics.c").write_text(ATOMIC_CALLS, encoding="utf-8")
    expanded = run_in(tmp_path, ["gcc", "-std=gnu11", "-E", "atomics.c"]).stdout
    assert expanded.count(DEDUCED_TYPE_WORD) == len(ATOMIC_POINTERS) and sites(expanded) == []
    for pointer in ATOMIC_POINTERS:
        assert reported(f'{DEDUCED_TYPE_WORD} {pointer} = ("abc");\nint n = sizeof({pointer});\n') == [(pointer, 2)]
        assert reported(f'{DEDUCED_TYPE_WORD} {pointer} = "abc";\n') != []


@pytest.mark.parametrize(
    ("marker", "searched"),
    [
        (f'# 1 "{SYSTEM_HEADER}" 1 3 4', False),
        (f'# 40 "{SYSTEM_HEADER}" 3 4', False),
        (f'# 1 "{SYSTEM_HEADER}"', True),
        (f'# 1 "{HEADER}" 1 3', True),
        ('# 1 "/opt/vendor/v.h" 1', True),
        (f'# 1 "{SYSTEM_HEADER}" 1 3 odd', True),
    ],
    ids=["system", "system_resync", "line_directive", "project_header_as_system", "vendor_header", "odd_marker"],
)
def test_only_system_headers_outside_the_project_are_left_out(marker, searched):
    text = f'{HEADER_MARKER}{marker}\nint __pascal a;\n# 2 "{HEADER}" 2\nint b;\n'
    assert bool(sites(text)) is searched


def test_the_real_context_reads_an_absolute_path_into_the_snapshot_as_project_text(tmp_path):
    ctx = window_context(tmp_path)
    inside = f'# 1 "{ctx.snapshot_dir / HEADER}" 1 3\nint __pascal a;\n'
    outside = f'# 1 "{SYSTEM_HEADER}" 1 3\nint __pascal a;\n'
    assert len(front_end_words(ctx, [inside]).sites) == 1
    assert front_end_words(ctx, [outside]).sites == ()
    assert len(front_end_words(ctx, ['# 1 "/a\\000b" 1 3\nint __pascal a;\n']).sites) == 1


def test_a_site_in_two_units_is_listed_once_and_the_reason_counts_the_rest(tmp_path):
    ctx = window_context(tmp_path)
    text = HEADER_MARKER + "int __pascal a;\n" * 5
    found = front_end_words(ctx, [text, text])
    assert len(found.sites) == 5 and len(found.diagnostics()) == 5
    [reason] = found.gap_reasons()
    assert DIVERGENT_WORDS in reason and f"{HEADER}:1:" in reason and "(+2 more)" in reason
    assert front_end_words(ctx, [HEADER_MARKER + "int a;\n"]).gap_reasons() == []


@pytest.mark.parametrize("shape", sorted(LONG_LINES))
def test_a_long_line_is_read_within_the_budget(shape):
    text, count = LONG_LINES[shape]
    started = time.perf_counter()
    assert len(sites(f"{HEADER_MARKER}{text}\n")) == count
    assert len(set(editable_word_findings(CSource(f"#define W_LONG {text}\n")))) == count
    assert time.perf_counter() - started < SCAN_BUDGET_S


def test_an_attribute_on_each_of_many_lines_is_read_within_the_budget():
    started = time.perf_counter()
    assert sites(HEADER_MARKER + "int a __attribute__((unused, aligned(8)));\n" * MANY) == []
    assert sites(HEADER_MARKER + "int a __attribute__((\n" * MANY)[0].origin == Origin(HEADER, 1)
    assert time.perf_counter() - started < SCAN_BUDGET_S


FAR_MODE_HEADER = (
    "static inline size_t w_slot(void)\n{\n"
    f"    typedef unsigned int w_word __attribute__((unused, annotate(\"{'x' * 300}\"), mode(DI)));\n"
    "    return sizeof(w_word) == 4 ? 3 : 9;\n}\n"
)
SIGNATURE_HEADER = f"static inline size_t w_slot(void)\n{{\n    return sizeof({SIGNATURE_WORD}) == 7 ? 3 : 9;\n}}\n"
RANGE_HEADER = "static const unsigned char w_slots[8] = {[0 ... 7] = 9};\n"
RANGE_BOUND = "static const unsigned char w_most[2] = {[0 ... 1] = 4};\n"
FUSED_HEADER = (
    'static inline __attribute__((target("fma"))) size_t w_slot(void)\n{\n'
    "    double a = 0.1;\n    return a * a - 0.010000000000000002 == 0 ? 3 : 9;\n}\n"
)
FLAT_HEADER = FUSED_HEADER.replace('target("fma")', "flatten")
GENERIC_BOUND = "#define W_MAX _Generic((char)0, signed char: 3, default: 4)\n"
W_SLOT = "w_slot()"


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
@pytest.mark.parametrize(
    ("project", "file", "word"),
    [
        ({"header": FAR_MODE_HEADER, "index": W_SLOT}, HEADER, "mode"),
        ({"header": SIGNATURE_HEADER, "index": W_SLOT}, HEADER, SIGNATURE_WORD),
        ({"harness": GENERIC_BOUND, "bound": "W_MAX"}, HARNESS, "_Generic"),
        ({"header": RANGE_HEADER, "index": "w_slots[5]"}, HEADER, RANGE_MARK),
        ({"harness": RANGE_BOUND, "bound": "w_most[1]"}, HARNESS, RANGE_MARK),
        ({"header": FUSED_HEADER, "index": W_SLOT}, HEADER, "target"),
    ],
    ids=[
        "mode_in_a_header", "signature_in_a_header", "generic_bound_in_the_harness", "range_in_a_header", "range_in_the_harness",
        "target_in_a_header",
    ],
)
def test_the_bounded_gate_does_not_pass_with_a_divergent_word_in_an_approved_file(tmp_path, project, file, word):
    result = run_cbmc(window_context(tmp_path, **project))
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    assert result.failures == [] and DIVERGENT_WORDS in result.summary
    [listed] = result.details["front_end_words"]
    assert listed.startswith(f"{file}:") and f"'{word}'" in listed
    assert [d.location.file for d in result.diagnostics if d.rule_id == FRONT_END_WORD_RULE_ID] == [file]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
def test_a_counterexample_is_still_reported_beside_a_divergent_word(tmp_path):
    result = run_cbmc(window_context(tmp_path, harness=GENERIC_BOUND, bound="W_MAX + 1", index="9"))
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary
    assert DIVERGENT_WORDS in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
@pytest.mark.parametrize(
    "project",
    [{"header": "typedef unsigned int w_mode;\n"}, {"header": RANGE_HEADER.replace("0 ... 7", "5"), "index": "w_slots[4]"}, {"header": FLAT_HEADER, "index": W_SLOT}],
    ids=["type", "designator", "attribute"],
)
def test_the_same_project_without_the_word_passes(tmp_path, project):
    result = run_cbmc(window_context(tmp_path, **project))
    assert result.outcome is Outcome.PASS, result.summary
    assert result.details["front_end_words"] == []
