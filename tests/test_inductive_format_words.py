from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from goto_pipeline_support import GOTO_CC_MACHINE, run_tool, tool
from inductive_build_support import TALLY, TALLY_HEADER, TALLY_SOURCE, built, tally_context, tally_spec_data

from leanc.backends.cbmc.program_inputs import checked_unit_path
from leanc.backends.cbmc.symbol_table import parse_symbol_table
from leanc.backends.inductive import build as inductive_build
from leanc.backends.inductive.cbmc_only_words import (
    CBMC_FORMAT_WORDS,
    GNU89_NAME_WORDS,
    STRICT_STANDARD_NAME_WORDS,
    WORD_RULE,
    cbmc_only_word_problems,
    compiler_names_for,
    gcc_names_for,
)
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.clang_nodes import Unit
from leanc.specs.model import Spec

BELOW = ("tally_below",)
UNIT_MARKER = '# 1 "src/tally.c"\n'
PROBE_UNIT = "probe.i"
PROBE_SOURCE = "probe.c"
PROBE_PROGRAM = "probe.goto"
GNU11 = "gnu11"
STRICT_C17 = "c17"
HALVING_LIMIT = 115
PROBE_UNWIND = "120"
PROVED = "VERIFICATION SUCCESSFUL"
COMPILE_STEP_PREFIX = "verify compile"
GCC_SYNTAX_ONLY = ["-fsyntax-only", "-Werror", "-Wall", "-Wextra", "-Wno-unused-variable"]
FORMAT_WORD_SOURCE = TALLY / "src" / "format_word.c"
FORMAT_WORD_LINE = 36
BUMP_HEADER = "include/bump.h"
BUMP_INCLUDE_AFTER_THE_LOOPS = '\n#include "bump.h"\n'
BUMP_WITH_AN_ASM_PARAMETER = "static inline long tally_bump(long asm)\n{\n    return asm + 1;\n}\n"
NO_NATIVE_READING = "_Float128x"


@dataclass(frozen=True)
class NativeFormat:
    spelling: str
    size: int
    alignment: int
    halvings: int | None = None
    digits_macro: str | None = None


REFUSED_FORMATS = {
    "__bf16": NativeFormat("__bf16", 2, 2, 7, "__BFLT16_MANT_DIG__"),
    "_Float32x": NativeFormat("_Float32x", 8, 8, 52, "__FLT32X_MANT_DIG__"),
    "_Float64x": NativeFormat("_Float64x", 16, 16, 63, "__FLT64X_MANT_DIG__"),
    "__float80": NativeFormat("__float80", 16, 16, 63, "__LDBL_MANT_DIG__"),
    "_Decimal32": NativeFormat("_Decimal32", 4, 4, 20),
    "_Decimal64": NativeFormat("_Decimal64", 8, 8, 50),
    "_Decimal128": NativeFormat("_Decimal128", 16, 16, 110),
    "_Complex": NativeFormat("_Complex double", 16, 8),
    "__complex__": NativeFormat("__complex__ double", 16, 8),
    "__complex": NativeFormat("__complex double", 16, 8),
}
SAME_FORMATS = [
    NativeFormat("float", 4, 4, 23, "__FLT_MANT_DIG__"),
    NativeFormat("double", 8, 8, 52, "__DBL_MANT_DIG__"),
    NativeFormat("_Float16", 2, 2, 10, "__FLT16_MANT_DIG__"),
    NativeFormat("_Float32", 4, 4, 23, "__FLT32_MANT_DIG__"),
    NativeFormat("_Float64", 8, 8, 52, "__FLT64_MANT_DIG__"),
    NativeFormat("_Float128", 16, 16, 112, "__FLT128_MANT_DIG__"),
    NativeFormat("__float128", 16, 16, 112, "__FLT128_MANT_DIG__"),
]
LONG_DOUBLE = NativeFormat("long double", 16, 16, 63, "__LDBL_MANT_DIG__")
LAYOUT_CLAIM = "sizeof(probe_t) == {size} && _Alignof(probe_t) == {alignment}"
HALVING_PROBE = (
    "typedef {spelling} probe_t;\n"
    "int main(void)\n"
    "{{\n"
    "    probe_t one = 1;\n"
    "    probe_t step = 1;\n"
    "    int halvings = 0;\n"
    "    while (halvings < {limit}) {{\n"
    "        probe_t half = step / 2;\n"
    "        probe_t sum = one + half;\n"
    "        if (sum == one)\n"
    "            break;\n"
    "        step = half;\n"
    "        halvings++;\n"
    "    }}\n"
    '    __CPROVER_assert({layout} && halvings == {halvings}, "native format");\n'
    "    return 0;\n"
    "}}\n"
)
LAYOUT_PROBE = 'typedef {spelling} probe_t;\nint main(void)\n{{\n    __CPROVER_assert({layout}, "native format");\n    return 0;\n}}\n'


