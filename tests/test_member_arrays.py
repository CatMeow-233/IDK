from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_agreement_support import checked_text, whole_program
from enum_operand_support import SOURCE, converted, enum_context, without_index_checks
from front_end_words_support import run_in
from inductive_build_support import RETURN_ONLY, SCANNED, scanned_inductively
from record_layout_support import HARNESS, PLAIN_HEADER, layout_project, tally_source, without_the_operand_conversions
from union_support import leave_unions_as_written

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.library_models import array_check_model
from leanc.backends.cbmc.program_inputs import converted_unit_path
from leanc.backends.inductive.harness_operands import NOT_TOLD_TO_THE_EDITABLE_CODE
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import OUTSIDE_THE_POINTED_ARRAY
from leanc.rules.writable_literals import LITERAL_TEST
from leanc.toolchain.tools import find_cbmc, find_clang

HEAD = f'# 1 "{SOURCE}"\n'
WRONG_RE = re.compile(r"^\[f_(\w+)\.assertion\.\d+\] .*: FAILURE$", re.MULTILINE)
TYPES = (
    "typedef unsigned char byte; typedef struct { int a, b; } pair; typedef int row[2];\n"
    "struct grid { int head; int cell[2][2]; int tail[2]; }; struct twins { byte name[2]; byte kind[2]; };\n"
    "struct pairs { pair first[2], last[2]; }; struct rows { row up[2]; row down[2]; }; struct names { const char *one[2], *two[2]; };\n"
    "struct boxes { struct { long v[2]; } box[2]; }; union both { int w[4]; struct { int a, b[3]; } s; };\n"
    "static int *same(int *p) { return p; }\n"
)
GRID = "struct grid g = {9, {{1, 2}, {3, 4}}, {5, 6}}; int *p = &g.cell[0][0]; int *q = p; (void)q;"
LEAVE_THE_ARRAY = {"long_in_a_nested_struct", "typedef", "pointers", "member_of_an_element", "arrow", "array_of_rows"}
NATIVE_START = (
    f"#include <stdlib.h>\n#include <string.h>\n#define __CPROVER_assert(c, m) ((c) || strcmp(m, \"{OUTSIDE_THE_POINTED_ARRAY}\") == 0 ? (void)0 : abort())\n"
    "#define __CPROVER_assume(c) ((c) ? (void)0 : abort())\n#define __CPROVER_size_t size_t\n#define __CPROVER_ssize_t long\n#define __CPROVER_POINTER_OFFSET(p) ((size_t)(p))\n#define __CPROVER_POINTER_OBJECT(p) 1ul\n#define __CPROVER_OBJECT_SIZE(p) (~(size_t)0 / 2)\n"
)
FLAT = "g.cell[k / 2][k % 2]"
READS = {
    "element": f"{GRID} int v = p[k];", "turned": f"{GRID} int v = k[p];", "sum": f"{GRID} int v = *(p + k);", "swapped_sum": f"{GRID} int v = *(k + p);",
    "difference": f"{GRID} p = &g.cell[1][1]; int v = 5 - *(p - k);", "row": f"{GRID} int v = *(g.cell[0] + k);",
    "address": f"{GRID} int v = (&p[k])[0];", "address_first": f"{GRID} int v = *&p[k];", "choice": f"{GRID} int v = *(k > 9 ? q : p + k);",
    "comma": f"{GRID} int v = *(k--, k++, p + k);", "cast": f"{GRID} int v = *(int *)(void *)(p + k);", "two_steps": f"{GRID} int v = (p + k)[0];",
    "condition": f"{GRID} int v = 0; if (p[k] == k + 1) v = k + 1;", "loop": f"{GRID} int v = 1; while (v < 4 && p[v - 1] != k + 1) v++;",
    "whole_struct": "struct { int cell[2][2]; } g = {{{1, 2}, {3, 4}}}; int *p = (int *)&g; int v = p[k];",
    "long_in_a_nested_struct": "struct boxes b = {{{{1, 2}}, {{3, 4}}}}; long *p = b.box[0].v; int v = (int)p[k];",
    "typedef": "struct twins t = {{1, 2}, {3, 4}}; byte *p = t.name; int v = p[k];",
    "union": "union both u = {{1, 2, 3, 4}}; int *p = &u.w[1]; p = u.s.b; int v = k ? p[k - 1] : 1;",
    "pointers": 'struct names n = {{"1", "2"}, {"3", "4"}}; const char **p = n.one; int v = *p[k] - 48;',
}
WRITES = {
    "store": "p[k] = 7;", "store_through_a_sum": "*(p + k) = 7;", "added": "p[k] += 6 - k;", "step": "p[k] = 6; p[k]++;", "step_before": "p[k] = 8; --p[k];",
    "index_with_an_effect": "int i = k; p[i++] = 7; if (i != k + 1) return;", "in_a_call": "*same(p) = 1; *same(&p[k]) = 7;",
    "value_of_a_store": "int v = (p[k] = 7); if (v != 7) return;",
}
OF_STRUCTS = {
    "member_of_an_element": "struct pairs s = {0}; pair *p = s.first; p[k].b = 7; int v = (k < 2 ? s.first[k & 1] : s.last[k & 1]).b;",
    "arrow": "struct pairs s = {0}; pair *p = s.first; (p + k)->b = 7; int v = (k < 2 ? s.first[k & 1] : s.last[k & 1]).b;",
    "array_of_rows": "struct rows s = {0}; row *p = s.up; p[k][1] = 7; int v = (k < 2 ? s.up[k & 1] : s.down[k & 1])[1];",
}
RIGHT_AS_WRITTEN = frozenset({"union", "in_a_call", "loop"})
FORMS = {name: f"{body} __CPROVER_assert(v == k + 1, \"read\");" for name, body in READS.items()} | {
    name: f"{GRID} {body} __CPROVER_assert({FLAT} == 7, \"stored\"); __CPROVER_assert(g.head == 9 && g.tail[0] == 5, \"others\");"
    for name, body in WRITES.items()
} | {name: f"{body} __CPROVER_assert(v == 7, \"stored\");" for name, body in OF_STRUCTS.items()}
UNTOUCHED = [
    "int f(struct grid *g, int k) { return g->cell[k & 1][1] + g->tail[k] + g->tail[1]; }",
    "int f(int *p) { return p[0] + *p + *(p + 1) + p++[0] + sizeof(p[p[0]]); }",
    "unsigned f(unsigned *p, int k) { return p[k]; }",
    "int *f(int *p, int k) { int *q = &p[2]; q += k; return q; }",
    "int f(int k) { static const int t[4] = {1, 2, 3, 4}; return t[k]; }",
    "short f(short (*p)[2], int k) { return p[k][1]; }",
]
SYSTEM = (
    '# 1 "/usr/include/other.h" 1 3\n'
    "typedef struct { int count; unsigned char first[2], rest[2]; } state; typedef struct { unsigned char up[4], down[4]; } both[1];\n"
    "struct frame { unsigned char to[6], from[6]; }; struct envelope { struct frame inside; }; typedef struct frame frames[2];\n"
    'extern struct frame shared; void *malloc(unsigned long);\n# 7 "src/impl.c" 2\n'
)
PUT = "static void put(void *at, int k) { unsigned char *bytes = at; bytes[k] = 7; }\n"
OF_THE_SYSTEM = {
    "variable": "struct frame h = {0}; put(&h, k + 6); int v = h.from[k];",
    "typedef": "state h = {0}; put(&h, k + 4); int v = (k < 2 ? h.first[k & 1] : h.rest[k & 1]);",
    "array": "frames h = {0}; put(&h[1], k + 6); int v = h[1].from[k];",
    "array_without_a_tag": "both h = {0}; put(&h, k + 2); int v = (k < 2 ? h[0].up[2 + (k & 1)] : h[0].down[k & 1]);",
    "member": "struct { int n; struct frame inside; } h = {0}; put(&h.inside, k + 6); int v = h.inside.from[k];",
    "member_of_a_member": "static struct envelope h; put(&h, k + 6); char *b = (char *)&h; int v = k == 0 ? b[6] : k == 1 ? b[7] : k == 2 ? b[8] : b[9];",
    "literal": "struct frame *h = &(struct frame){0}; put(h, k + 6); int v = h->from[k];",
    "size_of_a_value": "struct frame *h = malloc(sizeof *h); put(h, k + 6); int v = h->from[k];",
    "size_of_a_type": "void *p = malloc(sizeof(struct frame)); put(p, k + 6); int v = ((unsigned char *)p)[k + 6];",
    "object_of_the_library": "put(&shared, k + 6); int v = shared.from[k];",
}
BEHIND_A_POINTER = {
    "of_a_size_in_bytes": "struct frame *h = malloc(12); put(h, k + 6); int v = h->from[k];",
    "in_a_buffer": "unsigned char raw[16]; struct frame *h = (struct frame *)raw; put(h->to, k + 6); int v = h->from[k];",
    "in_words": "long raw[2]; struct frame *h = (struct frame *)raw; put(h->to, k + 6); int v = h->from[k];",
}
MAIN = "unsigned nondet_uint(void); int main(void) {{ int k = (int)(nondet_uint() & 3); switch (nondet_uint()) {{ {calls} }} return 0; }}\n"
WITH_A_MEMBER_ARRAY = "struct tally_box { int values[2]; };\n"


