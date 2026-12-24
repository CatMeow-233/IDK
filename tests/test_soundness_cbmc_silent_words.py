from __future__ import annotations

import time
from pathlib import Path

import pytest
from cbmc_words_support import (
    CLANG_BUILD_STANDARD,
    FIELD,
    PARAMETER,
    SHAPES,
    TOOL_TIMEOUT_S,
    VARIABLE,
    field_names,
    kept_by_cbmc,
    kept_by_clang,
    run_tool,
    symbols,
)
from record_layout_support import layout_error, without_comparing_layouts_and_constants

from leanc.backends.cbmc import gate, program_inputs, run_cbmc
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.front_end_words import FrontEndWords
from leanc.backends.cbmc.preprocess import PREPROCESS_FLAG, without_banner
from leanc.backends.cbmc.program_inputs import WITH_DEFINE, preprocessed_harness
from leanc.backends.cbmc.silent_words import (
    ATTRIBUTE_LINE_WINDOW,
    ATTRIBUTE_LIST_WINDOW,
    ATTRIBUTE_NAME_WORD,
    CBMC_DROPPED_WORDS,
    CBMC_SILENT_WORDS,
    CBMC_STORAGE_WORDS,
    MAX_LISTED_WORDS,
    SILENT_WORD_IN_TEXT,
    SILENT_WORD_RULE_ID,
    WordSite,
    silent_word_problem,
    silent_word_sites,
)
from leanc.foundation.status import Outcome, Status
from leanc.lang.c_lexer import CSource
from leanc.rules.preprocessor import Origin
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.tools import find_cbmc, find_clang

HEADER = "include/w.h"
EDITABLE = "src/w.c"
HARNESS = "harness/h.c"
WHAT = f"cbmc --preprocess of {EDITABLE}"
EDITABLE_MARKER = f'# 1 "{EDITABLE}"\n'
PLAIN_NAME = "probe_plain"
STORAGE_WORD = "__CPROVER_thread_local"
DROPPED_WORDS = ["__aligned", "__aligned__", "__cdecl__", "__clrcall", "__w64", "_cdecl", "_fastcall", "_stdcall"]
LISTED_WORDS = [*DROPPED_WORDS, STORAGE_WORD]
KEPT_NAMES = [PLAIN_NAME, "__w64x", "x__w64", "__w64$x", "x$__w64", "__aligned_count", "_stdcall2"]
CLANG_KEYWORD_WORDS = ["__cdecl", "__fastcall", "__stdcall", "__thiscall", "__vectorcall"]
INT_WIDTH = "32"
LONG_WIDTH = "64"
PADDED_STRUCT = (
    "struct probe_s { long a; long tail; } __attribute__((__aligned__(32)));\n"
    '_Static_assert(sizeof(struct probe_s) == 32, "padded for the compiler");\n'
    'int main(void)\n{\n    __CPROVER_assert(sizeof(struct probe_s) == 32, "padded for cbmc");\n    return 0;\n}\n'
)
CBMC_VERIFIED_EXIT = 0
BARE_ALIGNED_STRUCT = "struct probe_s { char c; } __attribute__((__aligned__));\n"
BARE_ALIGNED_FOR_THE_COMPILER = '_Static_assert(sizeof(struct probe_s) == 16, "aligned for the compiler");\n'
BARE_ALIGNED_FOR_CBMC = (
    'int main(void)\n{\n    __CPROVER_assert(sizeof(struct probe_s) == 1, "not aligned for cbmc");\n    return 0;\n}\n'
)
QUOTE_GAME_UNIT = (
    "int probe_a __attribute__((note('??/''))); struct probe_s { long __w64; long tail; }; "
    "int probe_b __attribute__((note('x')));\nstruct probe_s probe_v;\n"
)
FIELD_KEPT_FOR_THE_COMPILER = '_Static_assert(sizeof(struct probe_s) == 2 * sizeof(long), "the field is kept");\n'
SPLICED_ATTRIBUTE_NAME_IN_A_RAW_STRING = (
    "struct probe_s { long __aligned__; long tail; }; "
    'static const char *probe_a = R"(x" , *probe_b __attribute__((__alig\\\nned__)) = ")";\n'
)
HEAD_ON_A_PRAGMA_LINE = "long\n#pragma w_note __attribute__((\n__aligned__"
FIELD_AFTER_A_PRAGMA_LINE = f"struct probe_s {{ {HEAD_ON_A_PRAGMA_LINE}; long tail; }};\nstruct probe_s probe_v;\n"
TRIGRAPH_HIDDEN_ATTRIBUTE = (
    "struct probe_s { long\n//??/\n__attribute__((\n__aligned__\n//??/\n))\n; long tail; };\nstruct probe_s probe_v;\n"
)
PRAGMA_MACRO = '#define W_NOTE _Pragma("w_note") __attribute__\n'
HEAD_FROM_A_PRAGMA_MACRO = "long\n#pragma redefine_extname w_a w_b w_c W_NOTE\n((__aligned__))"
LIST_ENTRY = "unused, "
ENTRIES_INSIDE_THE_WINDOW = ATTRIBUTE_LIST_WINDOW // len(LIST_ENTRY) - 1
MANY_LINES = 20000
SCAN_BUDGET_S = 20

