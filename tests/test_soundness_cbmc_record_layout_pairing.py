from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from record_layout_support import (
    DISAGREEMENT,
    NO_COMPARISON,
    Shape,
    clang_compiles,
    clang_index_is_outside_the_window,
    clang_runs_the_index_outside_the_window,
    layout_error,
    layout_refusal,
    step_of,
    without_comparing_layouts_and_constants,
    without_the_layout_step,
)

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.record_layouts import RECORD_LAYOUT_RULE_ID
from leanc.foundation.status import Outcome

SIZE_CHECK = '_Static_assert(sizeof {measured} == {size}, "the size the compiler gives"); '
EVERY_CANDIDATE_MUST_AGREE = "none is the only one declared at this place, so each must agree"
NOT_A_PLAIN_NAME = "is not spelled with letters, digits and underscores only"
THREE_BYTES = "struct w_three { unsigned char a[3]; };"
ZERO_WIDTH_GAP = "char c; int : 0; char d;"
ALIGNED_HEAD = "_Alignas(long long) char c; char : 8; char : 8; char : 8; char d;"
POINTS_AND_SIZES = (
    "typedef struct { int x, y; } w_ipoint;\ntypedef struct { double x, y; } w_dpoint;\n"
    "typedef struct { int x, y; } w_isize;\nstatic w_ipoint p; static w_dpoint d; static w_isize z;\n"
    "int w_pick(void) { return p.x + (int)d.x + z.x; }"
)
TAGGED_UNIONS = (
    "struct w_a { int kind; union { int i; float f; } u; };\nstruct w_b { int kind; union { int i; float f; } u; };\n"
    "struct w_c { int kind; union { int i; double f; } u; };\n"
    "static struct w_a a; static struct w_b b; static struct w_c c;\nint w_pick(void) { return a.kind + b.kind + c.kind; }"
)
REPEATED_UNNAMED = (
    "typedef struct { int x; char y; } w_one;\ntypedef struct { int x; char y; } w_two;\n"
    "typedef struct { int x; char y; } w_three; typedef struct { int x; char y; } w_four;\n"
    "struct w_outer { struct { int a; } first; struct { int a; } second; };\n"
    "static w_one w_1; static w_two w_2; static w_three w_3; static w_four w_4; static struct w_outer w_o;"
)
NAME_TABLE = "static const struct {{ const char *name; {value} value; }} {table}[1] = {{{{\"a\", 1}}}};\n"
TABLE_USER = "int w_pick(void) {{ return (int)({sum}); }}"
TWO_SCOPES = (
    "static size_t w_a(void) {{ struct w_s {{ char c; char d; }} v; v.c = 1; v.d = 2; return sizeof v + (size_t)(v.d - v.c - 1); }}\n"
    "static size_t w_b(void) {{ struct{gap}w_s {{ int c; int d; }} v; v.c = 1; v.d = 2; return sizeof v + (size_t)(v.d - v.c - 1); }}"
)
TWO_SCOPES_INDEX = "w_a() + w_b() - 10"


def _tables(*values: str) -> str:
    tables = "".join(NAME_TABLE.format(value=value, table=f"w_table{number}") for number, value in enumerate(values))
    return tables + TABLE_USER.format(sum=" + ".join(f"w_table{number}[0].value" for number in range(len(values))))


@dataclass(frozen=True)
class SwappedTwin:
    template: str
    index: str
    measured: tuple[str, str]
    clang_sizes: tuple[int, int]
    fragment: str

    def shape(self, sizes: tuple[int, int] | None = None) -> Shape:
        checks = ("", "")
        if sizes is not None:
            checks = tuple(SIZE_CHECK.format(measured=name, size=size) for name, size in zip(self.measured, sizes))
        return Shape(self.template.format(first=checks[0], second=checks[1]), self.index)