def functions(bodies: dict[str, str]) -> str:
    calls = " ".join(f"case {index}: f_{name}(k); break;" for index, name in enumerate(bodies))
    return TYPES + "".join(f"static void f_{name}(int k) {{ {body} }}\n" for name, body in bodies.items()) + MAIN.format(calls=calls)


def exact(tmp_path: Path, text: str) -> str:
    result, _ = converted(enum_context(tmp_path), text)
    assert isinstance(result, str), result
    return result


def checked_by_cbmc(tmp_path: Path, text: str) -> str:
    (tmp_path / "unit.i").write_text(text, encoding="utf-8")
    done = run_in(tmp_path, [str(find_cbmc()), "unit.i", "--unwind", "5", "--pointer-check", "--bounds-check", "--pointer-overflow-check"])
    assert "VERIFICATION" in done.stdout, done.stdout[-800:]
    return done.stdout


def left_arrays(verdict: str) -> set[str]:
    failed = [line for line in verdict.splitlines() if line.endswith(": FAILURE")]
    assert all(OUTSIDE_THE_POINTED_ARRAY in line for line in failed), failed
    return {line.partition(".")[0].removeprefix("[").removeprefix("f_") for line in failed}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_cbmc_computes_an_access_that_leaves_a_member_array_as_the_build_does(tmp_path):
    text = HEAD + functions(FORMS)
    assert set(WRONG_RE.findall(checked_by_cbmc(tmp_path, text))) == set(FORMS) - RIGHT_AS_WRITTEN
    read = checked_text(tmp_path, text, ())
    assert read.text.count("\n") == text.count("\n")
    verdict = checked_by_cbmc(tmp_path, whole_program(read))
    assert left_arrays(verdict) == LEAVE_THE_ARRAY
    calls = " ".join(f"for (int k = 0; k < 4; k++) f_{name}(k);" for name in FORMS)
    stubs = f"{NATIVE_START}_Bool {LITERAL_TEST}(const void *p) {{ return !p; }}\n{array_check_model().replace("extern ", "static ")}#line 1\n"
    native = f"{stubs}{read.text.split('unsigned nondet_uint')[0]}int main(void) {{ {calls} return 0; }}\n"
    (tmp_path / "native.c").write_text(native, encoding="utf-8")
    built = run_in(tmp_path, [str(find_clang()), "-w", "-o", "native", "native.c"])
    assert built.returncode == 0, built.stderr
    assert run_in(tmp_path, ["./native"]).returncode == 0


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", UNTOUCHED)
def test_an_access_that_cbmc_computes_right_is_kept(tmp_path, monkeypatch, text):
    leave_unions_as_written(monkeypatch)
    result = exact(tmp_path, HEAD + TYPES + text)
    assert without_index_checks(result) == HEAD + TYPES + text, result