HEADER_TEXT = (
    "#ifndef W_H\n#define W_H\n#include <stddef.h>\n{extra}"
    "unsigned w_tally(const unsigned char *table, size_t count);\n#endif\n"
)
FRAME = "struct w_frame {{\n    unsigned char head[4];\n    {field};\n}};\n"
FRAME_SOURCE = (
    '#include "w.h"\n{frame}'
    "static size_t w_frame_size(void)\n{{\n    return sizeof(struct w_frame);\n}}\n"
    "unsigned w_tally(const unsigned char *table, size_t count)\n{{\n"
    "    unsigned char window[4] = {{0, 0, 0, 0}};\n    unsigned total = 0;\n"
    "    if (count > 4) {{\n        return 0;\n    }}\n"
    "    for (size_t i = 0; i < count; i++) {{\n        window[i] = table[i];\n    }}\n"
    "    if (count == 4 && table[0] == 0xA7) {{\n        window[w_frame_size() - 4] = 0;\n    }}\n"
    "    for (size_t i = 0; i < count; i++) {{\n        total += window[i];\n    }}\n"
    "    return total;\n}}\n"
)
TRUNCATING_SOURCE = (
    '#include "w.h"\n'
    "unsigned w_tally(const unsigned char *table, size_t count)\n{\n    unsigned total = 0;\n"
    "    if ((unsigned)count > 4u) {\n        return 0;\n    }\n"
    "    for (size_t i = 0; i < count; i++) {\n        total += table[i];\n    }\n"
    "    return total;\n}\n"
)
HARNESS_TEXT = (
    '#include <assert.h>\n#include <stddef.h>\n#include "leanc.h"\n#include "w.h"\n{typedef}'
    "int main(void)\n{{\n    unsigned char table[4];\n    {count_type} count = nondet_size_t();\n"
    "    LEANC_ASSUME(count <= {bound});\n"
    "    for (size_t i = 0; i < 4; i++) {{\n        table[i] = nondet_uchar();\n    }}\n"
    "    unsigned total = w_tally(table, count);\n"
    '    LEANC_REACH("called");\n    assert(total <= 4u * 255u);\n    return 0;\n}}\n'
)
SMALL_BOUND = "4"
WIDE_BOUND = "((size_t)1 << 40)"
DROPPED_FIELD = "long __w64"
HEADER_DROPPED_FIELD = "long _cdecl"
PLAIN_FIELD = "long wide"
FRAME_RECORD = "struct w_frame"
EDITABLE_FIELD_LINE = 4
HEADER_FIELD_LINE = 6
HEADER_PRAGMA_FIELD_LINE = 8
KEYWORD_TYPEDEF = f"typedef size_t {STORAGE_WORD};\n"
PLAIN_TYPEDEF = "typedef size_t tally_count;\n"
ASM_TYPEDEF = "typedef size_t asm;\n"
GCC_REJECTION = "gcc reported"
HARNESS_TYPEDEF_LINE = 5
HARNESS_USE_LINE = 9
VACUITY_ONLY_FIELD = "#ifdef LEANC_VACUITY_CHECK\nstruct w_spare {\n    long __clrcall;\n    long tail;\n};\n#endif\n"


