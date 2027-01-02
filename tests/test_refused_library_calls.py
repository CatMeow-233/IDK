from __future__ import annotations

import pytest
from library_model_support import symbol_table

from leanc.backends.cbmc.format_calls import LITERAL_FORMAT, LITERAL_STRINGS, ONE_FOR_EACH, UNREAD_CONVERSION
from leanc.backends.cbmc.library_models import (
    ARGUMENTS_NOT_VISIBLE,
    BYTES_LOST,
    DECLARED_WITH_ANOTHER_KIND_OF_TYPE,
    LOCALE_CHANGED,
    MODEL_NOT_MEASURED,
    PADDING_COMPARED,
    RefusedCall,
    called_library_functions,
    refused_calls,
)
from leanc.foundation.models import Location
from leanc.rules.library_models import HAVOC_SLICE

CALLS = """#include <stdio.h>
#include <stdlib.h>
#include <string.h>
struct padded { char kind; int value; };
struct nested { struct padded cells[2]; };
struct packed { int a, b; };
union mixed { char bytes[5]; int word; };
int (*w_printer)(const char *, ...) = printf;
void w_calls(const char *text, struct padded *p, struct nested *n, struct packed *q, union mixed *u, FILE *out)
{
    printf("plain %d %s\\n", 1, "literal");
    fprintf(out, "%s", text ? "yes" : "no");
    printf("%s", text);
    printf(text);
    printf("%d %d", 1);
    printf("%d%n", 1, (int *)0);
    fprintf(out, "%.*s", 3, text);
    printf(&"%s"[1]);
    memcmp(p, p + 1, sizeof *p);
    memcmp((const char *)n, "", 1);
    memcmp(q, q + 1, sizeof *q);
    memcmp(u, "", 1);
    memcmp(text, "abc", 3);
    getenv(text);
    printf("%s", text ? "yes" : text);
    (&memcmp)(p, p + 1, sizeof *p);
    (*memcmp)(p, p + 1, sizeof *p);
    int (*compare)(const void *, const void *, size_t) = memcmp;
    compare(p, p + 1, sizeof *p);
}
"""
CALLS_FILE = "calls.c"
FORMAT_LINES = {
    14: ("literal format", LITERAL_FORMAT), 15: ("fewer arguments", ONE_FOR_EACH), 16: ("writes memory", UNREAD_CONVERSION),
    18: ("literal format", LITERAL_FORMAT),
}
FORMAT_LINES_UNDER_DFCC = FORMAT_LINES | {13: ("%s", LITERAL_STRINGS), 17: ("%.*s", LITERAL_STRINGS), 25: ("%s", LITERAL_STRINGS)}
PADDED_LINES = (19, 20, 22)
POINTER_LINES = (26, 27, 28)
POINTER_LINE = 8


@pytest.mark.parametrize("under_dfcc, format_lines", [(False, FORMAT_LINES), (True, FORMAT_LINES_UNDER_DFCC)], ids=["bounded", "inductive"])
def test_the_refused_calls_of_a_program_carry_their_place_and_reason(tmp_path, needs_cbmc, under_dfcc, format_lines):
    (tmp_path / CALLS_FILE).write_text(CALLS)
    table = symbol_table(tmp_path, CALLS_FILE)
    refused = refused_calls(table, called_library_functions([table])[0], under_dfcc=under_dfcc)
    found = {(call.location.line, call.function): call for call in refused}
    printed = {line: call.reason for (line, function), call in found.items() if function in ("printf", "fprintf")}
    assert set(printed) == {*format_lines, POINTER_LINE}
    assert all(problem in printed[line] and printed[line].endswith(remedy) for line, (problem, remedy) in format_lines.items())
    compared = {line: call.reason for (line, function), call in found.items() if function == "memcmp"}
    assert compared == dict.fromkeys(PADDED_LINES, PADDING_COMPARED) | dict.fromkeys(POINTER_LINES, ARGUMENTS_NOT_VISIBLE)
    assert MODEL_NOT_MEASURED in found[24, "getenv"].reason
    assert found[24, "getenv"].location.function == "w_calls" and found[24, "getenv"].location.file == CALLS_FILE
    assert len(refused) == len(format_lines) + 1 + len(PADDED_LINES) + len(POINTER_LINES) + 1