def of_the_system(bodies: dict[str, str]) -> str:
    stored = {name: f'{body} __CPROVER_assert(v == 7, "stored");' for name, body in bodies.items()}
    return HEAD + SYSTEM + PUT + functions(stored).removeprefix(TYPES)


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", OF_THE_SYSTEM)
def test_a_system_record_counts_where_the_project_has_an_object_of_it(tmp_path, name):
    assert checked_text(tmp_path, of_the_system({name: OF_THE_SYSTEM[name]}), ()).tells.member_arrays == {"unsigned 8"}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_system_record_behind_a_pointer_alone_changes_nothing(tmp_path):
    text = of_the_system(BEHIND_A_POINTER)
    read = checked_text(tmp_path, text, ())
    assert not read.tells.member_arrays and left_arrays(checked_by_cbmc(tmp_path, whole_program(read))) == {"put"}
    text = of_the_system(OF_THE_SYSTEM)
    assert set(WRONG_RE.findall(checked_by_cbmc(tmp_path, text))) >= set(OF_THE_SYSTEM) - {"typedef"}
    assert left_arrays(checked_by_cbmc(tmp_path, whole_program(checked_text(tmp_path, text, ())))) == set()


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_harness_sees_a_write_behind_its_member_array(tmp_path, monkeypatch):
    harness = HARNESS.replace("int main(void)", "struct w_guarded { unsigned char name[4]; unsigned char kind; };\nint main(void)")
    harness = harness.replace("    unsigned total = w_tally(table, count);", "    struct w_guarded made = {{0, 0, 0, 0}, 7};\n    unsigned total = w_mark(made.name, count);")
    harness = harness.replace("assert(total <= 4u * 255u);", "assert(total == 0 && made.kind == 7);")
    signature = "unsigned w_mark(unsigned char *name, size_t at)"
    header = PLAIN_HEADER.replace("#endif\n", f"{signature};\n#endif\n")
    source = tally_source(f"{signature}\n{{\n    name[at] = 9;\n    return 0;\n}}")

    def outcome(place: str):
        return run_cbmc(layout_project(tmp_path / place, source=source, header=header, harness=harness, signature=signature))

    found = outcome("found")
    assert found.outcome is Outcome.FAIL and "made.kind == 7" in found.summary, found.summary
    without_the_operand_conversions(monkeypatch)
    assert outcome("as-written").outcome is Outcome.PASS


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_proves_a_loop_whose_condition_reads_such_a_pointer(tmp_path):
    harness = RETURN_ONLY.replace("c <= n);", "c <= n && a[c / 2] >= INT_MIN);").replace("#include <assert.h>", "#include <assert.h>\n#include <limits.h>")
    ctx, result = scanned_inductively(tmp_path, WITH_A_MEMBER_ARRAY + SCANNED, harness)
    assert converted_unit_path(ctx, "src/tally.c").read_text(encoding="utf-8").count("(*({ &a[i]; }))") == 2
    assert result.outcome is Outcome.PASS, result.summary
    [checked] = tmp_path.rglob("verify/trusted_1_harness.i")
    assert "(*({ &a[c / 2]; }))" in checked.read_text(encoding="utf-8")


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
@pytest.mark.parametrize("declared, parts", [(WITH_A_MEMBER_ARRAY, "signed 32"), ("#include <signal.h>\nstatic sigset_t blocked;\n", "unsigned 64")])
def test_an_array_that_only_the_inductive_harness_has_is_an_error(tmp_path, declared, parts):
    _, result = scanned_inductively(tmp_path, "\n" + SCANNED, RETURN_ONLY.replace("int main(void)", declared + "int main(void)"))
    assert result.outcome is Outcome.ERROR and NOT_TOLD_TO_THE_EDITABLE_CODE["member_arrays"].format(parts=parts) in result.summary, result.summary
