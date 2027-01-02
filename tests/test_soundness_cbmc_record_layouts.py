from __future__ import annotations

import dataclasses

import pytest
from record_layout_support import (
    HEADER_FILE,
    NO_VERDICT,
    PLAIN_HEADER,
    SOURCE_FILE,
    UNION_TAIL,
    Shape,
    clang_index_is_outside_the_window,
    clang_runs_the_index_outside_the_window,
    held_layout_problem,
    layout_error,
    names_the_layout_rule,
    step_of,
    without_comparing_layouts_and_constants,
    without_the_operand_conversions,
    without_the_layout_step,
    without_the_text_comparison,
    without_the_word_rule,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.record_layouts import RECORD_LAYOUT_RULE_ID
from leanc.foundation.status import Outcome
from leanc.toolchain.dwarfdump import DWARFDUMP_NOT_FOUND

NOT_COMPARABLE = "the record layouts of clang and CBMC cannot be compared"
ONLY_CBMC_LISTS = "clang's debug info has no such record"
ONLY_CLANG_LISTS = "CBMC's symbol table has no such record"
SECOND_SOURCE = "src/w2.c"
EARLIER_SOURCE = "src/a2.c"
BYTE_BIT_FIELDS = (
    "struct w_frame { unsigned char version : 4, type : 4, rate : 4, size : 4, layer : 4, path : 1, count : 2; "
    "unsigned char density : 4, linear : 4, bca : 1; unsigned int start; };"
)
ALIGNED_BLOCK = "struct w_frame { unsigned char head[16]; } __attribute__((__aligned__));"
OTHER_SIZE_PROTOTYPE = "size_t w_other_size(void);"
OTHER_SIZE_UNIT = "#include <stddef.h>\n{record}\nsize_t w_other_size(void) {{ return sizeof(struct w_frame); }}\n"
WIDE_FRAME = "struct w_frame { char a[12]; };"
NARROW_FRAME = "struct w_frame { char a[4]; };"
PER_UNIT_INDEX = "(w_other_size() == 12 && sizeof(struct w_frame) == 4) ? 4 : 0"
TYPE_NAMES_OF_EVERY_KIND = "\n".join(
    [
        "typedef void w_fn(void);",
        "typedef int w_open[];",
        "typedef void w_void;",
        "typedef struct w_forward w_forward_t;",
        "typedef int (*w_callback)(int);",
        "typedef const unsigned long w_fixed;",
        "typedef _Atomic int w_shared;",
        "typedef int w_none[0];",
        "typedef double w_grid[2][3];",
        "typedef __int128 w_wide;",
        "enum w_color { W_RED, W_GREEN };",
        "typedef enum __attribute__((packed)) { W_ON, W_OFF } w_small;",
        "typedef float w_spaced __attribute__((aligned(8)));",
        "struct w_frame { int n; char data[]; };",
        "struct w_nested { struct { short x; short y; }; union { int i; float f; }; };",
    ]
)
VARIADIC_USER = (
    "#include <stdarg.h>\nstatic int w_sum(int n, ...) { va_list ap; int t; va_start(ap, n); t = va_arg(ap, int); "
    "va_end(ap); return t + n; }"
)


DIVERGENT_TWINS = {
    "aligned system typedef named by the project": (
        Shape("#include <pthread.h>", "_Alignof(__pthread_unwind_buf_t) / 4"),
        "the alignment of __pthread_unwind_buf_t is 8 bytes for CBMC, 16 bytes for clang",
    ),
    "union tail padding": (Shape(UNION_TAIL, "32 - sizeof(struct w_frame)"), "32 bytes for CBMC, 20 bytes for clang"),
    "byte-sized bit-fields": (Shape(BYTE_BIT_FIELDS, "sizeof(struct w_frame) - 8"), "8 bytes for CBMC, 12 bytes for clang"),
    "alignment attribute without an argument": (
        Shape("struct w_frame { unsigned char head[4]; } __attribute__((__aligned__));", "sizeof(struct w_frame) - 4"),
        "4 bytes for CBMC, 16 bytes for clang",
    ),
    "_Alignas of a type": (
        Shape("struct w_frame { _Alignas(long double) unsigned char head[4]; };", "sizeof(struct w_frame) - 4"),
        "4 bytes for CBMC, 16 bytes for clang",
    ),
    "aligned typedef as a member": (
        Shape(
            "typedef unsigned char w_cell __attribute__((aligned(2 * 8)));\nstruct w_frame { w_cell head; };",
            "sizeof(struct w_frame) / 4",
        ),
        "1 byte for CBMC, 16 bytes for clang",
    ),
    "alignment of a record of equal size": (
        Shape(ALIGNED_BLOCK, "_Alignof(struct w_frame) / 4"),
        "the alignment of struct w_frame is 1 byte for CBMC, 16 bytes for clang",
    ),
    "alignment hidden behind a trailing pack pragma": (
        Shape(ALIGNED_BLOCK, "_Alignof(struct w_frame) / 4", tail="#pragma pack(1)\n"),
        "the alignment of struct w_frame is 1 byte for CBMC, 16 bytes for clang",
    ),
    "aligned typedef of an array": (
        Shape("typedef unsigned char w_cell[16] __attribute__((__aligned__));", "_Alignof(w_cell) / 4"),
        "the alignment of w_cell is 1 byte for CBMC, 16 bytes for clang",
    ),
    "typedef of a complex type": (
        Shape("typedef _Complex double w_pair;", "_Alignof(w_pair) / 2"),
        "the alignment of w_pair is 1 byte for CBMC, 8 bytes for clang",
    ),
    "typedef of a vector type": (
        Shape("typedef int w_lanes __attribute__((vector_size(16)));", "_Alignof(w_lanes) / 4"),
        "the alignment of w_lanes is 1 byte for CBMC, 16 bytes for clang",
    ),
    "typedef of va_list": (
        Shape("#include <stdarg.h>\ntypedef va_list w_args;", "sizeof(w_args) / 6"),
        "the layout probe of w_args: 16 bytes for CBMC, 32 bytes for clang",
    ),
    "record declared in the protected header": (
        Shape("", "32 - sizeof(struct w_frame)", header=PLAIN_HEADER.replace("#endif", UNION_TAIL + "\n#endif")),
        f"struct w_frame declared at {HEADER_FILE}:5: 32 bytes for CBMC, 20 bytes for clang",
    ),
    "pack pop on an empty stack": (
        Shape("#pragma pack(1)\n#pragma pack(pop)\nstruct w_frame { char c; int i; };", "(8 - sizeof(struct w_frame)) + 1"),
        "8 bytes for CBMC, 5 bytes for clang",
    ),
    "-fpack-struct": (
        Shape("struct w_frame { char c; int i; };", "(8 - sizeof(struct w_frame)) + 1", flags=("-fpack-struct=1",)),
        "8 bytes for CBMC, 5 bytes for clang",
    ),
    "-fshort-enums in a record": (
        Shape(
            "enum w_kind { W_A, W_B };\nstruct w_frame { enum w_kind k; char c; };",
            "(8 - sizeof(struct w_frame)) * 2 / 3",
            flags=("-fshort-enums",),
        ),
        "8 bytes for CBMC, 2 bytes for clang",
    ),
    "-fshort-enums on an enumeration": (
        Shape("enum w_kind { W_A, W_B };", "(4 - sizeof(enum w_kind)) + 1", flags=("-fshort-enums",)),
        "the alignment of enum w_kind is 4 bytes for CBMC, 1 byte for clang",
    ),
    "-mms-bitfields": (
        Shape("struct w_frame { char a : 4; int b : 4; };", "sizeof(struct w_frame) - 4", flags=("-mms-bitfields",)),
        "4 bytes for CBMC, 8 bytes for clang",
    ),
}
RECORD_ONLY_THE_TEXT_OF_CBMC_DECLARES = Shape(
    "#ifndef __clang__\nstruct w_only { int a; };\nstatic struct w_only w_keep;\nint w_pick(void) { return w_keep.a; }\n#endif"
)
RECORDS_ONE_TOOL_LISTS = {
    "unused static object of an unnamed record type": (Shape("static struct { int a; } w_unused;"), ONLY_CLANG_LISTS),
    "unused local record": (
        Shape("static unsigned w_width(void) { struct w_local { int a; }; return 4; }", "w_width() - 4"),
        ONLY_CLANG_LISTS,
    ),
    "local record used only in offsetof": (
        Shape(
            "static unsigned w_width(void) { struct w_local { int a; char b; }; "
            "return (unsigned)__builtin_offsetof(struct w_local, b); }",
            "w_width() - 4",
        ),
        ONLY_CLANG_LISTS,
    ),
}
REAL_BUGS_BOTH_TOOLS_SEE = {
    "plain record": Shape("struct w_frame { int a; char b; };", "sizeof(struct w_frame) - 4"),
    "union both tools lay out alike": Shape(
        "struct w_frame { unsigned short kind; union { char name[16]; unsigned int speed; } body; };",
        "24 - sizeof(struct w_frame)",
    ),
    "member alignment by expression": Shape(
        "struct w_frame { unsigned char head[4] __attribute__((aligned(sizeof(long) * 2))); };",
        "sizeof(struct w_frame) - 4",
    ),
    "two alignment attributes": Shape(
        "struct w_frame { unsigned char head[4]; } __attribute__((aligned(4), aligned(16)));",
        "sizeof(struct w_frame) - 4",
    ),
    "numeric alignment of a typedef": Shape(
        "typedef unsigned char w_cell[16] __attribute__((aligned(16)));", "_Alignof(w_cell) / 4"
    ),
}
AGREEING_PROGRAMS = {
    "type names of every kind": Shape(TYPE_NAMES_OF_EVERY_KIND),
    "typedef of long double": Shape("typedef long double w_real;"),
    "long double member": Shape("struct w_frame { long double x; char c; };\nstatic struct w_frame keep;", "(unsigned)keep.c"),
    "variadic function": Shape(VARIADIC_USER),
    "local record in use": Shape(
        "static unsigned w_width(void) { struct w_local { int a; char b; } v = {4, 2}; return (unsigned)v.a; }",
        "w_width() - 4",
    ),
    "warnings as errors": Shape(
        "struct w_frame { int n; char data[]; };\nstatic struct w_frame *keep;",
        "keep ? 0 : 0",
        flags=("-Werror", "-Wall", "-Wextra"),
    ),
    "pedantic errors": Shape(
        "struct w_frame { int n; char data[]; };\nstatic struct w_frame *keep;", "keep ? 0 : 0", flags=("-pedantic-errors",)
    ),
    "debug information switched off": Shape("struct w_frame { int a; char b; };", flags=("-g0",)),
    "record tag only clang's own header declares": Shape("#include <stdatomic.h>"),
    "record typedef the two tools' own headers declare apart": Shape(
        "#include <stdatomic.h>\nstatic atomic_flag w_flag;", "sizeof(w_flag) - 1"
    ),
    "string that spells a tag only clang's own header declares": Shape(
        '#include <stdatomic.h>\nstatic const char *w_text = "struct atomic_flag";', "w_text ? 0 : 0"
    ),
    "aligned system typedefs the project does not name": Shape("#include <pthread.h>\n#include <link.h>"),
    "system record in use": Shape("#include <pthread.h>\nstatic pthread_mutex_t w_mx;", "sizeof(w_mx) - 40"),
    "attribute between the keyword and the tag": Shape(
        "struct __attribute__((__packed__)) w_frame { char c; int i; };", "sizeof(struct w_frame) - 5"
    ),
}
SHAPES_OF_REFUSED_TYPES = {
    "typedef of a complex type": DIVERGENT_TWINS["typedef of a complex type"][0],
    "typedef of long double": AGREEING_PROGRAMS["typedef of long double"],
    "long double member": AGREEING_PROGRAMS["long double member"],
    "alignment of a complex type": Shape("", "_Alignof(_Complex double) / 2"),
}
LAYOUT_NO_SIZE_WORD_MEASURES = Shape(f"{UNION_TAIL}\nstatic struct w_frame w_f;", f"32 - {step_of('w_f')}")
REFUSED_FLAGS = [
    "-fdebug-prefix-map=/x=/y",
    "-ffile-prefix-map=/x=/y",
    "-fdebug-compilation-dir=/x",
    "-ffile-compilation-dir=/x",
    "-gcodeview",
]


@pytest.fixture
def word_rule_off_for_refused_types(name, monkeypatch):
    if name in SHAPES_OF_REFUSED_TYPES:
        without_the_word_rule(monkeypatch)


@pytest.mark.parametrize("name", SHAPES_OF_REFUSED_TYPES)
def test_a_type_the_word_rule_refuses_keeps_the_gate_from_passing(tmp_path, needs_layout_tools, name):
    res = run_cbmc(SHAPES_OF_REFUSED_TYPES[name].project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE and res.details["front_end_words"], res.summary


@pytest.mark.parametrize("name", DIVERGENT_TWINS)
@pytest.mark.usefixtures("word_rule_off_for_refused_types")
def test_a_layout_only_clang_compiles_stops_the_gate(tmp_path, needs_layout_tools, name):
    shape, fragment = DIVERGENT_TWINS[name]
    assert clang_index_is_outside_the_window(tmp_path, shape)
    layout_error(run_cbmc(shape.project(tmp_path)), fragment)


@pytest.mark.parametrize("name", DIVERGENT_TWINS)
@pytest.mark.usefixtures("word_rule_off_for_refused_types")
def test_without_both_comparisons_cbmc_passes_the_out_of_bounds_write(tmp_path, needs_layout_tools, monkeypatch, name):
    shape, _ = DIVERGENT_TWINS[name]
    without_comparing_layouts_and_constants(monkeypatch)
    without_the_operand_conversions(monkeypatch)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("declared, outcome, advice", [
    (UNION_TAIL, Outcome.ERROR, "its longest member `name` ends after 14 bytes and the union after 16 bytes; give `name` 16 bytes"),
    (UNION_TAIL.replace("name[14]", "name[16]"), Outcome.PASS, None), (BYTE_BIT_FIELDS, Outcome.ERROR, None),
], ids=["shorter than its union", "as long as its union", "no union"])
def test_a_union_with_padding_is_refused_with_the_size_that_helps(tmp_path, needs_layout_tools, declared, outcome, advice):
    res = run_cbmc(Shape(declared, "0").project(tmp_path))
    assert res.outcome is outcome and ("longest member" in res.summary) == (advice is not None), res.summary
    assert advice is None or advice in res.summary, res.summary


@pytest.mark.parametrize("name", REAL_BUGS_BOTH_TOOLS_SEE)
def test_a_layout_both_tools_share_reaches_the_counterexample(tmp_path, needs_layout_tools, name):
    shape = REAL_BUGS_BOTH_TOOLS_SEE[name]
    assert clang_index_is_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.FAIL, res.summary
    assert res.details["record_layouts"][SOURCE_FILE]["alignment_probes"] >= 1


@pytest.mark.parametrize("name", AGREEING_PROGRAMS)
@pytest.mark.usefixtures("word_rule_off_for_refused_types")
def test_an_agreeing_program_passes(tmp_path, needs_layout_tools, name):
    res = run_cbmc(AGREEING_PROGRAMS[name].project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.diagnostics == []


def test_a_layout_no_size_word_measures_stops_the_gate(tmp_path, needs_layout_tools):
    assert clang_runs_the_index_outside_the_window(tmp_path, LAYOUT_NO_SIZE_WORD_MEASURES)
    layout_error(run_cbmc(LAYOUT_NO_SIZE_WORD_MEASURES.project(tmp_path)), "32 bytes for CBMC, 20 bytes for clang")


def test_without_the_layout_step_the_constant_check_does_not_see_that_layout(tmp_path, needs_layout_tools, monkeypatch):
    without_the_layout_step(monkeypatch)
    res = run_cbmc(LAYOUT_NO_SIZE_WORD_MEASURES.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


def test_the_compared_records_and_probes_are_counted(tmp_path, needs_layout_tools):
    shape = Shape("struct w_frame { int a; char b; };\nstatic struct w_frame keep;", "keep.b")
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    counts = res.details["record_layouts"][SOURCE_FILE]
    assert counts == {"cbmc_records": 3, "clang_records": 3, "probes": 2, "alignment_probes": 1}


@pytest.mark.parametrize("name", RECORDS_ONE_TOOL_LISTS)
def test_a_project_record_only_one_tool_lists_is_refused(tmp_path, needs_layout_tools, name):
    shape, fragment = RECORDS_ONE_TOOL_LISTS[name]
    layout_error(run_cbmc(shape.project(tmp_path)), fragment)


@pytest.mark.parametrize("name", RECORDS_ONE_TOOL_LISTS)
def test_the_refused_one_tool_records_belong_to_honest_programs(tmp_path, needs_layout_tools, monkeypatch, name):
    shape, _ = RECORDS_ONE_TOOL_LISTS[name]
    without_the_layout_step(monkeypatch)
    assert run_cbmc(shape.project(tmp_path)).outcome is Outcome.PASS


def test_a_record_only_the_text_of_cbmc_declares_is_refused_by_the_layout_step_and_by_the_text_comparison(tmp_path, needs_layout_tools):
    res = run_cbmc(RECORD_ONLY_THE_TEXT_OF_CBMC_DECLARES.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE and "print different project text" in res.summary, res.summary
    held_layout_problem(res, ONLY_CBMC_LISTS)


def test_the_layout_step_alone_refuses_a_record_only_the_text_of_cbmc_declares(tmp_path, needs_layout_tools, monkeypatch):
    without_the_text_comparison(monkeypatch)
    layout_error(run_cbmc(RECORD_ONLY_THE_TEXT_OF_CBMC_DECLARES.project(tmp_path)), ONLY_CBMC_LISTS)


def test_without_both_steps_a_record_only_the_text_of_cbmc_declares_passes(tmp_path, needs_layout_tools, monkeypatch):
    without_the_text_comparison(monkeypatch)
    without_the_layout_step(monkeypatch)
    assert run_cbmc(RECORD_ONLY_THE_TEXT_OF_CBMC_DECLARES.project(tmp_path)).outcome is Outcome.PASS


def test_a_record_named_like_a_probe_is_an_error(tmp_path, needs_layout_tools):
    shape = Shape("struct leanc_layout_probe_0 { int x; };\nstruct w_frame { int a; };")
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.ERROR, res.summary
    assert "the debug-info compile of clang's preprocessed text of src/w.c failed" in res.summary


@pytest.mark.parametrize("earlier_or_later", [SECOND_SOURCE, EARLIER_SOURCE])
def test_cbmc_keeps_the_layout_of_each_unit_for_a_tag_two_units_define(tmp_path, needs_layout_tools, earlier_or_later):
    other = OTHER_SIZE_UNIT.format(record=WIDE_FRAME)
    shape = Shape(f"{OTHER_SIZE_PROTOTYPE}\n{NARROW_FRAME}", PER_UNIT_INDEX, more_sources=((earlier_or_later, other),))
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.FAIL, res.summary
    assert set(res.details["record_layouts"]) == {SOURCE_FILE, earlier_or_later}


def test_a_divergent_record_in_a_second_unit_stops_the_gate(tmp_path, needs_layout_tools):
    other = OTHER_SIZE_UNIT.format(record=UNION_TAIL)
    shape = Shape(OTHER_SIZE_PROTOTYPE, "32 - w_other_size()", more_sources=((SECOND_SOURCE, other),))
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.ERROR, res.summary
    assert f"the editable source {SECOND_SOURCE}" in res.summary
    assert f"struct w_frame declared at {SECOND_SOURCE}:2: 32 bytes for CBMC, 20 bytes for clang" in res.summary


def test_a_unit_without_debug_information_counts_no_records(tmp_path, needs_layout_tools):
    shape = Shape("struct w_frame { int a; };", more_sources=((SECOND_SOURCE, "int w_only_a_prototype(int);\n"),))
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["record_layouts"][SECOND_SOURCE] == {
        "cbmc_records": 0,
        "clang_records": 0,
        "probes": 0,
        "alignment_probes": 0,
    }


@pytest.mark.parametrize("flag", REFUSED_FLAGS)
def test_flags_that_rewrite_debug_information_names_are_an_error(tmp_path, needs_layout_tools, flag):
    res = run_cbmc(Shape("struct w_frame { int a; };", flags=(flag,)).project(tmp_path))
    assert res.outcome is Outcome.ERROR, res.summary
    assert NOT_COMPARABLE in res.summary and flag in res.summary and NO_VERDICT in res.summary
    names_the_layout_rule(res, RECORD_LAYOUT_RULE_ID)


def test_a_missing_dwarfdump_is_an_error(tmp_path, needs_layout_tools):
    ctx = Shape("struct w_frame { int a; };").project(tmp_path)
    ctx.tools = dataclasses.replace(ctx.tools, dwarfdump=None, dwarfdump_version=None)
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.ERROR, res.summary
    assert NOT_COMPARABLE in res.summary and DWARFDUMP_NOT_FOUND in res.summary


@pytest.mark.parametrize("version", ["LLVM version 17.0.6", "llvm-dwarfdump", None])
def test_a_dwarfdump_of_another_llvm_release_is_an_error(tmp_path, needs_layout_tools, version):
    ctx = Shape("struct w_frame { int a; };").project(tmp_path)
    ctx.tools = dataclasses.replace(ctx.tools, dwarfdump_version=version)
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.ERROR, res.summary
    assert NOT_COMPARABLE in res.summary and "is not the LLVM release of the compiler" in res.summary


def test_an_unknown_compiler_release_is_an_error(tmp_path, needs_layout_tools):
    ctx = Shape("struct w_frame { int a; };").project(tmp_path)
    ctx.tools = dataclasses.replace(ctx.tools, clang_version=None)
    res = run_cbmc(ctx)
    assert res.outcome is Outcome.ERROR, res.summary
    assert NOT_COMPARABLE in res.summary