SWAPPED_TWINS = {
    "block-scope records sharing a tag": SwappedTwin(
        f"static size_t w_a(void) {{{{ struct w_s {{{{ {ZERO_WIDTH_GAP} }}}} v; {{first}}v.c = 1; v.d = 2; "
        f"return {step_of('v')} + (size_t)(v.d - v.c - 1); }}}}\n"
        f"static size_t w_b(void) {{{{ struct w_s {{{{ {ALIGNED_HEAD} }}}} v; {{second}}v.c = 1; v.d = 2; "
        f"return {step_of('v')} - 5 + (size_t)(v.d - v.c - 1); }}}}\n",
        "(w_a() - 8) * 3 + w_b()",
        ("v", "v"),
        (5, 8),
        "8 bytes for CBMC, 5 bytes for clang",
    ),
    "unnamed records declared on one line": SwappedTwin(
        f"static size_t w_a(void) {{{{ struct {{{{ {ZERO_WIDTH_GAP} }}}} v; struct {{{{ {ALIGNED_HEAD} }}}} u; "
        "{first}{second}v.c = 1; v.d = 2; u.c = 1; u.d = 2; "
        f"return {step_of('v')} * 8 + {step_of('u')} + (size_t)(v.d - v.c - 1) + (size_t)(u.d - u.c - 1); }}}}\n",
        "w_a() == 48 ? 4 : 0",
        ("v", "u"),
        (5, 8),
        EVERY_CANDIDATE_MUST_AGREE,
    ),
}
UNCOMPARED_BEFORE = {
    "typedef name with a dollar sign": (
        Shape("typedef unsigned char w$cell[16] __attribute__((__aligned__));", "_Alignof(w$cell) / 4"),
        f"the type name w$cell that a project file of src/w.c declares, and the name {NOT_A_PLAIN_NAME}",
    ),
    "typedef name with a letter outside ASCII": (
        Shape("typedef unsigned char wé[16] __attribute__((__aligned__));", "_Alignof(wé) / 4"),
        f"the type name wé that a project file of src/w.c declares, and the name {NOT_A_PLAIN_NAME}",
    ),
    "tag with a dollar sign": (
        Shape(
            "struct w$frame { unsigned char head[16]; } __attribute__((__aligned__));\nstatic struct w$frame keep;\n"
            "unsigned char *w_keep(void) { return keep.head; }",
            "_Alignof(struct w$frame) / 4",
        ),
        f"the type name struct w$frame that a project file of src/w.c declares, and the name {NOT_A_PLAIN_NAME}",
    ),
    "atomic record member": (
        Shape("struct w_a { _Atomic struct w_t3 { char a[3]; } x; int y; };", "(sizeof(((struct w_a *)0)->x) - 3) * 4"),
        "declares an _Atomic type of struct w_t3",
    ),
    "pointer to an atomic record": (
        Shape(f"{THREE_BYTES}\nstatic _Atomic struct w_three *w_p;\nvoid *w_use(void) {{ return w_p; }}", "sizeof(*w_p)"),
        "declares an _Atomic type of struct w_three",
    ),
    "atomic record object in use": (
        Shape(f"{THREE_BYTES}\nstatic _Atomic struct w_three w_cell;\nvoid *w_use(void) {{ return &w_cell; }}", "sizeof(w_cell)"),
        "declares an _Atomic type of struct w_three",
    ),
}
AGREEING_PAIRINGS = {
    "unnamed records CBMC keeps once": Shape(REPEATED_UNNAMED, "sizeof(w_1) + sizeof(w_2) + sizeof(w_3) + sizeof(w_4) + sizeof(w_o) - 40"),
    "two tables of one unnamed record type": Shape(_tables("int", "int"), "sizeof(w_table1) - 16"),
    "typedef names say which unnamed record is meant": Shape(POINTS_AND_SIZES, "sizeof(w_isize) - 8"),
    "unnamed member records with shared member names": Shape(TAGGED_UNIONS, "sizeof(struct w_c) - sizeof(struct w_b) - 8"),
    "unnamed record a system header declares first": Shape(
        "#include <stdlib.h>\ntypedef struct { int quot; int rem; } w_qr;\nstatic w_qr w_v;\n"
        "int w_pick(void) { return w_v.quot + div(4, 2).quot; }",
        "sizeof(w_qr) - 8",
    ),
    "record declared before it is defined": Shape(
        "struct w_fwd;\nstatic struct w_fwd *w_p;\nstruct w_fwd { int z; };\nint w_pick(void) { return w_p ? w_p->z : 0; }",
        "sizeof(struct w_fwd) - 4",
    ),
    "unnamed record inside an unnamed record": Shape(
        "typedef struct { struct { int x, y; } pos; int id; } w_item;\nstatic w_item w_i;\n"
        "int w_pick(void) { return w_i.pos.x + w_i.id; }",
        "sizeof(w_item) - 12",
    ),
    "one tag in two scopes": Shape(TWO_SCOPES.format(gap=" "), TWO_SCOPES_INDEX),
    "unnamed record alone of its member names on a shared line": Shape(
        "struct { int x; } w_a; struct { char c; } w_b;\nstruct { double x; } w_d;",
        "(unsigned)(w_a.x & 0) + (unsigned)(w_b.c & 0) + (unsigned)((int)w_d.x & 0)",
    ),
    "atomic scalars": Shape(
        "struct w_cell { _Atomic int n; _Atomic(char *) s; _Atomic long long ll; };\nstatic struct w_cell keep;\n"
        "int w_pick(void) { return (int)keep.ll; }",
        "sizeof(struct w_cell) - 24",
    ),
}
HONEST_REFUSALS = {
    "third table whose member names two record types share": (Shape(_tables("int", "int", "double")), EVERY_CANDIDATE_MUST_AGREE),
    "unnamed record with the member names of div_t and ldiv_t": (
        Shape("#include <stdlib.h>\nstatic struct { int quot; int rem; } w_v;\nint w_pick(void) { return w_v.quot + div(4, 2).quot; }"),
        EVERY_CANDIDATE_MUST_AGREE,
    ),
    "tag of two scopes spelled on the line after its keyword": (
        Shape(TWO_SCOPES.format(gap="\n"), TWO_SCOPES_INDEX),
        "CBMC keeps 2 records under this name",
    ),
    "unnamed records a macro expands on one line for types of different sizes": (
        Shape(
            "#define W_OPTIONS W_OPTION(w_level, int) W_OPTION(w_name, const char *) W_OPTION(w_flag, char)\n"
            "#define W_OPTION(name, type) static struct { type value; int set; } name;\nW_OPTIONS\n#undef W_OPTION\n"
            "int w_pick(void) { return w_level.value + w_level.set + w_name.set + w_flag.value; }"
        ),
        EVERY_CANDIDATE_MUST_AGREE,
    ),
}
HONEST_UNCOMPARABLE = {
    "name with a dollar sign": (Shape("typedef int w$count;\nstatic w$count w_n;\nint w_pick(void) { return w_n; }"), NOT_A_PLAIN_NAME),
    "atomic record both tools lay out alike": (
        Shape("struct w_cell { _Atomic struct { int a; } v; int tail; };\nstatic struct w_cell keep;\nint w_pick(void) { return keep.tail; }"),
        "declares an _Atomic type of unnamed struct",
    ),
    "type only clang's text declares": (
        Shape("#ifdef __clang__\ntypedef int w_only;\n#endif"),
        "the type name w_only that a project file of src/w.c declares, and the name does not occur in the text CBMC analyses",
    ),
}
BITCODE_FLAGS = [("-flto",), ("-flto=thin",), ("-flto", "-ffat-lto-objects"), ("-fembed-bitcode",)]
PLAIN_RECORD = "struct w_frame { int a; char b; };\nstatic struct w_frame keep;"
NO_OBJECT_FILE = "llvm-dwarfdump of the debug-info compile of src/w.c failed"


