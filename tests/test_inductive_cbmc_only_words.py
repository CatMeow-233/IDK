from __future__ import annotations

import pytest
from goto_pipeline_support import GOTO_CC_MACHINE, run_tool, tool
from inductive_build_support import TALLY, TALLY_HEADER, built, tally_context, tally_spec_data

from leanc.backends.cbmc.symbol_table import parse_symbol_table
from leanc.backends.inductive import build as inductive_build
from leanc.backends.inductive.cbmc_only_words import (
    CBMC_DROPPED_WORDS,
    CBMC_KEYWORD_WORDS,
    GNU89_NAME_WORDS,
    WORD_RULE,
    WORD_RULE_ID,
    cbmc_only_word_problems,
    gcc_names_for,
)
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.specs.model import Spec
from leanc.toolchain.cprover import TESTED_INDUCTIVE_CBMC

BELOW = ("tally_below",)
HARNESS_MARKER = '# 1 "harness/inductive.c"\n'
HEADER_MARKER = '# 1 "include/hw.h"\n'
COMPILE_STEP_PREFIX = "verify compile"
GCC_CHECK_STEP_PREFIX = "gcc implicit-int check"
GNU11 = "gnu11"
GNU89 = "gnu89"
SCANNED_RELEASE = "5.95.1"
PLAIN_NAME = "probe_plain_name"
PROBE_UNIT = "probe.i"
PROBE_PROGRAM = "probe.goto"
GCC_STRICT = ["-fsyntax-only", "-Werror", "-Wall", "-Wextra", "-Wno-unused-variable"]
DROPPED_FIELD_SOURCE = TALLY / "src" / "dropped_field.c"
DROPPED_FIELD_LINE = 36
HEADER_FIELD_LINE = 10
HEADER_FIELD = "\nstruct tally_wire {\n    char bytes[8];\n    long __stdcall;\n};\n"


def problems(code: str, gcc_names: frozenset[str] = frozenset()) -> list[str]:
    return cbmc_only_word_problems(HARNESS_MARKER + code, gcc_names)


def test_a_typedef_named_like_a_cbmc_keyword_is_reported_at_each_use():
    code = "typedef unsigned long __CPROVER_thread_local;\n__CPROVER_thread_local len;\n"
    assert problems(code) == [
        "harness/inductive.c:1: __CPROVER_thread_local",
        "harness/inductive.c:2: __CPROVER_thread_local",
    ]


def test_a_word_in_a_header_is_reported_at_the_header():
    code = HEADER_MARKER + "struct hw { long __w64; long tail; };\n" + '# 3 "harness/inductive.c"\nint main(void) { return 0; }\n'
    assert cbmc_only_word_problems(code, frozenset()) == ["include/hw.h:1: __w64"]


@pytest.mark.parametrize(
    "code",
    [
        'void f(int c) { __CPROVER_assume(c); __CPROVER_assert(c, "s"); }\n',
        "void f(char *p) { __CPROVER_havoc_slice (p, 4); }\n",
        "long v __attribute__((__aligned__(8)));\n",
        "long v __attribute__ ((packed, __aligned__ (8)));\n",
        "struct s { char c; } __attribute((__aligned(16)));\n",
        'const char *s = "__cdecl offsetof __CPROVER_bool";\n',
        "long restrict_count; char *__restrict p;\n",
        "long restrict;\n",
    ],
)
def test_calls_attribute_names_literals_and_ordinary_names_are_accepted(code):
    assert problems(code) == []


@pytest.mark.parametrize(
    "code, word",
    [
        ("long __aligned__;\n", "__aligned__"),
        ("void p(const char *f, ...) __attribute__((format(printf, __aligned__, 2)));\n", "__aligned__"),
        ("long v __attribute__((unused)) __aligned;\n", "__aligned"),
        ("long v __attribute__((__w64));\n", "__w64"),
        ("struct s { long __cdecl; long tail; };\n", "__cdecl"),
        ("long f(long _stdcall) { return 1; }\n", "_stdcall"),
        ("void *g = (void *)__CPROVER_assume;\n", "__CPROVER_assume"),
        ("void (*__CPROVER_assert)(int, const char *);\n", "__CPROVER_assert"),
        ("int __CPROVER_rounding_mode = 3;\n", "__CPROVER_rounding_mode"),
        ("__CPROVER_bool wanted;\n", "__CPROVER_bool"),
        ("long offsetof;\n", "offsetof"),
        ("void f(void) { for (;;) __CPROVER_loop_invariant(1) { } }\n", "__CPROVER_loop_invariant"),
    ],
)
def test_keywords_dropped_words_and_uncalled_cprover_names_are_reported(code, word):
    assert problems(code) == [f"harness/inductive.c:1: {word}"]


def test_restrict_is_a_name_only_for_gnu89_projects():
    assert problems("typedef char *T; struct s { T restrict; long tail; };\n", GNU89_NAME_WORDS) == ["harness/inductive.c:1: restrict"]


@pytest.mark.parametrize("flags, expected", [([], frozenset()), (["-std=gnu89"], GNU89_NAME_WORDS), (["-std=gnu99"], frozenset())])
def test_the_gnu89_names_follow_the_standard_cbmc_preprocesses_in(flags, expected):
    data = tally_spec_data(BELOW)
    data["compile"] = {"flags": flags}
    assert gcc_names_for(Spec.model_validate(data)) == expected


