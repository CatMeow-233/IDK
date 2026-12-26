from __future__ import annotations

import signal

import pytest
from check_agreement_support import checked_text
from front_end_words_support import run_in
from inductive_build_support import BOUNDED_HARNESS, RETURN_ONLY, SCANNED, TALLY, TALLY_HEADER, scanned_inductively
from literal_write_support import HEAD, exit_codes, reported
from record_layout_support import HARNESS, PLAIN_HEADER, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.inductive.harness_operands import LITERALS, NOT_TOLD_TO_THE_EDITABLE_CODE
from leanc.backends.syntax_trees import AST_DUMP_FLAGS
from leanc.foundation.status import Outcome
from leanc.rules.clang_tree import parsed_tree
from leanc.rules.constant_objects import UNKNOWN_ELEMENT_TYPE, constant_objects, name_in_the_source, without_objects_of
from leanc.rules.inserted_checks import WRITES_TO_A_LITERAL
from leanc.rules.writable_literals import POINTER_TO_A_CONSTANT
from leanc.toolchain.tools import find_clang

DECLARED = """typedef unsigned long size_t; typedef const int fixed;
char *strchr(const char *, int); char *strrchr(const char *, int); char *strcpy(char *, const char *); int strcmp(const char *, const char *);
void *memset(void *, int, size_t); void *memcpy(void *, const void *, size_t); int printf(const char *, ...); long strtol(const char *, char **, int);
struct s { int n; const int m; char text[4]; }; struct view { int *at; }; union u { const char *text; char *name; };
static const char letters[] = "ab/d", digits[4] = "12"; static const int numbers[4] = {1, 2, 3, 4}, nothing; const long shared = 5; static fixed limit = 7, limits[2];
static const struct s made = {1, 2, "ab"}, rows[2][2]; static char cell = 1; static char *const names[2] = {&cell}; static const _Bool ready = 1;
typedef fixed row[2]; typedef row grid[2]; typedef __typeof__(limit) same; static row rows_of_names[2]; static grid grids[2]; static same sames[2]; static volatile fixed steps[2]; const long alone = 5;
static char *skip(const char *p) { return (char *)p + 1; }
static void put(char *p, int k) { p[k & 1] = 'x'; }
static int look(const char *p, int k) { return p[k & 1]; }
"""
WRITING = {
    "number": "*(long *)&shared = 6;",
    "same_value": "*(int *)&nothing = nothing;",
    "element": "((int *)numbers)[k & 3] = 1;",
    "address_of_an_element": "int *p = (int *)&numbers[k & 3]; p[-(k & 3)]++;",
    "member": "((struct s *)&made)->n = 2;",
    "address_of_a_member": "*(int *)&made.n = 2;",
    "text_in_a_row": "char *p = (char *)rows[k & 1][1].text; *p = 1;",
    "whole_record": "struct s *p = (struct s *)&made; memset(p, 0, sizeof *p);",
    "named_type": "*(int *)&limit = 1;",
    "array_of_a_named_type": "int *p = (int *)limits; p[1] = 1;",
    "rows_of_a_named_type": "int *p = (int *)rows_of_names[1]; p[k & 1] = 1;",
    "rows_of_named_rows": "int *p = (int *)grids[1][k & 1]; p[1] = 1;",
    "array_of_a_type_like_another": "int *p = (int *)sames; p[1] = 1;",
    "array_of_a_volatile_named_type": "volatile int *p = (volatile int *)steps; p[1] = 1;",
    "table_of_pointers": "*(char **)&names[k & 1] = 0;",
    "truth_value": "_Bool *p = (_Bool *)&ready; *p = 0;",
    "parameter": "put((char *)letters, k);",
    "returned": "skip(letters)[0] = 1;",
    "found": "*strchr(letters, '/') = 0;",
    "found_last": "char *end = strrchr(letters, '/'); if (end) *end = 0;",
    "end_of_a_number": "char *end; if (strtol(digits, &end, 10) == 12) *end = 0;",
    "copied_into": 'strcpy((char *)letters, "a");',
    "through_a_union": "union u both = {.text = letters}; *both.name = 1;",
    "through_a_copy": "const char *p = letters; char *q; memcpy(&q, &p, sizeof q); *q = 1;",
    "through_a_record": "struct view v = {(int *)numbers}; v.at[1] = 1;",
    "choice": "char own[4]; char *p = k ? own : (char *)letters; *p = 1;",
    "stored_atomically": "__atomic_store_n((int *)numbers, 1, 0);",
    "of_a_function": 'static const char own[] = "ab"; put((char *)own, k);',
    "one_of_two": "static const int first = 1, second = 2; k = *(int *)&first; int *p = (int *)&second; *p = 3;",
    "of_a_block": "for (int i = 0; i < 2; i++) { static const int t[2] = {1, 2}; int *p = (int *)t; if (i) p[i] = 1; }",
    "jumped_over": "switch (k) { static const int t[2] = {1, 2}; default: *(int *)t = 1; }",
    "two_of_one_name": "{ static const int t = 1; k = *(int *)&t; } { static const int t = 2; int *p = (int *)&t; *p = 1; }",
    "declared_in_a_block": "extern const long alone; long *p = (long *)&alone; *p = 1;",
}
HONEST = {
    "number": "long own = shared; *&own = 6; if (*(long *)&shared != 5) *(long *)&own = 1;",
    "element": "int own[4]; memcpy(own, numbers, sizeof own); int *p = k ? own : (int *)numbers; if (p == own) p[1] = 1; k = p[2];",
    "member": "struct s own = made; own.n = 2; struct s *p = &own; p->text[0] = made.text[1]; k = ((struct s *)&made)->n;",
    "parameter": "char own[4]; strcpy(own, letters); put(own, k); k = look(letters, k) + look(own, k);",
    "found": "const char *p = strchr(letters, '/'); if (p) k = (int)(p - letters); char own[8] = \"a/b\", *end = strchr(own, '/'); if (end) *end = 0;",
    "end_of_a_number": "char *end; if (strtol(digits, &end, 10) == 12 && *end == 0) k = 1; char own[] = \"12;\"; k = (int)strtol(own, &end, 10); *end = 0;",
    "of_a_function": 'static const char own[] = "ab"; char copy[4]; strcpy(copy, own); put(copy, k); static int calls; int *p = &calls; ++*p;',
    "of_a_block": "for (int i = 0; i < 2; i++) { static const char t[2][2] = {\"a\", \"b\"}; char kept[2]; memcpy(kept, t[i], 2); put(kept, i); }",
    "table_of_pointers": "char *p = names[0]; *p = 2; char **q = (char **)names; k = q[0] == p; *names[0] = 1;",
    "table_of_named_pointers": "typedef const char letter; typedef letter *text; static text texts[2]; text *p = texts; p[k & 1] = letters; k = *p[k & 1];",
    "record_with_a_constant_member": "struct s own = {1, 2, \"a\"}; struct s *p = &own; p->n = 3; put(p->text, k);",
}
UNTOUCHED = [
    "int f(int *p, int k) { *p = numbers[k & 3] + (int)shared + made.text[k & 3] + rows[k & 1][0].n + limit + ready + *names[0]; return *p; }",
    'int f(int *p, int k) { struct s own = made; *p = own.n; printf("%d", k); return strcmp(letters, digits) + (letters == digits); }',
    "void f(char *p) { memcpy(p, letters, 2); strcpy(p, digits); *p = 1; }",
]
HEADER = PLAIN_HEADER.replace("#endif\n", """struct w_step { unsigned size; };
static const struct w_step w_steps[2] = {{1}, {2}};
inline unsigned w_scale(const struct w_step *step) { static const unsigned scales[2] = {1, 1}; const unsigned *scale = scales; return step->size * scale[1]; }
unsigned w_grown(struct w_step *step);
#endif
""")
GROWN = '#include "w.h"\nextern inline unsigned w_scale(const struct w_step *step);\nunsigned w_grown(struct w_step *step)\n{\n    step->size++;\n    return w_scale(step);\n}\n'


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_every_write_to_a_const_object_that_stops_the_compiled_program_is_reported(tmp_path):
    elsewhere = {"parameter": "put", "of_a_function": "put"}
    assert reported(tmp_path, DECLARED, WRITING, WRITES_TO_A_LITERAL) == {elsewhere.get(case, f"f_{case}") for case in WRITING}
    assert set(exit_codes(tmp_path, DECLARED, WRITING).values()) == {-signal.SIGSEGV}