def problems(code: str, names: frozenset[str] = frozenset()) -> list[str]:
    return cbmc_only_word_problems(UNIT_MARKER + code, names)


def gcc_accepts(tmp_path, standard: str, text: str) -> bool:
    (tmp_path / PROBE_SOURCE).write_text(text, encoding="utf-8")
    return run_tool([tool("gcc"), f"-std={standard}", *GCC_SYNTAX_ONLY, PROBE_SOURCE], tmp_path).returncode == 0


def gcc_holds_the_native_format(tmp_path, native: NativeFormat) -> bool:
    layout = LAYOUT_CLAIM.format(size=native.size, alignment=native.alignment)
    text = f'typedef {native.spelling} probe_t;\n_Static_assert({layout}, "layout");\n'
    if native.digits_macro is not None:
        text += f'_Static_assert({native.digits_macro} - 1 == {native.halvings}, "digits");\n'
    return gcc_accepts(tmp_path, GNU11, text)


def goto_cc_compiles(tmp_path, text: str) -> bool:
    (tmp_path / PROBE_UNIT).write_text(text, encoding="utf-8")
    argv = [tool("goto-cc"), *GOTO_CC_MACHINE, f"-std={GNU11}", "-o", PROBE_PROGRAM, PROBE_UNIT]
    return run_tool(argv, tmp_path).returncode == 0


def cbmc_proves_the_native_format(tmp_path, native: NativeFormat) -> bool:
    layout = LAYOUT_CLAIM.format(size=native.size, alignment=native.alignment)
    if native.halvings is None:
        text = LAYOUT_PROBE.format(spelling=native.spelling, layout=layout)
    else:
        text = HALVING_PROBE.format(spelling=native.spelling, layout=layout, limit=HALVING_LIMIT, halvings=native.halvings)
    if not goto_cc_compiles(tmp_path, text):
        return False
    checked = run_tool([tool("cbmc"), PROBE_PROGRAM, "--unwind", PROBE_UNWIND, "--no-unwinding-assertions"], tmp_path)
    return PROVED in checked.stdout


def test_every_refused_type_word_has_a_measured_row():
    assert set(REFUSED_FORMATS) | {NO_NATIVE_READING} == CBMC_FORMAT_WORDS
    assert all(word in WORD_RULE for word in CBMC_FORMAT_WORDS)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("word", sorted(REFUSED_FORMATS))
def test_cbmc_does_not_prove_the_format_gcc_gives_a_refused_type_word(tmp_path, word):
    native = REFUSED_FORMATS[word]
    assert gcc_holds_the_native_format(tmp_path, native)
    assert not cbmc_proves_the_native_format(tmp_path, native)


