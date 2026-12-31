from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from check_agreement_support import BOUNDS, Shape, checked_text, model_errors
from inductive_build_support import INDUCTIVE_HARNESS, TALLY, tally_context, tally_spec_data
from inductive_gate_support import codes
from library_model_support import library_prototypes, symbol_table
from record_layout_support import HARNESS, SOURCE_FILE, layout_project, tally_source

from leanc.backends.cbmc import run_cbmc
from leanc.backends.cbmc.execution import ToolProblem, cbmc_limits
from leanc.backends.cbmc.library_models import array_check_model
from leanc.backends.cbmc.object_sizes import object_sizes
from leanc.backends.cbmc.program_inputs import prepare_inputs
from leanc.backends.inductive import run_inductive
from leanc.foundation.reasons import Reason
from leanc.foundation.status import Outcome
from leanc.rules.inserted_checks import OUTSIDE_THE_NAMED_ARRAY
from leanc.rules.known_forms import ATOMIC_ACCESSES, LIBRARY, LOCKED_ACCESSES
from leanc.rules.library_models import FORMAT_ARGUMENT, MEASURED_MODELS, OWN_MODELS, TEXT_ENDS
from leanc.rules.named_arrays import ACCESSES, ARRAY_CHECK_FUNCTIONS, BYTES_BETWEEN, WRITTEN_TEXTS, access_of
from leanc.rules.writable_literals import WRITERS, WRITTEN_ARGUMENTS, written_through

pytestmark = pytest.mark.usefixtures("needs_clang")

