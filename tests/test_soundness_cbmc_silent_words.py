from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from leanc.backends.cbmc import program_inputs, run_cbmc
from leanc.backends.cbmc.execution import cbmc_limits
from leanc.backends.cbmc.preprocess import PREPROCESS_FLAG
from leanc.backends.cbmc.program_inputs import WITH_DEFINE, preprocessed_harness
from leanc.backends.cbmc.silent_words import (
    ATTRIBUTE_NAME_WORDS,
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
from leanc.backends.cbmc.symbol_table import SHOW_SYMBOL_TABLE
from leanc.foundation.status import Outcome, Status
from leanc.rules.preprocessor import Origin
from leanc.specs.model import Spec
from leanc.toolchain.context import BackendContext, make_context
from leanc.toolchain.tools import find_cbmc, find_clang

TOOL_TIMEOUT_S = 120
HEADER = "include/w.h"
EDITABLE = "src/w.c"
HARNESS = "harness/h.c"
WHAT = f"cbmc --preprocess of {EDITABLE}"
EDITABLE_MARKER = f'# 1 "{EDITABLE}"\n'
PLAIN_NAME = "probe_plain"
STORAGE_WORD = "__CPROVER_thread_local"
LISTED_WORDS = sorted(CBMC_SILENT_WORDS)
DROPPED_WORDS = sorted(CBMC_DROPPED_WORDS)
VARIABLE = "variable"
PARAMETER = "parameter"
FIELD = "field"
SHAPES = {
    VARIABLE: "long {name};\nlong probe_tail;\n",
    PARAMETER: "long probe_f(long {name}) {{ return 1; }}\n",
    FIELD: "struct probe_s {{ long {name}; long tail; }};\nstruct probe_s probe_v;\n",
}
USES = {
    VARIABLE: "long {name};\nlong *probe_p = &{name};\n",
    PARAMETER: "long probe_f(long {name}) {{ return {name}; }}\n",
    FIELD: (
        "struct probe_s {{ long {name}; long tail; }};\n"
        '_Static_assert(sizeof(struct probe_s) == 2 * sizeof(long), "the field is kept");\n'
    ),
}
KEPT_NAMES = [PLAIN_NAME, "__w64x", "x__w64", "__w64$x", "x$__w64", "__aligned_count", "_stdcall2"]
CLANG_KEYWORD_WORDS = ["__cdecl", "__fastcall", "__stdcall", "__thiscall", "__vectorcall"]
CLANG_BUILD_STANDARD = "-std=c17"
STRUCT_TAG = "tag-probe_s"
INT_WIDTH = "32"
LONG_WIDTH = "64"
PADDED_STRUCT = (
    "struct probe_s { long a; long tail; } __attribute__((__aligned__(32)));\n"
    '_Static_assert(sizeof(struct probe_s) == 32, "padded for the compiler");\n'
    'int main(void)\n{\n    __CPROVER_assert(sizeof(struct probe_s) == 32, "padded for cbmc");\n    return 0;\n}\n'
)
CBMC_VERIFIED_EXIT = 0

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
EDITABLE_FIELD_LINE = 4
HEADER_FIELD_LINE = 6
KEYWORD_TYPEDEF = f"typedef size_t {STORAGE_WORD};\n"
PLAIN_TYPEDEF = "typedef size_t tally_count;\n"
HARNESS_TYPEDEF_LINE = 5
HARNESS_USE_LINE = 9
VACUITY_ONLY_FIELD = "#ifdef LEANC_VACUITY_CHECK\nstruct w_spare {\n    long __clrcall;\n    long tail;\n};\n#endif\n"


def _sites(code: str) -> list[WordSite]:
    return silent_word_sites(EDITABLE_MARKER + code)


def _words(code: str) -> list[str]:
    return [site.word for site in _sites(code)]


def _run(argv: list[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, capture_output=True, text=True, cwd=cwd, timeout=TOOL_TIMEOUT_S, check=False)


def _symbols(tmp_path: Path, unit: str) -> dict[str, Any]:
    (tmp_path / "probe.i").write_text(unit, encoding="utf-8")
    shown = _run([find_cbmc(), "probe.i", *SHOW_SYMBOL_TABLE], tmp_path)
    assert shown.returncode == 0, shown.stdout + shown.stderr
    tables = [entry["symbolTable"] for entry in json.loads(shown.stdout) if isinstance(entry, dict) and "symbolTable" in entry]
    assert len(tables) == 1
    return tables[0]


def _base_names(symbols: dict[str, Any]) -> set[str]:
    return {symbol["baseName"] for symbol in symbols.values()}


def _field_names(symbols: dict[str, Any]) -> list[str]:
    components = symbols[STRUCT_TAG]["type"]["namedSub"]["components"]["sub"]
    return [component["namedSub"]["name"]["id"] for component in components]


def _kept_by_cbmc(tmp_path: Path, shape: str, name: str) -> bool:
    symbols = _symbols(tmp_path, SHAPES[shape].format(name=name))
    return name in (_field_names(symbols) if shape == FIELD else _base_names(symbols))


def _kept_by_clang(tmp_path: Path, shape: str, name: str) -> bool:
    (tmp_path / "probe.c").write_text(USES[shape].format(name=name), encoding="utf-8")
    return _run([find_clang(), CLANG_BUILD_STANDARD, "-fsyntax-only", "probe.c"], tmp_path).returncode == 0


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


def _assert_refused(result, file: str, lines: list[int], word: str) -> None:
    assert result.outcome is Outcome.ERROR and result.status is Status.TOOL_ERROR, result.summary
    assert SILENT_WORD_IN_TEXT in result.summary and f"{word} ({file}:{lines[0]})" in result.summary
    assert [d.rule_id for d in result.diagnostics] == [SILENT_WORD_RULE_ID] * len(lines)
    assert [(d.location.file, d.location.line) for d in result.diagnostics] == [(file, line) for line in lines]


def test_the_listed_words_are_the_dropped_words_and_the_storage_word():
    assert CBMC_SILENT_WORDS == CBMC_DROPPED_WORDS | CBMC_STORAGE_WORDS
    assert frozenset({STORAGE_WORD}) == CBMC_STORAGE_WORDS
    assert ATTRIBUTE_NAME_WORDS < CBMC_DROPPED_WORDS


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
        "struct s { char c; } __attribute((__aligned(16)));\n",
        "struct s { char c; } __attribute__((__aligned__));\n",
        "typedef struct {\n  long long m __attribute__ ((__aligned__ (__alignof__ (long long))));\n} max_align;\n",
        "long v __attribute__((\n    __aligned__(8)\n));\n",
        "long a __attribute__((__aligned__(8))), b __attribute__((__aligned__(16)));\n",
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
        ('long v __attribute__((section("__aligned__")));\n', ["__aligned__"]),
        ("struct s { long __aligned__; } __attribute__((__aligned__(8)));\n", ["__aligned__"]),
        ("long (__aligned__);\n", ["__aligned__"]),
        ("long f(long a, long __aligned);\n", ["__aligned"]),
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
    assert problem.summary == f"{WHAT} holds __w64 ({EDITABLE}), {SILENT_WORD_IN_TEXT}"
    assert [(d.rule_id, d.location.file, d.location.line) for d in problem.diagnostics] == [(SILENT_WORD_RULE_ID, EDITABLE, None)]


def test_text_without_a_listed_word_is_no_problem():
    assert silent_word_problem(WHAT, EDITABLE, EDITABLE_MARKER + SHAPES[FIELD].format(name=PLAIN_NAME)) is None


def test_the_summary_lists_a_few_sites_and_counts_the_rest():
    extra = 2
    code = "".join(f"long f{index}(long _cdecl);\n" for index in range(MAX_LISTED_WORDS + extra))
    problem = silent_word_problem(WHAT, EDITABLE, EDITABLE_MARKER + code)
    assert problem is not None
    listed = ", ".join(f"_cdecl ({EDITABLE}:{line})" for line in range(1, MAX_LISTED_WORDS + 1))
    assert problem.summary == f"{WHAT} holds {listed} (+{extra} more), {SILENT_WORD_IN_TEXT}"
    assert len(problem.diagnostics) == MAX_LISTED_WORDS + extra


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", DROPPED_WORDS)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_clang_keeps_each_dropped_word_as_a_name_and_cbmc_keeps_nothing_of_that_name(tmp_path, word, shape):
    assert _kept_by_clang(tmp_path, shape, word)
    assert not _kept_by_cbmc(tmp_path, shape, word)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("word", CLANG_KEYWORD_WORDS)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_a_calling_convention_word_clang_drops_too_is_read_alike_and_not_listed(tmp_path, word, shape):
    assert word not in CBMC_SILENT_WORDS
    assert not _kept_by_clang(tmp_path, shape, word)
    assert not _kept_by_cbmc(tmp_path, shape, word)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("name", KEPT_NAMES)
@pytest.mark.parametrize("shape", list(SHAPES))
def test_clang_and_cbmc_keep_a_name_that_only_holds_a_listed_word(tmp_path, name, shape):
    assert _kept_by_clang(tmp_path, shape, name)
    assert _kept_by_cbmc(tmp_path, shape, name)


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize("shape", [VARIABLE, PARAMETER])
def test_cbmc_keeps_nothing_named_like_its_storage_keyword(tmp_path, shape):
    assert _kept_by_clang(tmp_path, shape, STORAGE_WORD)
    assert not _kept_by_cbmc(tmp_path, shape, STORAGE_WORD)


@pytest.mark.usefixtures("needs_cbmc")
def test_a_typedef_named_like_the_storage_keyword_makes_the_declaration_an_int_for_cbmc(tmp_path):
    plain = _symbols(tmp_path, "typedef unsigned long probe_wide;\nprobe_wide probe_v;\n")
    keyword = _symbols(tmp_path, f"typedef unsigned long {STORAGE_WORD};\n{STORAGE_WORD} probe_v;\n")
    assert plain["probe_v"]["type"]["namedSub"]["width"]["id"] == LONG_WIDTH
    assert keyword["probe_v"]["type"]["namedSub"]["width"]["id"] == INT_WIDTH
    assert keyword["probe_v"]["type"]["id"] == "signedbv"


@pytest.mark.usefixtures("needs_cbmc")
def test_cbmc_reads_the_accepted_attribute_spelling_as_an_alignment(tmp_path):
    assert silent_word_sites(PADDED_STRUCT) == []
    (tmp_path / "padded.c").write_text(PADDED_STRUCT, encoding="utf-8")
    assert _run(["gcc", "-std=gnu11", "-fsyntax-only", "padded.c"], tmp_path).returncode == 0
    assert _run([find_cbmc(), "padded.c"], tmp_path).returncode == CBMC_VERIFIED_EXIT


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(
    ("fields", "file", "line", "word"),
    [
        ({"editable_field": DROPPED_FIELD}, EDITABLE, EDITABLE_FIELD_LINE, "__w64"),
        ({"header_field": HEADER_DROPPED_FIELD}, HEADER, HEADER_FIELD_LINE, "_cdecl"),
    ],
    ids=["editable", "protected_header"],
)
def test_a_dropped_field_is_an_error_before_any_verify_run(tmp_path, fields, file, line, word):
    result = run_cbmc(_frame_project(tmp_path, **fields))
    _assert_refused(result, file, [line], word)
    assert WHAT in result.summary
    assert [PREPROCESS_FLAG in invocation.argv for invocation in result.invocations] == [True]


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
@pytest.mark.parametrize(
    "fields", [{"editable_field": DROPPED_FIELD}, {"header_field": HEADER_DROPPED_FIELD}], ids=["editable", "protected_header"]
)
def test_the_overflow_behind_a_dropped_field_passes_when_the_word_rule_is_off(tmp_path, monkeypatch, fields):
    _rule_off(monkeypatch)
    result = run_cbmc(_frame_project(tmp_path, **fields))
    assert result.outcome is Outcome.PASS, result.summary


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