@pytest.mark.usefixtures("needs_cbmc")
def test_goto_cc_takes_a_type_word_gcc_has_no_type_for(tmp_path):
    declaration = f"{NO_NATIVE_READING} probe;\n"
    assert not gcc_accepts(tmp_path, GNU11, declaration)
    assert goto_cc_compiles(tmp_path, declaration)


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("native", SAME_FORMATS, ids=lambda native: native.spelling)
def test_cbmc_proves_the_format_gcc_gives_an_accepted_type_word(tmp_path, native):
    assert gcc_holds_the_native_format(tmp_path, native)
    assert cbmc_proves_the_native_format(tmp_path, native)
    assert problems(f"{native.spelling} probe;\n") == []


@pytest.mark.usefixtures("needs_cbmc")
def test_long_double_differs_as_well_and_stays_accepted_as_a_documented_gap(tmp_path):
    assert gcc_holds_the_native_format(tmp_path, LONG_DOUBLE)
    assert not cbmc_proves_the_native_format(tmp_path, LONG_DOUBLE)
    assert problems("long double wide;\n") == []


@pytest.mark.parametrize(
    "code, word",
    [
        ("struct scaled { char tag; _Float32x scale; };\n", "_Float32x"),
        ("_Float64x wide;\n", "_Float64x"),
        ("union half { unsigned short bits; __bf16 value; };\n", "__bf16"),
        ("__float80 extended;\n", "__float80"),
        ("_Float128x widest;\n", "_Float128x"),
        ("_Decimal64 price;\n", "_Decimal64"),
        ("struct wire { char tag; double _Complex value; };\n", "_Complex"),
        ("__complex__ float pair;\n", "__complex__"),
        ("double __complex pair;\n", "__complex"),
    ],
)
def test_a_type_word_cbmc_formats_differently_is_reported(code, word):
    assert problems(code) == [f"src/tally.c:1: {word}"]


def test_names_that_only_contain_a_type_word_are_accepted():
    assert problems('long _Complex_count; long my_Float32x; const char *s = "_Float64x __bf16";\n') == []


@pytest.mark.parametrize(
    "flags, expected",
    [
        ([], STRICT_STANDARD_NAME_WORDS),
        (["-std=c11"], STRICT_STANDARD_NAME_WORDS),
        (["-std=iso9899:1999"], STRICT_STANDARD_NAME_WORDS),
        (["-std=gnu11"], frozenset()),
        (["-std=gnu17"], frozenset()),
        (["-std=gnu89"], GNU89_NAME_WORDS),
    ],
)
def test_asm_and_typeof_are_names_only_where_the_build_standard_is_not_a_gnu_one(flags, expected):
    data = tally_spec_data(BELOW)
    data["compile"] = {"flags": flags}
    spec = Spec.model_validate(data)
    assert compiler_names_for(spec) == expected
    assert gcc_names_for(spec) == expected - STRICT_STANDARD_NAME_WORDS


@pytest.mark.parametrize("word", sorted(STRICT_STANDARD_NAME_WORDS))
def test_a_strict_standard_name_is_reported_only_for_a_strict_standard_build(word):
    code = f"static inline long bump(long {word}) {{ return {word} + 1; }}\n"
    assert problems(code, STRICT_STANDARD_NAME_WORDS) == [f"src/tally.c:1: {word}", f"src/tally.c:1: {word}"]
    assert problems(code) == []


def kept_as_a_long_object(tmp_path, word: str) -> bool:
    if not goto_cc_compiles(tmp_path, f"long {word};\n"):
        return False
    shown = run_tool([tool("goto-instrument"), "--show-symbol-table", "--json-ui", PROBE_PROGRAM], tmp_path)
    table = parse_symbol_table(shown.stdout)
    assert not isinstance(table, str), table
    return word in table and table[word].defines and not table[word].is_type


@pytest.mark.usefixtures("needs_cbmc")
@pytest.mark.parametrize("word", sorted(STRICT_STANDARD_NAME_WORDS))
def test_a_strict_standard_reads_a_name_where_the_gnu_mode_of_both_tools_reads_a_keyword(tmp_path, word):
    declaration = f"long {word};\n"
    assert gcc_accepts(tmp_path, STRICT_C17, declaration)
    assert not gcc_accepts(tmp_path, GNU11, declaration)
    assert not kept_as_a_long_object(tmp_path, word)