DECLARATIONS = """typedef unsigned long size_t; typedef struct { short x, y; } point;
char *strcpy(char *, const char *); char *strncpy(char *, const char *, size_t); char *strcat(char *, const char *); char *strncat(char *, const char *, size_t);
void *memcpy(void *, const void *, size_t); void *memmove(void *, const void *, size_t); void *memset(void *, int, size_t); void bzero(void *, size_t);
int memcmp(const void *, const void *, size_t); int strcmp(const char *, const char *); int strncmp(const char *, const char *, size_t);
int strcasecmp(const char *, const char *); int strncasecmp(const char *, const char *, size_t); size_t strlen(const char *); char *strchr(const char *, int); char *strrchr(const char *, int);
int puts(const char *); int snprintf(char *, size_t, const char *, ...); long time(long *); long strtol(const char *, char **, int); int step(int *k) { return (*k)++; }
struct inner { char code[4]; }; struct last { int id; char hack[1]; }; struct open { int id; char tail[]; };
typedef char *text;
struct item { char name[4], full[8], rows[3][4], cube[2][2][4]; int cells[3]; point points[2]; struct inner inner; long times[2]; char *ends[2], word[8]; int id; struct last lasts[2]; };
typedef struct { short count; char text[6]; } line;
static struct item zero, ab = {"ab", "abcdefg", {"ab", "ab", "ab"}, {{"ab"}}, {0}, {{0}}, {"ab"}, {0}, {0}, "abcdefg", 7};
static struct item full = {"abcd", "efg", {"abcd", "abcd", "abcd"}, {{"abcd"}}, {0}, {{0}}, {"abcd"}, {0}, {0}, "abcdefg", 7};
"""
OBJECTS = "struct item r = ab, u = full, *p = &r, *q = &u; char big[160] = {0}; const char *text = &\"aaaaaaaaaaaa\"[12 - b]; "
STEPS, SIZES, CASES_OF_A_RUN = range(3), range(1, 9), 60
PLACES = {
    "p->name": lambda a: 4, "r.name + a": lambda a: 4 - a, "&(*p).name[a]": lambda a: 4 - a, "a + (p->name)": lambda a: 4 - a, "&*p->name": lambda a: 4,
    "(char *)&p->name": lambda a: 4, "p->rows[a]": lambda a: 4, "*(p->rows + a)": lambda a: 4, "&p->rows[a][1]": lambda a: 3, "p->cube[1][a & 1] + 2": lambda a: 2,
    "(char *)&p->rows[a]": lambda a: 12 - 4 * a, "(char *)(p->cells + a)": lambda a: 12 - 4 * a, "(char *)&p->points[a & 1]": lambda a: 8 - 4 * (a & 1),
    "p->inner.code": lambda a: 4, "(a ? p->name : p->full)": lambda a: 4 if a else 8, "(a, p->name + 1)": lambda a: 3, "(a ? p->name : big)": lambda a: 4 if a else 99, "__builtin_choose_expr(1, &p->name[a], big)": lambda a: 4 - a,
    "({ char *x = p->name; x + a; })": lambda a: 4 - a, "strchr(p->name, 'b') + a": lambda a: 3 - a, "p->full + 6 - a": lambda a: 2 + a,
    "p->full - 1 + a": lambda a: 7 + 2 - a if a else 0, "&p->rows[step(&a)][1]": lambda a: 3, "p->name + step(&a)": lambda a: 4 - a,
}
VARIABLES = {
    "char *at = p->name;": ("at", lambda a: 4), "char *at; at = p->name + 1;": ("at", lambda a: 3), "char *at = p->name; at += a;": ("at", lambda a: 4 - a),
    "char *at = p->name; at++;": ("&at[a]", lambda a: 3 - a), "char *start = p->name, *at = start + a;": ("at", lambda a: 4 - a),
    "char *at = big; if (a) at = p->name;": ("at", lambda a: 4 if a else 99), "char *at = p->name; if (a) at = big;": ("at", lambda a: 99 if a else 4),
    "char *at = p->name; at = 0; at = p->full;": ("at", lambda a: 8), "char *at = p->full; at = a ? p->name : at;": ("at", lambda a: 4 if a else 8),
    "char *at = 0; for (int i = 0; i <= a; i++) { char *row = p->rows[i]; at = row; }": ("at", lambda a: 4), "char (*row)[4] = p->rows;": ("row[a]", lambda a: 4),
    "char (*row)[4] = p->rows + a;": ("*row", lambda a: 4), "char *at = p->name; ": ("at++", lambda a: 4), "char *at;": ("(at = p->name)", lambda a: 4), "char *at = {p->name};": ("at + a", lambda a: 4 - a),
    "char *at = p->name; switch (a) { case 0: at++; }": ("at", lambda a: 4 if a else 3), "int *at = p->cells;": ("(char *)(at + a)", lambda a: 12 - 4 * a),
}
KEY_TO_ITEM = "struct item *back = (struct item *)(key - __builtin_offsetof(struct item, {})); memset(back, 0, {});"
CALLS = {
    "strcpy(p->name, text);": lambda b: b > 3, "strcpy(big, q->name);": lambda b: True, "strcpy(big, p->name);": lambda b: False,
    "strcat(p->name, text);": lambda b: b > 1, "strcat(strcpy(p->name, \"a\"), text);": lambda b: b > 2,
    "strcpy(strchr(p->name, 'b') ?: p->name, text);": lambda b: b > 2, "strcpy(strchr(p->name, 'z') ?: p->name, text);": lambda b: b > 3, "strcat(big, q->name);": lambda b: True, "strncat(p->name, text, b);": lambda b: b > 1,
    "strncat(p->name, text, 1);": lambda b: False, "strncat(big, q->name, b);": lambda b: b > 4, "strncpy(p->name, text, 4);": lambda b: False,
    "strncpy(p->name, text, 5);": lambda b: True, "strncpy(big, q->name, b);": lambda b: b > 4, "strncpy(big, p->name, 8);": lambda b: False,
    "memcpy(p->name, big, b);": lambda b: b > 4, "memcpy(big, p->name, b);": lambda b: b > 4, "memmove(p->name, p->full, b);": lambda b: b > 4,
    "memmove(p->full, p->name, b);": lambda b: b > 4, "memset(p->name, 1, b);": lambda b: b > 4, "bzero(p->name, b);": lambda b: b > 4, "memset(p->name, 1, 2 * sizeof(int));": lambda b: True,
    "(void)memcmp(p->name, q->name, b);": lambda b: b > 4, "(void)strlen(p->name);": lambda b: False, "(void)strlen(q->name);": lambda b: True,
    "(void)strchr(q->name, 'd');": lambda b: False, "(void)strchr(q->name, 'z');": lambda b: True, "(void)strchr(p->name, 'z');": lambda b: False,
    "(void)strrchr(q->name, 'a');": lambda b: True, "char *at = q->name; puts(at);": lambda b: True, "char *at = p->name; puts(at + 1);": lambda b: False,
    "char *at = q->name; (void)strtol(at, 0, 10);": lambda b: True, "(void)strtol(strchr(p->name, 'a'), 0, 10);": lambda b: False,
    "(void)strcmp(q->name, \"abcx\");": lambda b: False, "(void)strcmp(q->name, \"abcdx\");": lambda b: True, "(void)strcmp(big, q->name);": lambda b: False,
    "(void)strcmp(q->name, p->full);": lambda b: True, "(void)strcasecmp(\"ABCDEFG\", q->name);": lambda b: True, "(void)strcasecmp(\"ABxD\", q->name);": lambda b: False,
    "(void)strncasecmp(q->name, \"ABCDEFGH\", b);": lambda b: b > 4, "(void)strncasecmp(\"xb\", q->name, b);": lambda b: False,
    "(void)strncmp(q->name, p->full, b);": lambda b: b > 4, "(void)strncmp(text, p->full, 9);": lambda b: False,
    "memset(p->rows[1], 0, 4 * b);": lambda b: b > 2, "memset(p->rows[0], 0, sizeof p->rows);": lambda b: False, "memset(&p->rows[0][0], 0, sizeof p->rows);": lambda b: False,
    "memset(*(p->rows + 2), 0, 4 * b);": lambda b: b > 1, "memset(p->cube[0][0], 0, sizeof p->cube);": lambda b: False, "memset(p->rows[1], 0, 4 * b - 1);": lambda b: b > 1,
    "char (*row)[4] = p->rows; memset(row[1], 0, 4 * b);": lambda b: b > 2, "char *at = p->rows[1]; memset(at, 0, 4 * b);": lambda b: b > 2,
    "memmove(p->rows[0], p->rows[1], 2 * sizeof p->rows[0]);": lambda b: False, "time(&p->times[b & 3]);": lambda b: (b & 3) > 1,
    "(void)strtol(\"7\", p->ends + (b & 3), 10);": lambda b: (b & 3) > 1, "(void)__atomic_load_n(&p->cells[b & 3], 5);": lambda b: b & 3 == 3,
    "__sync_fetch_and_add(&p->cells[b & 3], 1);": lambda b: b & 3 == 3, "__atomic_store_n(p->cells + (b & 3), 1, 5);": lambda b: b & 3 == 3,
    "strncpy(b & 1 ? p->name : p->full, text, 6);": lambda b: b & 1 == 1, "strncpy(b & 1 ? p->full : p->name, text, 6);": lambda b: b & 1 == 0,
    "strcpy(p->name, \"four\");": lambda b: True, "strcpy(p->lasts[0].hack, text);": lambda b: True,
    "strcpy(memset(p->name, 0, 4), text);": lambda b: b > 3, "strcat(strncpy(p->name, \"a\", 2), text);": lambda b: b > 2, "strcpy(memcpy(p->name, \"a\", 2), text);": lambda b: b > 3,
    "strcpy(memmove(p->name, \"a\", 2), text);": lambda b: b > 3, "strcpy(strcat(p->name, \"c\"), text);": lambda b: b > 3, "strcpy(strncat(p->name, \"c\", 1), text);": lambda b: b > 3,
    "strcpy(strrchr(p->name, 'b'), text);": lambda b: b > 2, "char *at = p->rows[0]; char (*rows)[4] = (char (*)[4])big; at = rows[1]; memset(at, 0, 4 * b);": lambda b: False,
    "char **end = p->ends; if (b & 1) end = 0; (void)strtol(\"7\", end, 10);": lambda b: False, "<% char *at = p->name; strcpy(at, text); %>": lambda b: b > 3,
    "switch (b) { char *at; default: at = p->name; strcpy(at, text); }": lambda b: b > 3, "char *at = p->name, **to = &at; *to = big; strcpy(at, text);": lambda b: False,
    "(void)strlen((struct inner){\"ab\"}.code);": lambda b: False, "(void)strlen((struct item){\"abcd\", \"x\"}.name);": lambda b: True,
    "(void)strcmp(p->name, (struct inner){\"ab\"}.code);": lambda b: False, "strcpy(p->name, (char[2][8]){\"no\", \"later\"}[b & 1]);": lambda b: b & 1 == 1,
    "{strcat(strcpy((char[8]){0}, p->name), \"c\");}": lambda b: False, "const char *at = (const char[2][4]){\"off\", \"on\"}[b & 1]; puts(at); (void)strlen(at);": lambda b: False,
    "for (int i = 0; i < 2; i++) strcpy(p->rows[i], (struct inner){\"ab\"}.code);": lambda b: False, "bzero((struct item[2]){0}[b & 1].name, b);": lambda b: b > 4,
    "struct { char (*rows[2])[4]; int id; } all = {{p->rows, p->rows}, 0}; (void)__atomic_load_n(&all.rows[b & 1], 5);": lambda b: False,
    "char *key = p->full; " + KEY_TO_ITEM.format("full", "sizeof *back"): lambda b: False, "char *key = p->name; " + KEY_TO_ITEM.format("name", "sizeof *back"): lambda b: False,
    "void *start = p->full - 4; struct item *back = start; memset(back, 0, sizeof *back);": lambda b: False,
    "memset((line *)((char *)&p->rows[1] - 6), 0, sizeof(line));": lambda b: False, "struct item *back = (struct item *)(p->name + a); memset(back, 0, 4 + b);": lambda b: True,
    "struct inner *end = (struct inner *)(p->name + 4 + (b & 3) - sizeof *end); memset(end, 0, sizeof *end);": lambda b: b & 3 != 0,
}
BUILT_INS = (
    "(void)__builtin_mul_overflow(1, 2, {});", "(void)__builtin_ssub_overflow(1, 2, {});", "int v = 1; __atomic_load(&v, {}, 5);", "int v = 1; __atomic_load({}, &v, 5);",
    "int v = 1; __atomic_store(&v, {}, 5);", "int v = 1, w = 2; __atomic_exchange(&v, {}, &w, 5);", "int v = 1, w = 2; __atomic_exchange(&v, &w, {}, 5);",
    "int v = 1, w = 2; struct {{ int *at; }} kept = {{ {} }}; __atomic_exchange(&v, kept.at, &w, 5);",
    "int v = 1, w = 2; struct {{ int *at; }} kept = {{ {} }}; __atomic_exchange(&v, &w, kept.at, 5);",
    "int v = 1, *e = {}; (void)__atomic_compare_exchange_n(&v, e, 2, 0, 5, 5);", "int v = 1, w = 2; (void)__atomic_compare_exchange(&v, &w, {}, 0, 5, 5);",
    "int v = 1, w = 2; (void)__atomic_compare_exchange({}, &w, &v, 0, 5, 5);", "(void)__atomic_add_fetch({}, 1, 5);",
)
UNCHANGED = (
    "char own[4]; strcpy(own, s);", "memcpy(d, s, n);", 'strcpy(l->hack, "ab");', "memset(o->tail, 0, n);", "memset(p->name, 0, 4);", 'strcmp(p->name, "abc");',
    "memset(&p->id, 0, n);", "__CPROVER_assume(strlen(p->name) < 4);", "char *at = d; strcpy(at, s);", "strncmp(p->name, s, 4);", "memset(p->cells, 0, 12);", 'strcpy(d, "ab");', 'strcpy(p->name, "abc");', "memcpy(d, p, sizeof *p);",
    'char *at = p->name; snprintf(p->full, 8, "%s", s);', "memset(p->cells, 0, sizeof p->cells);", "memcpy(p->name, s, sizeof(p->name));", "memset(p->rows, 0, sizeof p->rows);", "strncpy(p->full, s, sizeof p->full - 1);", "memcpy(p->name, s, sizeof(int));", "memcpy(p->rows[n], s, 4);",
)
NOT_SURELY_INSIDE = (
    "memset(p->points, 0, sizeof p->points);", "memcpy(p->name, s, sizeof s);", "memcpy(p->name, s, sizeof(char *));", "memset(p->name, 0, sizeof p->full);", "memcpy(p->name, s, sizeof(text));",
    "strncpy(p->name, s, sizeof(int) - sizeof(long));", "memset(p->cells, 0, sizeof p->cells + 1);", "memcpy(p->name, s, sizeof(char[n]));", "char *at = p->full; memset(at, 0, sizeof p->full);",
    'char *at = p->name; snprintf(n ? p->full : at, 8, "%s", s);', 'char *at = p->name; snprintf(n ? at : p->full, 8, "%s", s);',
)
NOT_CHECKED_BY_THE_NAMED_ARRAY = {
    "__builtin_va_start", "__builtin_va_end", "__builtin_va_copy", "strtod", "strtof", "strtold", *(f"{start}strto{kind}max" for start in ("", "__isoc23_") for kind in "iu"),
}
NO_POINTER_INTO_AN_ARRAY = {"free", "realloc", "fputc", "putc", TEXT_ENDS}
WRONG = {
    "strcpy": "strcpy(line.name, text);", "strcat": "line.name[0] = count & 1 ? 'x' : 0; strcat(line.name, text);", "strncat": "line.name[0] = count & 1 ? 'x' : 0; strncat(line.name, text, 4);", "memcpy": "memcpy(line.name, text, strlen(text) + 1);",
    "memset": "memset(line.name, 'x', count + 4);", "variable": "char *at = line.name; strcpy(at, text);",
    "snprintf": "char *at = line.name; snprintf(at, sizeof line.full, \"%u\", (unsigned)count + 99995);",
    "sprintf": "char *at = count ? line.name : line.full; sprintf(at, \"%s-%u\", text, 77u);",
    "printf": "memcpy(line.name, \"Hugo\", 4); char *at = line.name; printf(\"%u %s\\n\", 1u, at);",
    "precision": "char *at = line.name; memcpy(at, \"Hugo\", 4); printf(\"%.*s\\n\", (int)count + 1, at + 1);",
    "strcmp": "memcpy(line.name, \"Hugo\", 4); char *at = line.name; count = strcmp(at, \"HugoB\") == 0;",
    "strlen": "memcpy(line.name, \"Hugo\", 4); line.full[0] = 0; count = strlen(line.name);",
}
SOURCE = """#include <stdio.h>
#include <string.h>
struct w_line {{ char mark[2]; char name[4]; char full[12]; }};
static unsigned w_named(size_t count)
{{
    struct w_line line = {{"", "", "Ada"}}, *p = &line;
    char text[6] = {{0}};
    for (size_t i = 0; i < count && i < @; i++) {{
        text[i] = 'a';
    }}
    {body}
    return p->full[0] == 'A' ? 0 : 1;
}}
"""