def _sites(code: str) -> list[WordSite]:
    return silent_word_sites(EDITABLE_MARKER + code)


def _words(code: str) -> list[str]:
    return [site.word for site in _sites(code)]


def _project(
    tmp_path: Path,
    *,
    source: str,
    header_extra: str = "",
    typedef: str = "",
    count_type: str = "size_t",
    bound: str = SMALL_BOUND,
) -> BackendContext:
    root = tmp_path / "proj"
    files = {
        HEADER: HEADER_TEXT.format(extra=header_extra),
        EDITABLE: source,
        HARNESS: HARNESS_TEXT.format(typedef=typedef, count_type=count_type, bound=bound),
    }
    for relative, text in files.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text, encoding="utf-8")
    data = {
        "spec_id": "cbmc-silent-word",
        "version": 1,
        "title": "window tally",
        "requirement": "test",
        "target": {
            "function": "w_tally",
            "signature": "unsigned w_tally(const unsigned char *table, size_t count)",
            "returns": {"type": "unsigned"},
        },
        "sources": {"editable": [EDITABLE], "headers": [HEADER], "include_dirs": ["include"]},
        "verification": {"harness": HARNESS, "unwind": 6, "timeout_s": TOOL_TIMEOUT_S},
        "gates": ["compile", "cbmc"],
    }
    return make_context(Spec.model_validate(data), root, tmp_path / "run")


def _frame_project(tmp_path: Path, *, editable_field: str | None = None, header_field: str | None = None) -> BackendContext:
    return _project(
        tmp_path,
        source=FRAME_SOURCE.format(frame=FRAME.format(field=editable_field) if editable_field else ""),
        header_extra=FRAME.format(field=header_field) if header_field else "",
    )


def _typedef_project(tmp_path: Path, typedef: str, count_type: str) -> BackendContext:
    return _project(tmp_path, source=TRUNCATING_SOURCE, typedef=typedef, count_type=count_type, bound=WIDE_BOUND)


def _rule_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(program_inputs, "silent_word_problem", lambda what, source, text: None)
    monkeypatch.setattr(gate, "check_front_end_words", lambda ctx, inputs: FrontEndWords(()))


def _assert_refused(result, file: str, lines: list[int], word: str) -> None:
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert SILENT_WORD_IN_TEXT in result.summary and f"{word} ({file}:{lines[0]})" in result.summary
    assert [d.rule_id for d in result.diagnostics] == [SILENT_WORD_RULE_ID] * len(lines)
    assert [(d.location.file, d.location.line) for d in result.diagnostics] == [(file, line) for line in lines]


def test_the_listed_words_are_pinned_word_by_word():
    assert frozenset(DROPPED_WORDS) == CBMC_DROPPED_WORDS
    assert frozenset({STORAGE_WORD}) == CBMC_STORAGE_WORDS
    assert frozenset(LISTED_WORDS) == CBMC_SILENT_WORDS
    assert ATTRIBUTE_NAME_WORD in CBMC_DROPPED_WORDS


@pytest.mark.parametrize("word", LISTED_WORDS)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_every_listed_word_is_found_in_every_declaration_shape(word, shape):
    assert _sites(SHAPES[shape].format(name=word)) == [WordSite(word, Origin(EDITABLE, 1))]


@pytest.mark.parametrize(
    "name", [*KEPT_NAMES, *CLANG_KEYWORD_WORDS, "my_cdecl", "__cdecl___", f"{STORAGE_WORD}_count", "aligned", "stdcall"]
)
def test_a_longer_or_shorter_identifier_is_not_a_listed_word(name):
    assert _sites(SHAPES[FIELD].format(name=name)) == []


