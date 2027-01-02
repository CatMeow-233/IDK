from __future__ import annotations

from functools import reduce
from operator import or_
from pathlib import Path

import pytest
from check_agreement_support import checked_text
from enum_operand_support import SOURCE
from record_layout_support import HARNESS, layout_project

from leanc.backends.cbmc import operand_conversions, run_cbmc
from leanc.foundation.models import StageResult
from leanc.foundation.status import Outcome
from leanc.rules.argument_lists import LIST_USED_AGAIN
from leanc.rules.array_check_functions import ENDS_IF
from leanc.rules.byte_flows import numbers_show_other_bytes
from leanc.rules.cut_pointers import may_cut_a_pointer
from leanc.rules.inserted_checks import KNOWN_OBJECT, OTHER_ARGUMENT
from leanc.rules.union_arrays import ADDED_MEMBER

TABLE = "unsigned w_tally(const unsigned char *table, size_t count);\n"
HEADER = f"#ifndef W_H\n#define W_H\n#include <stddef.h>\n{TABLE}{{}}#endif\n"
ENTRY = "struct entry { int value; int times; };\ninline void set_entry(struct entry *e, int value) { e->value = value; e->times += 1; }\n"
ONE_ENTRY = "unsigned one(struct entry *e, int value) { set_entry(e, value); return (unsigned)e->value; }\n"
ROWS = """static void filled(struct entry *rows, const unsigned char *table, size_t count)
{
    for (size_t i = 0; i < count; i++)
        set_entry(&rows[i], table[i]);
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct entry rows[4] = {{0, 0}}, last = {0, 0};
    filled(rows, table, count);
    return count ? one(&last, rows[count - 1].value) : 0;
}
"""
WORD = "union word { char bytes[4]; unsigned number; };\n"
SUM = """#include <stdarg.h>
#include "w.h"
double sum_of(int n, ...)
{
    va_list list;
    double sum = 0;
    va_start(list, n);
    while (n-- > 0)
        sum += va_arg(list, double);
    va_end(list);
    return sum;
}
"""
MEAN = f"""#include "w.h"
{WORD}static unsigned same(unsigned n) {{ return ((union word)n).number; }}
unsigned w_tally(const unsigned char *table, size_t count)
{{
    double first = count > 0 ? table[0] : 0;
    return same(2) == 2 ? (unsigned)sum_of(2, first, 1.0) + CLAIM : 0;
}}
"""
ITEM = """struct item { char name[4]; unsigned level; const struct item *next; };
unsigned levels(const struct item *item);
"""
LEVELS = """#include "w.h"
static const struct item *skip(const struct item *item) { return item->name[0] ? item : item->next; }
unsigned levels(const struct item *item)
{
    unsigned sum = 0;
    while (item && (item = skip(item))) {
        sum += item->level;
        item = item->next;
    }
    return sum;
}
"""
FOUND = """#include "w.h"
#include <string.h>
static const struct item *skip(const struct item *item, const char *name)
{
    while (item && strcmp(item->name, name) != 0)
        item = item->next;
    return item;
}
unsigned w_tally(const unsigned char *table, size_t count)
{
    struct item last = {"", 5, 0}, first = {"b", 1, &last};
    memcpy(last.name, "xyz", count);
    last.name[3] = 0;
    const struct item *found = skip(&first, "x");
    return found == (count == 1 ? &last : 0) && levels(&first) == (count ? 6 : 1) + CLAIM ? (table ? 1 : 0) : 9999;
}
"""


def _gate(directory: Path, source: str, more: str, header: str) -> StageResult:
    return run_cbmc(layout_project(directory, source=source, header=HEADER.format(header), harness=HARNESS.replace("count <= 4", "count <= 3"), more_sources=(("src/more.c", more),)))


@pytest.mark.usefixtures("needs_clang")
def test_a_shared_function_gets_the_same_checks_in_every_file(tmp_path):
    texts = (f"{ENTRY}{ONE_ENTRY}", f"typedef unsigned long size_t; struct entry; unsigned one(struct entry *, int);\n{ENTRY}{ROWS}")
    units = [checked_text(_directory(tmp_path, number), f'# 1 "{SOURCE}"\n{text}', ()) for number, text in enumerate(texts)]
    program = reduce(or_, (unit.tells for unit in units))
    alone, together = ([_shared_function(text) for text in made] for made in ([unit.text for unit in units], [unit.text_beside(program) for unit in units]))
    assert ENDS_IF not in alone[0] and ENDS_IF in alone[1]
    assert together == [alone[1], alone[1]]


def _shared_function(text: str, name: str = "void set_entry(") -> str:
    return next(line for line in text.split("\n") if name in line)