def _names(checked: str) -> bool:
    return OUTSIDE_THE_NAMED_ARRAY in checked


CONTRACT = {
    "file": "src/tally.c", "line": 7, "invariant": ["0 <= i", "i <= n", "0 <= c", "c <= i"], "assigns": ["i", "c", "at", "mark"], "decreases": "n - i",
}
LOOP = """#include "tally.h"
#include <string.h>
struct mark { unsigned char key[4]; int seen; };
int tally_below(const int *a, int n, int x)
{
    struct mark mark = {{0}, 0}; unsigned char *at; int c = 0;
    for (int i = 0; i < n; i++) {
        at = mark.key;
        memcpy(at, &a[i], @SIZE@);
        if (a[i] < x) {
            c++;
        }
    }
    return c;
}
"""


def _errors(directory: Path, shapes: list[tuple[Shape, tuple]]) -> list[set[str]]:
    directory.mkdir()
    return model_errors(directory, shapes, DECLARATIONS, unwind=14)


def _wrong_cases(directory: Path, cases: list[tuple[str, tuple, bool]]) -> list[tuple[str, tuple]]:
    shapes = [(Shape(OBJECTS + code, ("int", "int")), given) for code, given, _ in cases]
    starts = range(0, len(shapes), CASES_OF_A_RUN)
    found = [errors for at in starts for errors in _errors(directory / str(at), shapes[at : at + CASES_OF_A_RUN])]
    return [(code, given) for (code, given, is_wrong), errors in zip(cases, found) if (errors == {BOUNDS}) != is_wrong or errors - {BOUNDS}]