@pytest.mark.parametrize(
    "code",
    [
        "long v __attribute__((__aligned__(8)));\n",
        "long v __attribute__ ((packed, __aligned__ (8)));\n",
        "struct s { char c; } __attribute((__aligned__(16)));\n",
        "struct s { char c; } __attribute__((__aligned__));\n",
        "typedef int v4 __attribute__ ((__vector_size__ (16), __may_alias__, __aligned__ (1)));\n",
        "long v __attribute__((__aligned__(8), __aligned__(16)));\n",
        "long v __attribute__((__vector_size__(4 * 4), __aligned__(8)));\n",
        "typedef struct {\n  long long m __attribute__ ((__aligned__ (__alignof__ (long long))));\n} max_align;\n",
        "long v __attribute__((\n    __aligned__(8)\n));\n",
        "long a __attribute__((__aligned__(8))), b __attribute__((__aligned__(16)));\n",
        "long v\n__attribute__((__aligned__(8)));\n",
    ],
)
def test_an_alignment_attribute_name_is_accepted(code):
    assert _sites(code) == []


@pytest.mark.parametrize(
    ("code", "words"),
    [
        ("long __aligned__;\n", ["__aligned__"]),
        ("void p(const char *f, ...) __attribute__((format(printf, __aligned__, 2)));\n", ["__aligned__"]),
        ("long v __attribute__((unused)) __aligned;\n", ["__aligned"]),
        ("long v __attribute__((__aligned__(__aligned)));\n", ["__aligned"]),
        ("struct s { char c; } __attribute((__aligned(16)));\n", ["__aligned"]),
        ('long v __attribute__((section("__aligned__")));\n', ["__aligned__"]),
        ('long v __attribute__((section(".w"), __aligned__(8)));\n', ["__aligned__"]),
        ("long v __attribute__((note('a'), __aligned__(8)));\n", ["__aligned__"]),
        ("long v __attribute__(( (__aligned__(8)) ));\n", ["__aligned__"]),
        ("long v __attribute__((\f__aligned__(8)));\n", ["__aligned__"]),
        ("long v __attribute__((unused; __aligned__(8)));\n", ["__aligned__"]),
        ("long v my__attribute__((__aligned__(8)));\n", ["__aligned__"]),
        ("struct s { long __aligned__; } __attribute__((__aligned__(8)));\n", ["__aligned__"]),
        ("long (__aligned__);\n", ["__aligned__"]),
        ("long f(long a, long __aligned);\n", ["__aligned"]),
        (SPLICED_ATTRIBUTE_NAME_IN_A_RAW_STRING, ["__aligned__"]),
        (FIELD_AFTER_A_PRAGMA_LINE, ["__aligned__"]),
        ("struct s { long\n#pragma w_note __attribute__((unused,\n__aligned__; };\n", ["__aligned__"]),
        ("struct s { long\n  #  pragma w_note __attribute__((\n__aligned__; };\n", ["__aligned__"]),
        ("#pragma w_note __attribute__((__aligned__(8)))\n", ["__aligned__"]),
        ("int a = '#'; long v __attribute__((__aligned__(8)));\n", ["__aligned__"]),
    ],
)
def test_an_alignment_word_outside_the_attribute_name_position_is_reported(code, words):
    assert _words(code) == words


@pytest.mark.parametrize(
    ("code", "words"),
    [
        ('const char *s = "__cdecl__";\n', ["__cdecl__"]),
        ("#pragma weak _stdcall\n", ["_stdcall"]),
        ("long __w64\\U000000e9;\n", ["__w64"]),
        ("long __w64é;\n", ["__w64"]),
        ("long é__w64;\n", ["__w64"]),
        ("long __w64, _cdecl;\nlong f(long _stdcall);\n", ["__w64", "_cdecl", "_stdcall"]),
    ],
)
def test_the_scan_reads_the_raw_text_and_ascii_identifier_characters_only(code, words):
    assert _words(code) == words