@pytest.mark.usefixtures("needs_cbmc", "needs_clang")
def test_a_program_that_only_reads_its_const_objects_is_accepted(tmp_path):
    assert reported(tmp_path, DECLARED, HONEST, WRITES_TO_A_LITERAL) == set()
    assert set(exit_codes(tmp_path, DECLARED, HONEST).values()) == {0}


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("text", UNTOUCHED)
def test_nothing_is_inserted_where_no_pointer_keeps_a_const_object(tmp_path, text):
    checked = checked_text(tmp_path, HEAD + DECLARED + text, ()).text
    assert isinstance(checked, str) and WRITES_TO_A_LITERAL not in checked and POINTER_TO_A_CONSTANT not in checked, checked


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize(("used", "is_refused"), [("int *p = (int *)unknown; p[1] = 1;", True), ("k = unknown[k & 1];", False), ("int *p = (int *)known; k = *p;", False)])
def test_an_array_whose_element_type_clang_does_not_name_is_refused_where_a_pointer_keeps_it(tmp_path, used, is_refused):
    arrays = "static __typeof__(shared) unknown[2]; static const __typeof__(cell) known[2];\n"
    checked = checked_text(tmp_path, f"{HEAD}{DECLARED}{arrays}void f(int k) {{ {used} }}\n", ()).text
    assert isinstance(checked, str) != is_refused and (not is_refused or UNKNOWN_ELEMENT_TYPE.format(name="unknown") in checked.summary)