@pytest.mark.usefixtures("needs_cbmc")
def test_every_spelling_of_a_place_in_an_array_has_the_end_of_that_array(tmp_path):
    spelled = [("", place, room) for place, room in PLACES.items()] + [(declared, place, room) for declared, (place, room) in VARIABLES.items()]
    cases = [(f"{declared} memset({place}, 1, b);", (a, b), b > room(a)) for declared, place, room in spelled for a in STEPS for b in (room(a), room(a) + 1) if 0 < b < 13 and b % 4]
    cases += [(f"{declared} strcpy({place}, text);", (a, b), b >= room(a)) for declared, place, room in spelled for a in STEPS for b in (room(a) - 1, room(a)) if 0 < b < 9]
    assert _wrong_cases(tmp_path, cases) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_every_library_function_reads_and_writes_what_the_check_says(tmp_path):
    assert _wrong_cases(tmp_path, [(code, (0, b), is_wrong(b)) for code, is_wrong in CALLS.items() for b in SIZES]) == []


@pytest.mark.usefixtures("needs_cbmc")
def test_every_built_in_reads_and_writes_inside_the_array_that_each_pointer_names(tmp_path):
    assert _wrong_cases(tmp_path, [(code.format("&p->cells[b]"), (0, b), b == 3) for code in BUILT_INS for b in (2, 3)]) == []