def test_the_field_is_the_reported_site_when_an_attribute_name_follows_it():
    code = "struct s {\n    long __aligned__;\n} __attribute__((__aligned__(8)));\n"
    assert _sites(code) == [WordSite("__aligned__", Origin(EDITABLE, 2))]


def test_an_attribute_name_is_accepted_only_within_the_list_window():
    inside = f"long v __attribute__(({LIST_ENTRY * ENTRIES_INSIDE_THE_WINDOW}__aligned__(8)));\n"
    beyond = f"long v __attribute__(({LIST_ENTRY * (ENTRIES_INSIDE_THE_WINDOW + 1)}__aligned__(8)));\n"
    assert _words(inside) == []
    assert _words(beyond) == ["__aligned__"]


def _attribute_at_line_offset(offset: int) -> str:
    return "x" * (offset - 1) + " __attribute__((__aligned__(8)));\n"


def test_an_attribute_head_is_accepted_only_within_the_line_window():
    assert _words(_attribute_at_line_offset(ATTRIBUTE_LINE_WINDOW - 1)) == []
    assert _words(_attribute_at_line_offset(ATTRIBUTE_LINE_WINDOW)) == ["__aligned__"]
    unmarked = silent_word_sites(_attribute_at_line_offset(ATTRIBUTE_LINE_WINDOW + 1))
    assert [site.word for site in unmarked] == ["__aligned__"]


def test_many_attributes_on_one_line_are_scanned_within_the_budget():
    entries = ", ".join(f"a{index} __attribute__((__aligned__(8)))" for index in range(MANY_LINES))
    started = time.perf_counter()
    sites = _sites(f"long {entries};\n")
    assert time.perf_counter() - started < SCAN_BUDGET_S
    assert 0 < len(sites) < MANY_LINES and {site.word for site in sites} == {"__aligned__"}


def test_many_refused_sites_are_scanned_within_the_budget():
    text = EDITABLE_MARKER + "".join(f"extern int a{index}, __aligned__;\n" for index in range(MANY_LINES))
    started = time.perf_counter()
    sites = silent_word_sites(text)
    assert time.perf_counter() - started < SCAN_BUDGET_S
    assert len(sites) == MANY_LINES and sites[-1] == WordSite("__aligned__", Origin(EDITABLE, MANY_LINES))


def test_each_site_carries_the_file_and_line_cbmc_would_report():
    text = (
        f'# 1 "{EDITABLE}"\n# 1 "{HEADER}" 1\nint a;\nstruct hw {{ long __w64; long tail; }};\n# 2 "{EDITABLE}" 2\n'
        f"typedef unsigned long {STORAGE_WORD};\n"
    )
    assert silent_word_sites(text) == [WordSite("__w64", Origin(HEADER, 2)), WordSite(STORAGE_WORD, Origin(EDITABLE, 2))]


def test_a_site_without_an_origin_is_still_a_site_and_is_located_at_the_source():
    assert silent_word_sites("long __w64;\n") == [WordSite("__w64", None)]
    problem = silent_word_problem(WHAT, EDITABLE, "long __w64;\n")
    assert problem is not None and problem.outcome is Outcome.ERROR
    assert problem.summary == f"{WHAT} holds __w64 ({EDITABLE}): {SILENT_WORD_IN_TEXT}"
    assert [(d.rule_id, d.location.file, d.location.line) for d in problem.diagnostics] == [(SILENT_WORD_RULE_ID, EDITABLE, None)]


def test_a_word_spelled_several_times_on_one_line_is_one_reported_site():
    text = EDITABLE_MARKER + 'm("__w64"), m("__w64"), m("__w64");\nlong _cdecl;\n'
    assert len(silent_word_sites(text)) == 4
    problem = silent_word_problem(WHAT, EDITABLE, text)
    assert problem is not None
    assert problem.summary == f"{WHAT} holds __w64 ({EDITABLE}:1), _cdecl ({EDITABLE}:2): {SILENT_WORD_IN_TEXT}"
    assert [d.location.line for d in problem.diagnostics] == [1, 2]