WRAPPER = (
    "typedef __builtin_va_list va_list; int summed(int n, va_list ap);\n{}"
    "inline int sum_all(int n, ...) {{ va_list ap; __builtin_va_start(ap, n); int r = {}(n, ap); __builtin_va_end(ap); return r; }}\n"
)
COPYING = "int {}(int n, va_list ap) {{ va_list own; __builtin_va_copy(own, ap); int r = __builtin_va_arg(own, int); __builtin_va_end(own); return r + n; }}\n"


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("header, is_marked", [(WRAPPER.format("", "summed"), True), (WRAPPER.format(f"static {COPYING.format('copied')}", "copied"), False)], ids=["external", "static"])
def test_a_shared_function_hands_a_list_over_in_one_way_in_every_file(tmp_path, header, is_marked):
    texts = (f"{header}{COPYING.format('summed')}", f"{header}int f(int a) {{ return sum_all(1, a); }}\n")
    wrappers = [_shared_function(checked_text(_directory(tmp_path, number), f'# 1 "{SOURCE}"\n{text}', ()).text, "int sum_all(") for number, text in enumerate(texts)]
    assert wrappers[0] == wrappers[1] and (LIST_USED_AGAIN in wrappers[0]) == is_marked


def _directory(tmp_path: Path, number: int) -> Path:
    (tmp_path / str(number)).mkdir()
    return tmp_path / str(number)


@pytest.mark.usefixtures("needs_toolchain")
def test_the_gate_takes_such_a_function_for_one_definition(tmp_path):
    result = _gate(tmp_path, f'#include "w.h"\n{ROWS}', f'#include "w.h"\nextern inline void set_entry(struct entry *e, int value);\n{ONE_ENTRY}', f"{ENTRY}{ONE_ENTRY.partition(' {')[0]};\n")
    assert result.outcome is Outcome.PASS, result.summary


@pytest.mark.usefixtures("needs_clang")
def test_the_arguments_of_a_unit_beside_a_refused_one_have_no_marks(tmp_path):
    called = 'static float seen(int n, ...) { __builtin_va_list l; __builtin_va_start(l, n); float f = (float)__builtin_va_arg(l, double); __builtin_va_end(l); return f; }\n'
    unit = checked_text(tmp_path, f'# 1 "{SOURCE}"\n{called}float share(float f, char c) {{ return seen(1, f, c, 1.0f); }}\n', ())
    beside = unit.beside_a_refused_unit().text
    assert OTHER_ARGUMENT in unit.text and f"{ADDED_MEMBER}kind" in unit.text
    assert OTHER_ARGUMENT not in beside and ADDED_MEMBER not in beside
    assert "seen(1, ((double)(f)), ((int)(c)), ((double)(1.0f)))" in beside


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("0", Outcome.ERROR), ("5000", Outcome.FAIL)])
def test_a_refused_unit_reads_and_passes_arguments_as_the_others_do(tmp_path, claim, outcome):
    result = _gate(tmp_path, MEAN.replace("CLAIM", claim), SUM, "double sum_of(int n, ...);\n")
    assert result.outcome is outcome and "CBMC cannot convert `(union word)n`" in result.summary, result.summary
    assert OTHER_ARGUMENT not in {failure.description for failure in result.failures}


@pytest.mark.usefixtures("needs_toolchain")
@pytest.mark.parametrize("claim, outcome", [("0", Outcome.PASS), ("1", Outcome.FAIL)])
def test_private_functions_of_one_name_walk_lists_whose_links_only_the_checks_prove(tmp_path, claim, outcome):
    result = _gate(tmp_path, FOUND.replace("CLAIM", claim), LEVELS, ITEM)
    assert result.outcome is outcome and ("pointers" in result.details["raw"]) == (outcome is Outcome.PASS), result.summary
    assert KNOWN_OBJECT not in {failure.description for failure in result.failures}


ARRAY_OR_POINTER = {
    "a member or nothing": "struct s { int x; char t[4]; }; int f(int c, struct s *p) { const char *u = c ? p->t : 0; struct s *q = c ? p : (void *)0; q->t[c] = 1; return u[0]; }",
    "two kinds of pointers": "static int g(const void *w) { return w != 0; } int f(int c, short *p, const void *w) { long own[2] = {1, 2}; const void *v = c ? p : w; return g(c ? own : w) + (v == p); }",
    "a member that a cursor keeps": "struct s { char t[4]; struct s *next; }; struct k { char *at; }; void f(int c, struct s *p) { struct k k = {c ? p->t : 0}; k.at[c] = 0; }",
}


@pytest.mark.usefixtures("needs_clang")
@pytest.mark.parametrize("name", ARRAY_OR_POINTER)
def test_the_written_type_of_an_array_beside_nothing_changes_no_answer_about_the_program(tmp_path, monkeypatch, name):
    answers = []
    for directory in ("written", "as it was"):
        (tmp_path / directory).mkdir()
        unit = checked_text(tmp_path / directory, f'# 1 "{SOURCE}"\n{ARRAY_OR_POINTER[name]}\n', ())
        answers.append((unit.tells, may_cut_a_pointer([unit.tree], unit.tells.array_flows), numbers_show_other_bytes([unit.tree]), unit.checked))
        monkeypatch.setattr(operand_conversions, "decayed_arrays", lambda root: ())
    written, as_it_was = answers
    assert written[:-1] == as_it_was[:-1] and written[-1] != as_it_was[-1]
    assert written[1] == (name == "a member that a cursor keeps")