@pytest.mark.parametrize("code", UNCHANGED)
def test_a_call_that_cbmc_checks_itself_or_that_surely_stays_inside_gets_no_check(tmp_path, code):
    text = f"{DECLARATIONS}void f(struct item *p, struct last *l, struct open *o, char *d, const char *s, size_t n) {{ {code} }}\n"
    assert not _names(checked_text(tmp_path, text, ()).text)


@pytest.mark.parametrize("code", NOT_SURELY_INSIDE)
def test_a_call_whose_size_does_not_say_that_it_stays_inside_gets_a_check(tmp_path, code):
    text = f"{DECLARATIONS}void f(struct item *p, const char *s, size_t n) {{ {code} }}\n"
    assert _names(checked_text(tmp_path, text, ()).text)


@pytest.mark.parametrize(
    "declared, call",
    [("char *strcpy(char *);", "strcpy(p->name)"), ("void *memcpy(void *, void *);", "memcpy(p->name, p)"), ("int strlen(void);", "strlen()")],
)
def test_a_call_with_too_few_arguments_gets_no_check(tmp_path, declared, call):
    text = f"{declared} struct item {{ char name[4], full[8]; }}; void f(struct item *p) {{ {call}; }}\n"
    assert not _names(checked_text(tmp_path, text, ()).text)


