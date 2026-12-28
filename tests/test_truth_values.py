from __future__ import annotations

import pytest
from check_agreement_support import BOUNDS, SIGNED, TRUTH_VALUE, Shape, checked_text, differences, model_errors
from inductive_build_support import RETURN_ONLY, SCANNED, scanned_inductively
from record_layout_support import HARNESS, PLAIN_HEADER, SOURCE_FILE, layout_project, tally_source
from union_support import leave_unions_as_written

from leanc.backends.cbmc import operand_conversions, run_cbmc
from leanc.backends.inductive.harness_operands import BYTES_NOT_TOLD
from leanc.foundation.status import Outcome
from leanc.rules.byte_flows import ByteFlows
from leanc.rules.inserted_checks import NO_TRUTH_VALUE

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """union either { unsigned char byte; _Bool truth, both[2]; struct { int head; _Bool truth; } in; };
struct holder { int head; union either either; _Bool plain; }; struct marks { _Bool mark : 1; }; union marked { unsigned char byte; struct marks marks; };
struct rack { struct holder rows[2][1]; }; union inside { unsigned char bytes[16]; struct holder holder; };
void *memmove(void *, const void *, unsigned long); void *memset(void *, int, unsigned long); int memcmp(const void *, const void *, unsigned long); void *calloc(unsigned long, unsigned long); void *realloc(void *, unsigned long);
typedef _Bool flag; static union either shelf; void *memcpy(void *, const void *, unsigned long); static void take(_Bool value) { (void)value; }
static union either made(int a) { union either e; e.byte = a; return e; }
void *malloc(unsigned long); void free(void *); int getpid(void); static unsigned long some(void) { return getpid() % 3u + 1; }
"""
HELPERS = """struct sixteen { unsigned char bytes[16]; }; static void copy(void *to, const void *from) { *(struct sixteen *)to = *(const struct sixteen *)from; }
"""
UNION, BYTE = "union either e; e.byte = a; ", "unsigned char c = a; "
BYTES_OF_A_RECORD = "_Alignas(4) unsigned char bytes[16] = {0}; bytes[12] = a; "
BLOCK = "_Bool *f = malloc(some()); if (!f) return; *(unsigned char *)f = a; "
STORES_BYTES = [
    BYTES_OF_A_RECORD + "struct holder h; memcpy(&h, bytes, sizeof h); (void)h.plain;",
    BYTES_OF_A_RECORD + "const struct holder *p = (const struct holder *)bytes; (void)(p->plain ? 1 : 0);",
    BYTES_OF_A_RECORD + "struct holder h; copy(&h, bytes); struct holder *p = &h; { const flag *q = &p->plain; (void)(*q ? 1 : 0); }",
    BYTES_OF_A_RECORD + "struct rack rack; memmove(rack.rows[1], bytes, 16); int i = 1; if (rack.rows[i]->plain) { }",
    "struct holder h; *(unsigned char *)&h.plain = a; (void)h.plain;", "struct holder h; memset(&h, a, sizeof h); (void)h.plain;",
    "_Bool line[2]; memset(line, a, 2); { const flag *q = line + 1; (void)(*q ? 1 : 0); }", UNION + "{ const flag *q = &e.truth; (void)(*q ? 1 : 0); }", UNION + "{ const flag *q = e.both; (void)(*q ? 1 : 0); }",
    "union inside u; u.bytes[12] = a; struct holder h = u.holder; (void)h.plain;", "union inside u; u.bytes[12] = a; struct holder *p = &u.holder; (void)p->plain;",
    "union { struct { int head; _Bool on; } in; long number; } u; u.number = (long)a << 32; const flag *q = &u.in.on; (void)(*q ? 1 : 0);",
    "unsigned char *c = malloc(1); if (!c) return; *c = a; _Bool *f = realloc(c, 1); if (f) { const flag *q = f; (void)(*q ? 1 : 0); } free(f ? (void *)f : c);",
]
MAY_HOLD_ANOTHER_BYTE = [
    UNION + "(void)(e.truth ? 1 : 0);", UNION + "int r = e.truth; (void)r;", UNION + "if (!e.truth) { }", UNION + "take(e.truth);", UNION + "(void)e.both[0];",
    UNION + "union either *p = &e; (void)(p->truth + 1);", UNION + "e.truth |= 0;", UNION + "e.truth++;", UNION + "_Bool copy = e.truth; (void)copy;",
    "struct holder h; h.either.byte = a; struct holder *p = &h; (void)(p->either.truth == 1);", "shelf.byte = a; (void)shelf.truth;", "(void)made(a).truth;",
    "(void)made(a).both[0];", "(void)((union either){.byte = a}).truth;", BLOCK + "(void)(f[0] ? 1 : 0); free(f);", BLOCK + "int i = 0; (void)f[i++]; free(f + i - 1);",
    BLOCK + "for (int i = 0; i < 1 && *f; i++) { } free(f);", BYTE + "_Bool *p = (_Bool *)&c; (void)*p;", BYTE + "flag *p = (void *)&c; (void)(p[0] && 1);", BYTE + "_Bool b; memcpy(&b, &c, 1); (void)(b ? 1 : 2);",
    UNION + "union either *p = &e; (void)made(p->byte).truth;",
]
BRING_NO_BYTE = [
    "_Bool *f = malloc(2); free(f);", "struct holder *h = calloc(1, sizeof *h); if (h) h->plain = 1; free(h);", "_Bool *f = 0; f = (void *)0; f = realloc(f, 2); free(f);",
    "struct holder h; memset(&h, 0, sizeof h); memset(&h.plain, 1, 1); memset(&h.plain, '\\0', 1);", "struct holder h, k; memcpy(&h, &k, sizeof h); memmove(&h, &k, sizeof k);",
    "flag line[2]; _Bool other[2]; memcpy(line, other, 2);", "unsigned char bytes[16]; struct holder h; memcpy(bytes, &h, sizeof h); if (memcmp(&h, bytes, 16)) { }",
    "struct marks { int n; } *m = malloc(4); int *n = (int *)m; free(n);", "struct holder h; int *p = &h.head; char *c = (char *)p; (void)c;", "void (*f)(_Bool) = take; f(1);",
    "union either e; e.truth = a; (void)e.truth;", "struct holder h; h.either.byte = a; (void)h.either.byte;",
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
@pytest.mark.parametrize("wrong", [MAY_HOLD_ANOTHER_BYTE, STORES_BYTES], ids=["read_at_once", "stored_elsewhere"])
def test_a_bool_whose_byte_is_neither_zero_nor_one_is_found_where_it_is_read(tmp_path, wrong):
    shapes = [Shape(code, ("int",), "", BYTES) for code in (*wrong, *HOLDS_ZERO_OR_ONE)]
    assert differences(tmp_path / "checked", shapes, DECLARATIONS + HELPERS) == ([], [])
    missed, unfounded = differences(tmp_path / "as-written", shapes, DECLARATIONS + HELPERS, as_written=True)
    assert {(found.code, found.found, found.inputs) for found in missed} == {(code, TRUTH_VALUE, (byte,)) for code in wrong for byte in (2, 255)}
    assert unfounded == []


@pytest.mark.usefixtures("needs_cbmc")
def test_an_index_far_outside_is_found_although_the_address_comes_back_to_the_first_element(tmp_path):
    codes = [code for place in INDEXED for code in (f"(void){place};", f"{place} |= 1;", f"{place}++;")]
    cases = [(Shape(code, ("unsigned long",)), (index,)) for code in codes for index in (0, 1, 2, *AN_INDEX_FAR_OUTSIDE)]
    found = zip(cases, model_errors(tmp_path, cases, TABLES))
    assert [(shape.code, index) for (shape, (index,)), errors in found if bool(errors & {BOUNDS, SIGNED}) != (index > 1)] == []


@pytest.mark.parametrize(("place", "is_copied"), [("line[a]", True), ("rows[0][0]", True), ("made(either->byte).truth", True), ("flags[1]", False), ("either->truth", False)])
def test_only_a_bool_behind_a_pointer_is_read_through_its_address(tmp_path, place, is_copied):
    text = checked_text(tmp_path, f"{TABLES}void f(int a, int n) {{ _Bool rows[n][2]; rows[0][0] = 0; (void){place}; }}\n", ()).text
    assert text.count(f"= ({place})") == is_copied and text.count(f"= *(unsigned char *)&({place})") == (not is_copied), text


@pytest.mark.parametrize("code", [code for code in MAY_HOLD_ANOTHER_BYTE if code.startswith(BYTE)])
def test_one_conversion_of_a_pointer_to_a_bool_is_enough(tmp_path, code):
    assert NO_TRUTH_VALUE in checked_text(tmp_path, f"{DECLARATIONS}void f(int a) {{ {code} }}\n", ()).text


@pytest.mark.parametrize("code", [*STORES_BYTES, *(code for code in MAY_HOLD_ANOTHER_BYTE if code.startswith((BLOCK, BYTE)))])
def test_a_unit_that_may_store_any_byte_in_a_bool_tells_the_program(tmp_path, code):
    assert checked_text(tmp_path, f"{DECLARATIONS}{HELPERS}void f(int a) {{ {code} }}\n", ()).tells.bytes_in_truth_values


@pytest.mark.parametrize("code", BRING_NO_BYTE)
def test_a_unit_that_stores_only_zero_and_one_in_a_bool_tells_nothing(tmp_path, code):
    assert not checked_text(tmp_path, f"{DECLARATIONS}void f(int a) {{ {code} }}\n", ()).tells.bytes_in_truth_values


def test_unnamed_records_without_a_bool_tell_nothing(tmp_path):
    tree = "struct node { union { struct { struct node *left, *right; } pair; long number; } as; };"
    text = f"{tree} _Bool is_leaf(const struct node *n) {{ _Bool found = n->as.pair.left == 0; return found; }}\n"
    assert not checked_text(tmp_path, text, ()).tells.bytes_in_truth_values


@pytest.mark.parametrize("code", HOLDS_ZERO_OR_ONE)
def test_a_bool_that_is_only_written_as_a_bool_gets_no_check(tmp_path, monkeypatch, code):
    leave_unions_as_written(monkeypatch)
    text = f"{DECLARATIONS}void f(int a) {{ {code} }}\n"
    assert checked_text(tmp_path, text, ()).text == text


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_names_the_read_and_the_remedy(tmp_path):
    assert run_cbmc(layout_project(tmp_path / "honest", source=tally_source(HELPER, "w_on(count > 2) * 0"))).outcome is Outcome.PASS
    [failure] = run_cbmc(layout_project(tmp_path / "wrong", source=tally_source(HELPER, "w_on((unsigned char)count) * 0"))).failures
    assert failure.description == NO_TRUTH_VALUE and failure.location.file == SOURCE_FILE
    assert "in a harness, give it a value with nondet_bool()" in failure.explanation


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_checks_a_bool_that_another_file_reads(tmp_path, monkeypatch):
    header = PLAIN_HEADER.replace("#endif\n", "struct w_flags { _Bool first, second; };\nint w_on(const struct w_flags *flags);\nunsigned w_sum(const void *data);\n#endif\n")
    summed = "unsigned w_sum(const void *data)\n{\n    const unsigned char *at = data;\n    return at[0] + at[1];\n}\n"
    reader = (("src/on.c", '#include "w.h"\nint w_on(const struct w_flags *flags)\n{\n    return flags->second ? 1 : 0;\n}\n' + summed),)
    arbitrary = HARNESS.replace("    unsigned char table", "    struct w_flags given;\n    int on = w_on(&given);\n    unsigned char table").replace("(total <=", "(on * 0u + total <=")

    def result(name: str, statement: str, harness: str = HARNESS):
        function = f"static int w_read(const unsigned char *table)\n{{\n    struct w_flags flags;\n    {statement}\n    return w_on(&flags);\n}}"
        source = f"#include <string.h>\n{tally_source(function, 'count > 9 ? w_read(table) : 0')}"
        source = source.replace("    unsigned total = 0;", "    unsigned total = (unsigned)w_read(table) * 0u;")
        return run_cbmc(layout_project(tmp_path / name, source=source, header=header, harness=harness, more_sources=reader))

    copied = "memcpy(&flags, table, sizeof flags);"
    [failure] = result("copied", copied).failures
    assert failure.description == NO_TRUTH_VALUE and failure.location.short().startswith("src/on.c:4")
    assert result("compared", "flags.first = 0; flags.second = table[1] != 0;", arbitrary).outcome is Outcome.PASS
    assert result("cleared", "memset(&flags, 0, sizeof flags); flags.second = table[1];", arbitrary).outcome is Outcome.PASS
    assert result("summed", "flags.first = 0; flags.second = w_sum(table) != 0; (void)w_sum(&flags);", arbitrary).outcome is Outcome.PASS
    monkeypatch.setattr(operand_conversions, "byte_flows", lambda *_, **__: ByteFlows())
    assert result("as-before", copied).outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_checks_a_bool_whose_bytes_were_copied(tmp_path):
    first_line = "struct seen { int n; _Bool on; }; void *memcpy(void *, const void *, unsigned long); int is_on(const struct seen *seen) { return seen->on; }\n"
    for name, statement, outcome in (("copied", "memcpy(&seen.on, a, 1);", Outcome.INCONCLUSIVE), ("stored", "seen.on = a[0] != 0;", Outcome.PASS)):
        reading = f"    struct seen seen = {{0, 0}};\n    {statement}\n    if (is_on(&seen) && n < 0) c = 0;\n    return c;"
        _, result = scanned_inductively(tmp_path / name, first_line + SCANNED.replace("    return c;", reading), RETURN_ONLY)
        assert result.outcome is outcome and (outcome is Outcome.PASS or NO_TRUTH_VALUE in result.summary), result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_bytes_that_only_the_inductive_harness_passes_are_an_error(tmp_path):
    source = "struct seen { int n; _Bool on; }; int is_on(const void *data) { const struct seen *seen = data; return seen->on; }\n" + SCANNED
    harness = RETURN_ONLY.replace("int main(void)", "int is_on(const void *data);\nint main(void)").replace('    LEANC_REACH("end");', '    if (n < 0) is_on(a);\n    LEANC_REACH("end");')
    assert harness.count("is_on") == 2
    _, result = scanned_inductively(tmp_path, source, harness)
    assert result.outcome is Outcome.ERROR and BYTES_NOT_TOLD in result.summary, result.summary