def test_the_word_lists_were_read_from_the_scanner_of_the_only_tested_release():
    assert TESTED_INDUCTIVE_CBMC == (SCANNED_RELEASE,)
    assert SCANNED_RELEASE in WORD_RULE


def kept_as_a_long_object(tmp_path, standard: str, word: str) -> bool:
    (tmp_path / PROBE_UNIT).write_text(f"long {word};\n", encoding="utf-8")
    compiled = run_tool([tool("goto-cc"), *GOTO_CC_MACHINE, f"-std={standard}", "-o", PROBE_PROGRAM, PROBE_UNIT], tmp_path)
    if compiled.returncode != 0:
        return False
    shown = run_tool([tool("goto-instrument"), "--show-symbol-table", "--json-ui", PROBE_PROGRAM], tmp_path)
    table = parse_symbol_table(shown.stdout)
    assert not isinstance(table, str), table
    return word in table and table[word].defines and not table[word].is_type


def gcc_reads_a_plain_name(tmp_path, standard: str, word: str) -> bool:
    (tmp_path / PROBE_UNIT).write_text(f"long {word};\n", encoding="utf-8")
    return run_tool([tool("gcc"), f"-std={standard}", *GCC_STRICT, PROBE_UNIT], tmp_path).returncode == 0


LISTED_WORDS = [(GNU11, word) for word in sorted(CBMC_KEYWORD_WORDS | CBMC_DROPPED_WORDS)] + [
    (GNU89, word) for word in sorted(GNU89_NAME_WORDS)
]


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("standard, word", LISTED_WORDS)
def test_gcc_reads_each_listed_word_as_a_name_and_cbmc_keeps_no_object_of_that_name(tmp_path, standard, word):
    assert gcc_reads_a_plain_name(tmp_path, standard, word)
    assert not kept_as_a_long_object(tmp_path, standard, word)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("standard, word", [(GNU11, PLAIN_NAME), (GNU11, "restrict_count"), ("gnu99", "__aligned_count")])
def test_both_tools_keep_an_ordinary_name(tmp_path, standard, word):
    assert gcc_reads_a_plain_name(tmp_path, standard, word)
    assert kept_as_a_long_object(tmp_path, standard, word)


def compiled_anything(build) -> bool:
    return any(label.startswith(COMPILE_STEP_PREFIX) for label in build.argv)


@pytest.mark.usefixtures("needs_cbmc")
def test_a_harness_typedef_named_like_a_cbmc_keyword_is_an_error_before_any_tool_reads_it(tmp_path):
    build = built(tally_context(tmp_path, harness="cbmc_only_typedef.c", data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"the inductive harness harness/inductive.c (verify build) {WORD_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [WORD_RULE_ID]
    assert build.problem.details == (
        "harness/inductive.c:7: __CPROVER_thread_local",
        "harness/inductive.c:17: __CPROVER_thread_local",
    )
    assert not compiled_anything(build)
    assert not any(label.startswith(GCC_CHECK_STEP_PREFIX) for label in build.argv)


@pytest.mark.usefixtures("needs_cbmc")
def test_neither_gcc_nor_goto_cc_reports_the_typedef_when_the_word_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "cbmc_only_word_problems", lambda *args: [])
    build = built(tally_context(tmp_path, harness="cbmc_only_typedef.c", data=tally_spec_data(BELOW)))
    assert build.built, build.problem


@pytest.mark.usefixtures("needs_cbmc")
def test_an_editable_field_cbmc_drops_is_an_error_before_compiling(tmp_path):
    build = built(tally_context(tmp_path, source=DROPPED_FIELD_SOURCE, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"editable code or a header it includes {WORD_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [WORD_RULE_ID]
    assert build.problem.details == (f"src/tally.c:{DROPPED_FIELD_LINE}: __w64",)
    assert not compiled_anything(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_goto_cc_drops_the_editable_field_without_a_message_when_the_word_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "cbmc_only_word_problems", lambda *args: [])
    build = built(tally_context(tmp_path, source=DROPPED_FIELD_SOURCE, data=tally_spec_data(BELOW)))
    assert build.built, build.problem


@pytest.mark.usefixtures("needs_cbmc")
def test_a_dropped_word_in_a_protected_header_is_reported_for_the_editable_unit(tmp_path):
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8").replace("\n#endif", HEADER_FIELD + "\n#endif")
    build = built(tally_context(tmp_path, data=tally_spec_data(BELOW), extra={TALLY_HEADER: header}))
    assert build.problem.outcome is Outcome.ERROR
    assert build.problem.summary == f"editable code or a header it includes {WORD_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [WORD_RULE_ID]
    assert build.problem.details == (f"{TALLY_HEADER}:{HEADER_FIELD_LINE}: __stdcall",)


@pytest.mark.usefixtures("needs_cbmc")
def test_a_cbmc_type_keyword_in_the_harness_is_reported_by_the_word_check_first(tmp_path):
    build = built(tally_context(tmp_path, harness="cprover_bool.c", data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR
    assert build.problem.summary == f"the inductive harness harness/inductive.c (verify build) {WORD_RULE}"
    assert [found.rule_id for found in build.problem.diagnostics] == [WORD_RULE_ID]
    assert build.problem.details == ("harness/inductive.c:13: __CPROVER_bool",)