def test_text_without_a_listed_word_is_no_problem():
    assert silent_word_problem(WHAT, EDITABLE, EDITABLE_MARKER + SHAPES[FIELD].format(name=PLAIN_NAME)) is None


def test_the_summary_lists_a_few_sites_and_counts_the_rest():
    extra = 2
    code = "".join(f"long f{index}(long _cdecl);\n" for index in range(MAX_LISTED_WORDS + extra))
    problem = silent_word_problem(WHAT, EDITABLE, EDITABLE_MARKER + code)
    assert problem is not None
    listed = ", ".join(f"_cdecl ({EDITABLE}:{line})" for line in range(1, MAX_LISTED_WORDS + 1))
    assert problem.summary == f"{WHAT} holds {listed} (+{extra} more): {SILENT_WORD_IN_TEXT}"
    assert len(problem.diagnostics) == MAX_LISTED_WORDS + extra


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", DROPPED_WORDS)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_clang_keeps_each_dropped_word_as_a_name_and_cbmc_keeps_nothing_of_that_name(tmp_path, word, shape):
    assert kept_by_clang(tmp_path, shape, word)
    assert not kept_by_cbmc(tmp_path, shape, word)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", CLANG_KEYWORD_WORDS)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_calling_convention_word_clang_drops_too_is_read_alike_and_not_listed(tmp_path, word, shape):
    assert word not in CBMC_SILENT_WORDS
    assert not kept_by_clang(tmp_path, shape, word)
    assert not kept_by_cbmc(tmp_path, shape, word)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", KEPT_NAMES)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_clang_and_cbmc_keep_a_name_that_only_holds_a_listed_word(tmp_path, name, shape):
    assert kept_by_clang(tmp_path, shape, name)
    assert kept_by_cbmc(tmp_path, shape, name)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("shape", [VARIABLE, PARAMETER])
def test_cbmc_keeps_nothing_named_like_its_storage_keyword(tmp_path, shape):
    assert kept_by_clang(tmp_path, shape, STORAGE_WORD)
    assert not kept_by_cbmc(tmp_path, shape, STORAGE_WORD)