def _native(tmp_path: Path, name: str) -> Path:
    root = tmp_path / name
    root.mkdir()
    return root


@pytest.mark.parametrize("name", SWAPPED_TWINS)
def test_records_of_one_name_whose_layouts_swap_stop_the_gate(tmp_path, needs_layout_tools, name):
    twin = SWAPPED_TWINS[name]
    assert clang_compiles(_native(tmp_path, "clang-sizes"), twin.shape(twin.clang_sizes))
    assert clang_runs_the_index_outside_the_window(tmp_path, twin.shape())
    assert not clang_compiles(_native(tmp_path, "cbmc-sizes"), twin.shape(twin.clang_sizes[::-1]))
    res = run_cbmc(twin.shape().project(tmp_path))
    layout_error(res, twin.fragment)
    assert len(res.diagnostics) == len(twin.measured)


@pytest.mark.parametrize("name", SWAPPED_TWINS)
def test_without_the_layout_step_cbmc_passes_the_swapped_records(tmp_path, needs_layout_tools, monkeypatch, name):
    without_the_layout_step(monkeypatch)
    res = run_cbmc(SWAPPED_TWINS[name].shape().project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("name", UNCOMPARED_BEFORE)
def test_a_type_the_step_cannot_compare_stops_the_gate(tmp_path, needs_layout_tools, name):
    shape, fragment = UNCOMPARED_BEFORE[name]
    assert clang_index_is_outside_the_window(tmp_path, shape)
    layout_refusal(run_cbmc(shape.project(tmp_path)), fragment, RECORD_LAYOUT_RULE_ID)


@pytest.mark.parametrize("name", UNCOMPARED_BEFORE)
def test_without_both_comparisons_cbmc_passes_the_uncompared_type(tmp_path, needs_layout_tools, monkeypatch, name):
    shape, _ = UNCOMPARED_BEFORE[name]
    without_comparing_layouts_and_constants(monkeypatch)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary


@pytest.mark.parametrize("name", AGREEING_PAIRINGS)
def test_records_both_tools_place_alike_pass(tmp_path, needs_layout_tools, name):
    res = run_cbmc(AGREEING_PAIRINGS[name].project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.diagnostics == []


@pytest.mark.parametrize("name", HONEST_REFUSALS)
def test_a_record_the_tools_cannot_attribute_is_refused(tmp_path, needs_layout_tools, name):
    shape, fragment = HONEST_REFUSALS[name]
    layout_error(run_cbmc(shape.project(tmp_path)), fragment)


@pytest.mark.parametrize("name", HONEST_UNCOMPARABLE)
def test_a_name_no_probe_can_spell_is_refused(tmp_path, needs_layout_tools, name):
    shape, fragment = HONEST_UNCOMPARABLE[name]
    res = run_cbmc(shape.project(tmp_path))
    layout_refusal(res, fragment, RECORD_LAYOUT_RULE_ID)
    assert DISAGREEMENT not in res.summary and NO_COMPARISON in res.summary


@pytest.mark.parametrize("name", [*HONEST_REFUSALS, *HONEST_UNCOMPARABLE])
def test_the_refused_records_belong_to_honest_programs(tmp_path, needs_layout_tools, monkeypatch, name):
    shape, _ = {**HONEST_REFUSALS, **HONEST_UNCOMPARABLE}[name]
    without_the_layout_step(monkeypatch)
    assert run_cbmc(shape.project(tmp_path)).outcome is Outcome.PASS


@pytest.mark.parametrize("flags", BITCODE_FLAGS)
def test_bitcode_options_do_not_reach_the_debug_info_compile(tmp_path, needs_layout_tools, flags):
    shape = Shape(PLAIN_RECORD, "(unsigned)keep.b", flags=flags)
    res = run_cbmc(shape.project(tmp_path))
    assert res.outcome is Outcome.PASS, res.summary
    assert res.details["record_layouts"]["src/w.c"]["clang_records"] > 1


def test_a_compile_that_writes_bitcode_in_place_of_an_object_is_refused(tmp_path, needs_layout_tools):
    res = run_cbmc(Shape(PLAIN_RECORD, "(unsigned)keep.b", flags=("-emit-llvm",)).project(tmp_path))
    assert res.outcome is Outcome.ERROR and NO_OBJECT_FILE in res.summary, res.summary
    assert "record_layouts" not in res.details
