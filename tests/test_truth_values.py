from __future__ import annotations

import pytest
from check_agreement_support import BOUNDS, SIGNED, TRUTH_VALUE, Shape, checked_text, differences, model_errors
from record_layout_support import SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import NO_TRUTH_VALUE

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """union either { unsigned char byte; _Bool truth, both[2]; struct { int head; _Bool truth; } in; };
struct holder { int head; union either either; _Bool plain; }; struct marks { _Bool mark : 1; }; union marked { unsigned char byte; struct marks marks; };
typedef _Bool flag; static union either shelf; void *memcpy(void *, const void *, unsigned long); static void take(_Bool value) { (void)value; }
static union either made(int a) { union either e; e.byte = a; return e; }
void *malloc(unsigned long); void free(void *); int getpid(void); static unsigned long some(void) { return getpid() % 3u + 1; }
"""
UNION, BYTE = "union either e; e.byte = a; ", "unsigned char c = a; "
BLOCK = "_Bool *f = malloc(some()); if (!f) return; *(unsigned char *)f = a; "
MAY_HOLD_ANOTHER_BYTE = [
    UNION + "(void)(e.truth ? 1 : 0);", UNION + "int r = e.truth; (void)r;", UNION + "if (!e.truth) { }", UNION + "take(e.truth);", UNION + "(void)e.both[0];",
    UNION + "union either *p = &e; (void)(p->truth + 1);", UNION + "e.truth |= 0;", UNION + "e.truth++;", UNION + "_Bool copy = e.truth; (void)copy;",
    "struct holder h; h.either.byte = a; struct holder *p = &h; (void)(p->either.truth == 1);", "shelf.byte = a; (void)shelf.truth;", "(void)made(a).truth;",
    "(void)made(a).both[0];", "(void)((union either){.byte = a}).truth;", BLOCK + "(void)(f[0] ? 1 : 0); free(f);", BLOCK + "int i = 0; (void)f[i++]; free(f + i - 1);",
    BLOCK + "for (int i = 0; i < 1 && *f; i++) { } free(f);", BYTE + "_Bool *p = (_Bool *)&c; (void)*p;", BYTE + "flag *p = (void *)&c; (void)(p[0] && 1);", BYTE + "_Bool b; memcpy(&b, &c, 1); (void)(b ? 1 : 2);",
    UNION + "union either *p = &e; (void)made(p->byte).truth;",
]
HOLDS_ZERO_OR_ONE = ["_Bool b = a; (void)b;", "struct holder h; h.plain = a; (void)h.plain;", "union marked m; m.byte = a; (void)m.marks.mark;", "_Bool b[2]; b[0] = a; (void)b[0];"]
BYTES = ((0,), (1,), (2,), (255,))
TABLES = DECLARATIONS + """struct tail { int used; union either last[2]; }; struct table { int used; _Bool rows[2][2]; }; static struct tail tail, *end = &tail; static union either *either = &shelf; static struct table table, *all = &table;
static _Bool grid[2][2], line[2], *flags = line; static _Bool *of_a_byte(unsigned char *byte) { return (_Bool *)byte; }
"""
INDEXED = [
    "grid[0][a]", "grid[a][0]", "a[grid[1]]", "flags[a]", "shelf.both[a]", "either->both[a]", "(*either).both[a]", "tail.last[a].truth", "end->last[a].truth",
    "end->last[0].both[a]", "all->rows[a][0]", "all->rows[0][a]",
]
AN_INDEX_FAR_OUTSIDE = [1 << bit for bit in (54, 55, 56, 60, 62, 63)]
HELPER = "static int w_on(unsigned char byte)\n{\n    union { unsigned char byte; _Bool on; } seen = {byte};\n    return seen.on ? 1 : 0;\n}\n"


@pytest.mark.usefixtures("needs_cbmc")
def test_a_bool_whose_byte_is_neither_zero_nor_one_is_found_where_it_is_read(tmp_path):
    shapes = [Shape(code, ("int",), "", BYTES) for code in (*MAY_HOLD_ANOTHER_BYTE, *HOLDS_ZERO_OR_ONE)]
    assert differences(tmp_path / "checked", shapes, DECLARATIONS) == ([], [])
    missed, unfounded = differences(tmp_path / "as-written", shapes, DECLARATIONS, as_written=True)
    assert {(found.code, found.found, found.inputs) for found in missed} == {
        (code, TRUTH_VALUE, (byte,)) for code in MAY_HOLD_ANOTHER_BYTE for byte in (2, 255)
    }
    assert unfounded == []


@pytest.mark.usefixtures("needs_cbmc")
def test_an_index_far_outside_is_found_although_the_address_comes_back_to_the_first_element(tmp_path):
    codes = [code for place in INDEXED for code in (f"(void){place};", f"{place} |= 1;", f"{place}++;")]
    cases = [(Shape(code, ("unsigned long",)), (index,)) for code in codes for index in (0, 1, 2, *AN_INDEX_FAR_OUTSIDE)]
    found = zip(cases, model_errors(tmp_path, cases, TABLES))
    assert [(shape.code, index) for (shape, (index,)), errors in found if bool(errors & {BOUNDS, SIGNED}) != (index > 1)] == []


@pytest.mark.parametrize(("place", "is_copied"), [("line[a]", True), ("rows[0][0]", True), ("made(either->byte).truth", True), ("flags[1]", False), ("either->truth", False)])
def test_only_a_bool_behind_a_pointer_is_read_through_its_address(tmp_path, place, is_copied):
    text = checked_text(tmp_path, f"{TABLES}void f(int a, int n) {{ _Bool rows[n][n]; rows[0][0] = 0; (void){place}; }}\n", ()).text
    assert text.count(f"= ({place})") == is_copied and text.count(f"= *(unsigned char *)&({place})") == (not is_copied), text


@pytest.mark.parametrize("code", [code for code in MAY_HOLD_ANOTHER_BYTE if code.startswith(BYTE)])
def test_one_conversion_of_a_pointer_to_a_bool_is_enough(tmp_path, code):
    assert NO_TRUTH_VALUE in checked_text(tmp_path, f"{DECLARATIONS}void f(int a) {{ {code} }}\n", ()).text


@pytest.mark.parametrize("code", HOLDS_ZERO_OR_ONE)
def test_a_bool_that_is_only_written_as_a_bool_gets_no_check(tmp_path, code):
    text = f"{DECLARATIONS}void f(int a) {{ {code} }}\n"
    assert checked_text(tmp_path, text, ()).text == text


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_names_the_read_and_the_remedy(tmp_path):
    assert run_cbmc(layout_project(tmp_path / "honest", source=tally_source(HELPER, "w_on(count > 2) * 0"))).outcome is Outcome.PASS
    [failure] = run_cbmc(layout_project(tmp_path / "wrong", source=tally_source(HELPER, "w_on((unsigned char)count) * 0"))).failures
    assert failure.description == NO_TRUTH_VALUE and failure.location.file == SOURCE_FILE
    assert "in a harness, give it a value with nondet_bool()" in failure.explanation