@pytest.mark.usefixtures("needs_cbmc")
def test_the_memory_models_see_no_other_object_and_no_other_size(tmp_path):
    code = "memset(p->cells, 0, n * sizeof(int)); memcpy(p->points, s, (size_t)n); memmove(&p->points[n & 1], p->points, sizeof(point)); at = p->points; strcpy(p->name, s);"
    text = f"{DECLARATIONS}void f(struct item *p, const char *s, size_t n) {{ point *at; {code} memset(at, 0, n * sizeof *at); (void)memcmp(p->points, s, n); }}\n"
    checked = checked_text(tmp_path, text, ()).text
    assert _names(checked) and BYTES_BETWEEN in checked
    (tmp_path / "raw.i").write_text(text)
    (tmp_path / "checked.i").write_text(checked)
    assert object_sizes([symbol_table(tmp_path, "raw.i")]) == object_sizes([symbol_table(tmp_path, "checked.i")])


@pytest.mark.parametrize("name", ARRAY_CHECK_FUNCTIONS)
def test_a_function_name_of_the_check_is_refused(tmp_path, name):
    problem = checked_text(tmp_path, f"_Bool {name}(void) {{ return 1; }}\n", ()).text
    assert isinstance(problem, ToolProblem) and name in problem.summary


def test_every_function_that_the_checks_define_is_known_by_name():
    defined = re.findall(r"^[\w ]+?[ *]+(__VERIFIER_\w+)\([^;{]*\)\n\{", array_check_model(), re.M)
    assert sorted(defined) == sorted(ARRAY_CHECK_FUNCTIONS)


def test_every_modelled_function_that_gets_a_pointer_has_an_entry(tmp_path):
    declared = library_prototypes(tmp_path)
    given = {name: declared[name].partition("(")[2] for name in (OWN_MODELS | MEASURED_MODELS).intersection(declared)}
    pointers = {name for name, parameters in given.items() if "*" in parameters and not name.startswith("__CPROVER_")}
    assert pointers - NO_POINTER_INTO_AN_ARRAY - FORMAT_ARGUMENT.keys() <= ACCESSES.keys()
    for name, access in ACCESSES.items():
        parameters = given[name].split(",") if name in given else []
        assert all("*" in parameters[at] for at in access if parameters), name


