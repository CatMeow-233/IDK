from __future__ import annotations

from dataclasses import dataclass

import pytest
from record_layout_support import (
    DISAGREEMENT,
    ELEMENT_DISTANCE,
    NO_COMPARISON,
    PLAIN_HEADER,
    Shape,
    clang_compiles,
    clang_runs_the_index_outside_the_window,
    held_layout_problem,
    layout_error,
    layout_refusal,
    second_element_of,
    step_of,
    without_the_layout_step,
    without_the_operand_conversions,
    without_the_record_census,
    without_the_refusal_of_tags_clang_declares_itself,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.gate import RECORD_LAYOUT_PROBLEM
from leanc.foundation.status import Outcome
from leanc.rules.record_census import BUILTIN_RECORD_TAGS

ZERO_WIDTH_GAP = "char c; int : 0; char d;"
ZERO_WIDTH_GAP_AS_CBMC_READS_IT = "char c; char : 8; char : 8; char : 8; char d; char : 8; char : 8; char : 8;"
ALIGNED_HEAD = "_Alignas(long long) char c; char : 8; char : 8; char : 8; char d;"
ALIGNED_HEAD_AS_CBMC_READS_IT = "char c; char : 8; char : 8; char : 8; char d;"
DECOY_FUNCTION = "void w_decoy(void);\nvoid w_decoy(void)\n{{\n    struct s {{ {members} }};\n}}\n"
INSIDE_THE_WINDOW = '_Static_assert({index} == 0, "the index clang compiles is the first cell");\n'
TWO_UNDER_ONE_TAG = "clang laid out 2 record(s) named struct s and its debug information lists 1"
UNLISTED_UNNAMED = "clang laid out struct (unnamed at src/w.c:"
UNLISTED = "which its debug information does not list"
NO_DECLARATION_LINE = "without a declaration line"
NO_CENSUS = "do not match one for one"
LISTING_RUN_FAILED = "the record-listing compile of src/w.c failed with exit code 1"
FAILS_IN_THE_LISTING_RUN_ALONE = "can fail in this run alone"


A_TAG_CLANG_DECLARES_ITSELF = "the tag of a record clang declares itself"
HEADER_END = "#endif\n"
HEADER_RECORD_ON_THE_LINE_OF_A_SOURCE_RECORD = Shape(
    "\n\n\nstruct { char e; int f; } w_object;",
    f"9 - {ELEMENT_DISTANCE}",
    header=PLAIN_HEADER.replace(HEADER_END, second_element_of(f"struct {{ {ZERO_WIDTH_GAP} }}") + HEADER_END),
)


def _record_inside_a_cast_under_the_tag_of_two_others(tag: str) -> Shape:
    return Shape(
        f"void w_decoy(void);\nvoid w_decoy(void) {{ struct {tag} {{ {ZERO_WIDTH_GAP_AS_CBMC_READS_IT} }}; }} "
        f"static size_t w_v(void) {{ struct\n{tag} {{ {ZERO_WIDTH_GAP} }} v; v.c = 1; v.d = 2; return {step_of('v')} + (size_t)(v.d - v.c - 1); }} "
        f"void *w_q = (struct {tag} {{ {ALIGNED_HEAD_AS_CBMC_READS_IT} }} *)0;",
        "9 - w_v()",
    )


@dataclass(frozen=True)
class DecoyTwin:
    shape: Shape
    fragment: str


DECOY_TWINS = {
    "tagged record inside a cast and an unused record of its tag": DecoyTwin(
        Shape(
            DECOY_FUNCTION.format(members=ZERO_WIDTH_GAP_AS_CBMC_READS_IT) + second_element_of(f"struct s {{ {ZERO_WIDTH_GAP} }}"),
            f"9 - {ELEMENT_DISTANCE}",
        ),
        TWO_UNDER_ONE_TAG,
    ),
    "aligned tagged record inside a cast and an unused record of its tag": DecoyTwin(
        Shape(
            DECOY_FUNCTION.format(members=ALIGNED_HEAD_AS_CBMC_READS_IT) + second_element_of(f"struct s {{ {ALIGNED_HEAD} }}"),
            f"{ELEMENT_DISTANCE} - 4",
        ),
        TWO_UNDER_ONE_TAG,
    ),
    "unnamed record inside a cast and a used record with its member names on its line": DecoyTwin(
        Shape(
            f"struct {{ {ZERO_WIDTH_GAP_AS_CBMC_READS_IT} }} w_v; " + second_element_of(f"struct {{ {ZERO_WIDTH_GAP} }}"),
            f"9 - {ELEMENT_DISTANCE} + (w_v.c & 0)",
        ),
        UNLISTED_UNNAMED,
    ),
    "unnamed record CBMC keeps under an earlier one and a record inside sizeof on its line": DecoyTwin(
        Shape(
            "struct { char c; } w_d;\nstruct __attribute__((aligned)) { char c; } w_x; "
            "unsigned long w_n = sizeof(struct { _Alignas(16) char c; });",
            f"{step_of('w_x')} / 4 + (w_d.c & 0) + (w_n & 0)",
        ),
        UNLISTED_UNNAMED,
    ),
    "the same with a third record of other member names on the line": DecoyTwin(
        Shape(
            "struct { char c; } w_d;\nstruct __attribute__((aligned)) { char c; } w_x; struct { int z; } w_z; "
            "unsigned long w_n = sizeof(struct { _Alignas(16) char c; });",
            f"{step_of('w_x')} / 4 + (w_d.c & 0) + (w_n & 0) + (unsigned)(w_z.z & 0)",
        ),
        UNLISTED_UNNAMED,
    ),
    "unnamed record CBMC keeps under an earlier one and a record inside a cast on its line": DecoyTwin(
        Shape(
            "struct { char c; } w_d;\nstruct __attribute__((aligned)) { char c; } w_x; "
            "void *w_q = (struct { _Alignas(16) char c; } *)0;",
            f"{step_of('w_x')} / 4 + (w_d.c & 0)",
        ),
        UNLISTED_UNNAMED,
    ),
    "unnamed record CBMC keeps under an earlier one and a record of a static function called only in dead code on its line": DecoyTwin(
        Shape(
            "struct { char c; } w_d;\nstruct __attribute__((aligned)) { char c; } w_x; "
            "static void w_h(void) { struct { _Alignas(16) char c; } m; (void)m; } void w_k(void) { if (0) w_h(); }",
            f"{step_of('w_x')} / 4 + (w_d.c & 0)",
        ),
        UNLISTED_UNNAMED,
    ),
    "tagged record with its tag on the next line, an unused record on its keyword line and a record inside a cast on its tag line": DecoyTwin(
        _record_inside_a_cast_under_the_tag_of_two_others("w_s"),
        "clang laid out 3 record(s) named struct w_s and its debug information lists 2",
    ),
}
MERGED_UNNAMED = Shape(
    "struct { char c; } w_d;\nstruct __attribute__((aligned)) { char c; } w_x; struct { _Alignas(16) char c; } w_y;",
    f"{step_of('w_x')} / 4 + (w_d.c & 0) + (w_y.c & 0)",
)
EXPRESSION_RECORDS = {
    "unnamed record inside sizeof": (
        Shape("static unsigned w_width(void) { return (unsigned)sizeof(struct { int a; char b; }); }", "w_width() - 8"),
        UNLISTED,
    ),
    "tagged record inside sizeof": (
        Shape("static unsigned w_width(void) { return (unsigned)sizeof(struct w_in { int a; char b; }); }", "w_width() - 8"),
        "clang laid out 1 record(s) named struct w_in and its debug information lists 0",
    ),
    "unnamed record inside offsetof": (
        Shape("static unsigned w_width(void) { return (unsigned)__builtin_offsetof(struct { char c; long d; }, d); }", "w_width() - 8"),
        UNLISTED,
    ),
    "unnamed union inside _Alignof": (
        Shape("static unsigned w_width(void) { return (unsigned)_Alignof(union { char c; long d; }); }", "w_width() - 8"),
        UNLISTED,
    ),
    "unnamed record of a compound literal": (
        Shape("static int w_take(const int *p) { return p[0] + p[1]; }", "(unsigned)w_take(&(struct { int x; int y; }){1, 2}.x) - 3"),
        UNLISTED,
    ),
    "union inside a static inline function the unit does not call": (
        Shape("static inline unsigned w_bits(float f) { union { float f; unsigned u; } pun; pun.f = f; return pun.u; }"),
        UNLISTED,
    ),
    "struct inside a static function the unit does not call": (
        Shape("static int w_un(void) { struct w_loc { int a; char b; } v = {1, 2}; return v.a + v.b; }"),
        "clang laid out 1 record(s) named struct w_loc and its debug information lists 0",
    ),
    "unnamed record of a build-time assertion macro": (
        Shape(
            "#define W_MUST_BE_ZERO(e) (sizeof(struct { int : -!!(e); }))\n"
            "static unsigned w_width(void) { return (unsigned)W_MUST_BE_ZERO(sizeof(int) != 4); }",
            "w_width()",
        ),
        UNLISTED,
    ),
    "unnamed record inside a parameter list": (
        Shape("int w_take(struct { int a; } *p);"),
        UNLISTED,
    ),
    "records an intrinsics header defines inside its inline helpers": (
        Shape(
            "#include <emmintrin.h>\nstatic int w_sum(void) { __m128i a = _mm_set1_epi32(1); __m128i b = _mm_add_epi32(a, a); "
            "return _mm_cvtsi128_si32(b); }",
            "(unsigned)w_sum() - 2",
        ),
        "named struct __loadu_",
    ),
    "records <xmmintrin.h> defines inside its inline helpers, in a unit that calls none": (
        Shape("#include <xmmintrin.h>"),
        "named struct __loadu_",
    ),
}
CBMC_ONLY_HEADER = (
    "#ifndef W_H\n#define W_H\n#include <stddef.h>\nunsigned w_tally(const unsigned char *table, size_t count);\n"
    "#ifdef __clang__\n#define W_MASK\n#else\n#define W_MASK struct { _Alignas(16) char c; } w_y;\n#endif\n#endif\n"
)
RECORD_A_HEADER_DECLARES_FOR_CBMC_ALONE = Shape(
    "struct { char c; } w_d;\nstruct __attribute__((aligned)) { char c; } w_x; W_MASK",
    f"{step_of('w_x')} / 4 + (w_d.c & 0)",
    header=CBMC_ONLY_HEADER,
)
TRAILING_PACKED = "struct w_wire { char kind; int length; } __attribute__((packed));\n"
RECORDS_WITH_AN_ATTRIBUTE_AFTER_THE_BRACE = {
    "packed": Shape(TRAILING_PACKED + "static struct w_wire keep;", "sizeof(keep) - 5"),
    "aligned by a number": Shape(
        "struct w_cell { char c; } __attribute__((aligned(8)));\nstatic struct w_cell keep;", "sizeof(keep) - 8"
    ),
    "packed typedef of an unnamed record": Shape(
        "typedef struct { char kind; int length; } __attribute__((packed)) w_wire;\nstatic w_wire keep;", "sizeof(keep) - 5"
    ),
}
SIZE_ASSERTED_AFTER_A_TRAILING_ATTRIBUTE = {
    "static assertion on a packed size": Shape(
        TRAILING_PACKED + '_Static_assert(sizeof(struct w_wire) == 5, "wire size");\nstatic struct w_wire keep;', "sizeof(keep) - 5"
    ),
    "array bound that is negative unless the packed size holds": Shape(
        TRAILING_PACKED + "typedef char w_wire_is_5[sizeof(struct w_wire) == 5 ? 1 : -1];\nstatic struct w_wire keep;", "sizeof(keep) - 5"
    ),
}
LEADING_PACKED = "struct __attribute__((packed)) w_wire { char kind; int length; };\n"
PRAGMA_PACKED = "#pragma pack(push, 1)\nstruct w_wire { char kind; int length; };\n#pragma pack(pop)\n"
WIRE_SIZE_ASSERTED = '_Static_assert(sizeof(struct w_wire) == 5, "wire size");\nstatic struct w_wire keep;'
SIZE_ASSERTED_WITHOUT_A_TRAILING_ATTRIBUTE = {
    "attribute before the tag": Shape(LEADING_PACKED + WIRE_SIZE_ASSERTED, "sizeof(keep) - 5"),
    "pack pragma": Shape(PRAGMA_PACKED + WIRE_SIZE_ASSERTED, "sizeof(keep) - 5"),
}
BLOCK_POINTER = Shape("static int w_call(int (^fn)(int), int v) { return v + (fn != 0); }", "(unsigned)w_call(0, 3) - 3", flags=("-fblocks",))
RECORDS_BOTH_LISTS_HOLD = {
    "local typedef the program only measures": Shape(
        "static size_t w_m(void) { typedef struct { int u; char v; } w_local; return sizeof(w_local); }", "w_m() - 8"
    ),
    "argument list read through va_list": Shape(
        "#include <stdarg.h>\nstatic int w_sum(int n, ...) { va_list ap; int t = 0; va_start(ap, n); "
        "while (n-- > 0) t += va_arg(ap, int); va_end(ap); return t; }",
        "(unsigned)w_sum(1, 2) - 2",
    ),
    "compound literal of a named record": Shape(
        "struct w_pt { int x; int y; };\nstatic int w_take(struct w_pt p) { return p.x + p.y; }",
        "(unsigned)w_take((struct w_pt){1, 2}) - 3",
    ),
    "record pointed to through a cast": Shape(
        "struct w_view { unsigned char first; };\nstatic unsigned w_first(const unsigned char *bytes) { return ((const struct w_view *)bytes)->first; }",
        "w_first(table) & 3u",
    ),
    "union inside a static inline function the unit calls": Shape(
        "static inline unsigned w_bits(float f) { union { float f; unsigned u; } pun; pun.f = f; return pun.u; }", "w_bits(0.0f)"
    ),
    "named record in a parameter list and a pointer to a record declared later": Shape(
        "struct w_arg { int a; };\nint w_take(struct w_arg *p);\ntypedef int (*w_cb)(struct w_ctx *);\nstruct w_ctx { int n; };"
    ),
    "-fblocks without a block type": Shape("struct w_frame { int a; char b; };\nstatic struct w_frame keep;", "(unsigned)keep.b", flags=("-fblocks",)),
}


@pytest.mark.parametrize("name", DECOY_TWINS)
def test_a_record_clang_does_not_list_stops_the_gate_whatever_stands_beside_it(tmp_path, needs_layout_tools, name):
    twin = DECOY_TWINS[name]
    assert clang_runs_the_index_outside_the_window(tmp_path, twin.shape)
    res = run_cbmc(twin.shape.project(tmp_path))
    layout_refusal(res, twin.fragment)
    assert DISAGREEMENT not in res.summary


@pytest.mark.parametrize("name", DECOY_TWINS)
def test_without_the_layout_step_cbmc_passes_the_record_clang_does_not_list(tmp_path, needs_layout_tools, monkeypatch, name):
    without_the_layout_step(monkeypatch)
    res = run_cbmc(DECOY_TWINS[name].shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("name", DECOY_TWINS)
def test_comparing_the_records_alone_does_not_see_the_record_clang_does_not_list(tmp_path, needs_layout_tools, monkeypatch, name):
    without_the_record_census(monkeypatch)
    res = run_cbmc(DECOY_TWINS[name].shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.diagnostics == []


@pytest.mark.parametrize("name", EXPRESSION_RECORDS)
def test_a_record_clang_lays_out_and_does_not_list_is_refused(tmp_path, needs_layout_tools, name):
    shape, fragment = EXPRESSION_RECORDS[name]
    res = run_cbmc(shape.project(tmp_path))
    layout_refusal(res, fragment)
    assert NO_CENSUS in res.summary and NO_COMPARISON in res.summary


@pytest.mark.parametrize("name", EXPRESSION_RECORDS)
def test_without_the_layout_step_the_refused_expression_records_pass(tmp_path, needs_layout_tools, monkeypatch, name):
    shape, _ = EXPRESSION_RECORDS[name]
    without_the_layout_step(monkeypatch)
    without_the_operand_conversions(monkeypatch)
    assert run_cbmc(shape.project(tmp_path)).outcome is Outcome.PASS


def test_an_unnamed_record_cbmc_keeps_under_an_earlier_one_differs_when_a_declared_record_shares_its_line(tmp_path, needs_layout_tools):
    assert clang_runs_the_index_outside_the_window(tmp_path, MERGED_UNNAMED)
    layout_error(run_cbmc(MERGED_UNNAMED.project(tmp_path)), "1 byte for CBMC, 16 bytes for clang")


def test_an_unnamed_header_record_clang_does_not_list_is_not_hidden_by_a_source_record_on_its_line(tmp_path, needs_layout_tools):
    shape = HEADER_RECORD_ON_THE_LINE_OF_A_SOURCE_RECORD
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    layout_refusal(res, UNLISTED)
    assert NO_CENSUS in res.summary


def test_without_the_layout_step_cbmc_passes_the_header_record_on_the_line_of_a_source_record(tmp_path, needs_layout_tools, monkeypatch):
    without_the_layout_step(monkeypatch)
    res = run_cbmc(HEADER_RECORD_ON_THE_LINE_OF_A_SOURCE_RECORD.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


def test_a_record_a_protected_header_declares_for_cbmc_alone_is_refused_by_the_text_comparison_only(tmp_path, needs_layout_tools):
    shape = RECORD_A_HEADER_DECLARES_FOR_CBMC_ALONE
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    assert "print different project text" in res.summary and RECORD_LAYOUT_PROBLEM not in res.details


def test_a_record_clang_makes_for_a_block_pointer_is_held_and_the_gate_stays_inconclusive(tmp_path, needs_layout_tools):
    res = run_cbmc(BLOCK_POINTER.project(tmp_path))
    assert res.outcome is Outcome.INCONCLUSIVE, res.summary
    held_layout_problem(res, f"struct __block_descriptor {NO_DECLARATION_LINE}")
    assert NO_CENSUS in res.details[RECORD_LAYOUT_PROBLEM] and NO_COMPARISON in res.details[RECORD_LAYOUT_PROBLEM]


def test_without_the_layout_step_a_block_pointer_is_not_verified_either(tmp_path, needs_layout_tools, monkeypatch):
    without_the_layout_step(monkeypatch)
    assert run_cbmc(BLOCK_POINTER.project(tmp_path)).outcome is Outcome.INCONCLUSIVE


@pytest.mark.parametrize("name", RECORDS_BOTH_LISTS_HOLD)
def test_records_clang_lays_out_and_lists_pass(tmp_path, needs_layout_tools, name):
    res = run_cbmc(RECORDS_BOTH_LISTS_HOLD[name].project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.diagnostics == []


@pytest.mark.parametrize("name", RECORDS_WITH_AN_ATTRIBUTE_AFTER_THE_BRACE)
def test_a_record_with_an_attribute_after_its_brace_is_measured_as_the_build_lays_it_out(tmp_path, needs_layout_tools, name):
    shape = RECORDS_WITH_AN_ATTRIBUTE_AFTER_THE_BRACE[name]
    assert clang_compiles(tmp_path, shape, INSIDE_THE_WINDOW.format(index=shape.index))
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.diagnostics == []


@pytest.mark.parametrize("name", SIZE_ASSERTED_AFTER_A_TRAILING_ATTRIBUTE)
def test_a_constant_that_needs_the_trailing_attribute_fails_the_listing_run_and_is_refused(tmp_path, needs_layout_tools, name):
    shape = SIZE_ASSERTED_AFTER_A_TRAILING_ATTRIBUTE[name]
    assert clang_compiles(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    layout_refusal(res, FAILS_IN_THE_LISTING_RUN_ALONE)
    assert LISTING_RUN_FAILED in res.summary and NO_CENSUS not in res.summary


@pytest.mark.parametrize("name", SIZE_ASSERTED_AFTER_A_TRAILING_ATTRIBUTE)
def test_without_the_layout_step_the_program_the_listing_run_fails_on_passes(tmp_path, needs_layout_tools, monkeypatch, name):
    without_the_layout_step(monkeypatch)
    assert run_cbmc(SIZE_ASSERTED_AFTER_A_TRAILING_ATTRIBUTE[name].project(tmp_path)).outcome is Outcome.PASS


@pytest.mark.parametrize("name", SIZE_ASSERTED_WITHOUT_A_TRAILING_ATTRIBUTE)
def test_a_size_assertion_on_a_record_packed_before_its_brace_passes(tmp_path, needs_layout_tools, name):
    shape = SIZE_ASSERTED_WITHOUT_A_TRAILING_ATTRIBUTE[name]
    assert clang_compiles(tmp_path, shape, INSIDE_THE_WINDOW.format(index=shape.index))
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.diagnostics == []


@pytest.mark.parametrize("tag", sorted(BUILTIN_RECORD_TAGS))
def test_a_record_the_program_defines_under_a_tag_clang_declares_itself_is_refused(tmp_path, needs_layout_tools, tag):
    shape = _record_inside_a_cast_under_the_tag_of_two_others(tag)
    assert clang_runs_the_index_outside_the_window(tmp_path, shape)
    res = run_cbmc(shape.project(tmp_path))
    layout_refusal(res, f"spells {tag}, {A_TAG_CLANG_DECLARES_ITSELF}")


@pytest.mark.parametrize("tag", sorted(BUILTIN_RECORD_TAGS))
def test_without_the_tag_refusal_a_record_under_a_tag_clang_declares_itself_passes(tmp_path, needs_layout_tools, monkeypatch, tag):
    without_the_refusal_of_tags_clang_declares_itself(monkeypatch)
    res = run_cbmc(_record_inside_a_cast_under_the_tag_of_two_others(tag).project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