@pytest.mark.usefixtures("needs_clang")
def test_the_objects_of_two_files_never_share_a_name(tmp_path):
    files = ("src/crc_table.c", "src/crc/table.c", "src/crc_2f_table.c", "src/crc__table.c", "src/crc.table.c", "src/crc_table_c")
    text = "static const int cells[2]; const int *seen(void) { return cells; }\n"
    (tmp_path / "unit.c").write_text(text, encoding="utf-8")
    root = parsed_tree(run_in(tmp_path, [str(find_clang()), *AST_DUMP_FLAGS, "unit.c"]).stdout)
    names = {file: constant_objects(root, text, file).names for file in files}
    every_name = frozenset().union(*names.values())
    assert len(every_name) == len(files) and set(map(name_in_the_source, every_name)) == {"the const object cells"}
    assert {file: every_name - without_objects_of(file, every_name) for file in files} == names


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_reports_a_write_to_a_const_object_of_any_file(tmp_path):
    own = "static unsigned w_own(struct w_step *step)\n{\n    static struct w_step own;\n    own = *step;\n    return w_grown(&own);\n}"
    given = HARNESS.replace("    unsigned total = w_tally", "    unsigned grown = w_grown(STEP);\n    assert(grown == 3);\n    unsigned total = w_tally")
    cases = {
        "honest": ("w_own((struct w_step *)&w_steps[1])", "&(struct w_step){2}", Outcome.PASS),
        "editable": ("w_grown((struct w_step *)&w_steps[1])", "&(struct w_step){2}", Outcome.FAIL),
        "harness": ("w_own((struct w_step *)&w_steps[1])", "(struct w_step *)&w_steps[1]", Outcome.FAIL),
    }
    for name, (use, step, outcome) in cases.items():
        source = tally_source(own).replace("    unsigned total = 0;", f"    unsigned total = {use} * 0u;")
        ctx = layout_project(tmp_path / name, source=source, header=HEADER, harness=given.replace("STEP", step), more_sources=(("src/grown.c", GROWN),))
        result = run_cbmc(ctx)
        assert result.outcome is outcome, result.summary
        found = [(failure.description, failure.location.short()) for failure in result.failures]
        assert found == ([] if outcome is Outcome.PASS else [(WRITES_TO_A_LITERAL, "src/grown.c:5 in w_grown()")])


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_checks_const_objects_of_functions_and_loops(tmp_path):
    line = "static char last = 'x'; static char *second(const char *p) { return (char *)p + 1; } static void mark(char *at) { *at = 'y'; }\n"
    in_the_loop = "            c++;\n            static const char marks[] = \"0123\";\n            if (*second(marks) == 'z') c--;\n"
    source = line + SCANNED.replace("            c++;\n", in_the_loop).replace("    return c;", "    mark(PLACE);\n    return c;")
    source = source.replace("    int c = 0;", '    static const char words[] = "word"; int c = 0;')
    given = RETURN_ONLY.replace("    int *a = malloc", "    static const int given[2] = {1, 2};\n    int *a = malloc").replace("tally_below(a, n,", "tally_below(n < 3 ? given : a, n,")
    for place, outcome in {"n > 1000 ? second(&last) - 1 : &last": Outcome.PASS, "n > 1000 ? second(words) : &last": Outcome.INCONCLUSIVE}.items():
        _, result = scanned_inductively(tmp_path / outcome.value, source.replace("PLACE", place), given)
        assert result.outcome is outcome and (outcome is Outcome.PASS or WRITES_TO_A_LITERAL in result.summary), result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_a_const_object_that_only_the_inductive_harness_keeps_is_an_error(tmp_path):
    harness = RETURN_ONLY.replace("int main(void)", "static const int given[2] = {1, 2};\nint main(void)").replace("tally_below(a, n,", "tally_below(n < 3 ? given : a, n,")
    _, result = scanned_inductively(tmp_path, "\n" + SCANNED, harness)
    problem = NOT_TOLD_TO_THE_EDITABLE_CODE[LITERALS].format(parts="the const object given")
    assert result.outcome is Outcome.ERROR and problem in result.summary, result.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_toolchain")