@pytest.mark.usefixtures("needs_cbmc")
def test_a_typedef_named_like_the_storage_keyword_makes_the_declaration_an_int_for_cbmc(tmp_path):
    plain = symbols(tmp_path, "typedef unsigned long probe_wide;\nprobe_wide probe_v;\n")
    keyword = symbols(tmp_path, f"typedef unsigned long {STORAGE_WORD};\n{STORAGE_WORD} probe_v;\n")
    assert plain["probe_v"]["type"]["namedSub"]["width"]["id"] == LONG_WIDTH
    assert keyword["probe_v"]["type"]["namedSub"]["width"]["id"] == INT_WIDTH
    assert keyword["probe_v"]["type"]["id"] == "signedbv"


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_applies_the_accepted_attribute_name_with_an_argument(tmp_path):
    assert silent_word_sites(PADDED_STRUCT) == []
    (tmp_path / "padded.c").write_text(PADDED_STRUCT, encoding="utf-8")
    assert run_tool(["gcc", "-std=gnu11", "-fsyntax-only", "padded.c"], tmp_path).returncode == 0
    assert run_tool([find_cbmc(), "padded.c"], tmp_path).returncode == CBMC_VERIFIED_EXIT


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_cbmc_ignores_the_accepted_attribute_name_without_an_argument(tmp_path):
    assert silent_word_sites(BARE_ALIGNED_STRUCT) == []
    (tmp_path / "bare.c").write_text(BARE_ALIGNED_STRUCT + BARE_ALIGNED_FOR_THE_COMPILER, encoding="utf-8")
    assert run_tool([find_clang(), CLANG_BUILD_STANDARD, "-fsyntax-only", "bare.c"], tmp_path).returncode == 0
    (tmp_path / "bare_cbmc.c").write_text(BARE_ALIGNED_STRUCT + BARE_ALIGNED_FOR_CBMC, encoding="utf-8")
    assert run_tool([find_cbmc(), "bare_cbmc.c"], tmp_path).returncode == CBMC_VERIFIED_EXIT


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_search_that_skipped_literals_would_miss_a_field_cbmc_drops(tmp_path):
    assert "__w64" not in CSource(QUOTE_GAME_UNIT).code
    assert _words(QUOTE_GAME_UNIT) == ["__w64"]
    (tmp_path / "probe.c").write_text(QUOTE_GAME_UNIT + FIELD_KEPT_FOR_THE_COMPILER, encoding="utf-8")
    assert run_tool([find_clang(), CLANG_BUILD_STANDARD, "-fsyntax-only", "probe.c"], tmp_path).returncode == 0
    assert field_names(symbols(tmp_path, QUOTE_GAME_UNIT)) == ["tail"]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_an_attribute_head_on_a_pragma_line_starts_no_attribute_for_clang_or_cbmc(tmp_path):
    (tmp_path / "probe.c").write_text(FIELD_AFTER_A_PRAGMA_LINE + FIELD_KEPT_FOR_THE_COMPILER, encoding="utf-8")
    assert run_tool([find_clang(), CLANG_BUILD_STANDARD, "-fsyntax-only", "probe.c"], tmp_path).returncode == 0
    assert field_names(symbols(tmp_path, FIELD_AFTER_A_PRAGMA_LINE)) == ["tail"]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_a_trigraph_makes_clang_read_a_field_where_the_preprocessed_text_holds_an_attribute(tmp_path):
    (tmp_path / "probe.c").write_text(TRIGRAPH_HIDDEN_ATTRIBUTE + FIELD_KEPT_FOR_THE_COMPILER, encoding="utf-8")
    assert run_tool([find_clang(), CLANG_BUILD_STANDARD, "-fsyntax-only", "probe.c"], tmp_path).returncode == 0
    (tmp_path / "unit.c").write_text(TRIGRAPH_HIDDEN_ATTRIBUTE, encoding="utf-8")
    text = without_banner(run_tool([find_cbmc(), PREPROCESS_FLAG, "unit.c"], tmp_path).stdout)
    assert text is not None and "??/" not in text
    assert silent_word_sites(text) == []
    assert field_names(symbols(tmp_path, text)) == ["tail"]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(
    ("fields", "file", "line", "word"),
    [
        ({"editable_field": DROPPED_FIELD}, EDITABLE, EDITABLE_FIELD_LINE, "__w64"),
        ({"header_field": HEADER_DROPPED_FIELD}, HEADER, HEADER_FIELD_LINE, "_cdecl"),
        ({"header_field": HEAD_ON_A_PRAGMA_LINE}, HEADER, HEADER_PRAGMA_FIELD_LINE, "__aligned__"),
    ],
    ids=["editable", "protected_header", "protected_header_pragma_line"],
)
def test_a_dropped_field_is_an_error_before_any_verify_run(tmp_path, fields, file, line, word):
    result = run_cbmc(_frame_project(tmp_path, **fields))
    _assert_refused(result, file, [line], word)
    assert WHAT in result.summary
    assert [PREPROCESS_FLAG in invocation.argv for invocation in result.invocations] == [True]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(
    "fields",
    [{"editable_field": DROPPED_FIELD}, {"header_field": HEADER_DROPPED_FIELD}, {"header_field": HEAD_ON_A_PRAGMA_LINE}],
    ids=["editable", "protected_header", "protected_header_pragma_line"],
)
def test_the_overflow_behind_a_dropped_field_passes_when_the_word_rule_and_both_comparisons_are_off(
    tmp_path, monkeypatch, fields
):
    _rule_off(monkeypatch)
    without_comparing_layouts_and_constants(monkeypatch)
    result = run_cbmc(_frame_project(tmp_path, **fields))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang", "needs_dwarfdump")