TYPES = """typedef struct {{ int quot, rem; }} pair; typedef struct {{ float real; }} single; typedef union {{ long whole; double real; }} either;
typedef int lanes __attribute__((vector_size(8))); typedef struct {{ struct {{ lanes at[1]; }} in; }} nested; typedef float _Complex complex;
{declared}
void w_calls(void) {{ {call}; }}
"""
INTEGER_REGISTERS = {
    "long strtol(const char *, char **, int)": "strtol(0, 0, 0)", "char *strtol(const char *, char **, int)": "strtol(0, 0, 0)",
    "pair div(int, int)": "div(1, 1)", "float *malloc(unsigned long)": "malloc(1)", "int isdigit(unsigned)": "isdigit(1)", "void free(double *)": "free(0)",
}
FLOATING_REGISTERS = {
    "float fabsf(float)": "fabsf(1)", "double copysign(double, double)": "copysign(1, 1)", "long double fabsl(long double)": "fabsl(1)",
}
OTHER_REGISTERS = {
    "float atoi(const char *)": "atoi(0)", "int isdigit(float)": "isdigit(1)", "single toupper(int)": "toupper(1)", "either labs(long)": "labs(1)",
    "lanes strtol(const char *, char **, int)": "strtol(0, 0, 0)", "nested div(int, int)": "div(1, 1)", "float rand()": "rand()",
    "complex strtoul(const char *, char **, int)": "strtoul(0, 0, 0)", "double strlen(const char *)": "strlen(0)", "long fabs(double)": "fabs(1)",
    "double copysign(double, long)": "copysign(1, 1)", "long atol(double)": "atol(1)", "long strtol(const char *, char **, float)": "strtol(0, 0, 0)",
}


@pytest.mark.parametrize("declared, call", (INTEGER_REGISTERS | FLOATING_REGISTERS | OTHER_REGISTERS).items())
def test_a_modelled_function_declared_for_other_registers_is_refused(tmp_path, needs_cbmc, declared, call):
    (tmp_path / CALLS_FILE).write_text(TYPES.format(declared=f"extern {declared};", call=call))
    table = symbol_table(tmp_path, CALLS_FILE)
    refused = refused_calls(table, called_library_functions([table])[0])
    place = Location(file=CALLS_FILE, line=3)
    assert refused == ([RefusedCall(call.partition("(")[0], DECLARED_WITH_ANOTHER_KIND_OF_TYPE, place)] if declared in OTHER_REGISTERS else [])


LOCALE_CALLS = """#define _GNU_SOURCE
#include <stdlib.h>
#include <strings.h>
locale_t newlocale(int, const char *, locale_t);
locale_t uselocale(locale_t set) { return set; }
static char *setlocale(int category, const char *name) { return category ? (char *)name : NULL; }
long w_calls(const char *text)
{
    locale_t made = newlocale(1, "", (locale_t)0);
    return uselocale(made) != made && setlocale(1, text) != NULL && READ;
}
"""


@pytest.mark.parametrize("read, refused", [("atol(text)", ["uselocale"]), ("strcasecmp(text, text)", ["uselocale"]), ("labs(3)", []), ("ldiv(3, 1).rem", [])])
def test_a_function_that_sets_the_locale_is_refused_beside_the_models_of_the_c_locale(tmp_path, needs_cbmc, read, refused):
    (tmp_path / CALLS_FILE).write_text(LOCALE_CALLS.replace("READ", read))
    table = symbol_table(tmp_path, CALLS_FILE)
    found = refused_calls(table, called_library_functions([table])[0])
    assert [(call.function, call.reason, call.location.line) for call in found] == [(name, LOCALE_CHANGED, 10) for name in refused]


def test_a_called_function_without_a_visible_reference_is_refused_without_a_place(tmp_path, needs_cbmc):
    (tmp_path / CALLS_FILE).write_text(CALLS)
    table = symbol_table(tmp_path, CALLS_FILE)
    declared = {name: table[name] for name in ("getenv", "memcmp", "printf")}
    assert {call.function: call.location for call in refused_calls(declared, frozenset(declared))} == dict.fromkeys(declared)


BUILT_INS = """void w_calls(unsigned *words, __CPROVER_size_t n)
{
    char bytes[8];
    __CPROVER_array_set(bytes, 0);
    __CPROVER_array_copy(bytes, (char *)words);
    __CPROVER_array_replace((char *)words, bytes);
    __CPROVER_havoc_slice(words, n);
}
"""


def test_the_built_ins_that_lose_bytes_are_refused_and_havoc_slice_where_no_model_answers_it(tmp_path, needs_cbmc):
    (tmp_path / CALLS_FILE).write_text(BUILT_INS)
    table = symbol_table(tmp_path, CALLS_FILE)
    called = called_library_functions([table])[0]
    refused = {call.function: call for call in refused_calls(table, called)}
    assert {name: call.location.line for name, call in refused.items()} == {
        "__CPROVER_array_set": 4, "__CPROVER_array_copy": 5, "__CPROVER_array_replace": 6,
    }
    assert all(BYTES_LOST in call.reason for call in refused.values())
    assert {call.function for call in refused_calls(table, called, under_dfcc=True)} == {*refused, HAVOC_SLICE}