def compiled_anything(build) -> bool:
    return any(label.startswith(COMPILE_STEP_PREFIX) for label in build.argv)


@pytest.mark.usefixtures("needs_cbmc")
def test_an_editable_field_of_a_type_cbmc_formats_differently_is_an_error_before_compiling(tmp_path):
    build = built(tally_context(tmp_path, source=FORMAT_WORD_SOURCE, data=tally_spec_data(BELOW)))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"editable code or a header it includes {WORD_RULE}"
    assert build.problem.details == (f"src/tally.c:{FORMAT_WORD_LINE}: _Float32x",)
    assert not compiled_anything(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_goto_cc_takes_the_editable_field_without_a_message_when_the_word_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "cbmc_only_word_problems", lambda *args: [])
    build = built(tally_context(tmp_path, source=FORMAT_WORD_SOURCE, data=tally_spec_data(BELOW)))
    assert build.built, build.problem


def project_with_an_editable_only_header() -> dict[str, str]:
    source = (TALLY / TALLY_SOURCE).read_text(encoding="utf-8")
    return {BUMP_HEADER: BUMP_WITH_AN_ASM_PARAMETER, TALLY_SOURCE: source + BUMP_INCLUDE_AFTER_THE_LOOPS}


def spec_data_with_the_editable_only_header(flags: list[str]) -> dict[str, Any]:
    data = tally_spec_data(BELOW)
    data["sources"]["headers"] = [TALLY_HEADER, BUMP_HEADER]
    data["compile"] = {"flags": flags}
    return data


def with_the_raw_text_where_clang_reads_a_keyword(monkeypatch) -> None:
    monkeypatch.setattr(inductive_build, "converted_text", lambda ctx, source, names, **_: checked_unit_path(ctx, source).read_text(encoding="utf-8"))
    monkeypatch.setattr(inductive_build, "editable_tree", lambda steps, root, source, text: Unit(source, []))


@pytest.mark.usefixtures("needs_cbmc")
def test_a_parameter_named_asm_in_a_header_only_the_editable_code_includes_is_an_error_before_compiling(tmp_path):
    data = spec_data_with_the_editable_only_header([])
    build = built(tally_context(tmp_path, data=data, extra=project_with_an_editable_only_header()))
    assert build.problem.outcome is Outcome.ERROR and build.problem.reason is Reason.TOOL_ERROR
    assert build.problem.summary == f"editable code or a header it includes {WORD_RULE}"
    assert build.problem.details == (f"{BUMP_HEADER}:1: asm", f"{BUMP_HEADER}:3: asm")
    assert not compiled_anything(build)


@pytest.mark.usefixtures("needs_cbmc")
def test_goto_cc_takes_the_asm_parameter_without_a_message_when_the_word_check_is_skipped(tmp_path, monkeypatch):
    monkeypatch.setattr(inductive_build, "cbmc_only_word_problems", lambda *args: [])
    with_the_raw_text_where_clang_reads_a_keyword(monkeypatch)
    data = spec_data_with_the_editable_only_header([])
    build = built(tally_context(tmp_path, data=data, extra=project_with_an_editable_only_header()))
    assert build.built, build.problem


@pytest.mark.usefixtures("needs_cbmc")
def test_a_gnu_standard_build_leaves_the_asm_parameter_to_the_compiler_that_reads_a_keyword_too(tmp_path, monkeypatch):
    with_the_raw_text_where_clang_reads_a_keyword(monkeypatch)
    data = spec_data_with_the_editable_only_header(["-std=gnu11"])
    build = built(tally_context(tmp_path, data=data, extra=project_with_an_editable_only_header()))
    assert build.built, build.problem