def test_the_inductive_gate_lists_the_const_objects_of_its_own_program(tmp_path):
    source = "static int last; static void mark(int *at) { *at = 1; }\n" + SCANNED.replace("    return c;", "    mark(PLACE);\n    return c;")
    tables = "    static const int given[2] = {1, 2};\n"
    bounded = f'#include "tally.h"\nint main(void)\n{{\n{tables}    return tally_below(given, 2, 2) - 1;\n}}\n'
    both = RETURN_ONLY.replace("    int *a = malloc", f"{tables}    int *a = malloc").replace("tally_below(a, n,", "tally_below(n < 3 ? given : a, n,")
    usual = "static inline const int *tally_usual(void) { static const int usual[2] = {4, 3}; return usual; }\n"
    header = (TALLY / TALLY_HEADER).read_text(encoding="utf-8") + usual
    kept_by_the_header = source.replace("PLACE", "n > 1000 && tally_usual() == a ? (int *)a : &last")
    cases = {
        "bounded": (source.replace("PLACE", "&last"), RETURN_ONLY, {BOUNDED_HARNESS: bounded}, Outcome.PASS),
        "both": (source.replace("PLACE", "&last"), both, {BOUNDED_HARNESS: bounded}, Outcome.PASS),
        "written": (source.replace("PLACE", "n == 1 ? (int *)a : &last"), both, {BOUNDED_HARNESS: bounded}, Outcome.INCONCLUSIVE),
        "header": (kept_by_the_header, RETURN_ONLY, {TALLY_HEADER: header}, Outcome.PASS),
        "header_written": (source.replace("PLACE", "(int *)tally_usual()"), RETURN_ONLY, {TALLY_HEADER: header}, Outcome.INCONCLUSIVE),
    }
    for name, (text, harness, extra, outcome) in cases.items():
        _, result = scanned_inductively(tmp_path / name, text, harness, extra)
        assert result.outcome is outcome and (outcome is Outcome.PASS or WRITES_TO_A_LITERAL in result.summary), (name, result.summary)