def test_every_pointer_that_another_table_calls_written_has_a_check():
    for name in {*LIBRARY, *ATOMIC_ACCESSES, *LOCKED_ACCESSES, *WRITERS, *WRITTEN_ARGUMENTS} - NOT_CHECKED_BY_THE_NAMED_ARRAY:
        written = {argument["at"] for argument in written_through(name, [{"at": at} for at in range(3)])}
        in_known_forms = LIBRARY[name].writes.keys() if name in LIBRARY else written
        assert name.startswith("__CPROVER_") or written | in_known_forms <= access_of(name).keys() | WRITTEN_TEXTS.get(name, {}).keys(), name
        assert name.startswith("__CPROVER_") or written == set(in_known_forms), name


def test_a_generic_atomic_built_in_has_a_check_for_each_of_its_pointers():
    generic = {name: len(access_of(name)) for name in ATOMIC_ACCESSES if not name.endswith("_n") and "fetch" not in name}
    assert generic == {"__atomic_load": 2, "__atomic_store": 2, "__atomic_exchange": 3, "__atomic_compare_exchange": 3}


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
@pytest.mark.parametrize("name", WRONG)
def test_the_bounded_gate_finds_a_library_call_that_leaves_a_member(tmp_path, name):
    source = SOURCE.format(body=WRONG[name])
    wrong = run_cbmc(layout_project(tmp_path / "wrong", source=tally_source(source.replace("@", "5"), "w_named(count) * 0")))
    assert wrong.outcome is Outcome.FAIL and {failure.description for failure in wrong.failures} == {OUTSIDE_THE_NAMED_ARRAY}, wrong.summary
    assert wrong.failures[0].location.short().startswith(SOURCE_FILE)


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_the_bounded_gate_passes_library_calls_that_stay_inside(tmp_path):
    body = "strcpy(line.name, text); char *at = line.name; strcpy(at, text); memcpy(p->name, text, strlen(text) + 1); count = strlen(line.name);"
    body += "line.name[0] = count & 1 ? 'x' : 0; line.name[1] = 0; strcat(at, count & 2 ? \"yz\" : \"z\"); "
    body += 'count += strlen((struct w_line){"", "ab"}.name); count += strcmp(line.name, (struct w_line){"", "ab"}.name) == 0; '
    body += 'puts(strcat(strcpy((char[8]){0}, line.name), "c")); const char *word = (const char[2][4]){"off", "on"}[count & 1]; puts(word); '
    body += 'snprintf(at, sizeof line.name, "%u", (unsigned)count + 12345); printf("%s\\n", at + 1); memcpy(at, "Hugo", 4); printf("%.*s %.4s\\n", 3, at + 1, at);'
    honest = run_cbmc(layout_project(tmp_path, source=tally_source(SOURCE.format(body=body).replace("@", "3"), "w_named(count) * 0")))
    assert honest.outcome is Outcome.PASS, honest.summary


@pytest.mark.usefixtures("needs_cbmc", "needs_layout_tools")
def test_a_library_call_of_the_harness_is_checked_too(tmp_path):
    held = "struct held { char name[4]; int id; };\nint main(void)\n{\n    struct held held = {\"\", 7};\n    char *at = held.name;\n    memset(at, 1, @);\n"
    harness = HARNESS.replace("int main(void)\n{\n", held)
    assert harness != HARNESS
    lost = run_cbmc(layout_project(tmp_path, source=tally_source(""), harness=re.sub("@", "5", harness)))
    assert OUTSIDE_THE_NAMED_ARRAY in {failure.description for failure in lost.failures}, lost.summary


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("size, outcome", [("4", Outcome.PASS), ("i & 7", Outcome.INCONCLUSIVE)])
def test_the_inductive_gate_follows_a_pointer_that_a_contract_loop_sets(tmp_path, size, outcome):
    source = tmp_path / "tally.c"
    source.write_text(LOOP.replace("@SIZE@", size), encoding="utf-8")
    harness = (TALLY / "harness" / "return_only.c").read_text(encoding="utf-8")
    ctx = tally_context(
        tmp_path, data=tally_spec_data(("tally_below",)), source=source, contracts=json.dumps({"loops": [CONTRACT]}), extra={INDUCTIVE_HARNESS: harness}
    )
    prepare_inputs(ctx, cbmc_limits(ctx), [], with_vacuity=False)
    result = run_inductive(ctx)
    assert result.outcome is outcome, result.summary
    if outcome is not Outcome.PASS:
        assert set(codes(result)) == {Reason.PROPERTY_UNPROVED} and OUTSIDE_THE_NAMED_ARRAY in result.summary