@pytest.mark.parametrize(
    "fields",
    [{"editable_field": DROPPED_FIELD}, {"header_field": HEADER_DROPPED_FIELD}, {"header_field": HEAD_ON_A_PRAGMA_LINE}],
    ids=["editable", "protected_header", "protected_header_pragma_line"],
)
def test_with_the_word_rule_off_the_layout_step_still_refuses_the_dropped_field(tmp_path, monkeypatch, fields):
    _rule_off(monkeypatch)
    layout_error(run_cbmc(_frame_project(tmp_path, **fields)), FRAME_RECORD)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(
    "fields", [{"editable_field": PLAIN_FIELD}, {"header_field": PLAIN_FIELD}], ids=["editable", "protected_header"]
)
def test_the_overflow_behind_a_plain_field_is_a_counterexample(tmp_path, fields):
    result = run_cbmc(_frame_project(tmp_path, **fields))
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_harness_typedef_named_like_the_storage_keyword_is_an_error(tmp_path):
    result = run_cbmc(_typedef_project(tmp_path, KEYWORD_TYPEDEF, STORAGE_WORD))
    _assert_refused(result, HARNESS, [HARNESS_TYPEDEF_LINE, HARNESS_USE_LINE], STORAGE_WORD)
    assert f"cbmc --preprocess of {HARNESS}" in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_narrowed_harness_input_passes_when_the_word_rule_is_off(tmp_path, monkeypatch):
    _rule_off(monkeypatch)
    result = run_cbmc(_typedef_project(tmp_path, KEYWORD_TYPEDEF, STORAGE_WORD))
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_plain_harness_typedef_reaches_the_truncated_count(tmp_path):
    result = run_cbmc(_typedef_project(tmp_path, PLAIN_TYPEDEF, "tally_count"))
    assert result.outcome is Outcome.FAIL and result.status is Status.COUNTEREXAMPLE_FOUND, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_asm_as_a_harness_typedef_name_is_inconclusive_because_gcc_rejects_it(tmp_path):
    assert silent_word_sites(ASM_TYPEDEF) == []
    result = run_cbmc(_typedef_project(tmp_path, ASM_TYPEDEF, "asm"))
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    assert GCC_REJECTION in result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_known_gap_an_attribute_head_from_a_pragma_macro_is_not_reported_and_gcc_makes_the_gate_inconclusive(tmp_path):
    header_extra = PRAGMA_MACRO + FRAME.format(field=HEAD_FROM_A_PRAGMA_MACRO)
    result = run_cbmc(_project(tmp_path, source=FRAME_SOURCE.format(frame=""), header_extra=header_extra))
    assert result.outcome is Outcome.INCONCLUSIVE and result.status is Status.UNKNOWN, result.summary
    assert GCC_REJECTION in result.summary
    assert SILENT_WORD_RULE_ID not in [diagnostic.rule_id for diagnostic in result.diagnostics]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_word_only_the_vacuity_text_holds_is_an_error(tmp_path):
    ctx = _project(tmp_path, source=FRAME_SOURCE.format(frame=FRAME.format(field=PLAIN_FIELD)), header_extra=VACUITY_ONLY_FIELD)
    result = run_cbmc(ctx)
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert f"{WHAT}{WITH_DEFINE} holds __clrcall ({HEADER}:6)" in result.summary
    assert {d.rule_id for d in result.diagnostics} == {SILENT_WORD_RULE_ID}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_the_harness_text_read_for_review_is_refused_the_same_way(tmp_path):
    ctx = _typedef_project(tmp_path, KEYWORD_TYPEDEF, STORAGE_WORD)
    problem = preprocessed_harness(ctx, cbmc_limits(ctx), [])
    assert isinstance(problem, program_inputs.ToolProblem)
    assert problem.outcome is Outcome.ERROR and SILENT_WORD_IN_TEXT in problem.summary
